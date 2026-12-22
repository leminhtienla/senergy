"""Gộp lịch sử từng ngày của cloudinverter.net thành bảng và file CSV.

Không phụ thuộc Home Assistant để kiểm thử độc lập được. Đơn vị đã đối chiếu
với file Excel do web xuất (1302 mẫu trong ngày): công suất tính bằng W, SOC
bằng %.
"""
from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

# (cột CSV, field API)
COLUMNS: tuple[tuple[str, str], ...] = (
    ("pv_w", "Production"),
    ("load_w", "load"),
    ("eps_w", "epsload"),
    ("generator_w", "genload"),
    ("grid_import_w", "powerFromGrid"),
    ("grid_export_w", "powerToGrid"),
    ("battery_charge_w", "powerToBattery"),
    ("battery_discharge_w", "powerFromBattery"),
    ("battery2_charge_w", "powerToBattery2"),
    ("battery2_discharge_w", "powerFromBattery2"),
    ("pv_direct_use_w", "ConsumedDirectly"),
    ("grid_to_battery_w", "gridToBat"),
    ("generator_to_battery_w", "genToBat"),
    ("soc_pct", "SOC"),
    ("soc2_pct", "SOC2"),
)
HEADER: tuple[str, ...] = ("time", *(name for name, _ in COLUMNS))

