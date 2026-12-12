"""Colour and finish settings in MongoDB (`settings`, _id "colour").

Matches the standalone `hood_colour_test` settings:
  - autoRoiAroundGlare: automatically place ROIs around the largest red glare region
  - roiCount / minValidRois / roiSizePct: multi-ROI count, minimum valid ROIs, and ROI size %
  - glareThresh / darkThresh / maxGlarePct / maxChromaStd: pixel & ROI quality filters
  - toleranceDe: CIEDE2000 colour match tolerance
  - finishMasters / finishMinDensity: Pearl vs Candy finish check when matched master contains a token (default "white")
"""

import threading
import time
from typing import Any

from app.database import get_db
from app.services.colour.engine import Settings

COLOUR_SETTINGS_ID = "colour"
POSITIONS = ("hood", "roof")
RELOAD_SECONDS = 1.0

DEFAULT_CIRCLE = {"cx": 0.5, "cy": 0.25, "r": 0.05}

# key, default, minimum, maximum, integer
_NUMBERS: tuple[tuple[str, float, float, float, bool], ...] = (
    ("glareThresh", 242, 0, 255, True),
    ("darkThresh", 18, 0, 255, True),
    ("maxGlarePct", 20.0, 0.0, 100.0, False),
    ("roiSizePct", 10.0, 1.0, 50.0, False),
    ("toleranceDe", 3.0, 0.1, 50.0, False),
    ("roiCount", 4, 1, 12, True),
    ("minValidRois", 3, 1, 12, True),
    ("maxChromaStd", 7.0, 1.0, 30.0, False),
    ("finishMinDensity", 2.0, 0.0, 50.0, False),
)
NUMBER_LABEL = {
    "glareThresh": "Glare threshold",
    "darkThresh": "Dark threshold",
    "maxGlarePct": "Max glare %",
    "roiSizePct": "ROI size %",
    "toleranceDe": "ΔE00 tolerance",
    "roiCount": "Number of ROIs",
    "minValidRois": "Min valid ROIs",
    "maxChromaStd": "Max colour spread",
    "finishMinDensity": "Pearl flake min (/10k px)",
}


def _number(value: Any, default: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number else default  # NaN


def _circle(data: Any) -> dict[str, float]:
    data = data if isinstance(data, dict) else {}
    return {key: _number(data.get(key), default) for key, default in DEFAULT_CIRCLE.items()}


def default_colour_settings() -> dict[str, Any]:
    return serialize_colour_settings(None)


def serialize_colour_settings(doc: dict[str, Any] | None) -> dict[str, Any]:
    doc = doc or {}
    circles = doc.get("circles") if isinstance(doc.get("circles"), dict) else {}
    out: dict[str, Any] = {"circles": {name: _circle(circles.get(name)) for name in POSITIONS}}
    for key, default, _low, _high, integer in _NUMBERS:
        number = _number(doc.get(key), default)
        out[key] = int(round(number)) if integer else number
    out["autoRoiAroundGlare"] = doc.get("autoRoiAroundGlare") is not False
    raw_manual = doc.get("manualRois") if isinstance(doc.get("manualRois"), list) else []
    manual_rois: list[dict[str, float]] = []
    for item in raw_manual[:12]:
        if isinstance(item, dict):
            cx = min(0.98, max(0.02, _number(item.get("cx"), 0.5)))
            cy = min(0.98, max(0.02, _number(item.get("cy"), 0.25)))
            manual_rois.append({"cx": cx, "cy": cy})
    out["manualRois"] = manual_rois
    out["finishMasters"] = str(doc.get("finishMasters") if doc.get("finishMasters") is not None else "white").strip()
    out["srgbEncoded"] = doc.get("srgbEncoded") is not False
    return out


def merge_colour_settings(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    merged = {**base, **{key: value for key, value in changes.items() if key != "circles" and value is not None}}
    circles = {name: dict(base["circles"][name]) for name in POSITIONS}
    for name, value in (changes.get("circles") or {}).items():
        if name in circles and isinstance(value, dict):
            circles[name].update({key: val for key, val in value.items() if key in DEFAULT_CIRCLE and val is not None})
    merged["circles"] = circles
    return merged


def validate_colour_settings(settings: dict[str, Any]) -> str | None:
    for key, _default, low, high, integer in _NUMBERS:
        value = settings.get(key)
        if value is None or not low <= value <= high:
            shown = (lambda v: str(int(v))) if integer else (lambda v: f"{v:g}")
            return f"{NUMBER_LABEL[key]} must be between {shown(low)} and {shown(high)}"
    if settings["minValidRois"] > settings["roiCount"]:
        return "Min valid ROIs cannot be greater than Number of ROIs"
    return None


def read_colour_settings() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": COLOUR_SETTINGS_ID})
    except RuntimeError:
        doc = None
    return serialize_colour_settings(doc)


def save_colour_settings(settings: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    clean = serialize_colour_settings(settings)
    get_db().settings.update_one({"_id": COLOUR_SETTINGS_ID}, {"$set": {**clean, **extra}}, upsert=True)
    invalidate()
    return clean


def engine_settings(settings: dict[str, Any], position: str = "hood") -> Settings:
    circle = settings["circles"].get(position) or settings["circles"][POSITIONS[0]]
    return Settings(
        auto_roi_around_glare=bool(settings["autoRoiAroundGlare"]),
        roi_count=int(settings["roiCount"]),
        min_valid_rois=int(settings["minValidRois"]),
        roi_size_pct=float(settings["roiSizePct"]),
        manual_rois=tuple((float(p["cx"]), float(p["cy"])) for p in (settings.get("manualRois") or [])),
        roi_cx=circle["cx"],
        roi_cy=circle["cy"],
        roi_r=circle["r"],
        glare_thresh=int(settings["glareThresh"]),
        dark_thresh=int(settings["darkThresh"]),
        max_glare_pct=float(settings["maxGlarePct"]),
        max_chroma_std=float(settings["maxChromaStd"]),
        tolerance_de=float(settings["toleranceDe"]),
        finish_masters=str(settings["finishMasters"]),
        finish_min_density=float(settings["finishMinDensity"]),
        sparkle_min_flake_density=float(settings["finishMinDensity"]),
        srgb_encoded=bool(settings["srgbEncoded"]),
    )


_lock = threading.Lock()
_cache: tuple[float, dict[str, Any]] | None = None


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def current_settings() -> dict[str, Any]:
    global _cache
    now = time.monotonic()
    with _lock:
        if _cache is not None and now - _cache[0] < RELOAD_SECONDS:
            return _cache[1]
    settings = read_colour_settings()
    with _lock:
        _cache = (now, settings)
    return settings
