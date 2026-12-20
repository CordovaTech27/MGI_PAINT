"""Reset the hood/roof cycle when the empty floor is back in view.

One reference photo of the floor between cars, and squares placed on parts a
vehicle covers (the painted bars, not the moving chain). A spot matches when
the same pattern is on the live frame, allowing a small shift and a change in
brightness. The cycle resets when every required spot stays green for the hold time
(2 seconds unless changed in Settings). It fires again when a hood or a
roof is stored, even if the floor never went dark, and then waits so a
steady empty floor does not reset twice.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.database import get_db
from app.paths import get_runtime_dir

SETTINGS_ID = "vehicleReset"
MAX_ROIS = 12
DEFAULT_MIN_VALID = 4
DEFAULT_SIZE = 0.08
MATCH_SCORE = 0.55
MATCH_PERCENT = round(MATCH_SCORE * 100, 1)
DEFAULT_MATCH_SCORE = int(MATCH_PERCENT)
DEFAULT_HOLD_SECONDS = 2.0
MISSES_NEEDED = 2
POLL_SECONDS = 0.35
WORK_SIDE = 640

_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None
_reference_key: tuple[float, int] | None = None
_reference_gray: np.ndarray | None = None
_last_frame_id = -1
_last_matched = False
_latch = {
    "greenSince": None,
    "misses": 0,
    "held": False,
    "announced": False,
    "sawCapture": False,
}
_spots: dict[str, Any] = {"total": 0, "identified": 0, "minValid": 0, "points": []}


def storage_dir() -> Path:
    return get_runtime_dir() / "data" / "vehicle_reset"


def reference_path() -> Path:
    return storage_dir() / "reference.png"


def fresh_latch() -> dict[str, Any]:
    return {"greenSince": None, "misses": 0, "held": False, "announced": False, "sawCapture": False}


def hold_seconds(value: Any) -> float:
    """How long every required spot must stay green. Clamped to 0.5–30 seconds."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = DEFAULT_HOLD_SECONDS
    return min(30.0, max(0.5, seconds))


def step_latch(
    state: dict[str, Any],
    matched: bool,
    captured_now: bool,
    busy: bool,
    now: float,
    hold: float,
    trace_waiting: bool = False,
) -> tuple[dict[str, Any], bool]:
    """Advance the reset latch by one camera check.

    `matched` means enough spots agreed this frame. The reset fires once that
    green has lasted `hold` seconds without a break. A stored hood or roof arms
    it again, including when the floor stayed green. A waiting TraceID also arms
    the next reset after the floor leaves, even if hood and roof were not captured.
    """
    nxt = dict(state)
    if captured_now:
        nxt["sawCapture"] = True
    if matched:
        nxt["misses"] = 0
        if nxt.get("greenSince") is None:
            nxt["greenSince"] = now
        nxt["held"] = (now - float(nxt["greenSince"])) >= hold
    else:
        nxt["misses"] = int(nxt["misses"]) + 1
        nxt["greenSince"] = None
        nxt["held"] = False
        if nxt["misses"] >= MISSES_NEEDED and nxt["announced"] and (nxt["sawCapture"] or trace_waiting):
            nxt["announced"] = False
    # Hood or roof is stored and the green hold is already satisfied.
    if matched and nxt["held"] and nxt["announced"] and nxt["sawCapture"] and not busy:
        nxt["announced"] = False
    fire = bool(nxt["held"] and not nxt["announced"] and not busy)
    if fire:
        nxt["announced"] = True
        nxt["sawCapture"] = False
    return nxt, fire


def default_settings() -> dict[str, Any]:
    return {
        "enabled": False,
        "minValid": DEFAULT_MIN_VALID,
        "matchScore": DEFAULT_MATCH_SCORE,
        "holdSeconds": DEFAULT_HOLD_SECONDS,
        "rois": [],
    }


def match_percent(value: Any) -> float:
    """Score, 1 to 100, at which a spot counts as identified."""
    try:
        score = float(value)
    except (TypeError, ValueError):
        score = float(DEFAULT_MATCH_SCORE)
    return min(100.0, max(1.0, score))