# Cột công suất -> khoá điện năng ước tính trong ngày
_ENERGY = {
    "pv_w": "pv_kwh",
    "load_w": "load_kwh",
    "grid_import_w": "grid_import_kwh",
    "grid_export_w": "grid_export_kwh",
    "battery_charge_w": "battery_charge_kwh",
    "battery_discharge_w": "battery_discharge_kwh",
}
# Mất mẫu lâu hơn mức này thì không ngoại suy công suất cho cả khoảng trống
_MAX_GAP = timedelta(minutes=5)
_STEP = timedelta(minutes=1)


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_day(day: date, samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Đổi các mẫu thô của 1 ngày thành dòng đã sắp theo giờ, bỏ mẫu trùng giờ."""
    rows: dict[str, dict[str, Any]] = {}
    for sample in samples:
        try:
            stamp = datetime.fromisoformat(f"{day.isoformat()} {sample['inTime']}")
        except (KeyError, ValueError):
            continue
        text = stamp.isoformat(sep=" ")
        rows[text] = {
            "time": text,
            **{name: _number(sample.get(field)) for name, field in COLUMNS},
        }
    return [rows[key] for key in sorted(rows)]


def summarize_day(day: date, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Số mẫu và điện năng ước tính (cộng dồn công suất từng phút) của 1 ngày."""
    totals = dict.fromkeys(_ENERGY.values(), 0.0)
    for index, row in enumerate(rows):
        step = _STEP
        if index + 1 < len(rows):
            step = min(
                datetime.fromisoformat(rows[index + 1]["time"])
                - datetime.fromisoformat(row["time"]),
                _MAX_GAP,
            )
        hours = step.total_seconds() / 3600
        for column, key in _ENERGY.items():
            totals[key] += (row[column] or 0.0) * hours / 1000
    return {
        "date": day.isoformat(),
        "rows": len(rows),
        **{key: round(value, 2) for key, value in totals.items()},
    }


# Mô tả cột cho người và công cụ phân tích; {n} là số chuỗi PV / pha
_DESCRIPTIONS = {
    "time": "Thời điểm lấy mẫu, giờ địa phương của biến tần",
    "pv_w": "Tổng công suất PV (W)",
    "load_w": "Công suất tải (W)",
    "eps_w": "Công suất ngõ dự phòng EPS (W)",
    "generator_w": "Công suất máy phát (W)",
    "grid_import_w": "Công suất mua từ lưới (W)",
    "grid_export_w": "Công suất phát lên lưới (W)",
    "battery_charge_w": "Công suất sạc pin (W)",
    "battery_discharge_w": "Công suất xả pin (W)",
    "battery2_charge_w": "Công suất sạc pin thứ hai (W)",
    "battery2_discharge_w": "Công suất xả pin thứ hai (W)",
    "pv_direct_use_w": "PV cấp thẳng cho tải (W)",
    "grid_to_battery_w": "Công suất từ lưới sạc vào pin (W)",
    "generator_to_battery_w": "Công suất từ máy phát sạc vào pin (W)",
    "soc_pct": "Dung lượng pin còn lại SOC (%)",
    "soc2_pct": "SOC pin thứ hai (%)",
    "soh_pct": "Sức khoẻ pin SOH (%)",
    "inverter_temp_c": "Nhiệt độ biến tần (°C)",
    "battery_temp_c": "Nhiệt độ pin (°C)",
    "battery_capacity_ah": "Dung lượng pin khai báo (Ah)",
    "bms_version": "Phiên bản BMS (chữ)",
    "running_time_h": "Tổng số giờ chạy (h)",
    "pv_kw": "Tổng công suất PV theo file Excel (kW, làm tròn 0,01)",
    "grid_freq_hz": "Tần số lưới (Hz)",
    "load_freq_hz": "Tần số tải (Hz)",
    "eps_freq_hz": "Tần số EPS (Hz)",
    "generator_freq_hz": "Tần số máy phát (Hz)",
}
_COUNTERS = {
    "pv": "sản lượng PV",
    "grid_import": "điện mua lưới",
    "grid_export": "điện bán lưới",
    "load": "điện tiêu thụ",
    "eps": "điện EPS",
    "smart_load": "điện smart load",
}
_PHASE_LABELS = {
    "pv_string": "chuỗi PV",
    "grid_l": "lưới pha",
    "load_l": "tải pha",
    "eps_l": "EPS pha",
    "generator_l": "máy phát pha",
}
_QUANTITY = {"v": "Điện áp", "a": "Dòng điện", "w": "Công suất"}


def describe_column(name: str) -> str:
    """Mô tả tiếng Việt kèm đơn vị của một cột."""
    if name in _DESCRIPTIONS:
        return _DESCRIPTIONS[name]
    for prefix, label in _COUNTERS.items():
        if name == f"{prefix}_today_kwh":
            if prefix == "pv":
                return f"Bộ đếm {label} từ đầu ngày (kWh), tăng dần và về 0 lúc 0 giờ"
            # Máy chủ ghi cùng một giá trị cho mọi phút của ngày
            return (
                f"Tổng {label} của cả ngày (kWh), giống nhau ở mọi dòng trong ngày; "
                f"theo giờ thì lấy hiệu của {prefix}_total_kwh"
            )
        if name == f"{prefix}_total_kwh":
            return f"Bộ đếm {label} lũy kế (kWh)"
    for prefix, label in _PHASE_LABELS.items():
        number, _, unit = name.removeprefix(prefix).partition("_")
        if name.startswith(prefix) and number.isdigit() and unit in _QUANTITY:
            sign = "; âm khi phát lên lưới" if name.startswith("grid_l") and unit == "w" else ""
            return f"{_QUANTITY[unit]} {label} {number} ({unit.upper()}{sign})"
    return "Cột có trong file của hãng nhưng chưa rõ ý nghĩa"


def merge_details(
    rows: list[dict[str, Any]], details: dict[str, dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Ghép thông số từ Excel vào các dòng công suất theo đúng thời điểm."""
    merged = {row["time"]: dict(row) for row in rows}
    extra: dict[str, None] = {}
    for stamp, values in details.items():
        row = merged.setdefault(stamp, {"time": stamp})
        for name, value in values.items():
            if row.get(name) is None:
                row[name] = value
            if name not in HEADER:
                extra[name] = None
    columns = [*HEADER, *extra]
    return (
        [{name: merged[key].get(name) for name in columns} for key in sorted(merged)],
        columns,
    )


def write_files(
    path: Path, rows: list[dict[str, Any]], columns: list[str], metadata: dict[str, Any]
) -> None:
    """Ghi CSV UTF-8 có BOM và file .json mô tả cạnh nó.

    Ghi file tạm rồi đổi tên để không để lại file dở.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)
    temp.write_text(
        json.dumps(
            {**metadata, "columns": {name: describe_column(name) for name in columns}},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    temp.replace(path.with_suffix(".json"))
