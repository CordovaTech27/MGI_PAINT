from typing import Any

from app.config import JWT_EXPIRY_HOURS
from app.database import get_db

AUTH_SETTINGS_ID = "auth"
MIN_JWT_EXPIRY_HOURS = 1
MAX_JWT_EXPIRY_HOURS = 8760


def serialize_auth_settings(doc: dict[str, Any] | None) -> dict[str, float]:
    if not doc:
        return {"jwtExpiryHours": float(JWT_EXPIRY_HOURS)}
    value = doc.get("jwtExpiryHours", JWT_EXPIRY_HOURS)
    try:
        hours = float(value)
    except (TypeError, ValueError):
        hours = float(JWT_EXPIRY_HOURS)
    return {"jwtExpiryHours": hours}


def read_auth_settings() -> dict[str, float]:
    try:
        doc = get_db().settings.find_one({"_id": AUTH_SETTINGS_ID})
    except RuntimeError:
        return serialize_auth_settings(None)
    return serialize_auth_settings(doc)


def read_jwt_expiry_hours() -> float:
    settings = read_auth_settings()
    hours = settings["jwtExpiryHours"]
    if hours < MIN_JWT_EXPIRY_HOURS or hours > MAX_JWT_EXPIRY_HOURS:
        return float(JWT_EXPIRY_HOURS)
    return hours


def validate_jwt_expiry_hours(hours: float) -> str | None:
    if hours < MIN_JWT_EXPIRY_HOURS or hours > MAX_JWT_EXPIRY_HOURS:
        return f"JWT expiry must be between {MIN_JWT_EXPIRY_HOURS} and {MAX_JWT_EXPIRY_HOURS} hours"
    return None
