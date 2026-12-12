"""Reject hood captures that look like known non-hood panels (e.g. trunk / back side).

Distance alone cannot tell hood from a rear panel at the same height. After the camera
captures a hood frame, compare it with reference images under:

  - bundled: ``app/assets/hood_reject/``
  - station override: ``<runtime>/data/hood_reject/`` (extra or replacement refs)

If the live frame is similar enough to any reference, the trigger skips colour processing
and the PLC does not mark hood as captured.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.paths import get_runtime_dir

# Whole-frame similarity after resize. Trunk/back-side shots of this station typically
# score ~0.85+ against the stored ref; a real painted hood stays well below.
MATCH_THRESHOLD = 0.72
COMPARE_WIDTH = 320
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def bundled_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "assets" / "hood_reject"


def station_dir() -> Path:
    return get_runtime_dir() / "data" / "hood_reject"


def reference_paths() -> list[Path]:
    """Station folder first (operators can drop new rejects), then bundled defaults."""
    seen: set[str] = set()
    paths: list[Path] = []
    for folder in (station_dir(), bundled_dir()):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in _IMAGE_SUFFIXES or not path.is_file():
                continue
            key = path.name.lower()
            if key in seen:
                continue
            seen.add(key)
            paths.append(path)
    return paths


def _to_gray_bgr(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def _prepare(image: np.ndarray, width: int = COMPARE_WIDTH) -> np.ndarray:
    gray = _to_gray_bgr(image)
    h, w = gray.shape[:2]
    if w <= 0 or h <= 0:
        return gray
    scale = width / float(w)
    size = (width, max(1, int(round(h * scale))))
    return cv2.resize(gray, size, interpolation=cv2.INTER_AREA)


def similarity(frame: np.ndarray, reference: np.ndarray) -> float:
    """Return 0..1 similarity (1 = identical after normalize). Uses gray + edge NCC."""
    a = _prepare(frame)
    b = _prepare(reference)
    if a.size == 0 or b.size == 0:
        return 0.0
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
    gray_score = float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0])
    edges_a = cv2.Canny(a, 40, 120)
    edges_b = cv2.Canny(b, 40, 120)
    edge_score = float(cv2.matchTemplate(edges_a, edges_b, cv2.TM_CCOEFF_NORMED)[0, 0])
    # Prefer structure (ribs / bumper curve) over raw brightness so lighting shifts hurt less.
    score = max(gray_score, 0.35 * gray_score + 0.65 * edge_score)
    if not np.isfinite(score):
        return 0.0
    return float(np.clip(score, -1.0, 1.0))


@lru_cache(maxsize=1)
def _loaded_refs(token: tuple[tuple[str, float], ...]) -> list[tuple[str, np.ndarray]]:
    refs: list[tuple[str, np.ndarray]] = []
    for path_str, _mtime in token:
        image = cv2.imread(path_str, cv2.IMREAD_COLOR)
        if image is None:
            print(f"Hood reject reference unreadable: {path_str}", flush=True)
            continue
        refs.append((Path(path_str).name, image))
    return refs


def _ref_token() -> tuple[tuple[str, float], ...]:
    token: list[tuple[str, float]] = []
    for path in reference_paths():
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        token.append((str(path), mtime))
    return tuple(token)


def loaded_references() -> list[tuple[str, np.ndarray]]:
    return _loaded_refs(_ref_token())


def clear_cache() -> None:
    _loaded_refs.cache_clear()


def best_match(frame: np.ndarray | None, threshold: float = MATCH_THRESHOLD) -> dict[str, Any] | None:
    """If `frame` matches a reject reference, return match info; otherwise None."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    refs = loaded_references()
    if not refs:
        return None
    best_name = ""
    best_score = -1.0
    for name, reference in refs:
        score = similarity(frame, reference)
        if score > best_score:
            best_score = score
            best_name = name
    if best_score < threshold:
        return None
    return {
        "matched": True,
        "name": best_name,
        "score": round(float(best_score), 4),
        "threshold": threshold,
        "reason": f"Rejected: looks like non-hood reference ({best_name})",
    }
