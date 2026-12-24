"""Đọc và ghi cài đặt biến tần bằng tài khoản kỹ thuật viên."""
from __future__ import annotations

import asyncio
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import SenergyApiError, SenergyCloudApi
from .const import (
    ACCOUNT_TYPE_TECHNICIAN,
    CONF_ACCOUNT_TYPE,
    CONF_MEMBER_ID,
    CONF_PASSWORD,
    DOMAIN,
    SETTING_POLL_INTERVAL,
    SETTING_REGISTERS,
    SETTING_TIMEOUT,
    SETTINGS_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


def get_settings_api(hass: HomeAssistant, entry: ConfigEntry) -> SenergyCloudApi | None:
    """API cài đặt: tài khoản kỹ thuật viên của entry này, nếu không thì của entry khác.

    Không có tài khoản kỹ thuật viên nào trong HA thì không có chức năng cài đặt.
    """
    for candidate in (entry, *hass.config_entries.async_entries(DOMAIN)):
        if candidate.data.get(CONF_ACCOUNT_TYPE) == ACCOUNT_TYPE_TECHNICIAN:
            return SenergyCloudApi(
                async_get_clientsession(hass),
                candidate.data[CONF_MEMBER_ID],
                candidate.data[CONF_PASSWORD],
                account_type=ACCOUNT_TYPE_TECHNICIAN,
            )
    return None


class SenergySettingsCoordinator(DataUpdateCoordinator[dict[str, str]]):
    """Giá trị cài đặt của 1 biến tần. Chỉ quét khi có entity cài đặt được bật."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: SenergyCloudApi,
        goods_id: str,
    ) -> None:
        self.api = api
        self.goods_id = goods_id
        self._lock = asyncio.Lock()
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"senergy_inverter_settings_{goods_id}",
            update_interval=timedelta(seconds=SETTINGS_SCAN_INTERVAL),
        )

    async def _async_update_data(self) -> dict[str, str]:
        try:
            return await self.api.async_get_settings(self.goods_id, SETTING_REGISTERS)
        except SenergyApiError as err:
            raise UpdateFailed(f"Lỗi đọc cài đặt {self.goods_id}: {err}") from err

    async def _async_wait(
        self, registers: tuple[str, ...], expected: dict[str, str] | None = None
    ) -> dict[str, str]:
        """Chờ biến tần xác nhận, rồi đọc lại; expected thì phải khớp giá trị."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + SETTING_TIMEOUT
        while loop.time() < deadline:
            await asyncio.sleep(SETTING_POLL_INTERVAL)
            done, result = await self.api.async_get_setting_status(self.goods_id)
            # Ngay sau khi gửi, máy chủ có thể còn trả kết quả của lệnh trước
            if not done or not set(registers) <= result.keys():
                continue
            if expected and any(result[reg] == "2" for reg in registers):
                raise SenergyApiError("Biến tần không nhận giá trị này")
            values = await self.api.async_get_settings(
                self.goods_id, SETTING_REGISTERS
            )
            if not expected or all(values.get(k) == v for k, v in expected.items()):
                return values
        raise SenergyApiError(
            f"Biến tần chưa xác nhận sau {SETTING_TIMEOUT} giây, hãy kiểm tra lại"
        )

    async def async_write(self, register: str, value: str) -> None:
        """Ghi 1 cài đặt, chờ xác nhận và đọc lại."""
        async with self._lock:
            try:
                await self.api.async_tech_login()
                values = await self.api.async_get_settings(
                    self.goods_id, SETTING_REGISTERS
                )
                if register not in values:
                    raise SenergyApiError("Biến tần không có mục cài đặt này")
                old = values[register]
                if old != value:
                    await self.api.async_write_settings(
                        self.goods_id, {register: value}
                    )
                    values = await self._async_wait((register,), {register: value})
                    _LOGGER.info(
                        "%s: đổi cài đặt %s từ %s sang %s",
                        self.goods_id, register, old, value,
                    )
            except SenergyApiError as err:
                # Lệnh có thể đã tới biến tần: đọc lại để không hiện giá trị sai
                await self.async_refresh()
                raise HomeAssistantError(f"Không đổi được cài đặt: {err}") from err
            self.async_set_updated_data(values)

    async def async_reread(self) -> None:
        """Yêu cầu biến tần gửi lại cài đặt (khi đã đổi trên máy hoặc app)."""
        async with self._lock:
            try:
                await self.api.async_tech_login()
                await self.api.async_request_settings(self.goods_id, SETTING_REGISTERS)
                values = await self._async_wait(SETTING_REGISTERS)
            except SenergyApiError as err:
                raise HomeAssistantError(f"Không đọc được cài đặt: {err}") from err
            self.async_set_updated_data(values)


class SenergySettingEntity(CoordinatorEntity[SenergySettingsCoordinator]):
    """Entity cài đặt: mặc định tắt, người dùng tự bật cho từng biến tần."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False
    _register: str | None = None

    def __init__(self, coordinator: SenergySettingsCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.goods_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.goods_id)})

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.coordinator.data is None:
            await self.coordinator.async_request_refresh()

    @property
    def raw_value(self) -> str | None:
        return (self.coordinator.data or {}).get(self._register or "")

    @property
    def available(self) -> bool:
        return super().available and (
            self._register is None or self.raw_value is not None
        )
