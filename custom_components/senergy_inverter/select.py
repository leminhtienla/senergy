"""Chọn chế độ làm việc và ưu tiên PV của biến tần Senergy."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, REG_BACKUP_PV_PRIORITY, REG_WORK_MODE
from .settings import SenergySettingEntity, SenergySettingsCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Tạo entity cài đặt cho biến tần có tài khoản kỹ thuật viên."""
    for subentry_id, coordinator in hass.data[DOMAIN][entry.entry_id].items():
        if coordinator.settings:
            async_add_entities(
                [
                    SenergySettingSelect(coordinator.settings, "work_mode"),
                    SenergySettingSelect(coordinator.settings, "backup_pv_priority"),
                ], config_subentry_id=subentry_id
            )


_WORK_MODES = {
    "0": "self_consumption",
    "1": "feed_in_priority",
    "2": "time_based",
    "3": "backup",
}
_PV_PRIORITIES = {"0": "battery_first", "1": "load_first"}
# Chế độ theo giờ cần lịch sạc/xả riêng: chỉ hiện khi biến tần đang dùng, không cho chọn
_READ_ONLY_OPTIONS = {"time_based"}


class SenergySettingSelect(SenergySettingEntity, SelectEntity):
    """1 cài đặt dạng danh sách."""

    def __init__(self, coordinator: SenergySettingsCoordinator, key: str) -> None:
        super().__init__(coordinator, key)
        work_mode = key == "work_mode"
        self._register = REG_WORK_MODE if work_mode else REG_BACKUP_PV_PRIORITY
        self._values = _WORK_MODES if work_mode else _PV_PRIORITIES

    @property
    def options(self) -> list[str]:
        current = self.current_option
        return [
            option
            for option in self._values.values()
            if option not in _READ_ONLY_OPTIONS or option == current
        ]

    @property
    def current_option(self) -> str | None:
        return self._values.get(self.raw_value or "")

    async def async_select_option(self, option: str) -> None:
        if option == self.current_option and option in _READ_ONLY_OPTIONS:
            return
        value = next(key for key, name in self._values.items() if name == option)
        await self.coordinator.async_write(self._register, value)
