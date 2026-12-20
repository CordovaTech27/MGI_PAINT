"""Current TraceID vehicle.

Live mode takes a barcode scan (USB keyboard or COM). Simulator mode walks the
TraceID–colour table. Triggers look up the expected paint colour from that table.
"""

from __future__ import annotations

import re
import threading
from datetime import datetime, timezone
from typing import Any

from app.database import get_db
from app.services.trace_colours import (
    colour_code,
    colour_error_for,
    colour_for,
    dual_tone_for,
    finish_for,
    list_mappings,
    mapping_active_for,
    read_reference,
    roof_colour_for,
)
from app.services.trace_models import model_code, model_for
from app.services.traceid_settings import read_traceid_settings

CURRENT_ID = "traceid_current"
BUFFER_ID = "traceid_buffer"
_TRACE_RE = re.compile(r"^[A-Z0-9_./]{1,64}$")

_lock = threading.Lock()
_latest: dict[str, Any] | None = None
_buffer: dict[str, Any] | None = None
_sequence = 0
_scan_reject_seq = 0
_scan_reject: dict[str, Any] | None = None

BUFFER_FULL_MESSAGE = (
    "You cannot scan the TraceID as you already have one TraceID in buffer. "
    "Please wait for current car to get processing complete."
)


class TraceIdError(ValueError):
    pass


def expected_trace_length() -> int:
    try:
        sample = str(read_reference().get("sampleTraceId") or "")
    except Exception:
        sample = ""
    return len(sample)


def split_trace_ids(raw: str) -> list[str]:
    """Split a payload that is one TraceID, or several TraceIDs typed back to back."""
    cleaned = normalize_trace_id(raw)
    length = expected_trace_length()
    if length and len(cleaned) != length:
        if len(cleaned) > length and len(cleaned) % length == 0:
            return [cleaned[index : index + length] for index in range(0, len(cleaned), length)]
        raise TraceIdError(f"TraceID must be {length} characters")
    return [cleaned]


def normalize_trace_id(raw: str) -> str:
    """Accept a barcode payload as a TraceID.

    Scanners may wrap the value in `*...*`. Spaces and dashes are ignored.
    """
    cleaned = re.sub(r"[\s\-]", "", (raw or "").strip().upper())
    if cleaned.startswith("*") and cleaned.endswith("*") and len(cleaned) > 2:
        cleaned = cleaned[1:-1]
    if not cleaned:
        raise TraceIdError("TraceID is empty")
    if not _TRACE_RE.fullmatch(cleaned):
        raise TraceIdError("TraceID must be letters, numbers, or _ . /")
    return cleaned


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return value


def _model_error(trace_id: str, model: str) -> str:
    if model:
        return ""
    code = model_code(trace_id)
    return f"No model mapped for code {code}" if code else f"No model code in TraceID {trace_id}"


