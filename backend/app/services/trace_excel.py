"""Read TraceID reference rows from an uploaded Excel or CSV file."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

MAX_EXCEL_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
_TRACE_RE = re.compile(r"^[A-Z0-9]{8,64}$")

_TRACE_HEADERS = {
    "traceid",
    "trace",
    "tracebarcode",
    "barcode",
    "vin",
    "vehicleid",
    "sampletraceid",
}
_COLOUR_HEADERS = {"colour", "color", "paint", "paintcolour", "paintcolor", "bodycolour", "bodycolor"}
_MODEL_HEADERS = {"model", "vehicle", "vehiclemodel", "carmodel"}
_TONE_HEADERS = {"tone", "dualtone", "dual", "rooftone"}
_ROOF_HEADERS = {"roofcolour", "roofcolor", "rooftop", "rooftopcolour", "rooftopcolor", "dualcolour", "dualcolor"}


class TraceExcelError(ValueError):
    pass


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").strip().lower())


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _clean_trace(raw: str) -> str:
    return re.sub(r"[\s\-]", "", (raw or "").strip().upper())


def _truthy_tone(raw: str) -> bool | None:
    key = _key(raw)
    if not key:
        return None
    if key in {"dual", "dualtone", "yes", "true", "1", "y"}:
        return True
    if key in {"single", "singletone", "no", "false", "0", "n"}:
        return False
    if "dual" in key:
        return True
    if "single" in key:
        return False
    return None


def _header_map(headers: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for index, header in enumerate(headers):
        key = _key(header)
        if not key:
            continue
        if "trace" not in found and (key in _TRACE_HEADERS or key.startswith("trace")):
            found["trace"] = index
        elif "colour" not in found and key in _COLOUR_HEADERS:
            found["colour"] = index
        elif "model" not in found and key in _MODEL_HEADERS:
            found["model"] = index
        elif "tone" not in found and key in _TONE_HEADERS:
            found["tone"] = index
        elif "roof" not in found and key in _ROOF_HEADERS:
            found["roof"] = index
    return found


def _looks_like_trace(value: str) -> bool:
    return bool(_TRACE_RE.fullmatch(_clean_trace(value)))


def _guess_trace_column(rows: list[list[str]]) -> int | None:
    if not rows:
        return None
    width = max(len(row) for row in rows)
    best_index = None
    best_score = 0
    for index in range(width):
        score = sum(1 for row in rows if index < len(row) and _looks_like_trace(row[index]))
        if score > best_score:
            best_score = score
            best_index = index
    return best_index if best_score else None


def _value(row: list[str], index: int | None) -> str:
    if index is None or index >= len(row):
        return ""
    return _cell(row[index])


def rows_from_table(table: list[list[str]]) -> list[dict[str, Any]]:
    cleaned = [[_cell(cell) for cell in row] for row in table if any(_cell(cell) for cell in row)]
    if not cleaned:
        raise TraceExcelError("The Excel file has no rows")
    headers = cleaned[0]
    mapping = _header_map(headers)
    known_headers = _TRACE_HEADERS | _COLOUR_HEADERS | _MODEL_HEADERS | _TONE_HEADERS | _ROOF_HEADERS
    has_header = mapping.get("trace") is not None or any(_key(cell) in known_headers for cell in headers)
    body = cleaned[1:] if has_header else cleaned
    if mapping.get("trace") is None:
        guessed = _guess_trace_column(body or cleaned)
        if guessed is None:
            guessed = _guess_trace_column(cleaned)
        if guessed is None:
            raise TraceExcelError("No TraceID column found. Use a TraceID, Colour, and Model header row.")
        mapping["trace"] = guessed
        if not has_header:
            body = cleaned
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in body:
        trace_id = _clean_trace(_value(raw, mapping.get("trace")))
        if not trace_id or not _looks_like_trace(trace_id):
            continue
        if trace_id in seen:
            continue
        seen.add(trace_id)
        roof = _value(raw, mapping.get("roof"))
        tone = _truthy_tone(_value(raw, mapping.get("tone")))
        if tone is None:
            tone = bool(roof)
        rows.append(
            {
                "traceId": trace_id,
                "colour": _value(raw, mapping.get("colour")),
                "model": _value(raw, mapping.get("model")),
                "dualTone": bool(tone),
                "roofColour": roof if tone else "",
            }
        )
        if len(rows) >= MAX_ROWS:
            break
    if not rows:
        raise TraceExcelError("No TraceID rows found in the Excel file")
    return rows


def _col_index(ref: str) -> int:
    letters = "".join(char for char in ref if char.isalpha())
    number = 0
    for char in letters:
        number = number * 26 + (ord(char.upper()) - 64)
    return max(number - 1, 0)


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    values: list[str] = []
    for item in root.findall("m:si", _NS):
        values.append("".join(node.text or "" for node in item.findall(".//m:t", _NS)))
    return values


def _first_sheet_path(archive: zipfile.ZipFile) -> str:
    names = set(archive.namelist())
    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {rel.get("Id"): rel.get("Target") for rel in rels.findall("r:Relationship", _REL_NS)}
        sheet = workbook.find("m:sheets/m:sheet", _NS)
        if sheet is not None:
            rel_id = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = targets.get(rel_id or "")
            if target:
                path = target.lstrip("/")
                if not path.startswith("xl/"):
                    path = f"xl/{path}"
                if path in names:
                    return path
    sheets = sorted(name for name in names if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"))
    if not sheets:
        raise TraceExcelError("The Excel file has no worksheet")
    return sheets[0]


def _xlsx_table(data: bytes) -> list[list[str]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise TraceExcelError("The file is not a valid Excel workbook") from exc
    with archive:
        shared = _shared_strings(archive)
        sheet = ET.fromstring(archive.read(_first_sheet_path(archive)))
        table: list[list[str]] = []
        for row in sheet.findall("m:sheetData/m:row", _NS):
            values: dict[int, str] = {}
            for cell in row.findall("m:c", _NS):
                ref = cell.get("r") or ""
                index = _col_index(ref) if ref else (max(values) + 1 if values else 0)
                kind = cell.get("t")
                if kind == "s":
                    raw = cell.findtext("m:v", default="", namespaces=_NS)
                    try:
                        text = shared[int(raw)]
                    except (ValueError, IndexError):
                        text = raw
                elif kind == "inlineStr":
                    text = "".join(node.text or "" for node in cell.findall(".//m:t", _NS))
                else:
                    text = cell.findtext("m:v", default="", namespaces=_NS) or ""
                values[index] = _cell(text)
            if not values:
                continue
            width = max(values) + 1
            table.append([values.get(index, "") for index in range(width)])
        return table


def _csv_table(data: bytes) -> list[list[str]]:
    text = data.decode("utf-8-sig", errors="replace")
    return [list(row) for row in csv.reader(io.StringIO(text))]


def parse_reference_file(data: bytes, filename: str = "") -> list[dict[str, Any]]:
    if not data:
        raise TraceExcelError("No Excel file was sent")
    if len(data) > MAX_EXCEL_BYTES:
        raise TraceExcelError("The Excel file is larger than 5 MB")
    name = (filename or "").strip().lower()
    if name.endswith(".xls") and not name.endswith(".xlsx"):
        raise TraceExcelError("Save the file as .xlsx or .csv")
    if name.endswith(".csv") or (not name.endswith(".xlsx") and data[:2] != b"PK"):
        table = _csv_table(data)
    else:
        table = _xlsx_table(data)
    return rows_from_table(table)
