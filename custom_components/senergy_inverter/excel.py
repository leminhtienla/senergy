"""Đọc file Excel lịch sử do máy chủ cloudinverter.net xuất thành cột số.

Mỗi ô của file là chuỗi kèm đơn vị, ví dụ "235.20V/2.13A/479.00W". Module này
tách thành từng cột số riêng để phân tích được ngay. Chỉ dùng thư viện chuẩn.
"""
from __future__ import annotations

from datetime import datetime
import io
import re
from typing import Any
from xml.etree import ElementTree as ET
import zipfile

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_VALUE = re.compile(r"\s*([-+]?\d+(?:\.\d+)?)\s*([^\d\s]*)\s*")
_UNITS = {
    "v": "v", "a": "a", "w": "w", "kw": "kw", "hz": "hz", "kwh": "kwh",
    "ah": "ah", "%": "pct", "℃": "c", "°c": "c", "hrs": "h",
}

# Tiêu đề (viết thường, bỏ khoảng trắng thừa) -> tên cột chưa kèm đơn vị
_NAMES = {
    "pv": "pv",
    "temperature": "inverter_temp",
    "e-today": "pv_today",
    "e-total": "pv_total",
    "h-total": "running_time",
    "gridfac": "grid_freq",
    "loadfac": "load_freq",
    "backuploadfac": "eps_freq",
    "genfac": "generator_freq",
    "feed-in energy today": "grid_export_today",
    "purchased energy today": "grid_import_today",
    "consumption today": "load_today",
    "total feed-in energy": "grid_export_total",
    "total purchased energy": "grid_import_total",
    "total consumption": "load_total",
    "capacity": "battery_capacity",
    "bms_version": "bms_version",
    "soc": "soc",
    "soh": "soh",
    "batterytemp": "battery_temp",
    "backuploadday": "eps_today",
    "backuploadtotal": "eps_total",
    "smartloadday": "smart_load_today",
    "smartloadtotal": "smart_load_total",
}
# Cột có số thứ tự chuỗi PV / pha
_PHASES = {
    "mppt": "pv_string",
    "grid": "grid_l",
    "load": "load_l",
    "backupload": "eps_l",
    "gen": "generator_l",
}
_TEXT = {"bms_version"}


def _column_name(header: str) -> str:
    key = " ".join(header.lower().split())
    if key in _NAMES:
        return _NAMES[key]
    if (match := re.fullmatch(r"([a-z]+)(\d+)", key)) and match[1] in _PHASES:
        return f"{_PHASES[match[1]]}{match[2]}"
    return re.sub(r"[^a-z0-9]+", "_", key).strip("_") or "unknown"


def _parse_cell(name: str, text: str) -> dict[str, Any]:
    """Tách một ô thành {cột: giá trị}; ô lạ giữ nguyên dạng chữ."""
    if name in _TEXT:
        return {name: text}
    result: dict[str, Any] = {}
    for part in text.split("/"):
        match = _VALUE.fullmatch(part)
        if match is None or (match[2] and match[2].lower() not in _UNITS):
            return {} if text.strip() in ("", "-") else {name: text}
        unit = _UNITS.get(match[2].lower(), "")
        result[f"{name}_{unit}" if unit else name] = float(match[1])
    return result


def _sheets(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    rels = {
        rel.get("Id"): rel.get("Target", "")
        for rel in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    }
    result = []
    for sheet in ET.fromstring(archive.read("xl/workbook.xml")).iter(f"{_NS}sheet"):
        target = rels.get(sheet.get(_REL), "").lstrip("/")
        result.append(
            (sheet.get("name", ""), target if target.startswith("xl/") else f"xl/{target}")
        )
    return result


def _rows(archive: zipfile.ZipFile, path: str, shared: list[str]):
    """Duyệt từng dòng dạng {chữ cột: nội dung} mà không giữ cả sheet trong RAM."""
    with archive.open(path) as handle:
        for _, row in ET.iterparse(handle):
            if row.tag != f"{_NS}row":
                continue
            cells: dict[str, str] = {}
            for cell in row.iter(f"{_NS}c"):
                letter = re.sub(r"\d", "", cell.get("r", ""))
                if cell.get("t") == "inlineStr":
                    text = "".join(t.text or "" for t in cell.iter(f"{_NS}t"))
                else:
                    text = cell.findtext(f"{_NS}v") or ""
                    if cell.get("t") == "s" and text:
                        text = shared[int(text)]
                if text != "":
                    cells[letter] = text
            row.clear()
            yield cells


def parse_workbook(content: bytes) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Trả (thông tin đầu file, {thời gian: {cột: giá trị}}) gộp từ mọi sheet."""
    info: dict[str, str] = {}
    data: dict[str, dict[str, Any]] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared = [
                    "".join(t.text or "" for t in item.iter(f"{_NS}t"))
                    for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))
                ]
            for _, path in _sheets(archive):
                names: dict[str, str] | None = None
                for cells in _rows(archive, path, shared):
                    first = cells.get("A", "")
                    if names is None:
                        if first == "Time":
                            names = {
                                letter: _column_name(text)
                                for letter, text in cells.items()
                                if letter != "A"
                            }
                        elif first and "B" in cells:
                            info[first] = cells["B"]
                        continue
                    try:
                        stamp = datetime.fromisoformat(first).isoformat(sep=" ")
                    except ValueError:
                        continue
                    row = data.setdefault(stamp, {})
                    for letter, name in names.items():
                        if letter in cells:
                            row.update(_parse_cell(name, cells[letter]))
    except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError) as err:
        raise ValueError(f"File Excel của máy chủ không đọc được: {err}") from err
    return info, data
