"""Config flow cho Senergy Cloud Inverter (hỗ trợ cả thành viên & kỹ thuật viên)."""
from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import SenergyApiError, SenergyAuthError, SenergyCloudApi
from .const import (
    ACCOUNT_TYPE_MEMBER,
    ACCOUNT_TYPE_TECHNICIAN,
    CONF_ACCOUNT_TYPE,
    CONF_CUSTOMER_MEMBER_ID,
    CONF_DATA_SIGN,
    CONF_DEVICE_NAME,
    CONF_GOODS_ID,
    CONF_LOGIN_SIGN,
    CONF_MEMBER_ID,
    CONF_PASSWORD,
    DOMAIN,
    SUBENTRY_TYPE_INVERTER,
)
from .coordinator import is_technician_account

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ACCOUNT_TYPE, default=ACCOUNT_TYPE_MEMBER): SelectSelector(
            SelectSelectorConfig(
                options=[ACCOUNT_TYPE_MEMBER, ACCOUNT_TYPE_TECHNICIAN],
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="account_type",
            )
        ),
        vol.Required(CONF_MEMBER_ID): str,
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)

# Khi cấu hình lại (đổi mật khẩu / tên): giữ nguyên loại tài khoản, MemberID,
# customer_member_id và GoodsID (unique_id không đổi). Sign tự sinh lại.
STEP_RECONFIGURE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
        vol.Optional(CONF_DEVICE_NAME, default="Senergy Inverter"): str,
    }
)


