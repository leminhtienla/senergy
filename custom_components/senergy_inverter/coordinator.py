"""DataUpdateCoordinator cho Senergy Cloud Inverter."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SenergyApiError, SenergyCloudApi
from .const import (
    ACCOUNT_TYPE_TECHNICIAN,
    CONF_ACCOUNT_TYPE,
    CONF_GOODS_ID,
    DEFAULT_SCAN_INTERVAL,
)

if TYPE_CHECKING:
    from .settings import SenergySettingsCoordinator

_LOGGER = logging.getLogger(__name__)


def is_technician_account(entry: ConfigEntry) -> bool:
    """Entry chỉ giữ tài khoản kỹ thuật viên (biến tần nằm ở subentry).

    Entry kỹ thuật viên tạo từ 0.3.x có sẵn goods_id nên vẫn là entry 1 biến tần.
    """
    return (
        entry.data.get(CONF_ACCOUNT_TYPE) == ACCOUNT_TYPE_TECHNICIAN
        and CONF_GOODS_ID not in entry.data
    )


class SenergyDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator poll dữ liệu InverterDetailInfoNewone định kỳ."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: SenergyCloudApi,
        goods_id: str,
        data_sign: str | None = None,
    ) -> None:
        self.api = api
        self.goods_id = goods_id
        self.data_sign = data_sign or None
        # Có khi HA đã lưu một tài khoản kỹ thuật viên (xem settings.py)
        self.settings: SenergySettingsCoordinator | None = None
        super().__init__(
            hass,
            _LOGGER,
            name=f"senergy_inverter_{goods_id}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.api.async_get_inverter_detail(
                self.goods_id, self.data_sign
            )
        except SenergyApiError as err:
            raise UpdateFailed(
                f"Lỗi lấy dữ liệu biến tần {self.goods_id}: {err}"
            ) from err
