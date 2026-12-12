"""Test images for the Settings page, kept in memory only: they are never written to disk or to MongoDB."""

import secrets
import threading
import time

import numpy as np

MAX_SAMPLES = 3
LIFETIME_SECONDS = 15 * 60

_lock = threading.Lock()
_samples: dict[str, tuple[float, np.ndarray, str]] = {}


def _expire(now: float) -> None:
    for key in [k for k, (stamp, _f, _s) in _samples.items() if now - stamp > LIFETIME_SECONDS]:
        del _samples[key]
    while len(_samples) > MAX_SAMPLES:
        del _samples[min(_samples, key=lambda k: _samples[k][0])]


def add(frame: np.ndarray, source: str) -> str:
    """Keep `frame` and return its id. `source` is "upload" or "live"."""
    now = time.monotonic()
    sample_id = secrets.token_urlsafe(9)
    with _lock:
        _expire(now)
        _samples[sample_id] = (now, frame, source)
        _expire(now)
    return sample_id


def get(sample_id: str) -> np.ndarray | None:
    now = time.monotonic()
    with _lock:
        _expire(now)
        entry = _samples.get(sample_id)
        if entry is None:
            return None
        _samples[sample_id] = (now, entry[1], entry[2])  # using a sample keeps it alive
        return entry[1]
