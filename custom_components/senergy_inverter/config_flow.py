"""Config flow cho Senergy Cloud Inverter (hỗ trợ cả thành viên & kỹ thuật viên)."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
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
)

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


class CannotFetchData(HomeAssistantError):
    """Không lấy được dữ liệu biến tần."""


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow cho Senergy Cloud Inverter."""

    VERSION = 1

    def __init__(self) -> None:
        self._account_type: str = ACCOUNT_TYPE_MEMBER
        self._member_id: str = ""
        self._password: str = ""
        self._customer_member_id: str | None = None
        self._api: SenergyCloudApi | None = None
        self._customers: list[dict[str, Any]] = []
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
            self._customer_member_id = None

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
                    self._customers = await self._api.async_list_customers()
                    if not self._customers:
                        errors["base"] = "no_customers"
                    else:
                        return await self.async_step_select_customer()
                else:
                    await self._api.async_login()
                    self._inverters = await self._api.async_list_inverters()
                    if not self._inverters:
                        errors["base"] = "no_inverters"
                    else:
                        return await self.async_step_select_inverter()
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

    async def async_step_select_customer(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Bước 2 (chỉ kỹ thuật viên): Chọn tài khoản khách hàng."""
        errors: dict[str, str] = {}
        assert self._api is not None

        if user_input is not None:
            customer_id = user_input[CONF_CUSTOMER_MEMBER_ID]
            try:
                self._inverters = await self._api.async_list_customer_inverters(
                    customer_id
                )
            except SenergyAuthError:
                errors["base"] = "invalid_auth"
            except SenergyApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception(
                    "Lỗi không xác định khi lấy biến tần của khách %s", customer_id
                )
                errors["base"] = "unknown"
            else:
                if not self._inverters:
                    errors["base"] = "no_inverters"
                else:
                    self._customer_member_id = customer_id
                    return await self.async_step_select_inverter()

        options: list[SelectOptionDict] = []
        for cust in self._customers:
            cid = str(cust.get("MemberID") or "").strip()
            note = str(cust.get("Note") or "").strip()
            kwp = cust.get("Kwp")
            parts = [cid]
            if note:
                parts.append(note)
            if kwp not in (None, "", 0, "0"):
                parts.append(f"{kwp} kWp")
            options.append(SelectOptionDict(value=cid, label=" · ".join(parts)))

        schema = vol.Schema(
            {
                vol.Required(CONF_CUSTOMER_MEMBER_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="select_customer",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "member_id": self._member_id,
                "count": str(len(self._customers)),
            },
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

            owner_id = (
                self._customer_member_id
                if self._account_type == ACCOUNT_TYPE_TECHNICIAN
                and self._customer_member_id
                else self._member_id
            )
            await self.async_set_unique_id(f"{owner_id}_{goods_id}")
            self._abort_if_unique_id_configured()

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
                if self._customer_member_id:
                    entry_data[CONF_CUSTOMER_MEMBER_ID] = self._customer_member_id
                return self.async_create_entry(title=device_name, data=entry_data)

        options: list[SelectOptionDict] = []
        for inv in self._inverters:
            gid = inv["goods_id"]
            gname = inv.get("goods_name") or gid
            model = inv.get("model_name") or ""
            label = f"{gname} — {model} ({gid})" if model else f"{gname} ({gid})"
            options.append(SelectOptionDict(value=gid, label=label))

        schema = vol.Schema(
            {
                vol.Required(CONF_GOODS_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_DEVICE_NAME, default=""): str,
            }
        )
        owner_display = self._customer_member_id or self._member_id
        return self.async_show_form(
            step_id="select_inverter",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "owner_id": owner_display,
                "count": str(len(self._inverters)),
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Cấu hình lại entry hiện có (đổi mật khẩu / tên thiết bị, tự sinh sign)."""
        entry = self._get_reconfigure_entry()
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
