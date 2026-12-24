"""SOC ngưng xả khi hòa lưới của biến tần Senergy."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    DOMAIN,
    MAX_END_SOC,
    MIN_END_SOC,
    REG_CAPACITY_MODE,
    REG_OFF_GRID_END_SOC,
    REG_ON_GRID_END_SOC,
    REG_PROTOCOL,
)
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
                [SenergyOnGridEndSoc(coordinator.settings, "on_grid_end_soc")], config_subentry_id=subentry_id
            )


def _to_int(value: str | None) -> int | None:
    try:
        return int(value or "")
    except ValueError:
        return None


class SenergyOnGridEndSoc(SenergySettingEntity, NumberEntity):
    """Mức SOC mà pin ngưng xả khi còn điện lưới (ngõ pin 1)."""

    _register = REG_ON_GRID_END_SOC
    _attr_native_step = 1
    _attr_native_max_value = MAX_END_SOC
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.BOX

    @property
    def available(self) -> bool:
        """Chỉ có khi firmware hỗ trợ và biến tần quản lý pin theo SOC."""
        data = self.coordinator.data or {}
        return (
            super().available
            and (_to_int(data.get(REG_PROTOCOL)) or 0) >= 1047
            and data.get(REG_CAPACITY_MODE) == "0"
        )

    @property
    def native_min_value(self) -> float:
        """Không thấp hơn mức SOC kết thúc xả đang đặt trên biến tần."""
        floor = _to_int((self.coordinator.data or {}).get(REG_OFF_GRID_END_SOC)) or 0
        return min(max(MIN_END_SOC, floor), MAX_END_SOC)

    @property
    def native_value(self) -> int | None:
        return _to_int(self.raw_value)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_write(self._register, str(int(round(value))))
