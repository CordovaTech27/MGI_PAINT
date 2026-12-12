"""Ctenophora Modbus-RTU master for the 2CH / 4CH LED controllers (from Light/).

Controllers are RX-only: fire-and-forget writes at 250000 8E1. No reply is expected;
a successful serial TX is our acknowledgement that the start/stop command went out.
"""

from __future__ import annotations

import time
from typing import Sequence

BAUD = 250000
FC_WRITE_SINGLE = 0x06
FC_WRITE_MULTI = 0x10
FRAME_GAP_S = 0.002
MAX_CHANNELS = 4


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF


def _with_crc(body: bytes) -> bytes:
    crc = crc16_modbus(body)
    return body + bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def build_write_single(addr: int, reg: int, value: int) -> bytes:
    value = max(0, min(255, int(value)))
    body = bytes(
        [
            addr & 0xFF,
            FC_WRITE_SINGLE,
            (reg >> 8) & 0xFF,
            reg & 0xFF,
            (value >> 8) & 0xFF,
            value & 0xFF,
        ]
    )
    return _with_crc(body)


def build_write_multiple(addr: int, start: int, values: Sequence[int]) -> bytes:
    vals = [max(0, min(255, int(v))) for v in values]
    qty = len(vals)
    if not (1 <= qty <= 123):
        raise ValueError("register quantity must be 1..123")
    bc = qty * 2
    body = bytearray(
        [
            addr & 0xFF,
            FC_WRITE_MULTI,
            (start >> 8) & 0xFF,
            start & 0xFF,
            (qty >> 8) & 0xFF,
            qty & 0xFF,
            bc,
        ]
    )
    for v in vals:
        body += bytes([(v >> 8) & 0xFF, v & 0xFF])
    return _with_crc(bytes(body))


class ModbusMaster:
    """Opens the RS-485 port at 250000 8E1 and transmits write frames."""

    def __init__(self, port: str, baud: int = BAUD):
        import serial

        self.ser = serial.Serial(
            port=port,
            baudrate=baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_EVEN,
            stopbits=serial.STOPBITS_ONE,
            timeout=0,
            write_timeout=1.0,
        )

    def send(self, frame: bytes) -> None:
        self.ser.write(frame)
        self.ser.flush()
        time.sleep(FRAME_GAP_S)

    def write_channels(self, addr: int, values: Sequence[int], start: int = 0) -> None:
        vals = list(values)
        if len(vals) == 1:
            self.send(build_write_single(addr, start, vals[0]))
        else:
            self.send(build_write_multiple(addr, start, vals))

    def all(self, addr: int, value: int, nch: int) -> None:
        self.send(build_write_multiple(addr, 0, [value] * nch))

    def off(self, addr: int, nch: int) -> None:
        self.all(addr, 0, nch)

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass
