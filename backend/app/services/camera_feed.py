"""Basler USB camera: one camera, newest full-resolution frame kept in memory.

A single supervisor thread owns the camera. It opens the selected camera (or the
first USB camera found), writes the basic features saved in Settings (exposure, gain,
white balance, ...; see camera_params) and grabs continuously. Everything else, such
as pixel format and image size, stays as configured in pylon Viewer. It reopens the
camera when a different one is selected or the camera drops out.
"""

import math
import threading
import time
from collections import deque
from typing import Any

from app.services import camera_params
from app.services.camera_params import ensure_pylon_dll_path
from app.services.camera_settings import (
    clear_camera_params,
    read_camera_defaults,
    read_camera_settings,
    save_camera_defaults,
    save_camera_params,
)

import numpy as np

_CAMERA_IMPORT_ERROR: str | None = None
try:
    import cv2
except ImportError as exc:  # pragma: no cover - machines without OpenCV
    cv2 = None
    _CAMERA_IMPORT_ERROR = str(exc).strip() or type(exc).__name__

try:
    ensure_pylon_dll_path()
    from pypylon import genicam, pylon
except ImportError as exc:  # pragma: no cover - machines without the Basler SDK
    genicam = None
    pylon = None
    # Keep cv2 available so saved inspection images can still be resized/served.
    if _CAMERA_IMPORT_ERROR is None:
        _CAMERA_IMPORT_ERROR = str(exc).strip() or type(exc).__name__

USB_DEVICE_CLASS = "BaslerUsb"
PREVIEW_MAX_WIDTH = 1280
JPEG_QUALITY = 80
RETRY_SECONDS = 2.0
SETTINGS_POLL_SECONDS = 1.0
FPS_WINDOW_SECONDS = 2.0
PARAM_REQUEST_SECONDS = 5.0
# No new frame for this long means the grab loop is blocked (often behind a capture
# conversion, or a USB stall). StopGrabbing unblocks RetrieveResult so the camera reopens.
STALL_SECONDS = 5.0


class _ParamRequest:
    def __init__(self, values: dict[str, Any]) -> None:
        self.values = values
        self.errors: dict[str, str] = {}
        self.applied = False
        self.done = threading.Event()


def _short_error(exc: Exception) -> str:
    text = str(exc).strip()
    lowered = text.lower()
    if "no device is available" in lowered or "no device contains" in lowered:
        return "Camera not found"
    if "exclusively" in lowered or "already open" in lowered or "in use" in lowered or "access denied" in lowered:
        return "Camera is in use by another application (close pylon Viewer or test app)"
    line = text.splitlines()[0] if text else "Camera error"
    return line[:120]


def _get(nodemap: Any, name: str) -> Any:
    node = nodemap.GetNode(name)
    if node is None or not genicam.IsReadable(node):
        return None
    try:
        return node.Value
    except Exception:
        return None


def _read_current(camera: Any) -> dict[str, Any]:
    """Values the camera is running with, read only, so the UI can show them."""
    nodemap = camera.GetNodeMap()
    current: dict[str, Any] = {
        "exposureUs": _get(nodemap, "ExposureTime") or _get(nodemap, "ExposureTimeAbs"),
        "exposureAuto": _get(nodemap, "ExposureAuto"),
        "gainDb": _get(nodemap, "Gain"),
        "gainAuto": _get(nodemap, "GainAuto"),
        "balanceWhiteAuto": _get(nodemap, "BalanceWhiteAuto"),
        "gamma": _get(nodemap, "Gamma"),
        "blackLevel": _get(nodemap, "BlackLevel"),
        "fps": _get(nodemap, "ResultingFrameRate") or _get(nodemap, "ResultingFrameRateAbs"),
        "offsetX": _get(nodemap, "OffsetX"),
        "offsetY": _get(nodemap, "OffsetY"),
        "width": _get(nodemap, "Width"),
        "height": _get(nodemap, "Height"),
    }
    return {key: round(value, 3) if isinstance(value, float) else value for key, value in current.items()}


