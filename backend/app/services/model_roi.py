"""Per-vehicle-model hood/roof measurement circles (ROI).

Stored in MongoDB `settings` with `_id` "model_roi". Live colour processing still uses
the global circles in colour settings; these entries are saved for MES later.
"""

from __future__ import annotations

from typing import Any

from app.database import get_db
from app.services.colour.settings import DEFAULT_CIRCLE, POSITIONS, read_colour_settings
from app.services.vehicle_models import DEFAULT_MODELS, read_models

MODEL_ROI_ID = "model_roi"
VEHICLE_MODELS = DEFAULT_MODELS


def _number(value: Any, default: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number else default


def _circle(data: Any) -> dict[str, float]:
    data = data if isinstance(data, dict) else {}
    return {key: _number(data.get(key), default) for key, default in DEFAULT_CIRCLE.items()}


def _circles(data: Any) -> dict[str, dict[str, float]]:
    data = data if isinstance(data, dict) else {}
    return {name: _circle(data.get(name)) for name in POSITIONS}


def _model_entry(name: str, data: Any, fallback_circles: dict[str, dict[str, float]]) -> dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    use_default = data.get("useDefault") is not False  # missing → follow default
    circles = _circles(data.get("circles") or data)
    # if circles were never set, copy fallback so the UI has numbers when toggling off default
    if not isinstance(data.get("circles"), dict) and not any(
        isinstance(data.get(pos), dict) for pos in POSITIONS
    ):
        circles = {pos: dict(fallback_circles[pos]) for pos in POSITIONS}
    return {
        "name": name,
        "useDefault": bool(use_default),
        "circles": circles,
    }


def default_from_colour() -> dict[str, dict[str, float]]:
    colour = read_colour_settings()
    return {name: dict(colour["circles"][name]) for name in POSITIONS}


def serialize_model_roi(doc: dict[str, Any] | None, default_circles: dict[str, dict[str, float]] | None = None) -> dict[str, Any]:
    doc = doc or {}
    default = _circles(doc.get("default") or default_circles or default_from_colour())
    raw_models = doc.get("models") if isinstance(doc.get("models"), dict) else {}
    names = read_models()
    models = {
        name: _model_entry(name, raw_models.get(name), default)
        for name in names
    }
    return {
        "default": default,
        "models": models,
        "modelNames": names,
        "note": "Live colour checks still use Colour setup circles. Model ROIs are stored for MES.",
    }


def validate_model_roi(settings: dict[str, Any]) -> str | None:
    for pos, circle in settings["default"].items():
        if not (0.0 < circle["cx"] < 1.0 and 0.0 < circle["cy"] < 1.0):
            return f"Default {pos} circle centre must be inside the image"
        if not 0.005 <= circle["r"] <= 0.5:
            return f"Default {pos} circle radius must be between 0.5% and 50% of the image width"
    for name, model in settings["models"].items():
        for pos, circle in model["circles"].items():
            if not (0.0 < circle["cx"] < 1.0 and 0.0 < circle["cy"] < 1.0):
                return f"{name} {pos} circle centre must be inside the image"
            if not 0.005 <= circle["r"] <= 0.5:
                return f"{name} {pos} circle radius must be between 0.5% and 50% of the image width"
    return None


def merge_model_roi(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    names = read_models()
    merged = {
        "default": {pos: dict(base["default"][pos]) for pos in POSITIONS},
        "models": {
            name: {
                "name": name,
                "useDefault": base["models"].get(name, {}).get("useDefault", True),
                "circles": {
                    pos: dict((base["models"].get(name, {}).get("circles") or base["default"])[pos])
                    for pos in POSITIONS
                },
            }
            for name in names
        },
        "modelNames": names,
        "note": base.get("note", ""),
    }
    if isinstance(changes.get("default"), dict):
        for pos, value in changes["default"].items():
            if pos in merged["default"] and isinstance(value, dict):
                merged["default"][pos].update(
                    {key: float(val) for key, val in value.items() if key in DEFAULT_CIRCLE and val is not None}
                )
    for name, value in (changes.get("models") or {}).items():
        if name not in merged["models"] or not isinstance(value, dict):
            continue
        entry = merged["models"][name]
        if "useDefault" in value and value["useDefault"] is not None:
            entry["useDefault"] = bool(value["useDefault"])
        circles = value.get("circles") if isinstance(value.get("circles"), dict) else value
        if isinstance(circles, dict):
            for pos in POSITIONS:
                patch = circles.get(pos)
                if isinstance(patch, dict):
                    entry["circles"][pos].update(
                        {key: float(val) for key, val in patch.items() if key in DEFAULT_CIRCLE and val is not None}
                    )
    return serialize_model_roi({"default": merged["default"], "models": merged["models"]})


def read_model_roi() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": MODEL_ROI_ID})
    except RuntimeError:
        doc = None
    return serialize_model_roi(doc)


def save_model_roi(settings: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    clean = serialize_model_roi(settings)
    payload = {
        "default": clean["default"],
        "models": {
            name: {"useDefault": model["useDefault"], "circles": model["circles"]}
            for name, model in clean["models"].items()
        },
        **extra,
    }
    get_db().settings.update_one({"_id": MODEL_ROI_ID}, {"$set": payload}, upsert=True)
    return clean


def circles_for_model(model_name: str | None) -> dict[str, dict[str, float]]:
    """Resolve hood/roof circles for a model name (for future MES). Unknown → default."""
    settings = read_model_roi()
    if not model_name:
        return settings["default"]
    key = str(model_name).strip()
    match = next((name for name in settings["models"] if name.lower() == key.lower()), None)
    if match is None:
        return settings["default"]
    model = settings["models"][match]
    if model["useDefault"]:
        return settings["default"]
    return model["circles"]
