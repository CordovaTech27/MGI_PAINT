"""Inspection light settings in MongoDB (`settings`, _id "light").

    {
      enabled: true,
      port: "COM3",
      addr: 1,                 # controller DIP 0..15 (0 = broadcast)
      nch: 4,                  # 2 or 4 channels
      levels: [0, 255, 0, 0],  # CH1 Blue, CH2 White, CH3 Red, CH4 Green
      settleSeconds: 2.0,      # wait after ON (TX ack) before grabbing the frame
    }
"""

from __future__ import annotations

import os
from typing import Any

from app.database import get_db
from app.services.vehicle_models import read_models

LIGHT_SETTINGS_ID = "light"
MAX_PORT_LENGTH = 32


def _default_model_settle(default_settle: float, models: list[str] | None = None) -> dict[str, dict[str, Any]]:
    names = models if models is not None else read_models()
    return {
        name: {"useDefault": True, "settleSeconds": default_settle}
        for name in names
    }


def _serialize_model_settle(raw: Any, default_settle: float, models: list[str] | None = None) -> dict[str, dict[str, Any]]:
    raw = raw if isinstance(raw, dict) else {}
    names = models if models is not None else read_models()
    out: dict[str, dict[str, Any]] = {}
    for name in names:
        entry = raw.get(name) if isinstance(raw.get(name), dict) else {}
        use_default = entry.get("useDefault") is not False
        try:
            val = float(entry.get("settleSeconds", default_settle))
        except (TypeError, ValueError):
            val = default_settle
        if val != val:  # NaN
            val = default_settle
        val = min(10.0, max(0.0, val))
        out[name] = {"useDefault": bool(use_default), "settleSeconds": val}
    return out


def default_light_settings() -> dict[str, Any]:
    # Station default: FTDI RS-485 on COM3; ON → 2 s settle → capture → OFF.
    port = (os.getenv("LIGHT_PORT") or "COM3").strip()
    models = read_models()
    return {
        "enabled": True,
        "port": port,
        "addr": int(os.getenv("LIGHT_ADDR", "1")),
        "nch": 4,
        # CH1 Blue, CH2 White, CH3 Red, CH4 Green — white full for paint inspection.
        "levels": [0, 255, 0, 0],
        "settleSeconds": 2.0,
        "modelSettle": _default_model_settle(2.0, models),
        "modelNames": models,
    }


def serialize_light_settings(doc: dict[str, Any] | None) -> dict[str, Any]:
    base = default_light_settings()
    raw = doc or {}
    models = read_models()
    levels = raw.get("levels")
    if not isinstance(levels, list) or not levels:
        levels = base["levels"]
    levels = [max(0, min(255, int(v))) for v in levels[:4]]
    while len(levels) < 4:
        levels.append(0)
    nch = int(raw.get("nch", base["nch"]) or 4)
    nch = 2 if nch <= 2 else 4
    settle = float(raw.get("settleSeconds", base["settleSeconds"]))
    settle = min(10.0, max(0.0, settle))
    addr = int(raw.get("addr", base["addr"]))
    addr = min(15, max(0, addr))
    port = str(raw.get("port", base["port"]) or "").strip()[:MAX_PORT_LENGTH]
    return {
        "enabled": bool(raw.get("enabled", base["enabled"])),
        "port": port,
        "addr": addr,
        "nch": nch,
        "levels": levels,
        "settleSeconds": settle,
        "modelSettle": _serialize_model_settle(raw.get("modelSettle"), settle, models),
        "modelNames": models,
    }


def settle_seconds_for_model(cfg: dict[str, Any], model_name: str | None) -> float:
    """Resolve settleSeconds for a vehicle model (follows default unless overridden)."""
    default_settle = float(cfg.get("settleSeconds") or 0)
    if not model_name:
        return default_settle
    key = str(model_name).strip().lower()
    model_settle = cfg.get("modelSettle") or {}
    match = next((name for name in model_settle if name.lower() == key), None)
    if match is None:
        return default_settle
    entry = model_settle.get(match)
    if not isinstance(entry, dict) or entry.get("useDefault", True):
        return default_settle
    return float(entry.get("settleSeconds", default_settle))


def _doc() -> dict[str, Any] | None:
    try:
        return get_db().settings.find_one({"_id": LIGHT_SETTINGS_ID})
    except RuntimeError:
        return None


def read_light_settings() -> dict[str, Any]:
    return serialize_light_settings(_doc())


def save_light_settings(values: dict[str, Any]) -> dict[str, Any]:
    clean = serialize_light_settings({**(_doc() or {}), **values})
    get_db().settings.update_one(
        {"_id": LIGHT_SETTINGS_ID},
        {"$set": clean, "$unset": {"offDelaySeconds": ""}},
        upsert=True,
    )
    return clean


def validate_light_settings(config: dict[str, Any]) -> str | None:
    if len(str(config.get("port") or "")) > MAX_PORT_LENGTH:
        return f"Port must be {MAX_PORT_LENGTH} characters or less"
    if not str(config.get("port") or "").strip():
        return "Serial port is required"
    return None