def encode_jpeg(frame: Any, max_width: int = PREVIEW_MAX_WIDTH) -> bytes | None:
    if cv2 is None or frame is None:
        return None
    height, width = frame.shape[:2]
    if width > max_width:
        scale = max_width / width
        frame = cv2.resize(frame, (max_width, max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
    return encoded.tobytes() if ok else None


def _signature(config: dict[str, Any]) -> tuple:
    return (config.get("serialNumber") or "",)


# GenICam Bayer name -> (row, col) of the red and blue pixel in each 2×2 cell.
_BAYER_CELLS = {"RG": ((0, 0), (1, 1)), "BG": ((1, 1), (0, 0)), "GR": ((0, 1), (1, 0)), "GB": ((1, 0), (0, 1))}


def _fast_preview(raw: Any, pixel_format: str) -> Any:
    """Small BGR preview straight from a raw 8-bit frame, without demosaicing.

    Each sampled 2×2 Bayer cell becomes one pixel, skipping cells so the result is at
    most PREVIEW_MAX_WIDTH wide. Full demosaicing plus resizing costs more than the
    time between frames at 12 MP. Returns None for formats this does not handle.
    """
    if raw.dtype != np.uint8 or raw.ndim != 2:
        return None
    if pixel_format.startswith("Mono"):
        step = max(1, math.ceil(raw.shape[1] / PREVIEW_MAX_WIDTH))
        return raw[::step, ::step]
    cell = _BAYER_CELLS.get(pixel_format[5:7]) if pixel_format.startswith("Bayer") else None
    if cell is None:
        return None
    (ry, rx), (by, bx) = cell
    step = 2 * max(1, math.ceil(raw.shape[1] / 2 / PREVIEW_MAX_WIDTH))
    height, width = raw.shape[0] // step * step, raw.shape[1] // step * step
    raw = raw[:height, :width]
    planes = (raw[by::step, bx::step], raw[ry::step, 1 - rx :: step], raw[ry::step, rx::step])
    return cv2.merge([np.ascontiguousarray(plane) for plane in planes])


def _converter() -> Any:
    converter = pylon.ImageFormatConverter()
    converter.OutputPixelFormat = pylon.PixelType_BGR8packed
    converter.OutputBitAlignment.Value = "MsbAligned"
    return converter


class CameraFeedService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._watch_thread: threading.Thread | None = None
        # Newest grab result, held so a capture can be converted with pylon exactly like
        # pylon Viewer would. Guarded by its own lock because conversion takes ~50 ms.
        self._result_lock = threading.Lock()
        self._result: Any = None
        # The frame before `_result`. Released one grab later so a floor check can read
        # the raw buffer without holding the grab lock, and without the buffer being freed
        # on the very next frame.
        self._prev_result: Any = None
        self._result_id = 0
        self._raw: Any = None
        self._frame_id = 0
        self._preview: tuple[int, bytes | None] = (-1, None)
        self._fps = 0.0
        self._last_frame_at: float | None = None
        self._grab_camera: Any = None
        self._devices: list[dict[str, str]] = []
        self._info: dict[str, Any] = {}
        self._status = {"status": "offline", "message": "Starting"}
        self._open_camera = False
        self._requests: list[_ParamRequest] = []
        self._once: set[str] = set()

    # ── lifecycle ──

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="camera-usb", daemon=True)
        self._thread.start()
        if self._watch_thread is None or not self._watch_thread.is_alive():
            self._watch_thread = threading.Thread(target=self._watch, name="camera-watch", daemon=True)
            self._watch_thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    # ── read side (API threads) ──

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self._status,
                **self._info,
                "measuredFps": round(self._fps, 1),
                "frameId": self._frame_id,
                "devices": list(self._devices),
            }

    def capture_frame(self) -> tuple[int, Any]:
        """Newest frame at full resolution, converted to BGR by pylon. Only done on capture.

        The grab result is detached before conversion. Convert can take ~50 ms and must not
        run while this thread holds `_result_lock`, or the grab loop blocks in `_keep_result`
        and the live feed stops while status still says online.
        """
        with self._result_lock:
            grab = self._result
            frame_id = self._result_id
            if grab is None:
                return frame_id, None
            self._result = None
        try:
            return frame_id, _converter().Convert(grab).GetArray()
        finally:
            grab.Release()

    def preview(self) -> tuple[int, bytes | None]:
        with self._lock:
            frame_id, raw = self._frame_id, self._raw
            pixel_format = self._info.get("pixelFormat", "")
            if raw is None:
                return frame_id, None
            if self._preview[0] == frame_id:
                return self._preview
        frame = _fast_preview(raw, pixel_format)
        if frame is None:
            frame_id, frame = self.capture_frame()
            if frame is None:
                return frame_id, None
        jpeg = encode_jpeg(frame)
        with self._lock:
            if frame_id >= self._preview[0]:
                self._preview = (frame_id, jpeg)
        return frame_id, jpeg

    def preview_array(self) -> tuple[int, Any]:
        """Small BGR preview for checks that must not run a full-frame convert.

        The lock is held only long enough to read the current frame. The shrink happens
        after it is released, so the grab loop is not stuck copying 12 MB.
        """
        with self._lock:
            raw = self._raw
            frame_id = self._frame_id
            pixel_format = self._info.get("pixelFormat", "")
        if raw is None:
            return frame_id, None
        return frame_id, _fast_preview(raw, pixel_format)

    def update_params(self, values: dict[str, Any]) -> dict[str, Any]:
        """Write features to the open camera and save the ones that took (None clears)."""
        once = {key for key in camera_params.AUTO_KEYS if values.get(key) == "Once"}
        request = _ParamRequest(values)
        with self._lock:
            online = self._open_camera
            if online:
                self._requests.append(request)
        if online and not request.done.wait(PARAM_REQUEST_SECONDS):
            request.errors = {key: "The camera did not respond" for key in values}
        if not request.applied:
            request.errors.update({key: "The camera is not connected" for key in once})
        save_camera_params(
            {key: value for key, value in values.items() if key not in request.errors and key not in once}
        )
        return {"applied": request.applied, "errors": request.errors}

    # ── camera thread ──

    def _set_status(self, status: str, message: str = "") -> None:
        with self._lock:
            self._status = {"status": status, "message": message}

    def _release_grab(self, grab: Any) -> None:
        if grab is None:
            return
        try:
            grab.Release()
        except Exception:
            pass

    def _keep_result(self, grab: Any, frame_id: int) -> None:
        """Keep the newest grab, and the one before it. Release the one older than those.

        The floor check reads the raw buffer after this lock is free. Freeing a grab on
        the very next frame would pull that buffer out from under the read.
        """
        with self._result_lock:
            older = self._prev_result
            self._prev_result = self._result
            self._result = grab
            self._result_id = frame_id
        self._release_grab(older)

    def _clear(self) -> None:
        with self._result_lock:
            current, previous = self._result, self._prev_result
            self._result = None
            self._prev_result = None
        self._release_grab(current)
        self._release_grab(previous)
        with self._lock:
            self._raw = None
            self._preview = (-1, None)
            self._fps = 0.0
            self._last_frame_at = None
            self._grab_camera = None
            self._info = {}
            self._open_camera = False
            requests, self._requests = self._requests, []
            self._once.clear()
        for request in requests:
            request.done.set()

    # ── camera features ──

    def _refresh(self, camera: Any) -> None:
        controls = camera_params.describe(camera)
        current = _read_current(camera)
        with self._lock:
            self._info = {**self._info, "controls": controls, "current": current}
            once = set(self._once)
        for auto_key in once:
            if controls.get(auto_key, {}).get("value") != "Once":
                self._settle(auto_key, controls)
                with self._lock:
                    self._once.discard(auto_key)

    def _settle(self, auto_key: str, controls: dict[str, Any]) -> None:
        """Save the auto mode the camera ended in together with the values it chose."""
        values = {auto_key: controls.get(auto_key, {}).get("value")}
        for key in camera_params.dependents(auto_key):
            if key in controls:
                values[key] = controls[key]["value"]
        try:
            save_camera_params({key: value for key, value in values.items() if value is not None})
        except Exception as exc:
            print(f"Could not save camera settings: {exc}", flush=True)

    def _apply_requests(self, camera: Any) -> None:
        with self._lock:
            requests, self._requests = self._requests, []
        if not requests:
            return
        for request in requests:
            request.errors = camera_params.apply(camera, request.values)
            request.applied = True
        self._refresh(camera)
        controls = self._info.get("controls", {})
        for request in requests:
            for auto_key in camera_params.AUTO_KEYS:
                mode = request.values.get(auto_key)
                if mode == "Off" and auto_key not in request.errors:
                    self._settle(auto_key, controls)
                elif mode == "Once" and auto_key not in request.errors:
                    with self._lock:
                        self._once.add(auto_key)
            request.done.set()

    def _apply_saved(self, camera: Any, serial: str) -> dict[str, str]:
        try:
            if read_camera_defaults(serial) is None:
                values = {key: info["value"] for key, info in camera_params.describe(camera).items()}
                save_camera_defaults(serial, values)
            saved = read_camera_settings()["params"]
        except Exception as exc:
            print(f"Could not read camera settings: {exc}", flush=True)
            return {}
        errors = camera_params.apply(camera, saved)
        for key, error in errors.items():
            print(f"Camera setting {key}: {error}", flush=True)
        return errors

    def _run(self) -> None:
        if pylon is None or cv2 is None:
            detail = _CAMERA_IMPORT_ERROR or "Basler pylon SDK (pypylon) or OpenCV is not installed"
            if "Application Control" in detail or "blocked this file" in detail.lower():
                detail = (
                    "Camera libraries blocked by Windows Application Control / Device Guard "
                    f"({detail}). Ask IT to allowlist pypylon (_pylon.pyd / _genicam.pyd) "
                    "or MG-Paint-Backend.exe"
                )
            self._set_status("error", detail)
            return
        while not self._stop.is_set():
            settings = read_camera_settings()
            camera = self._open(settings)
            if camera is None:
                self._stop.wait(RETRY_SECONDS)
                continue
            try:
                self._grab(camera, _signature(settings))
                retry = 0.0  # settings changed: reopen straight away
            except Exception as exc:
                print(f"Camera stopped: {_short_error(exc)}", flush=True)
                self._set_status("error", _short_error(exc))
                retry = RETRY_SECONDS
            finally:
                self._clear()
                try:
                    if camera.IsGrabbing():
                        camera.StopGrabbing()
                    camera.Close()
                except Exception:
                    pass
            if retry:
                self._stop.wait(retry)

    def _open(self, settings: dict[str, Any]) -> Any:
        try:
            factory = pylon.TlFactory.GetInstance()
            devices = [d for d in factory.EnumerateDevices() if d.GetDeviceClass() == USB_DEVICE_CLASS]
        except Exception as exc:
            self._set_status("error", f"Camera search failed: {_short_error(exc)}")
            return None

        listed = [{"serialNumber": d.GetSerialNumber(), "model": d.GetModelName()} for d in devices]
        with self._lock:
            self._devices = listed
        if not devices:
            self._set_status("offline", "No Basler USB camera found. Check the USB 3 cable.")
            return None

        wanted = settings.get("serialNumber") or ""
        device = next((d for d in devices if d.GetSerialNumber() == wanted), None) if wanted else devices[0]
        if device is None:
            self._set_status("offline", f"Camera {wanted} not found")
            return None

        self._set_status("connecting", f"Opening {device.GetModelName()} ({device.GetSerialNumber()})")
        camera = None
        try:
            camera = pylon.InstantCamera(factory.CreateDevice(device))
            camera.Open()
            param_errors = self._apply_saved(camera, device.GetSerialNumber())
            nodemap = camera.GetNodeMap()
            info = {
                "model": device.GetModelName(),
                "serialNumber": device.GetSerialNumber(),
                "pixelFormat": _get(nodemap, "PixelFormat") or "",
                "sensorWidth": _get(nodemap, "SensorWidth") or _get(nodemap, "WidthMax"),
                "sensorHeight": _get(nodemap, "SensorHeight") or _get(nodemap, "HeightMax"),
                "current": _read_current(camera),
                "controls": camera_params.describe(camera),
                "paramErrors": param_errors,
            }
            with self._lock:
                self._info = info
                self._open_camera = True
            print(f"Camera {info['model']} {info['serialNumber']} opened at "
                  f"{info['current']['width']}x{info['current']['height']}", flush=True)
            return camera
        except Exception as exc:
            print(f"Camera open failed: {_short_error(exc)}", flush=True)
            self._set_status("error", _short_error(exc))
            if camera is not None:
                try:
                    camera.Close()
                except Exception:
                    pass
            return None

    def _watch(self) -> None:
        """Reopen the camera when frames stop arriving but the status is still online."""
        while not self._stop.wait(1.0):
            with self._lock:
                camera = self._grab_camera
                last = self._last_frame_at
                online = self._status.get("status") == "online"
            if camera is None or last is None or not online:
                continue
            if time.monotonic() - last < STALL_SECONDS:
                continue
            print("Camera grab stalled; reopening", flush=True)
            self._set_status("connecting", "Live feed stalled, reopening camera")
            with self._lock:
                self._last_frame_at = time.monotonic()
            try:
                if camera.IsGrabbing():
                    camera.StopGrabbing()
            except Exception as exc:
                print(f"Camera reopen failed: {_short_error(exc)}", flush=True)

    def _grab(self, camera: Any, signature: tuple) -> None:
        camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)
        with self._lock:
            self._grab_camera = camera
            self._last_frame_at = time.monotonic()
        self._set_status("connecting", "Waiting for first frame")

        arrivals: deque[float] = deque()
        next_settings_check = time.perf_counter() + SETTINGS_POLL_SECONDS
        while not self._stop.is_set():
            now = time.perf_counter()
            if now >= next_settings_check:
                next_settings_check = now + SETTINGS_POLL_SECONDS
                if _signature(read_camera_settings()) != signature:
                    self._set_status("connecting", "Switching camera")
                    return
                self._refresh(camera)
            if camera.IsCameraDeviceRemoved():
                raise RuntimeError("Camera disconnected")
            self._apply_requests(camera)

            exposure_us = self._info.get("current", {}).get("exposureUs") or 0
            timeout_ms = int(max(1000, 3 * exposure_us / 1000))
            grab = camera.RetrieveResult(timeout_ms, pylon.TimeoutHandling_Return)
            if not camera.IsGrabbing():
                return
            if grab is None or not grab.IsValid():
                continue
            if not grab.GrabSucceeded():
                grab.Release()
                continue
            # Only copy the raw sensor data here (~5 ms); colour conversion of a full
            # frame (~50 ms) would cap the loop below the camera's frame rate.
            raw = grab.GetArray()
            frame_id = self._frame_id + 1
            self._keep_result(grab, frame_id)

            now = time.perf_counter()
            arrivals.append(now)
            while now - arrivals[0] > FPS_WINDOW_SECONDS:
                arrivals.popleft()
            with self._lock:
                first = self._raw is None
                self._raw = raw
                self._frame_id = frame_id
                self._last_frame_at = time.monotonic()
                if len(arrivals) > 1:
                    self._fps = (len(arrivals) - 1) / (arrivals[-1] - arrivals[0])
            if first:
                self._set_status("online", "")


_service = CameraFeedService()


def start_camera_feed() -> None:
    _service.start()


def stop_camera_feed() -> None:
    _service.stop()


def camera_status() -> dict[str, Any]:
    return _service.status()


def preview_jpeg() -> tuple[int, bytes | None]:
    return _service.preview()


def preview_array() -> tuple[int, Any]:
    return _service.preview_array()


def capture_frame() -> tuple[int, Any]:
    return _service.capture_frame()


def update_camera_params(values: dict[str, Any]) -> dict[str, Any]:
    return _service.update_params(values)


def reset_camera_params() -> dict[str, Any]:
    """Clear saved features and put back the camera's values from before this app changed them."""
    serial = camera_status().get("serialNumber") or ""
    defaults = read_camera_defaults(serial) if serial else None
    result = _service.update_params(defaults or {})
    clear_camera_params()
    return result
