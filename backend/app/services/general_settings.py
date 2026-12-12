from pathlib import Path
from typing import Any

from app.database import get_db
from app.paths import get_runtime_dir

GENERAL_SETTINGS_ID = "general"
MAX_PATH_LENGTH = 1024


def default_general_settings() -> dict[str, str]:
    data_dir = get_runtime_dir() / "data"
    return {
        "captureDir": str(data_dir / "captures"),
    }


GENERAL_PATH_KEYS = tuple(default_general_settings())


def serialize_general_settings(doc: dict[str, Any] | None) -> dict[str, Any]:
    settings = {key: "" for key in GENERAL_PATH_KEYS}
    for key in GENERAL_PATH_KEYS:
        value = (doc or {}).get(key, "")
        settings[key] = value.strip() if isinstance(value, str) else ""
    settings["defaults"] = default_general_settings()
    return settings


def read_general_settings() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": GENERAL_SETTINGS_ID})
    except RuntimeError:
        doc = None
    return serialize_general_settings(doc)


def resolved_path(key: str) -> Path:
    """Configured folder, or the default under the backend data folder when left empty."""
    settings = read_general_settings()
    return Path(settings[key] or settings["defaults"][key])


def validate_folder_path(path: str) -> str | None:
    if len(path) > MAX_PATH_LENGTH:
        return f"Path must be {MAX_PATH_LENGTH} characters or less"
    if path and not Path(path).is_absolute():
        return "Enter a full folder path, for example D:\\MG-Paint\\captures"
    if path and Path(path).exists() and not Path(path).is_dir():
        return "This path is a file, not a folder"
    return None