def _gray(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def _fit(image: np.ndarray) -> np.ndarray:
    gray = _gray(image)
    height, width = gray.shape[:2]
    long_side = max(height, width)
    if long_side > WORK_SIDE:
        scale = WORK_SIDE / float(long_side)
        gray = cv2.resize(
            gray,
            (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
            interpolation=cv2.INTER_AREA,
        )
    return gray


def normalise_rois(rois: list[dict[str, Any]]) -> list[dict[str, float]]:
    """Keep up to MAX_ROIS squares whose centre sits inside the picture."""
    cleaned: list[dict[str, float]] = []
    for raw in rois[:MAX_ROIS]:
        try:
            roi = {key: float(raw[key]) for key in ("cx", "cy", "size")}
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= roi["cx"] <= 1 or not 0 <= roi["cy"] <= 1:
            continue
        roi["size"] = min(0.25, max(0.02, roi["size"]))
        cleaned.append({key: round(value, 5) for key, value in roi.items()})
    return cleaned


def _crop(gray: np.ndarray, cx: float, cy: float, side: int, *, allow_edge: bool = False) -> np.ndarray | None:
    height, width = gray.shape[:2]
    x = int(round(cx * (width - 1))) - side // 2
    y = int(round(cy * (height - 1))) - side // 2
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(width, x + side), min(height, y + side)
    if not allow_edge and (x0 != x or y0 != y or x1 - x0 != side or y1 - y0 != side):
        return None
    if x1 - x0 < 12 or y1 - y0 < 12:
        return None
    patch = gray[y0:y1, x0:x1]
    if patch.size == 0 or float(patch.std()) < 3:
        return None
    return patch


def spot_score(reference: np.ndarray, live: np.ndarray, roi: dict[str, float]) -> float:
    """How well this square's pattern shows on the live frame. 0 when it cannot be read.

    Both pictures are already gray and scaled the same way.
    """
    ref_side = max(12, int(round(roi["size"] * reference.shape[1])))
    live_side = max(12, int(round(roi["size"] * live.shape[1])))
    patch = _crop(reference, roi["cx"], roi["cy"], ref_side)
    if patch is None:
        return 0.0
    if patch.shape[0] != live_side or patch.shape[1] != live_side:
        patch = cv2.resize(patch, (live_side, live_side), interpolation=cv2.INTER_AREA)
    margin = max(4, int(round(0.03 * live.shape[1])))
    window = _crop(live, roi["cx"], roi["cy"], live_side + margin * 2, allow_edge=True)
    if window is None or window.shape[0] < patch.shape[0] or window.shape[1] < patch.shape[1]:
        return 0.0
    scored = cv2.matchTemplate(window, patch, cv2.TM_CCOEFF_NORMED)
    if scored.size == 0:
        return 0.0
    return round(float(max(0.0, scored.max())) * 100, 1)


def spots_needed(min_valid: int, roi_count: int) -> int:
    """Reset cannot ask for more spots than were placed."""
    needed = max(1, int(min_valid))
    if roi_count > 0:
        return min(roi_count, needed)
    return needed


def spots_from_scores(scores: list[float], min_valid: int, match_score: float = MATCH_PERCENT) -> dict[str, Any]:
    """One signal per spot. A spot is identified when its match reaches the reset level."""
    level = match_percent(match_score)
    points = [{"n": index + 1, "identified": score >= level} for index, score in enumerate(scores)]
    return {
        "total": len(points),
        "identified": sum(1 for point in points if point["identified"]),
        "minValid": min_valid,
        "points": points,
    }


def spot_status() -> dict[str, Any]:
    """Latest live identification, updated by the camera watcher."""
    with _lock:
        return {
            "total": _spots["total"],
            "identified": _spots["identified"],
            "minValid": _spots["minValid"],
            "points": [dict(point) for point in _spots["points"]],
        }


def _remember_spots(spots: dict[str, Any]) -> None:
    global _spots
    with _lock:
        _spots = spots


def measure(
    reference: np.ndarray,
    live: np.ndarray,
    rois: list[dict[str, float]],
    min_valid: int,
    match_score: float = MATCH_PERCENT,
) -> dict[str, Any]:
    """Score every spot. A reset needs at least min_valid spots at the match level."""
    ref = _fit(reference)
    frame = _fit(live)
    level = match_percent(match_score)
    scores = [spot_score(ref, frame, roi) for roi in rois]
    valid = sum(1 for score in scores if score >= level)
    return {
        "scores": scores,
        "valid": valid,
        "minValid": min_valid,
        "reset": bool(rois) and valid >= min_valid,
    }


def _read_image(path: Path) -> np.ndarray | None:
    if not path.is_file():
        return None
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def _write_png(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise OSError(f"Could not encode {path.name}")
    path.write_bytes(encoded.tobytes())


def read_settings() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": SETTINGS_ID}) or {}
    except Exception as exc:
        print(f"Vehicle reset settings unread: {exc}", flush=True)
        doc = {}
    rois = normalise_rois(doc.get("rois") or [])
    min_valid = doc.get("minValid", DEFAULT_MIN_VALID)
    try:
        min_valid = int(min_valid)
    except (TypeError, ValueError):
        min_valid = DEFAULT_MIN_VALID
    min_valid = spots_needed(min(MAX_ROIS, max(1, min_valid)), len(rois))
    image = reference_path()
    return {
        "enabled": bool(doc.get("enabled", False)),
        "minValid": min_valid,
        "matchScore": int(match_percent(doc.get("matchScore", DEFAULT_MATCH_SCORE))),
        "holdSeconds": hold_seconds(doc.get("holdSeconds", DEFAULT_HOLD_SECONDS)),
        "rois": rois,
        "hasImage": image.is_file(),
        "imageWidth": int(doc.get("imageWidth") or 0),
        "imageHeight": int(doc.get("imageHeight") or 0),
    }


def public_settings() -> dict[str, Any]:
    return read_settings()


def save_settings(
    enabled: bool,
    min_valid: int,
    rois: list[dict[str, Any]],
    user_id: str,
    match_score: float = DEFAULT_MATCH_SCORE,
    green_seconds: float = DEFAULT_HOLD_SECONDS,
) -> dict[str, Any]:
    cleaned = normalise_rois(rois)
    if len(rois) != len(cleaned):
        raise ValueError("Each spot needs a centre inside the picture.")
    count = max(1, len(cleaned))
    kept = min(count, max(1, int(min_valid)))
    payload = {
        "enabled": bool(enabled),
        "minValid": kept,
        "matchScore": int(match_percent(match_score)),
        "holdSeconds": hold_seconds(green_seconds),
        "rois": cleaned,
        "updatedAt": datetime.now(timezone.utc),
        "updatedBy": user_id,
    }
    get_db().settings.update_one({"_id": SETTINGS_ID}, {"$set": payload}, upsert=True)
    return public_settings()


def save_image(data: bytes) -> dict[str, Any]:
    if not data:
        raise ValueError("Choose an image of the empty floor.")
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("That file could not be read as an image.")
    _write_png(reference_path(), image)
    height, width = image.shape[:2]
    get_db().settings.update_one(
        {"_id": SETTINGS_ID},
        {"$set": {"imageWidth": int(width), "imageHeight": int(height)}},
        upsert=True,
    )
    global _reference_key, _reference_gray
    with _lock:
        _reference_key = None
        _reference_gray = None
    return public_settings()


def _cached_reference() -> np.ndarray | None:
    global _reference_key, _reference_gray
    path = reference_path()
    if not path.is_file():
        return None
    stat = path.stat()
    key = (stat.st_mtime, stat.st_size)
    with _lock:
        if _reference_key == key and _reference_gray is not None:
            return _reference_gray
    image = _read_image(path)
    if image is None:
        return None
    gray = _fit(image)
    with _lock:
        _reference_key = key
        _reference_gray = gray
    return gray


def check_live(rois: list[dict[str, Any]], min_valid: int, match_score: float = DEFAULT_MATCH_SCORE) -> dict[str, Any]:
    """Score the current camera picture against the saved floor. Used from Settings."""
    from app.services.camera_feed import preview_array

    reference = _read_image(reference_path())
    if reference is None:
        raise ValueError("Upload a picture of the empty floor first.")
    cleaned = normalise_rois(rois)
    if not cleaned:
        raise ValueError("Place at least one spot on the floor.")
    _frame_id, frame = preview_array()
    if frame is None:
        raise ValueError("No live frame. Check that the camera is online.")
    kept = min(max(1, len(cleaned)), max(1, int(min_valid)))
    return measure(reference, frame, cleaned, kept, match_score)


def _tick() -> None:
    global _last_frame_id, _last_matched, _latch
    settings = read_settings()
    rois = settings["rois"]
    level = settings["matchScore"]
    needed = spots_needed(settings["minValid"], len(rois))
    if not rois or not settings["hasImage"]:
        _last_matched = False
        _remember_spots(spots_from_scores([], needed, level))
        return
    from app.services.camera_feed import preview_array

    frame_id, frame = preview_array()
    if frame is None:
        _last_matched = False
        _remember_spots(spots_from_scores([0.0] * len(rois), needed, level))
    elif frame_id != _last_frame_id:
        _last_frame_id = frame_id
        reference = _cached_reference()
        if reference is None:
            _last_matched = False
            _remember_spots(spots_from_scores([0.0] * len(rois), needed, level))
        else:
            result = measure(reference, frame, rois, needed, level)
            _remember_spots(spots_from_scores(result["scores"], needed, level))
            _last_matched = bool(result["reset"])
    # Same camera frame: keep the last match and still count the hold time.
    if not settings["enabled"]:
        return
    from app.services.plc import cycle_flags, note_vehicle_reset
    from app.services.traceid import current, live_source

    flags = cycle_flags()
    trace_waiting = live_source() and bool(current().get("traceId"))
    _latch, fire = step_latch(
        _latch,
        _last_matched,
        flags.get("seen") or flags["captured"],
        flags["busy"],
        time.monotonic(),
        float(settings["holdSeconds"]),
        trace_waiting,
    )
    if fire:
        if not note_vehicle_reset():
            _latch["announced"] = False


def _loop() -> None:
    while not _stop.wait(POLL_SECONDS):
        try:
            _tick()
        except Exception as exc:
            print(f"Vehicle reset check failed: {exc}", flush=True)


def start_vehicle_reset() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="vehicle-reset", daemon=True)
    _thread.start()


def stop_vehicle_reset() -> None:
    _stop.set()
