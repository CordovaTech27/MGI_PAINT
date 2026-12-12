"""PLC settings in MongoDB (`settings`, _id "plc").

    {
      ip: "192.168.1.50",               # Allen-Bradley Logix PLC, EtherNet/IP
      slot: 0,                          # processor slot
      tag: "Local:1:I.Ch0Data",         # analog distance from the SICK DT35
      stableSamples: 5,                 # samples in a row inside a range that make a trigger
      points: {
        hood: {setpoint, tolMinus, tolPlus},   # range = setpoint - tolMinus .. setpoint + tolPlus
        roof: {setpoint, tolMinus, tolPlus},
      },
    }
"""

import ipaddress
from typing import Any

from app.database import get_db

PLC_SETTINGS_ID = "plc"
TRIGGER_POINTS = ("hood", "roof")
DEFAULT_TAG = "Local:1:I.Ch0Data"
DEFAULT_TOLERANCE = 100.0
DEFAULT_STABLE_SAMPLES = 5
MAX_STABLE_SAMPLES = 1000


def _number(value: Any, default: float | None) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number else default  # NaN


def _point(data: Any) -> dict[str, float | None]:
    data = data if isinstance(data, dict) else {}
    return {
        "setpoint": _number(data.get("setpoint"), None),
        "tolMinus": abs(_number(data.get("tolMinus"), DEFAULT_TOLERANCE) or 0.0),
        "tolPlus": abs(_number(data.get("tolPlus"), DEFAULT_TOLERANCE) or 0.0),
    }


def serialize_plc_settings(doc: dict[str, Any] | None) -> dict[str, Any]:
    doc = doc or {}
    points = doc.get("points") if isinstance(doc.get("points"), dict) else {}
    samples = _number(doc.get("stableSamples"), DEFAULT_STABLE_SAMPLES) or DEFAULT_STABLE_SAMPLES
    return {
        "ip": str(doc.get("ip") or "").strip(),
        "slot": int(_number(doc.get("slot"), 0) or 0),
        "tag": str(doc.get("tag") or "").strip() or DEFAULT_TAG,
        "stableSamples": max(1, min(MAX_STABLE_SAMPLES, int(samples))),
        "points": {name: _point(points.get(name)) for name in TRIGGER_POINTS},
    }


def read_plc_settings() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": PLC_SETTINGS_ID})
    except RuntimeError:
        doc = None
    return serialize_plc_settings(doc)


def validate_plc_settings(settings: dict[str, Any]) -> str | None:
    ip = settings.get("ip") or ""
    if ip:
        try:
            ipaddress.IPv4Address(ip)
        except ValueError:
            return "Enter the PLC IP address, for example 192.168.1.50"
    if not 0 <= int(settings.get("slot") or 0) <= 16:
        return "Slot must be between 0 and 16"
    if len(settings.get("tag") or "") > 200:
        return "Tag must be 200 characters or less"
    if not 1 <= int(settings.get("stableSamples") or 0) <= MAX_STABLE_SAMPLES:
        return f"Samples in range must be between 1 and {MAX_STABLE_SAMPLES}"
    return None


def save_plc_settings(settings: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    clean = serialize_plc_settings(settings)
    get_db().settings.update_one({"_id": PLC_SETTINGS_ID}, {"$set": {**clean, **extra}}, upsert=True)
    return clean
