"""TraceID settings in MongoDB (`settings`, _id "traceid").

    {
      source: "simulator" | "live" | "inactive",
      scanner: "hid" | "com",          # live barcode source
      comPort: "",
      baudRate: 9600,
    }
"""

from typing import Any

from app.database import get_db

TRACEID_SETTINGS_ID = "traceid"
BAUD_RATES = (9600, 19200, 38400, 57600, 115200)


def default_traceid_settings() -> dict[str, Any]:
    return {
        "source": "live",
        "scanner": "hid",
        "comPort": "",
        "baudRate": 9600,
    }


def serialize_traceid_settings(doc: dict[str, Any] | None) -> dict[str, Any]:
    defaults = default_traceid_settings()
    data = doc or {}
    source = str(data.get("source") or defaults["source"]).strip().lower()
    if source not in ("simulator", "live", "inactive"):
        source = "simulator"
    scanner = str(data.get("scanner") or defaults["scanner"]).strip().lower()
    if scanner not in ("hid", "com"):
        scanner = "hid"
    try:
        baud = int(data.get("baudRate", defaults["baudRate"]))
    except (TypeError, ValueError):
        baud = defaults["baudRate"]
    if baud not in BAUD_RATES:
        baud = defaults["baudRate"]
    return {
        "source": source,
        "scanner": scanner,
        "comPort": str(data.get("comPort") or "").strip().upper(),
        "baudRate": baud,
    }


def read_traceid_settings() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": TRACEID_SETTINGS_ID})
    except Exception:
        doc = None
    return serialize_traceid_settings(doc)


def validate_traceid_settings(payload: dict[str, Any]) -> str | None:
    if payload.get("source") not in ("simulator", "live", "inactive"):
        return "TraceID source must be active, inactive, or simulator"
    if payload.get("scanner") not in ("hid", "com"):
        return "Barcode scanner must be USB keyboard or COM"
    if payload.get("source") == "live" and payload.get("scanner") == "com":
        if not str(payload.get("comPort") or "").strip():
            return "Select a COM port for the barcode scanner"
    try:
        baud = int(payload.get("baudRate"))
    except (TypeError, ValueError):
        return "Baud rate must be a number"
    if baud not in BAUD_RATES:
        return "Baud rate is not supported"
    return None


def save_traceid_settings(payload: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    stored = serialize_traceid_settings(payload)
    if extra:
        stored = {**stored, **extra}
    get_db().settings.update_one({"_id": TRACEID_SETTINGS_ID}, {"$set": stored}, upsert=True)
    return serialize_traceid_settings(stored)
