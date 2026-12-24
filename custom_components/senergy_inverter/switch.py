"""Bật tắt sạc pin từ lưới của biến tần Senergy."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, REG_GRID_CHARGE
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
                [SenergyGridChargeSwitch(coordinator.settings, "grid_charge")], config_subentry_id=subentry_id
            )


class SenergyGridChargeSwitch(SenergySettingEntity, SwitchEntity):
    """Cho phép lấy điện lưới sạc pin."""

    _register = REG_GRID_CHARGE

    @property
    def is_on(self) -> bool | None:
        return None if self.raw_value is None else self.raw_value == "1"

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_write(self._register, "1")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_write(self._register, "0")
