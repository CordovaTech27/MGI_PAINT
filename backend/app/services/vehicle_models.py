"""Vehicle models list in MongoDB (`settings`, _id "models").

Used by model-wise light settle times, model ROI, and MES triggers.
"""

from __future__ import annotations

from typing import Any

from app.database import get_db

MODELS_SETTINGS_ID = "models"
DEFAULT_MODELS: tuple[str, ...] = ("Hector", "Comet", "Tomhawk", "Windsor")
MAX_MODEL_NAME = 40
MAX_MODELS = 30


def _clean_models(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return list(DEFAULT_MODELS)
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        name = str(item or "").strip()[:MAX_MODEL_NAME]
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(name)
        if len(out) >= MAX_MODELS:
            break
    return out


def read_models() -> list[str]:
    try:
        doc = get_db().settings.find_one({"_id": MODELS_SETTINGS_ID})
    except RuntimeError:
        doc = None
    if not doc or not isinstance(doc.get("models"), list):
        return list(DEFAULT_MODELS)
    cleaned = _clean_models(doc.get("models"))
    return cleaned if cleaned else list(DEFAULT_MODELS)


def validate_models(models: list[str]) -> str | None:
    if not models:
        return "At least one vehicle model is required"
    return None


def save_models(raw: list[str], extra: dict[str, Any] | None = None) -> list[str]:
    cleaned = _clean_models(raw)
    err = validate_models(cleaned)
    if err:
        raise ValueError(err)
    payload: dict[str, Any] = {"models": cleaned, **(extra or {})}
    get_db().settings.update_one({"_id": MODELS_SETTINGS_ID}, {"$set": payload}, upsert=True)
    return cleaned
