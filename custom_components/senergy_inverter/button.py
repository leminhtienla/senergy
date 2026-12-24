"""Đọc lại cài đặt từ biến tần Senergy."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .settings import SenergySettingEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Tạo entity cài đặt cho biến tần có tài khoản kỹ thuật viên."""
    for subentry_id, coordinator in hass.data[DOMAIN][entry.entry_id].items():
        if coordinator.settings:
            async_add_entities(
                [SenergyRereadButton(coordinator.settings, "reread_settings")], config_subentry_id=subentry_id
            )


class SenergyRereadButton(SenergySettingEntity, ButtonEntity):
    """Bấm sau khi đổi cài đặt trên màn hình biến tần hoặc app của hãng."""

    async def async_press(self) -> None:
        await self.coordinator.async_reread()
