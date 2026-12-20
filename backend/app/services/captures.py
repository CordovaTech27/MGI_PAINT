"""Grab the newest full-resolution frame and save it as it came from the camera.

Images are kept in one folder per day under the capture folder:

    <captureDir>/<YYYY-MM-DD>/<TraceID>_<id>.png            full frame, lossless
    <captureDir>/<YYYY-MM-DD>/previews/<TraceID>_<id>.jpg   1920 px wide, for viewing
    <captureDir>/<YYYY-MM-DD>/thumbs/<TraceID>_<id>.jpg     480 px wide, for report cards

The files are written by a single background worker so the trigger answers at once;
the preview stays in memory as well for the Captured view.
"""

import queue
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from app.services.camera_feed import camera_status, capture_frame, encode_jpeg
from app.services.general_settings import resolved_path
from app.services.light import lit_for_capture

PREVIEW_MAX_WIDTH = 1920
THUMB_MAX_WIDTH = 480
KEEP_PREVIEWS = 20
PNG_COMPRESSION = 1  # fast; 12 MP frames take seconds at the default level


@dataclass
class _Job:
    capture_id: str
    frame: Any
    preview: bytes
    path: Path
    preview_path: Path
    thumb_path: Path
    on_saved: Callable[[str | None], None] | None


_lock = threading.Lock()
_previews: "OrderedDict[str, bytes]" = OrderedDict()
_jobs: "queue.Queue[_Job]" = queue.Queue()
_worker: threading.Thread | None = None


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # numpy tofile also handles non-ASCII paths, which cv2.imwrite does not on Windows.
    np.frombuffer(data, dtype=np.uint8).tofile(str(path))


def _save(job: _Job) -> None:
    _write(job.preview_path, job.preview)
    thumb = encode_jpeg(job.frame, THUMB_MAX_WIDTH)
    if thumb is not None:
        _write(job.thumb_path, thumb)
    ok, png = cv2.imencode(".png", job.frame, [int(cv2.IMWRITE_PNG_COMPRESSION), PNG_COMPRESSION])
    if not ok:
        raise RuntimeError("PNG encoding failed")
    _write(job.path, png)


def _save_worker() -> None:
    while True:
        job = _jobs.get()
        error: str | None = None
        try:
            _save(job)
        except Exception as exc:
            error = str(exc) or exc.__class__.__name__
            print(f"Capture {job.capture_id} not saved: {error}", flush=True)
        if job.on_saved is not None:
            try:
                job.on_saved(error)
            except Exception as exc:
                print(f"Capture {job.capture_id} saved callback failed: {exc}", flush=True)
        _jobs.task_done()


def _ensure_worker() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_save_worker, name="capture-save", daemon=True)
            _worker.start()


def _remember(capture_id: str, preview: bytes) -> None:
    with _lock:
        _previews[capture_id] = preview
        _previews.move_to_end(capture_id)
        while len(_previews) > KEEP_PREVIEWS:
            _previews.popitem(last=False)


def _file_label(label: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", label or "").strip("-")[:40] or "capture"


def capture(
    label: str | None = None,
    on_saved: Callable[[str | None], None] | None = None,
    on_frame: Callable[[Any], None] | None = None,
    model: str | None = None,
) -> dict[str, Any] | None:
    """Take the newest frame. `on_saved(error)` runs once the files are on disk (error is None on success).

    `on_frame(frame)` gets the full-resolution BGR frame itself, for the colour check.

    Pulse on capture: ON → settle (default 2 s or model-specific) → grab → OFF.
    Pulse off: the lamp stays on and the grab does not turn it off.
    """
    with lit_for_capture(model=model) as light_info:
        frame_id, frame = capture_frame()
        if frame is None:
            return None
        if on_frame is not None:
            on_frame(frame)
        preview = encode_jpeg(frame, PREVIEW_MAX_WIDTH)
        if preview is None:
            return None

        now = datetime.now()
        capture_id = now.strftime("%Y%m%d_%H%M%S_%f")[:-3]
        folder = resolved_path("captureDir") / now.strftime("%Y-%m-%d")
        stem = f"{_file_label(label)}_{capture_id}"
        path = folder / f"{stem}.png"
        preview_path = folder / "previews" / f"{stem}.jpg"
        thumb_path = folder / "thumbs" / f"{stem}.jpg"

        _remember(capture_id, preview)
        _ensure_worker()
        _jobs.put(_Job(capture_id, frame, preview, path, preview_path, thumb_path, on_saved))

        status = camera_status()
        height, width = frame.shape[:2]
        return {
            "id": capture_id,
            "frameId": frame_id,
            "capturedAt": now.isoformat(timespec="milliseconds"),
            "folder": str(folder),
            "path": str(path),
            "filename": path.name,
            "previewPath": str(preview_path),
            "thumbPath": str(thumb_path),
            "width": width,
            "height": height,
            "camera": f"{status.get('model', '')} {status.get('serialNumber', '')}".strip(),
            "light": light_info,
        }


def _read_file(path: str | None) -> bytes | None:
    if not path:
        return None
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


def _decode(path: str | None) -> Any:
    if not path or not Path(path).is_file():
        return None
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def image_jpeg(image: dict[str, Any], size: str) -> bytes | None:
    """JPEG of a stored capture: size "preview" (1920 px) or "thumb" (480 px)."""
    if size == "preview":
        with _lock:
            cached = _previews.get(str(image.get("id") or ""))
        if cached is not None:
            return cached
        data = _read_file(image.get("previewPath"))
        if data is not None:
            return data
        frame = _decode(image.get("path"))
        return encode_jpeg(frame, PREVIEW_MAX_WIDTH) if frame is not None else None

    data = _read_file(image.get("thumbPath"))
    if data is not None:
        return data
    with _lock:
        cached = _previews.get(str(image.get("id") or ""))
    frame = cv2.imdecode(np.frombuffer(cached, dtype=np.uint8), cv2.IMREAD_COLOR) if cached else None
    if frame is None:
        frame = _decode(image.get("previewPath"))
    if frame is None:
        frame = _decode(image.get("path"))
    return encode_jpeg(frame, THUMB_MAX_WIDTH) if frame is not None else None