def _record(
    trace_id: str,
    source: str,
    colour: str | None = None,
    dual_tone: bool | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    expected = colour if colour is not None else colour_for(trace_id)
    dual = dual_tone_for(trace_id) if dual_tone is None else bool(dual_tone)
    vehicle_model = model if model is not None else model_for(trace_id)
    reference = read_reference()
    error = ""
    if not expected:
        error = colour_error_for(trace_id)
    return {
        "vin": trace_id,
        "traceId": trace_id,
        "colour": expected,
        "dualTone": dual,
        "roofColour": roof_colour_for(trace_id) if dual else "",
        "model": vehicle_model,
        "colourDigits": list(reference["digits"]),
        "modelDigits": list(reference["modelDigits"]),
        "vsn": "",
        "source": source,
        "receivedAt": datetime.now(timezone.utc),
        "mapped": {"traceId": trace_id, "colour": expected, "dualTone": dual, "model": vehicle_model},
        "json": {},
        "xml": "",
        "error": error,
        "modelError": _model_error(trace_id, vehicle_model),
    }


def _persist(doc_id: str, record: dict[str, Any] | None) -> None:
    try:
        if record and record.get("traceId"):
            payload = {key: value for key, value in record.items()}
            get_db().settings.update_one({"_id": doc_id}, {"$set": payload}, upsert=True)
        else:
            get_db().settings.replace_one(
                {"_id": doc_id},
                {"_id": doc_id, "traceId": "", "vin": ""},
                upsert=True,
            )
    except Exception:
        pass


def _store(record: dict[str, Any]) -> dict[str, Any]:
    global _latest
    _persist(CURRENT_ID, record)
    with _lock:
        _latest = dict(record)
    return serialize_current(record)


def _store_buffer(record: dict[str, Any] | None) -> dict[str, Any]:
    global _buffer
    _persist(BUFFER_ID, record)
    with _lock:
        _buffer = dict(record) if record and record.get("traceId") else None
    return serialize_current(_buffer)


def _clear_current() -> dict[str, Any]:
    global _latest
    _persist(CURRENT_ID, None)
    with _lock:
        _latest = None
    return serialize_current(None)


def live_source() -> bool:
    return read_traceid_settings()["source"] == "live"


def inactive_source() -> bool:
    return read_traceid_settings()["source"] == "inactive"


def trace_ready() -> bool:
    """Live captures need a locked current TraceID. Simulator always has a vehicle."""
    if inactive_source():
        return False
    if not live_source():
        return True
    return bool(current().get("traceId"))


def serialize_current(record: dict[str, Any] | None) -> dict[str, Any]:
    if not record:
        reference = read_reference()
        return {
            "traceId": "",
            "colour": "",
            "dualTone": False,
            "roofColour": "",
            "model": "",
            "colourDigits": list(reference["digits"]),
            "modelDigits": list(reference["modelDigits"]),
            "traceIdLength": len(str(reference.get("sampleTraceId") or "")),
            "source": "",
            "receivedAt": None,
            "error": "",
            "modelError": "",
        }
    trace_id = str(record.get("traceId") or "")
    dual = bool(record.get("dualTone"))
    model = str(record.get("model") or "")
    reference = read_reference()
    colour = str(record.get("colour") or "")
    error = str(record.get("error") or "")
    if trace_id:
        try:
            dual = dual_tone_for(trace_id)
            model = model_for(trace_id) or model
            mapped = colour_for(trace_id)
            if mapping_active_for(trace_id) is False:
                colour = ""
                error = colour_error_for(trace_id)
            else:
                colour = mapped or colour
                if colour:
                    error = ""
                elif not error:
                    error = colour_error_for(trace_id)
        except Exception:
            pass
    roof = str(record.get("roofColour") or "")
    if trace_id and dual:
        try:
            roof = roof_colour_for(trace_id)
        except Exception:
            pass
    elif not dual:
        roof = ""
    return {
        "traceId": trace_id,
        "colour": colour,
        "dualTone": dual,
        "roofColour": roof,
        "model": model,
        "colourDigits": list(reference["digits"]),
        "modelDigits": list(reference["modelDigits"]),
        "traceIdLength": len(str(reference.get("sampleTraceId") or "")),
        "source": str(record.get("source") or ""),
        "receivedAt": _iso(record.get("receivedAt")),
        "error": error,
        "modelError": _model_error(trace_id, model) if trace_id else "",
    }


def current() -> dict[str, Any]:
    global _latest
    with _lock:
        if _latest is not None:
            return serialize_current(_latest)
    try:
        doc = get_db().settings.find_one({"_id": CURRENT_ID})
    except Exception:
        doc = None
    if doc and doc.get("traceId"):
        with _lock:
            _latest = dict(doc)
        return serialize_current(doc)
    return serialize_current(None)


def current_buffer() -> dict[str, Any]:
    global _buffer
    with _lock:
        if _buffer is not None:
            return serialize_current(_buffer)
    try:
        doc = get_db().settings.find_one({"_id": BUFFER_ID})
    except Exception:
        doc = None
    if doc and doc.get("traceId"):
        with _lock:
            _buffer = dict(doc)
        return serialize_current(doc)
    return serialize_current(None)


def _notify_plc_trace_ready() -> None:
    try:
        from app.services.plc import note_traceid_ready

        note_traceid_ready()
    except Exception:
        pass


def accept_scan(raw: str, source: str) -> dict[str, Any]:
    settings = read_traceid_settings()
    if settings["source"] == "inactive":
        raise TraceIdError("TraceID is inactive")
    if settings["source"] != "live":
        raise TraceIdError("TraceID source is simulator; switch to Live TraceID to scan")
    if source.startswith("usb") and settings["scanner"] != "hid":
        raise TraceIdError("USB scanner is not the active TraceID source")
    if source.startswith("com:") and settings["scanner"] != "com":
        raise TraceIdError("COM scanner is not the active TraceID source")
    stored: dict[str, Any] | None = None
    last_error: TraceIdError | None = None
    for trace_id in split_trace_ids(raw):
        try:
            stored = _accept_one(trace_id, source)
        except TraceIdError as exc:
            last_error = exc
    if last_error is not None and (stored is None or str(last_error) == BUFFER_FULL_MESSAGE):
        raise last_error
    return stored or current()


def _accept_one(trace_id: str, source: str) -> dict[str, Any]:
    record = _record(trace_id, source)
    locked = current()
    buffered = current_buffer()
    current_id = str(locked.get("traceId") or "")
    buffer_id = str(buffered.get("traceId") or "")
    if not current_id:
        stored = _store(record)
        print(
            f"[TraceID] {stored['traceId']} colour={stored['colour'] or 'unmapped'} from {source}",
            flush=True,
        )
        _notify_plc_trace_ready()
        return stored
    if trace_id == current_id:
        print(f"[TraceID] duplicate current {trace_id} from {source}", flush=True)
        return locked
    if not buffer_id:
        stored_buffer = _store_buffer(record)
        print(
            f"[TraceID] buffer >> {stored_buffer['traceId']} colour={stored_buffer['colour'] or 'unmapped'} from {source}",
            flush=True,
        )
        return stored_buffer
    if trace_id == buffer_id:
        print(f"[TraceID] duplicate buffer {trace_id} from {source}", flush=True)
        return buffered
    note_buffer_full_reject(trace_id, source)
    raise TraceIdError(BUFFER_FULL_MESSAGE)


def note_buffer_full_reject(trace_id: str, source: str) -> None:
    global _scan_reject_seq, _scan_reject
    with _lock:
        _scan_reject_seq += 1
        _scan_reject = {
            "id": _scan_reject_seq,
            "reason": "buffer_full",
            "message": BUFFER_FULL_MESSAGE,
            "traceId": trace_id,
            "source": source,
            "at": datetime.now(timezone.utc).isoformat(),
        }
    print(f"[TraceID] rejected {trace_id} from {source}: buffer full", flush=True)


def last_scan_reject() -> dict[str, Any]:
    with _lock:
        if _scan_reject:
            return dict(_scan_reject)
    return {"id": 0, "reason": "", "message": "", "traceId": "", "source": "", "at": ""}


def refresh_current_colour() -> None:
    """If a mapping changed, keep the current vehicle and buffer colours in sync."""
    current()
    current_buffer()
    with _lock:
        latest = dict(_latest) if _latest else None
        buffered = dict(_buffer) if _buffer else None
    if latest and latest.get("traceId"):
        record = _record(str(latest["traceId"]), str(latest.get("source") or ""), colour_for(str(latest["traceId"])))
        record["receivedAt"] = latest.get("receivedAt") or record["receivedAt"]
        _store(record)
    if buffered and buffered.get("traceId"):
        record = _record(
            str(buffered["traceId"]),
            str(buffered.get("source") or ""),
            colour_for(str(buffered["traceId"])),
        )
        record["receivedAt"] = buffered.get("receivedAt") or record["receivedAt"]
        _store_buffer(record)
    try:
        from app.services.plc import note_traceid_ready

        note_traceid_ready()
    except Exception:
        pass


def _notify_plc_trace_cleared() -> None:
    try:
        from app.services.plc import note_traceid_cleared

        note_traceid_cleared()
    except Exception:
        pass


def clear_manual() -> dict[str, Any]:
    """Operator clear: drop the current TraceID. A buffered TraceID moves up to current."""
    buffered = current_buffer()
    _store_buffer(None)
    if buffered.get("traceId"):
        source = str(buffered.get("source") or "buffer")
        stored = _store(_record(str(buffered["traceId"]), source))
        print(f"[TraceID] cleared current; buffer >> {stored['traceId']}", flush=True)
        _notify_plc_trace_ready()
        return stored
    cleared = _clear_current()
    print("[TraceID] cleared current", flush=True)
    _notify_plc_trace_cleared()
    return cleared


def advance_after_vehicle() -> dict[str, Any]:
    """End of one live cycle: promote the buffer to current, or clear current."""
    if not live_source():
        return current()
    buffered = current_buffer()
    _store_buffer(None)
    if buffered.get("traceId"):
        source = str(buffered.get("source") or "buffer")
        record = _record(str(buffered["traceId"]), source)
        stored = _store(record)
        print(f"[TraceID] promoted buffer >> {stored['traceId']} to current", flush=True)
        return stored
    cleared = _clear_current()
    print("[TraceID] cycle ended; waiting for the next scan", flush=True)
    return cleared


def _master_names() -> list[str]:
    try:
        from app.services.colour.masters import current_masters

        return [master.name for master in current_masters() if master.name]
    except Exception:
        return []


def _simulate() -> dict[str, Any]:
    global _sequence
    mappings = []
    try:
        mappings = list_mappings()
    except Exception:
        mappings = []
    with _lock:
        index = _sequence
        _sequence += 1
    if mappings:
        row = mappings[index % len(mappings)]
        code = str(row.get("code") or row.get("traceId") or "")
        record = _record(
            f"SIM-{code}" if code else "SIM",
            "simulator",
            str(row.get("colour") or ""),
            bool(row.get("dualTone")),
            "",
        )
        _store(record)
        return record
    stamp = datetime.now().strftime("%H%M%S")
    trace_id = f"TRC{stamp}{index:04d}"
    colours = _master_names()
    colour = colours[index % len(colours)] if colours and index % 3 != 2 else "MismatchColour"
    record = _record(trace_id, "simulator", colour)
    _store(record)
    return record


def vehicle_for_trigger() -> dict[str, Any]:
    settings = read_traceid_settings()
    if settings["source"] == "simulator":
        return _simulate()
    if settings["source"] == "inactive":
        raise TraceIdError("No TraceID has been scanned")
    latest = current()
    if not latest.get("traceId"):
        raise TraceIdError("No TraceID has been scanned")
    colour = (
        colour_for(latest["traceId"])
        if mapping_active_for(latest["traceId"]) is False
        else (latest.get("colour") or colour_for(latest["traceId"]))
    )
    dual = bool(latest.get("dualTone")) if "dualTone" in latest else dual_tone_for(str(latest["traceId"]))
    if mapping_active_for(str(latest.get("traceId") or "")) is False:
        dual = dual_tone_for(str(latest["traceId"]))
    vehicle_model = str(latest.get("model") or "") or model_for(str(latest["traceId"]))
    if colour:
        error = ""
    else:
        error = colour_error_for(str(latest["traceId"]))
    return {
        "vin": latest["traceId"],
        "traceId": latest["traceId"],
        "colour": colour,
        "dualTone": dual,
        "roofColour": roof_colour_for(str(latest.get("traceId") or "")) if dual else "",
        "model": vehicle_model,
        "vsn": "",
        "source": latest.get("source") or "live",
        "mapped": {"traceId": latest["traceId"], "colour": colour, "dualTone": dual, "model": vehicle_model},
        "json": {},
        "xml": "",
        "error": error,
        "modelError": _model_error(str(latest["traceId"]), vehicle_model),
    }


def _with_position(values: dict[str, Any], vehicle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Hood checks the body colour. Dual-tone roof checks the rooftop colour. Single-tone roof is not checked."""
    source = vehicle or values
    trace_id = str(source.get("traceId") or values.get("traceId") or values.get("vin") or "")
    position = str(values.get("position") or "").strip().lower()
    dual = bool(source.get("dualTone")) if "dualTone" in source else (dual_tone_for(trace_id) if trace_id else False)
    body = str(source.get("colour") or values.get("colour") or "")
    roof = str(source.get("roofColour") or "")
    if trace_id:
        try:
            dual = dual_tone_for(trace_id)
            mapped = colour_for(trace_id)
            body = "" if mapping_active_for(trace_id) is False else (mapped or body)
            roof = roof_colour_for(trace_id) if dual else ""
        except Exception:
            pass
    # Single-tone roof is the same paint as the body; the roof colour is not checked.
    unscanned = bool(values.get("unscanned")) or str(values.get("mesError") or source.get("mesError") or "") == "No TraceID has been scanned"
    skip = unscanned or (position == "roof" and not dual)
    colour = body
    finish = ""
    if trace_id:
        try:
            finish = finish_for(trace_id)
        except Exception:
            finish = ""
    if position == "roof":
        if dual:
            colour = roof or colour
        finish = ""
        lowered = " ".join(colour.strip().lower().split())
        if lowered in ("pearl white", "pearlwhite", "candy white", "candywhite"):
            colour = "White"
    elif not finish:
        lowered = colour.strip().lower()
        if lowered.startswith("pearl"):
            finish = "Pearl"
        elif lowered.startswith("candy"):
            finish = "Candy"
    model = str(source.get("model") or values.get("model") or "")
    if trace_id:
        try:
            model = model_for(trace_id) or model
        except Exception:
            pass
    mes_error = str(values.get("mesError") or source.get("mesError") or source.get("error") or "")
    if unscanned:
        mes_error = mes_error or "No TraceID has been scanned"
    elif colour and (
        mes_error.startswith("No colour mapped")
        or mes_error.startswith("No colour code")
        or mes_error.startswith("TraceID reference")
    ):
        mes_error = ""
    elif trace_id:
        try:
            inactive = mapping_active_for(trace_id) is False
        except Exception:
            inactive = False
        if inactive:
            mes_error = colour_error_for(trace_id)
        elif not colour and not mes_error:
            mes_error = colour_error_for(trace_id)
    return {
        **values,
        "colour": colour,
        "dualTone": dual,
        "roofColour": roof,
        "finish": finish,
        "model": model,
        "skipColourCheck": skip,
        "unscanned": unscanned,
        "traceId": trace_id or str(values.get("traceId") or ""),
        "mesError": mes_error,
    }


def apply_traceid(values: dict[str, Any]) -> dict[str, Any]:
    """Attach the current TraceID and expected colour unless this trigger already has them."""
    if values.get("mesApplied"):
        return _with_position(values)
    try:
        vehicle = vehicle_for_trigger()
    except TraceIdError as exc:
        unscanned = str(exc) == "No TraceID has been scanned"
        return {
            **values,
            "vin": str(values.get("vin") or "TraceID unavailable"),
            "colour": "",
            "finish": str(values.get("finish") or ""),
            "mesError": str(exc),
            "mesApplied": True,
            "traceId": "",
            "skipColourCheck": unscanned,
            "unscanned": unscanned,
        }
    except Exception as exc:
        return {
            **values,
            "vin": str(values.get("vin") or "TraceID unavailable"),
            "colour": "",
            "finish": str(values.get("finish") or ""),
            "mesError": f"TraceID lookup failed: {exc}",
            "mesApplied": True,
            "traceId": "",
            "skipColourCheck": False,
        }
    error = str(vehicle.get("error") or "")
    attached = {
        **values,
        "vin": vehicle["traceId"],
        "colour": str(vehicle.get("colour") or ""),
        "dualTone": bool(vehicle.get("dualTone")),
        "roofColour": str(vehicle.get("roofColour") or ""),
        "model": str(vehicle.get("model") or values.get("model") or ""),
        "finish": "",
        "traceId": vehicle.get("traceId") or "",
        "vsn": vehicle.get("vsn") or "",
        "mes": vehicle.get("mapped") or {},
        "mesJson": vehicle.get("json") or {},
        "mesXml": vehicle.get("xml") or "",
        "mesApplied": True,
        "mesError": error,
    }
    return _with_position(attached, vehicle)


def refresh_stored_inspection(doc: dict[str, Any]) -> dict[str, Any]:
    """Re-read the current Reference mapping for a stored inspection TraceID."""
    details = dict(doc.get("details") or {})
    vin = str(doc.get("vin") or "")
    trace_id = str(details.get("traceId") or "")
    if not trace_id and vin and vin != "TraceID unavailable":
        trace_id = vin
    return apply_traceid(
        {
            **details,
            "vin": vin or trace_id,
            "traceId": trace_id,
            "colour": str(doc.get("colour") or details.get("colour") or ""),
            "finish": str(doc.get("finish") or details.get("finish") or ""),
            "mesApplied": True,
            "position": str(details.get("position") or ""),
        }
    )


def start_traceid() -> None:
    from app.services.trace_colours import ensure_indexes
    from app.services.trace_models import ensure_indexes as ensure_model_indexes
    from app.services.traceid_serial import sync_serial

    ensure_indexes()
    ensure_model_indexes()
    current()
    current_buffer()
    sync_serial()


def stop_traceid() -> None:
    from app.services.traceid_serial import stop_serial

    stop_serial()


def restart_traceid() -> None:
    from app.services.traceid_serial import sync_serial

    sync_serial()
