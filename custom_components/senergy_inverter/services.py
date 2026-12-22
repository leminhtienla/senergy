"""Service của Senergy Cloud Inverter."""
from __future__ import annotations

from datetime import timedelta
import logging
from pathlib import Path
import re
from typing import Any

import voluptuous as vol

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.util import dt as dt_util

from .api import SenergyApiError
from .const import (
    ATTR_DEVICE_ID,
    ATTR_END_DATE,
    ATTR_INCLUDE_DATA,
    ATTR_START_DATE,
    DOMAIN,
    EXPORT_DIR,
    MAX_HISTORY_DAYS,
    SERVICE_EXPORT_HISTORY,
)
from .coordinator import SenergyDataUpdateCoordinator
from .excel import parse_workbook
from .history import HEADER, merge_details, parse_day, summarize_day, write_files

_LOGGER = logging.getLogger(__name__)

_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_START_DATE): cv.date,
        vol.Optional(ATTR_END_DATE): cv.date,
        vol.Optional(ATTR_INCLUDE_DATA, default=False): cv.boolean,
    }
)


def _get_coordinator(hass: HomeAssistant, device_id: str) -> SenergyDataUpdateCoordinator:
    device = dr.async_get(hass).async_get(device_id)
    goods_ids = {
        identifier[1]
        for identifier in (device.identifiers if device else ())
        if identifier[0] == DOMAIN
    }
    if not goods_ids:
        raise ServiceValidationError("Thiết bị đã chọn không phải biến tần Senergy")
    for coordinators in hass.data.get(DOMAIN, {}).values():
        for coordinator in coordinators.values():
            if coordinator.goods_id in goods_ids:
                return coordinator
    raise ServiceValidationError("Biến tần đã chọn chưa sẵn sàng")


async def _async_export_history(call: ServiceCall) -> ServiceResponse:
    """Gọi API từng ngày, gộp lại, ghi CSV và trả tóm tắt."""
    hass = call.hass
    coordinator = _get_coordinator(hass, call.data[ATTR_DEVICE_ID])

    today = dt_util.now().date()
    end = call.data.get(ATTR_END_DATE, today)
    start = call.data.get(ATTR_START_DATE, end - timedelta(days=MAX_HISTORY_DAYS - 1))
    if start > end:
        raise ServiceValidationError("Ngày đầu phải trước hoặc trùng ngày cuối")
    if end > today:
        raise ServiceValidationError("Ngày cuối không được ở tương lai")
    count = (end - start).days + 1
    if count > MAX_HISTORY_DAYS:
        raise ServiceValidationError(
            f"Chỉ lấy tối đa {MAX_HISTORY_DAYS} ngày mỗi lần (đang chọn {count} ngày)"
        )

    rows: list[dict[str, Any]] = []
    days: list[dict[str, Any]] = []
    # Gọi lần lượt, không song song, để không dồn tải lên máy chủ của hãng
    for offset in range(count):
        day = start + timedelta(days=offset)
        try:
            samples = await coordinator.api.async_get_day_history(
                coordinator.goods_id, day
            )
        except (SenergyApiError, TimeoutError) as err:
            raise HomeAssistantError(
                f"Không lấy được lịch sử ngày {day.isoformat()}: {err}"
            ) from err
        day_rows = parse_day(day, samples)
        rows.extend(day_rows)
        days.append(summarize_day(day, day_rows))

    # Điện áp, dòng, tần số, nhiệt độ, SOH, bộ đếm kWh chỉ có trong file Excel
    columns = list(HEADER)
    model = warning = None
    try:
        content = await coordinator.api.async_get_history_workbook(
            coordinator.goods_id, start, end
        )
        info, details = await hass.async_add_executor_job(parse_workbook, content)
        if info.get("SN") not in (None, coordinator.goods_id):
            raise ValueError("file Excel không phải của biến tần đã chọn")
        model = info.get("Model")
        if not details:
            raise ValueError("file Excel không có dữ liệu")
        rows, columns = merge_details(rows, details)
    except (SenergyApiError, ValueError) as err:
        warning = f"Chỉ có cột công suất và SOC, thiếu thông số chi tiết: {err}"
        _LOGGER.warning("%s: %s", coordinator.goods_id, warning)

    if not rows:
        raise HomeAssistantError(
            f"Máy chủ không có dữ liệu từ {start.isoformat()} đến {end.isoformat()}"
        )

    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", coordinator.goods_id)
    path = Path(
        hass.config.path(
            EXPORT_DIR, f"senergy_{safe_id}_{start.isoformat()}_{end.isoformat()}.csv"
        )
    )
    try:
        await hass.async_add_executor_job(
            write_files, path, rows, columns, {
                "goods_id": coordinator.goods_id,
                "model": model,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "sample_interval_s": 60,
                "warning": warning,
                "notes": [
                    "Ô trống nghĩa là máy chủ không có giá trị ở phút đó.",
                    "days.*_kwh là ước tính cộng dồn từ công suất; cần số chính "
                    "xác thì lấy hiệu của các cột *_total_kwh.",
                    "Trừ pv_today_kwh, các cột *_today_kwh là tổng cả ngày, "
                    "không phải giá trị tại phút đó.",
                ],
                "days": days,
            }
        )
    except OSError as err:
        raise HomeAssistantError(f"Không ghi được file {path}: {err}") from err

    response: dict[str, Any] = {
        "goods_id": coordinator.goods_id,
        "file": str(path),
        "description_file": str(path.with_suffix(".json")),
        "rows": len(rows),
        "columns": len(columns),
        "warning": warning,
        "days": days,
    }
    if call.data[ATTR_INCLUDE_DATA]:
        response["data"] = rows
    return response


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Đăng ký service của integration."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT_HISTORY,
        _async_export_history,
        schema=_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
