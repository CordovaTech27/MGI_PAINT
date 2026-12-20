"""COM barcode reader for TraceID scans — same sink as the USB keyboard scanner."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from app.services.traceid import TraceIdError, accept_scan, normalize_trace_id
from app.services.traceid_settings import read_traceid_settings

logger = logging.getLogger(__name__)
_BUFFER_IDLE_CLEAR_SEC = 0.5

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()
_serial: Any = None
_port_name = ""
_baud_rate = 0


def list_com_ports() -> list[str]:
    try:
        from serial.tools import list_ports
    except Exception:
        return []
    try:
        names = [str(port.device).strip().upper() for port in list_ports.comports()]
        return sorted({name for name in names if name})
    except Exception:
        logger.exception("Failed to list COM ports")
        return []


def serial_status() -> dict[str, Any]:
    ser = _serial
    return {
        "running": _thread is not None and _thread.is_alive(),
        "port": _port_name,
        "baud": _baud_rate,
        "isOpen": bool(ser is not None and getattr(ser, "is_open", False)),
    }


def stop_serial() -> None:
    global _thread, _serial, _port_name, _baud_rate
    with _lock:
        _stop.set()
        ser = _serial
        _serial = None
        if ser is not None:
            try:
                if getattr(ser, "is_open", False):
                    ser.close()
            except Exception:
                pass
        thread = _thread
        _thread = None
        _port_name = ""
        _baud_rate = 0
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=2)


def sync_serial() -> None:
    settings = read_traceid_settings()
    if settings["source"] != "live" or settings["scanner"] != "com":
        stop_serial()
        return
    port = str(settings.get("comPort") or "").strip()
    baud = int(settings.get("baudRate") or 0)
    if not port or baud <= 0:
        stop_serial()
        return
    _start(port, baud)


def _start(port: str, baud: int) -> None:
    global _thread, _port_name, _baud_rate
    port_name = port.strip().upper()
    with _lock:
        if _thread is not None and _thread.is_alive() and _port_name == port_name and _baud_rate == baud:
            return
    stop_serial()
    with _lock:
        _stop.clear()
        _port_name = port_name
        _baud_rate = baud
        _thread = threading.Thread(target=_run, name="traceid-serial", daemon=True, args=(port_name, baud))
        _thread.start()
    print(f"[TraceID COM] starting {port_name} @ {baud}", flush=True)


def _flush(buffer: str, source: str) -> str:
    text = buffer.replace("\r", "\n")
    leftover = ""
    for part in text.split("\n"):
        candidate = part.strip()
        if not candidate:
            continue
        try:
            normalize_trace_id(candidate)
        except TraceIdError:
            leftover = candidate
            continue
        try:
            accept_scan(candidate, source)
        except TraceIdError as exc:
            print(f"[TraceID COM] rejected {candidate!r}: {exc}", flush=True)
        leftover = ""
    return leftover


def _run(port_name: str, baud_rate: int) -> None:
    global _serial
    try:
        import serial
    except Exception:
        logger.exception("pyserial is not available; TraceID COM reader disabled")
        print("[TraceID COM] pyserial missing", flush=True)
        return

    source = f"com:{port_name}"
    while not _stop.is_set():
        ser = None
        buffer = ""
        last_byte_at = 0.0
        try:
            ser = serial.Serial(
                port=port_name,
                baudrate=baud_rate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.2,
                write_timeout=0.5,
            )
            ser.dtr = True
            ser.rts = True
            _serial = ser
            print(f"[TraceID COM] connected {port_name} @ {baud_rate}", flush=True)
            while not _stop.is_set():
                waiting = ser.in_waiting
                chunk = ser.read(waiting) if waiting and waiting > 0 else ser.read(64)
                now = time.monotonic()
                if not chunk:
                    if buffer.strip():
                        buffer = _flush(buffer, source)
                        if buffer.strip() and last_byte_at > 0 and (now - last_byte_at) >= _BUFFER_IDLE_CLEAR_SEC:
                            buffer = ""
                            last_byte_at = 0.0
                    continue
                last_byte_at = now
                buffer += chunk.decode("utf-8", errors="ignore")
                if "\r" in buffer or "\n" in buffer:
                    buffer = _flush(buffer, source)
        except Exception as exc:
            if not _stop.is_set():
                print(f"[TraceID COM] {port_name} error: {exc}", flush=True)
                _stop.wait(2.0)
        finally:
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass
            if _serial is ser:
                _serial = None