async def _validate_entry_data(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Kiểm tra đăng nhập và đọc thử InverterDetailInfoNewone."""
    session = async_get_clientsession(hass)
    api = SenergyCloudApi(
        session,
        data[CONF_MEMBER_ID],
        data[CONF_PASSWORD],
        login_sign=data.get(CONF_LOGIN_SIGN),
        account_type=data.get(CONF_ACCOUNT_TYPE, ACCOUNT_TYPE_MEMBER),
        customer_member_id=data.get(CONF_CUSTOMER_MEMBER_ID),
    )
    await api.async_login()
    result = await api.async_get_inverter_detail(
        data[CONF_GOODS_ID], data.get(CONF_DATA_SIGN)
    )
    if not result or "GoodsID" not in result:
        raise CannotFetchData(
            f"Không nhận được dữ liệu hợp lệ từ GoodsID={data[CONF_GOODS_ID]}"
        )


def _inverter_configured(hass: HomeAssistant, goods_id: str) -> bool:
    """Biến tần đã có ở entry riêng hoặc dưới một tài khoản kỹ thuật viên."""
    return any(
        entry.data.get(CONF_GOODS_ID) == goods_id
        or any(
            sub.data.get(CONF_GOODS_ID) == goods_id
            for sub in entry.subentries.values()
        )
        for entry in hass.config_entries.async_entries(DOMAIN)
    )


def _customer_schema(customers: list[dict[str, Any]]) -> vol.Schema:
    options: list[SelectOptionDict] = []
    for cust in customers:
        cid = str(cust.get("MemberID") or "").strip()
        parts = [cid]
        if note := str(cust.get("Note") or "").strip():
            parts.append(note)
        kwp = cust.get("Kwp")
        if kwp not in (None, "", 0, "0"):
            parts.append(f"{kwp} kWp")
        options.append(SelectOptionDict(value=cid, label=" · ".join(parts)))
    return vol.Schema(
        {
            vol.Required(CONF_CUSTOMER_MEMBER_ID): SelectSelector(
                SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
            )
        }
    )


def _inverter_schema(inverters: list[dict[str, str]]) -> vol.Schema:
    options: list[SelectOptionDict] = []
    for inv in inverters:
        gid = inv["goods_id"]
        gname = inv.get("goods_name") or gid
        model = inv.get("model_name") or ""
        label = f"{gname} — {model} ({gid})" if model else f"{gname} ({gid})"
        options.append(SelectOptionDict(value=gid, label=label))
    return vol.Schema(
        {
            vol.Required(CONF_GOODS_ID): SelectSelector(
                SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
            ),
            vol.Optional(CONF_DEVICE_NAME, default=""): str,
        }
    )


class CannotFetchData(HomeAssistantError):
    """Không lấy được dữ liệu biến tần."""


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow cho Senergy Cloud Inverter."""

    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: config_entries.ConfigEntry
    ) -> dict[str, type[config_entries.ConfigSubentryFlow]]:
        """Chỉ entry tài khoản kỹ thuật viên mới có nút thêm biến tần."""
        if is_technician_account(config_entry):
            return {SUBENTRY_TYPE_INVERTER: InverterSubentryFlow}
        return {}

    def __init__(self) -> None:
        self._account_type: str = ACCOUNT_TYPE_MEMBER
        self._member_id: str = ""
        self._password: str = ""
        self._api: SenergyCloudApi | None = None
        self._inverters: list[dict[str, str]] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Bước 1: Chọn loại tài khoản và đăng nhập."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._account_type = user_input[CONF_ACCOUNT_TYPE]
            self._member_id = user_input[CONF_MEMBER_ID].strip()
            self._password = user_input[CONF_PASSWORD]

            session = async_get_clientsession(self.hass)
            self._api = SenergyCloudApi(
                session,
                self._member_id,
                self._password,
                account_type=self._account_type,
            )

            try:
                if self._account_type == ACCOUNT_TYPE_TECHNICIAN:
                    await self._api.async_tech_login()
                    # Chỉ lưu tài khoản; biến tần được thêm sau dưới dạng subentry
                    await self.async_set_unique_id(
                        f"{ACCOUNT_TYPE_TECHNICIAN}_{self._member_id}"
                    )
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"Kỹ thuật viên {self._member_id}",
                        data={
                            CONF_ACCOUNT_TYPE: ACCOUNT_TYPE_TECHNICIAN,
                            CONF_MEMBER_ID: self._member_id,
                            CONF_PASSWORD: self._password,
                        },
                    )
                else:
                    await self._api.async_login()
                    self._inverters = await self._api.async_list_inverters()
                    if not self._inverters:
                        errors["base"] = "no_inverters"
                    else:
                        return await self.async_step_select_inverter()
            except AbortFlow:
                raise
            except SenergyAuthError:
                errors["base"] = "invalid_auth"
            except SenergyApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Lỗi không xác định khi đăng nhập Senergy")
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    async def async_step_select_inverter(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Bước cuối: Chọn 1 biến tần để tạo config entry."""
        errors: dict[str, str] = {}
        assert self._api is not None

        inv_map = {inv["goods_id"]: inv for inv in self._inverters}

        if user_input is not None:
            goods_id = user_input[CONF_GOODS_ID]
            chosen = inv_map.get(goods_id, {})
            custom_name = (user_input.get(CONF_DEVICE_NAME) or "").strip()
            default_name = chosen.get("goods_name") or goods_id
            device_name = custom_name or default_name

            await self.async_set_unique_id(f"{self._member_id}_{goods_id}")
            self._abort_if_unique_id_configured()
            if _inverter_configured(self.hass, goods_id):
                return self.async_abort(reason="already_configured")

            try:
                result = await self._api.async_get_inverter_detail(goods_id)
                if not result or "GoodsID" not in result:
                    raise CannotFetchData(
                        f"Không nhận được dữ liệu từ GoodsID={goods_id}"
                    )
            except SenergyAuthError:
                errors["base"] = "invalid_auth"
            except CannotFetchData:
                errors["base"] = "cannot_fetch_data"
            except SenergyApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception(
                    "Lỗi không xác định khi kiểm tra biến tần %s", goods_id
                )
                errors["base"] = "unknown"
            else:
                entry_data: dict[str, Any] = {
                    CONF_ACCOUNT_TYPE: self._account_type,
                    CONF_MEMBER_ID: self._member_id,
                    CONF_PASSWORD: self._password,
                    CONF_GOODS_ID: goods_id,
                    CONF_DEVICE_NAME: device_name,
                }
                return self.async_create_entry(title=device_name, data=entry_data)

        return self.async_show_form(
            step_id="select_inverter",
            data_schema=_inverter_schema(self._inverters),
            errors=errors,
            description_placeholders={
                "owner_id": self._member_id,
                "count": str(len(self._inverters)),
            },
        )

    def _current_entry(self) -> config_entries.ConfigEntry:
        """Entry đang được cấu hình lại hoặc đang cần đăng nhập lại."""
        if self.source == config_entries.SOURCE_REAUTH:
            return self._get_reauth_entry()
        return self._get_reconfigure_entry()

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> config_entries.FlowResult:
        """HA gọi khi đăng nhập hỏng: dùng chung form nhập lại mật khẩu."""
        return await self.async_step_reconfigure()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Cấu hình lại entry hiện có (đổi mật khẩu / tên thiết bị, tự sinh sign)."""
        entry = self._current_entry()
        if is_technician_account(entry):
            return await self.async_step_reconfigure_account()
        errors: dict[str, str] = {}

        if user_input is not None:
            new_data = dict(entry.data)
            new_data[CONF_PASSWORD] = user_input[CONF_PASSWORD]
            new_name = (user_input.get(CONF_DEVICE_NAME) or "").strip()
            new_data[CONF_DEVICE_NAME] = (
                new_name or entry.data.get(CONF_DEVICE_NAME) or entry.title
            )
            # Xóa sign cũ (nếu nâng cấp từ v0.2.x) để luôn tự sinh sign theo mật khẩu mới
            new_data.pop(CONF_LOGIN_SIGN, None)
            new_data.pop(CONF_DATA_SIGN, None)

            try:
                await _validate_entry_data(self.hass, new_data)
            except SenergyAuthError:
                errors["base"] = "invalid_auth"
            except CannotFetchData:
                errors["base"] = "cannot_fetch_data"
            except SenergyApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Lỗi không xác định khi cấu hình lại Senergy")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    title=new_data[CONF_DEVICE_NAME],
                    data=new_data,
                )

        suggested = {
            CONF_DEVICE_NAME: entry.data.get(CONF_DEVICE_NAME, entry.title),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_RECONFIGURE_SCHEMA, suggested
            ),
            errors=errors,
            description_placeholders={
                "member_id": entry.data.get(CONF_MEMBER_ID, ""),
                "goods_id": entry.data.get(CONF_GOODS_ID, ""),
            },
        )

    async def async_step_reconfigure_account(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Đổi mật khẩu tài khoản kỹ thuật viên cho mọi biến tần bên dưới."""
        entry = self._current_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            api = SenergyCloudApi(
                async_get_clientsession(self.hass),
                entry.data[CONF_MEMBER_ID],
                user_input[CONF_PASSWORD],
                account_type=ACCOUNT_TYPE_TECHNICIAN,
            )
            try:
                await api.async_tech_login()
            except SenergyAuthError:
                errors["base"] = "invalid_auth"
            except SenergyApiError:
                errors["base"] = "cannot_connect"
            else:
                # Entry đang chạy có update listener tự nạp lại khi dữ liệu đổi;
                # entry lỗi đăng nhập thì chưa có listener nên phải nạp lại ở đây.
                reload_here = not entry.update_listeners
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )
                if reload_here:
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(
                    reason="reauth_successful"
                    if self.source == config_entries.SOURCE_REAUTH
                    else "reconfigure_successful"
                )

        return self.async_show_form(
            step_id="reconfigure_account",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    )
                }
            ),
            errors=errors,
            description_placeholders={"member_id": entry.data[CONF_MEMBER_ID]},
        )


class InverterSubentryFlow(config_entries.ConfigSubentryFlow):
    """Thêm một biến tần vào tài khoản kỹ thuật viên đã lưu."""

    def __init__(self) -> None:
        self._api: SenergyCloudApi | None = None
        self._customers: list[dict[str, Any]] = []
        self._customer_member_id: str = ""
        self._inverters: list[dict[str, str]] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Đăng nhập bằng tài khoản đã lưu rồi cho chọn khách hàng."""
        errors: dict[str, str] = {}
        if self._api is None:
            data = self._get_entry().data
            api = SenergyCloudApi(
                async_get_clientsession(self.hass),
                data[CONF_MEMBER_ID],
                data[CONF_PASSWORD],
                account_type=ACCOUNT_TYPE_TECHNICIAN,
            )
            try:
                await api.async_tech_login()
                self._customers = await api.async_list_customers()
            except SenergyAuthError:
                return self.async_abort(reason="invalid_auth")
            except SenergyApiError:
                return self.async_abort(reason="cannot_connect")
            if not self._customers:
                return self.async_abort(reason="no_customers")
            self._api = api

        if user_input is not None:
            customer_id = user_input[CONF_CUSTOMER_MEMBER_ID]
            try:
                self._inverters = await self._api.async_list_customer_inverters(
                    customer_id
                )
            except SenergyAuthError:
                errors["base"] = "customer_login_failed"
            except SenergyApiError:
                errors["base"] = "cannot_connect"
            else:
                if self._inverters:
                    self._customer_member_id = customer_id
                    return await self.async_step_select_inverter()
                errors["base"] = "no_inverters"

        return self.async_show_form(
            step_id="user",
            data_schema=_customer_schema(self._customers),
            errors=errors,
            description_placeholders={"count": str(len(self._customers))},
        )

    async def async_step_select_inverter(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Chọn biến tần của khách và tạo subentry."""
        errors: dict[str, str] = {}
        assert self._api is not None
        if user_input is not None:
            goods_id = user_input[CONF_GOODS_ID]
            if _inverter_configured(self.hass, goods_id):
                return self.async_abort(reason="already_configured")
            try:
                result = await self._api.async_get_inverter_detail(goods_id)
            except SenergyApiError:
                errors["base"] = "cannot_connect"
            else:
                if "GoodsID" in result:
                    names = {i["goods_id"]: i["goods_name"] for i in self._inverters}
                    name = (user_input.get(CONF_DEVICE_NAME) or "").strip()
                    name = name or names.get(goods_id) or goods_id
                    return self.async_create_entry(
                        title=name,
                        data={
                            CONF_CUSTOMER_MEMBER_ID: self._customer_member_id,
                            CONF_GOODS_ID: goods_id,
                        },
                        unique_id=goods_id,
                    )
                errors["base"] = "cannot_fetch_data"

        return self.async_show_form(
            step_id="select_inverter",
            data_schema=_inverter_schema(self._inverters),
            errors=errors,
            description_placeholders={
                "owner_id": self._customer_member_id,
                "count": str(len(self._inverters)),
            },
        )
