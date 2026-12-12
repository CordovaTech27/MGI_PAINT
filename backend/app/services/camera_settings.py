"""Camera settings in MongoDB (`settings`, _id "camera").

    {
      serialNumber: "",                 # camera to open; empty = first USB camera found
      params: {exposureAuto, exposureUs, gainDb, ...},   # written to the camera on connect
      defaults: {<serial>: {...}},      # camera values before this app first changed them
    }
"""

from typing import Any

from app.database import get_db
from app.services.camera_params import PARAM_KEYS

CAMERA_SETTINGS_ID = "camera"
MAX_SERIAL_LENGTH = 32


def _params(doc: dict[str, Any] | None) -> dict[str, Any]:
    saved = (doc or {}).get("params") or {}
    return {key: saved[key] for key in PARAM_KEYS if saved.get(key) is not None}


def serialize_camera_settings(doc: dict[str, Any] | None) -> dict[str, Any]:
    serial = (doc or {}).get("serialNumber", "")
    return {
        "serialNumber": serial.strip() if isinstance(serial, str) else "",
        "params": _params(doc),
    }


def _doc() -> dict[str, Any] | None:
    try:
        return get_db().settings.find_one({"_id": CAMERA_SETTINGS_ID})
    except RuntimeError:
        return None


def read_camera_settings() -> dict[str, Any]:
    return serialize_camera_settings(_doc())


def save_camera_params(values: dict[str, Any]) -> None:
    """Save (value) or clear (None) individual camera features."""
    unknown = set(values) - set(PARAM_KEYS)
    if unknown:
        raise ValueError(f"Unknown camera settings: {', '.join(sorted(unknown))}")
    update: dict[str, Any] = {}
    set_values = {f"params.{key}": value for key, value in values.items() if value is not None}
    unset_values = {f"params.{key}": "" for key, value in values.items() if value is None}
    if set_values:
        update["$set"] = set_values
    if unset_values:
        update["$unset"] = unset_values
    if update:
        get_db().settings.update_one({"_id": CAMERA_SETTINGS_ID}, update, upsert=True)


def clear_camera_params() -> None:
    get_db().settings.update_one({"_id": CAMERA_SETTINGS_ID}, {"$unset": {"params": ""}})


def read_camera_defaults(serial: str) -> dict[str, Any] | None:
    defaults = ((_doc() or {}).get("defaults") or {}).get(serial)
    return dict(defaults) if isinstance(defaults, dict) else None


def save_camera_defaults(serial: str, values: dict[str, Any]) -> None:
    get_db().settings.update_one(
        {"_id": CAMERA_SETTINGS_ID}, {"$set": {f"defaults.{serial}": values}}, upsert=True
    )


def validate_camera_config(config: dict[str, Any]) -> str | None:
    if len(str(config.get("serialNumber") or "")) > MAX_SERIAL_LENGTH:
        return f"Serial number must be {MAX_SERIAL_LENGTH} characters or less"
    return None
