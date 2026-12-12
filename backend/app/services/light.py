"""Inspection light.

Pulse on capture (enabled):
  1. Trigger asks for a frame
  2. TX Modbus ON → successful TX is the start acknowledgement
  3. Wait settleSeconds (default 2 s) — light delay only
  4. Grab the camera frame
  5. TX Modbus OFF immediately (no post-capture delay)

Pulse off (enabled is false): the lamp stays at the saved levels. Captures do not
turn it off.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

from app.services.ctenophora_modbus import ModbusMaster
from app.services.light_settings import read_light_settings, settle_seconds_for_model

_lock = threading.Lock()
_master: ModbusMaster | None = None
_master_port: str | None = None
_on = False
_capture_lock = threading.Lock()


class LightError(RuntimeError):
    pass


def _close_unlocked() -> None:
    global _master, _master_port, _on
    if _master is not None:
        try:
            _master.close()
        except Exception:
            pass
    _master = None
    _master_port = None
    _on = False


def _ensure_master(port: str) -> ModbusMaster:
    global _master, _master_port
    if _master is not None and _master_port == port:
        try:
            if _master.ser.is_open:
                return _master
        except Exception:
            _close_unlocked()
    _close_unlocked()
    _master = ModbusMaster(port)
    _master_port = port
    return _master


def _write_levels(settings: dict[str, Any], levels: list[int]) -> None:
    global _on
    port = str(settings.get("port") or "").strip()
    if not port:
        raise LightError("Light serial port is not set")
    master = _ensure_master(port)
    nch = int(settings.get("nch") or 4)
    addr = int(settings.get("addr") or 1)
    values = [int(v) for v in levels[:nch]]
    while len(values) < nch:
        values.append(0)
    master.write_channels(addr, values)
    _on = any(v > 0 for v in values)


def _is_on() -> bool:
    with _lock:
        return _on


def status() -> dict[str, Any]:
    settings = read_light_settings()
    with _lock:
        connected = False
        if _master is not None:
            try:
                connected = bool(_master.ser.is_open)
            except Exception:
                connected = False
        on = _on
    if settings.get("enabled"):
        message = ""
    elif on:
        message = "Pulse off — lamp held on"
    else:
        message = "Pulse off — lamp should be on"
    return {
        **settings,
        "connected": connected,
        "on": on,
        "message": message,
    }


def turn_on(settings: dict[str, Any] | None = None) -> None:
    """TX ON levels. Successful flush = start acknowledgement."""
    cfg = settings or read_light_settings()
    levels = list(cfg.get("levels") or [0, 255, 0, 0])
    with _lock:
        _write_levels(cfg, levels)
    print(f"Light ON ({cfg.get('port')}) levels={levels[: int(cfg.get('nch') or 4)]}", flush=True)


def turn_off(settings: dict[str, Any] | None = None) -> None:
    cfg = settings or read_light_settings()
    nch = int(cfg.get("nch") or 4)
    with _lock:
        if not cfg.get("port"):
            return
        try:
            _write_levels(cfg, [0] * nch)
            print(f"Light OFF ({cfg.get('port')})", flush=True)
        except Exception as exc:
            print(f"Light OFF failed: {exc}", flush=True)
            _close_unlocked()


def apply_light_mode(settings: dict[str, Any] | None = None) -> None:
    """Match the lamp to the saved mode. Pulse: off until the next capture. Otherwise hold ON."""
    cfg = settings or read_light_settings()
    if not str(cfg.get("port") or "").strip():
        print("Light: no serial port set", flush=True)
        return
    if cfg.get("enabled"):
        try:
            turn_off(cfg)
        except Exception as exc:
            print(f"Light pulse mode OFF skipped ({cfg.get('port')}): {exc}", flush=True)
        return
    try:
        turn_on(cfg)
        print(f"Light held ON ({cfg.get('port')}) — pulse on capture is off", flush=True)
    except Exception as exc:
        print(f"Light hold ON failed ({cfg.get('port')}): {exc}", flush=True)


def start_light_service() -> None:
    """Apply the saved mode: pulse leaves the lamp off, otherwise hold it on."""
    apply_light_mode()


def stop_light_service() -> None:
    cfg = read_light_settings()
    try:
        if cfg.get("port"):
            turn_off(cfg)
    except Exception as exc:
        print(f"Light shutdown OFF failed: {exc}", flush=True)
    with _lock:
        _close_unlocked()


@contextmanager
def lit_for_capture(model: str | None = None) -> Iterator[dict[str, Any]]:
    """Pulse: ON → settle → yield (capture) → OFF. Pulse off: leave the lamp on.

    settleSeconds is a light delay before the grab only (uses model-specific override
    when configured, otherwise falls back to the default settleSeconds).
    """
    cfg = read_light_settings()
    settle = settle_seconds_for_model(cfg, model)
    info = {
        "used": False,
        "settleSeconds": settle,
        "model": model or "",
        "pulse": bool(cfg.get("enabled")),
        "error": "",
    }
    if not str(cfg.get("port") or "").strip():
        info["error"] = "Light serial port is empty"
        print(info["error"], flush=True)
        yield info
        return
    if not cfg.get("enabled"):
        # Always on: do not pulse, and do not turn the lamp off after the grab.
        info["used"] = True
        info["settleSeconds"] = 0
        try:
            if not _is_on():
                turn_on(cfg)
                info["settleSeconds"] = settle
                if settle > 0:
                    time.sleep(settle)
        except Exception as exc:
            info["error"] = str(exc) or type(exc).__name__
            print(f"Light hold ON failed: {info['error']}", flush=True)
        yield info
        return

    with _capture_lock:
        try:
            turn_on(cfg)  # successful TX = start acknowledgement
            info["used"] = True
            if settle > 0:
                time.sleep(settle)
            yield info
        except Exception as exc:
            info["error"] = str(exc) or type(exc).__name__
            print(f"Light ON failed: {info['error']}", flush=True)
            yield info
        finally:
            try:
                turn_off(cfg)
            except Exception as exc:
                print(f"Light OFF after capture failed: {exc}", flush=True)
