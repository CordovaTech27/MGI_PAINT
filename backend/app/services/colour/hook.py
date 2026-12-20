"""The colour and pearl hook: runs after every trigger captured a frame.

`submit()` only puts the frame on a small queue, so the trigger answers at once. One worker thread
measures the frame with the settings and master colours saved in MongoDB, writes `status` and `result`
on the inspection, saves the analysis picture next to the capture, and tells the trigger service so the
Home page shows the result. A failing check never breaks a trigger: it is stored as a failed result with
the reason.
"""

import queue
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

from app.services import inspections
from app.services.colour import analysis as colour_analysis
from app.services.colour import check
from app.services.colour.masters import current_masters, masters_for_position
from app.services.colour.settings import current_settings, engine_settings

QUEUE_SIZE = 4  # a 12 MP frame is ~37 MB, so the queue is small on purpose
UNSCANNED_REASON = "Crossed without scanning"
SINGLE_TONE_ROOF_REASON = "Not Applicable for single tone"


def apply_skip_outcome(
    status: str,
    result: dict[str, Any],
    *,
    unscanned: bool,
    skip_colour_check: bool,
    position: str,
) -> tuple[str, dict[str, Any]]:
    """Keep the measured colour, but do not pass/fail when there was no scan or a single-tone roof."""
    if unscanned:
        result["skipped"] = True
        result["unscanned"] = True
        result["reason"] = UNSCANNED_REASON
        result["masterMatched"] = None
        return "unscanned", result
    if skip_colour_check:
        result["skipped"] = True
        result["reason"] = SINGLE_TONE_ROOF_REASON
        result["masterMatched"] = None
        return "pass", result
    return status, result


@dataclass
class _Job:
    inspection_id: str
    position: str
    expected: dict[str, Any]
    frame: np.ndarray
    on_done: Callable[[str], None] | None
    context: dict[str, Any]


_jobs: "queue.Queue[_Job | None]" = queue.Queue(maxsize=QUEUE_SIZE)
_worker: threading.Thread | None = None
_lock = threading.Lock()


def camera_snapshot() -> dict[str, Any] | None:
    """Camera values at this moment (exposure, gain, white balance, ...), read from the live feed; None if unavailable."""
    try:
        from app.services.camera_feed import camera_status

        status = camera_status()
        keys = ("status", "model", "serialNumber", "pixelFormat", "current", "measuredFps", "frameId")
        return {key: status[key] for key in keys if key in status} or None
    except Exception:
        return None


def run_check(
    frame: np.ndarray,
    position: str,
    expected: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Run the multi-ROI colour & finish check on one frame; returns `(status, result, analysis)`.

    `result` is stored on `inspections.result`; `analysis` is stored on `inspections.analysis`.
    """
    context = {**(context or {}), "position": position}
    settings = current_settings()
    es = engine_settings(settings, position)
    masters = masters_for_position(current_masters(), position)

    def work() -> tuple[dict[str, Any], str, dict[str, Any]]:
        reading = check.read_frame(frame, es, masters, check_finish=position != "roof")
        status, result = check.evaluate(reading, expected, masters, position=position)
        result["position"] = position
        return reading, status, result

    (reading, status, result), measure_ms = check.timed(work)
    analysis: dict[str, Any] = {}
    try:
        analysis, detail_ms = check.timed(check.analysis_document, frame, es, masters, reading, status, result, expected, context)
    except Exception as exc:  # the summary must still be stored
        detail_ms = 0
        print(f"Analysis details not built: {exc}", flush=True)
    result["durationMs"] = measure_ms + detail_ms
    if analysis:
        analysis["durationMs"] = result["durationMs"]
        analysis["timings"] = {"measureMs": measure_ms, "detailsMs": detail_ms}
    return status, result, analysis


def _failed(reason: str, position: str, expected: dict[str, Any]) -> dict[str, Any]:
    return {
        "finish": "",
        "colour": "",
        "actualColour": "",
        "swatch": "",
        "valid": False,
        "expected": {"colour": expected.get("colour", ""), "finish": expected.get("finish", "")},
        "reason": reason,
        "position": position,
        "masterMatched": False,
    }


def store_analysis(inspection_id: str, analysis: dict[str, Any]) -> None:
    """Keep the full measurement; a failure here is logged and never touches the stored result."""
    if not analysis:
        return
    try:
        colour_analysis.save(inspection_id, analysis)
    except Exception as exc:
        print(f"Inspection {inspection_id}: analysis not stored: {exc}", flush=True)


def _process(job: _Job) -> None:
    analysis: dict[str, Any] = {}
    try:
        status, result, analysis = run_check(job.frame, job.position, job.expected, job.context)
    except Exception as exc:  # the check must never take the station down
        reason = f"Colour check failed: {str(exc) or exc.__class__.__name__}"
        print(f"Inspection {job.inspection_id}: {reason}", flush=True)
        status, result = "fail", _failed(reason, job.position, job.expected)
    status, result = apply_skip_outcome(
        status,
        result,
        unscanned=bool(job.expected.get("unscanned") or job.context.get("unscanned")),
        skip_colour_check=bool(job.expected.get("skipColourCheck") or job.context.get("skipColourCheck")),
        position=job.position,
    )
    try:
        inspections.set_result(job.inspection_id, status, result)
    except Exception as exc:
        print(f"Inspection {job.inspection_id}: result not stored: {exc}", flush=True)
        return
    store_analysis(job.inspection_id, analysis)
    if job.on_done is not None:
        try:
            job.on_done(job.inspection_id)
        except Exception as exc:
            print(f"Inspection {job.inspection_id}: result callback failed: {exc}", flush=True)
    print(f"Inspection {job.inspection_id}: colour {status} ({result.get('finish') or '-'} {result.get('colour') or '-'})", flush=True)


def _run() -> None:
    while True:
        job = _jobs.get()
        if job is None:
            return
        try:
            _process(job)
        finally:
            _jobs.task_done()


def start_colour_hook() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, name="colour-check", daemon=True)
            _worker.start()


def stop_colour_hook() -> None:
    global _worker
    with _lock:
        worker, _worker = _worker, None
    if worker is not None and worker.is_alive():
        try:
            _jobs.put_nowait(None)
        except queue.Full:
            pass


def submit(
    inspection_id: str,
    position: str,
    expected: dict[str, Any],
    frame: np.ndarray,
    image: dict[str, Any] | None,
    on_done: Callable[[str], None] | None = None,
    context: dict[str, Any] | None = None,
) -> bool:
    """Queue a stored inspection's frame for the check. False (and a stored reason) when the queue is full.

    `context` is what only the trigger knows (vin, source) - the camera values are read here, at capture time.
    """
    start_colour_hook()
    context = {**(context or {}), "image": image}
    context.setdefault("camera", camera_snapshot())
    job = _Job(inspection_id, position, expected, frame, on_done, context)
    try:
        _jobs.put_nowait(job)
        return True
    except queue.Full:
        reason = "Colour check busy: too many frames waiting"
        try:
            status, result = apply_skip_outcome(
                "fail",
                _failed(reason, position, expected),
                unscanned=bool(expected.get("unscanned") or (context or {}).get("unscanned")),
                skip_colour_check=bool(expected.get("skipColourCheck") or (context or {}).get("skipColourCheck")),
                position=position,
            )
            inspections.set_result(inspection_id, status, result)
            if on_done is not None:
                on_done(inspection_id)
        except Exception as exc:
            print(f"Inspection {inspection_id}: {reason}; not stored: {exc}", flush=True)
        return False
