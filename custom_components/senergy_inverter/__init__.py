"""Senergy Cloud Inverter integration cho Home Assistant."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SenergyApiError, SenergyAuthError, SenergyCloudApi
from .const import (
    ACCOUNT_TYPE_MEMBER,
    CONF_ACCOUNT_TYPE,
    CONF_CUSTOMER_MEMBER_ID,
    CONF_DATA_SIGN,
    CONF_GOODS_ID,
    CONF_LOGIN_SIGN,
    CONF_MEMBER_ID,
    CONF_PASSWORD,
    DOMAIN,
)
from .coordinator import SenergyDataUpdateCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Thiết lập config entry (tương thích cả entry thành viên v0.2.x lẫn kỹ thuật viên)."""
    session = async_get_clientsession(hass)
    api = SenergyCloudApi(
        session,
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
        hass,
        api,
        entry.data[CONF_GOODS_ID],
        entry.data.get(CONF_DATA_SIGN),
    )
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Gỡ config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
