"""Senergy Cloud Inverter integration cho Home Assistant."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import SenergyApiError, SenergyAuthError, SenergyCloudApi
from .const import (
    ACCOUNT_TYPE_MEMBER,
    ACCOUNT_TYPE_TECHNICIAN,
    CONF_ACCOUNT_TYPE,
    CONF_CUSTOMER_MEMBER_ID,
    CONF_DATA_SIGN,
    CONF_GOODS_ID,
    CONF_LOGIN_SIGN,
    CONF_MEMBER_ID,
    CONF_PASSWORD,
    DOMAIN,
    SUBENTRY_TYPE_INVERTER,
)
from .coordinator import SenergyDataUpdateCoordinator, is_technician_account
from .services import async_setup_services
from .settings import SenergySettingsCoordinator, get_settings_api

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Đăng ký service dùng chung cho mọi config entry."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Thiết lập entry 1 biến tần hoặc entry tài khoản kỹ thuật viên."""
    # Khoá là subentry_id; entry 1 biến tần (không có subentry) dùng khoá None
    coordinators: dict[str | None, SenergyDataUpdateCoordinator]
    if is_technician_account(entry):
        coordinators = await _async_setup_technician(hass, entry)
        # Thêm / xoá biến tần thì nạp lại entry
        entry.async_on_unload(entry.add_update_listener(_async_reload))
    else:
        coordinators = {None: await _async_setup_single(hass, entry)}

    if settings_api := get_settings_api(hass, entry):
        for coordinator in coordinators.values():
            coordinator.settings = SenergySettingsCoordinator(
                hass, entry, settings_api, coordinator.goods_id
            )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinators
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_setup_single(
    hass: HomeAssistant, entry: ConfigEntry
) -> SenergyDataUpdateCoordinator:
    api = SenergyCloudApi(
        async_get_clientsession(hass),
        entry.data[CONF_MEMBER_ID],
        entry.data[CONF_PASSWORD],
        login_sign=entry.data.get(CONF_LOGIN_SIGN),
        account_type=entry.data.get(CONF_ACCOUNT_TYPE, ACCOUNT_TYPE_MEMBER),
        customer_member_id=entry.data.get(CONF_CUSTOMER_MEMBER_ID),
    )
    try:
        await api.async_login()
    except SenergyAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except SenergyApiError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = SenergyDataUpdateCoordinator(
        hass, api, entry.data[CONF_GOODS_ID], entry.data.get(CONF_DATA_SIGN)
    )
    await coordinator.async_config_entry_first_refresh()
    return coordinator


async def _async_setup_technician(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str | None, SenergyDataUpdateCoordinator]:
    """Đăng nhập kỹ thuật viên 1 lần, mở 1 phiên cho mỗi khách hàng."""

    def make_api(customer_id: str | None = None) -> SenergyCloudApi:
        return SenergyCloudApi(
            async_get_clientsession(hass),
            entry.data[CONF_MEMBER_ID],
            entry.data[CONF_PASSWORD],
            account_type=ACCOUNT_TYPE_TECHNICIAN,
            customer_member_id=customer_id,
        )

    try:
        await make_api().async_tech_login()
    except SenergyAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except SenergyApiError as err:
        raise ConfigEntryNotReady(str(err)) from err

    apis: dict[str, SenergyCloudApi] = {}
    coordinators: dict[str | None, SenergyDataUpdateCoordinator] = {}
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_INVERTER:
            continue
        customer_id = subentry.data[CONF_CUSTOMER_MEMBER_ID]
        if customer_id not in apis:
            apis[customer_id] = api = make_api(customer_id)
            try:
                await api.async_login_as_customer(customer_id)
            except SenergyApiError as err:
                # Một khách lỗi không được chặn các khách khác; coordinator sẽ
                # tự đăng nhập lại ở lần quét sau.
                _LOGGER.warning("Chưa mở được phiên của một khách hàng: %s", err)
        coordinators[subentry.subentry_id] = SenergyDataUpdateCoordinator(
            hass, apis[customer_id], subentry.data[CONF_GOODS_ID]
        )
    for coordinator in coordinators.values():
        await coordinator.async_refresh()
    return coordinators


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Gỡ config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
