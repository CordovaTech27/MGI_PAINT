"""Allen-Bradley PLC: SICK DT35 distance from an analog tag, and the hood and roof triggers.

One thread reads the tag over EtherNet/IP (pylogix) about 50 times a second. While a cycle
is armed, each calibrated trigger point counts samples in a row that fall inside
its range (setpoint - tolMinus .. setpoint + tolPlus); a sample outside resets the count.
When the count reaches `stableSamples` the camera captures and the inspection is stored
like any other trigger, with `position` hood or roof. A point stops triggering once its
image is taken, and the cycle ends when every calibrated point has its image.

Triggering is always automatic and cannot be stopped from the UI or the API (the only other way to
trigger is Trigger Manual on Home): as soon as the PLC is connected and at least one point is
calibrated, the service waits until the station is clear, then arms a cycle by itself, and after each
cycle waits until the vehicle has left and arms the next one. The station counts as clear once the
sensor reads beyond the hood range on the side away from the roof (the empty-station side) for
`stableSamples` samples in a row, so a vehicle already standing at the sensor when the app starts
is not captured twice.

Sequence per vehicle: **hood once → roof once → wait → empty-floor reset → hood again**.
After hood is taken, further hood readings are ignored and the cycle only looks for roof.
After roof is taken, the distance reading does not start the next hood. Both points stay
done until the empty-floor reset. That reset clears hood and roof no matter what was
captured, then waits for hood.
"""

import random
import threading
import time
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from app.services.camera_feed import camera_status
from app.services.plc_settings import TRIGGER_POINTS, read_plc_settings
from app.services.triggers import TriggerError, submit_trigger

try:
    from pylogix import PLC
except ImportError:  # pragma: no cover - pylogix missing from the install
    PLC = None

POLL_SECONDS = 0.02
RETRY_SECONDS = 2.0
SETTINGS_RELOAD_SECONDS = 1.0
AVERAGE_SAMPLES = 10
RATE_WINDOW_SECONDS = 2.0
SOCKET_TIMEOUT_SECONDS = 2.0
# Empty-station / far reading on this SICK setup. At or above this: clear hood+roof and await again.
STATION_RESET_VALUE = 13000.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _in_range(value: float, point: dict[str, Any]) -> bool:
    setpoint = point.get("setpoint")
    if setpoint is None:
        return False
    return setpoint - point["tolMinus"] <= value <= setpoint + point["tolPlus"]


def _calibrated(settings: dict[str, Any]) -> list[str]:
    return [name for name in TRIGGER_POINTS if settings["points"][name]["setpoint"] is not None]


def _station_clear(value: float, settings: dict[str, Any]) -> bool:
    """True when the reading is on the empty-station side of every trigger range."""
    if value >= STATION_RESET_VALUE:
        return True
    points = settings["points"]
    hood, roof = points["hood"], points["roof"]
    if hood["setpoint"] is not None and roof["setpoint"] is not None and hood["setpoint"] != roof["setpoint"]:
        if hood["setpoint"] > roof["setpoint"]:
            return value > hood["setpoint"] + hood["tolPlus"]
        return value < hood["setpoint"] - hood["tolMinus"]
    return not any(_in_range(value, points[name]) for name in _calibrated(settings))


def _waiting_message(points: list[str]) -> str:
    """Next point in the hood → roof sequence."""
    if "hood" in points and "roof" in points:
        return "Waiting for hood"
    if points:
        return f"Waiting for {' and '.join(points)}"
    return "Waiting"


def _hood_ready(cycle: dict[str, Any], settings: dict[str, Any]) -> bool:
    """Hood is done or mid-capture, so roof may start counting."""
    if settings["points"]["hood"]["setpoint"] is None:
        return True
    hood = cycle["points"]["hood"]
    return hood["captured"] is not None or bool(hood.get("capturing"))


def _capture_busy(cycle: dict[str, Any]) -> bool:
    return any(cycle["points"][name].get("capturing") for name in TRIGGER_POINTS)


_VIN_CHARS = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"


def _sample_values() -> dict[str, Any]:
    """Vehicle data for an automatic cycle until VIN, colour and finish come from MES."""
    vin = "LSKG" + "".join(random.choice(_VIN_CHARS) for _ in range(13))
    return {"vin": vin, "colour": "Sample", "finish": "Sample", "model": "Sample"}


def _idle_cycle(message: str = "Waiting for the PLC") -> dict[str, Any]:
    return {
        "armed": False,
        "id": None,
        "values": None,
        "startedAt": None,
        "message": message,
        "waitingClear": False,
        "clearCount": 0,
        "points": {
            name: {
                "count": 0,
                "inRange": False,
                "captured": None,
                "error": None,
                "capturing": False,
                "needExit": False,
            }
            for name in TRIGGER_POINTS
        },
    }


class PlcService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._settings: dict[str, Any] | None = None
        self._connection = {"connected": False, "message": "Starting"}
        self._value: float | None = None
        self._read_at: str | None = None
        self._recent: deque[float] = deque(maxlen=AVERAGE_SAMPLES)
        self._arrivals: deque[float] = deque()
        self._cycle = _idle_cycle()
        # After a successful roof capture, ignore roof (and delay re-arm) until sensor >= reset.
        self._roof_locked_until_reset = False
        self._fire_threads: list[threading.Thread] = []
        self._vehicle_reset = {"id": 0, "message": "", "at": None}

    # ── lifecycle ──

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="plc", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    # ── API side ──

    def current_distance(self) -> float | None:
        with self._lock:
            return self._value

    def status(self) -> dict[str, Any]:
        with self._lock:
            settings = self._settings or read_plc_settings()
            recent = list(self._recent)
            rate = (
                (len(self._arrivals) - 1) / (self._arrivals[-1] - self._arrivals[0])
                if len(self._arrivals) > 1 and self._arrivals[-1] > self._arrivals[0]
                else 0.0
            )
            payload = {
                **self._connection,
                "ip": settings["ip"],
                "tag": settings["tag"],
                "value": self._value,
                "average": round(sum(recent) / len(recent), 2) if recent else None,
                "readAt": self._read_at,
                "rateHz": round(rate, 1),
                "settings": settings,
                "cycle": deepcopy(self._cycle),
                "roofLockedUntilReset": self._roof_locked_until_reset,
                "vehicleReset": dict(self._vehicle_reset) if self._vehicle_reset.get("id") else None,
            }
        from app.services.vehicle_reset import spot_status

        payload["resetSpots"] = spot_status()
        return payload

    def reset_triggers(self) -> dict[str, Any]:
        """Manual reset: clear hood/roof captures and roof lock, then wait for hood again."""
        with self._lock:
            settings = self._settings or read_plc_settings()
            calibrated = _calibrated(settings)
            self._roof_locked_until_reset = False
            values = dict(self._cycle["values"]) if self._cycle.get("values") else _sample_values()
            if calibrated:
                self._arm_locked(values, calibrated)
            else:
                self._cycle = _idle_cycle("Calibrate the hood and roof triggers in Settings → PLC to start")
            print("PLC manual reset: hood and roof cleared, waiting for hood", flush=True)
        return self.status()

    def cycle_flags(self) -> dict[str, bool]:
        """Whether a hood or roof is saved, and whether a capture is still in progress."""
        with self._lock:
            points = self._cycle["points"]
            return {
                "busy": _capture_busy(self._cycle),
                "captured": any(points[name].get("captured") for name in TRIGGER_POINTS),
            }

    def note_vehicle_reset(self) -> bool:
        """Empty-floor reset: clear hood and roof no matter what, then wait for hood.

        A capture that is still saving is dropped with the old cycle. The message stays
        until the next hood capture replaces it.
        """
        with self._lock:
            settings = self._settings or read_plc_settings()
            calibrated = _calibrated(settings)
            self._roof_locked_until_reset = False
            # A new vehicle: do not keep the VIN from the cycle that just finished.
            values = _sample_values()
            if calibrated:
                self._arm_locked(values, calibrated)
            else:
                self._cycle = _idle_cycle("Awaiting new vehicle.")
            self._cycle["message"] = "Awaiting new vehicle."
            self._vehicle_reset = {
                "id": int(self._vehicle_reset.get("id") or 0) + 1,
                "message": "Awaiting new vehicle.",
                "at": _now(),
            }
            print("Vehicle reset: floor pattern seen, awaiting new vehicle", flush=True)
            return True

    def _arm_locked(self, values: dict[str, Any], points: list[str]) -> None:
        self._cycle = {
            **_idle_cycle(),
            "armed": True,
            "id": f"{time.time_ns()}",
            "values": values,
            "startedAt": _now(),
            "message": _waiting_message(points),
        }
        print(f"PLC cycle armed for VIN {values['vin']} ({', '.join(points)})", flush=True)

    # ── PLC thread ──

    def _set_connection(self, connected: bool, message: str = "") -> None:
        with self._lock:
            self._connection = {"connected": connected, "message": message}
            if not connected:
                self._value = None
                self._recent.clear()
                self._arrivals.clear()

    def _run(self) -> None:
        if PLC is None:
            self._set_connection(False, "pylogix is not installed")
            return
        comm = None
        target: tuple[str, int] | None = None
        next_reload = 0.0
        settings = read_plc_settings()
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_reload:
                next_reload = now + SETTINGS_RELOAD_SECONDS
                try:
                    settings = read_plc_settings()
                except Exception as exc:
                    print(f"PLC settings could not be read: {exc}", flush=True)
                with self._lock:
                    self._settings = settings

            if not settings["ip"]:
                comm = self._close(comm)
                self._set_connection(False, "Enter the PLC IP address in Settings")
                self._stop.wait(SETTINGS_RELOAD_SECONDS)
                continue
            if comm is None or target != (settings["ip"], settings["slot"]):
                comm = self._close(comm)
                target = (settings["ip"], settings["slot"])
                comm = PLC(settings["ip"], settings["slot"])
                comm.SocketTimeout = SOCKET_TIMEOUT_SECONDS

            value, error = self._read(comm, settings["tag"])
            if error:
                if self._connection["connected"] or self._connection["message"] != error:
                    print(f"PLC {settings['ip']}: {error}", flush=True)
                self._set_connection(False, error)
                comm = self._close(comm)
                self._stop.wait(RETRY_SECONDS)
                continue
            self._sample(value, settings)
            self._stop.wait(POLL_SECONDS)
        self._close(comm)

    @staticmethod
    def _close(comm: Any) -> None:
        if comm is not None:
            try:
                comm.Close()
            except Exception:
                pass
        return None

    @staticmethod
    def _read(comm: Any, tag: str) -> tuple[float, str | None]:
        try:
            response = comm.Read(tag)
        except Exception as exc:
            return 0.0, f"Cannot reach the PLC ({exc})"
        if response.Status != "Success":
            return 0.0, f"{tag}: {response.Status}"
        value = response.Value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 0.0, f"{tag} is not an analog value ({value!r})"
        return float(value), None

    def _sample(self, value: float, settings: dict[str, Any]) -> None:
        now = time.monotonic()
        due: list[str] = []
        with self._lock:
            if not self._connection["connected"]:
                print(f"PLC {settings['ip']} connected, {settings['tag']} = {value:g}", flush=True)
            self._connection = {"connected": True, "message": ""}
            self._value = value
            self._read_at = _now()
            self._recent.append(value)
            self._arrivals.append(now)
            while now - self._arrivals[0] > RATE_WINDOW_SECONDS:
                self._arrivals.popleft()

            cycle = self._cycle
            calibrated = _calibrated(settings)
            hood_ready = _hood_ready(cycle, settings)
            roof_point = cycle["points"]["roof"]

            for name in TRIGGER_POINTS:
                point = settings["points"][name]
                state = cycle["points"][name]
                inside = _in_range(value, point)
                state["inRange"] = inside
                # Roof → sunroof → roof: only the first roof capture counts until reset.
                if name == "roof" and self._roof_locked_until_reset:
                    state["count"] = 0
                    continue
                # Strict order: hood first (captured or still saving), then roof.
                if name == "roof" and not hood_ready:
                    state["count"] = 0
                    continue
                # Hood is once per vehicle. A later hood reading stays ignored until reset.
                if name == "hood" and (state["captured"] or roof_point["captured"] or self._roof_locked_until_reset):
                    state["count"] = 0
                    continue
                if (
                    not cycle["armed"]
                    or state["captured"]
                    or state.get("capturing")
                    or point["setpoint"] is None
                ):
                    state["count"] = 0
                    continue
                # A point that just fired must leave its band before it can count again.
                # Hood does not use this to start another hood; reset clears the capture.
                if state.get("needExit"):
                    state["count"] = 0
                    if inside:
                        continue
                    state["needExit"] = False
                state["count"] = state["count"] + 1 if inside else 0
                if state["count"] >= settings["stableSamples"]:
                    # Claim the point now so the PLC keeps reading while the camera saves.
                    state["capturing"] = True
                    state["count"] = 0
                    state["error"] = None
                    due.append(name)
                    if name == "hood":
                        cycle["message"] = "Hood capturing. Waiting for roof"
                        hood_ready = True

            waiting = cycle["waitingClear"] or cycle["id"] is None  # after a vehicle, or at startup
            roof_held = self._roof_locked_until_reset or cycle["points"]["roof"]["captured"] is not None
            if not cycle["armed"] and cycle["id"] is None and not calibrated:
                # nothing can run yet: say why, so an idle station is never a mystery
                cycle["message"] = "Calibrate the hood and roof triggers in Settings → PLC to start"
            if roof_held:
                # Hood and roof are done. Distance must not start the next hood.
                cycle["armed"] = False
                cycle["waitingClear"] = True
                cycle["clearCount"] = 0
                cycle["message"] = "Roof captured. Waiting for reset"
            elif not cycle["armed"] and waiting and calibrated:
                if not cycle["waitingClear"]:
                    cycle["waitingClear"] = True
                    cycle["message"] = "Auto: next cycle starts when the station is clear"
                # Only a cycle that has not taken a roof may arm from a clear station.
                cycle["clearCount"] = cycle["clearCount"] + 1 if _station_clear(value, settings) else 0
                if cycle["clearCount"] >= settings["stableSamples"]:
                    self._arm_locked(_sample_values(), calibrated)
                    cycle = self._cycle
            cycle_id = cycle["id"]
            values = dict(cycle["values"] or {})
            # The sample that completed the stable count, not a later reading after the grab.
            if due:
                values["distance"] = round(float(value), 2)
        for name in due:
            thread = threading.Thread(
                target=self._fire,
                args=(cycle_id, name, values, settings),
                name=f"plc-fire-{name}",
                daemon=True,
            )
            self._fire_threads.append(thread)
            thread.start()

    def wait_fires(self, timeout: float = 5.0) -> None:
        """Tests: wait for background captures started by `_sample`."""
        threads = list(self._fire_threads)
        self._fire_threads.clear()
        for thread in threads:
            thread.join(timeout=timeout)

    def _fire(self, cycle_id: str | None, name: str, values: dict[str, Any], settings: dict[str, Any]) -> None:
        record = None
        if camera_status().get("status") != "online":
            error = "Camera is not online"
        else:
            try:
                record = submit_trigger({**values, "position": name}, "plc")
                error = record.get("captureError")
            except TriggerError as exc:
                error = str(exc)

        with self._lock:
            state = self._cycle["points"].get(name)
            if self._cycle["id"] != cycle_id or state is None:
                return
            state["capturing"] = False
            state["count"] = 0
            if not self._cycle["armed"] and state["captured"] is None:
                # Cycle was reset while we were saving; do not revive an old capture.
                return
            if error or record is None:
                if state["error"] != error:
                    print(f"PLC {name} trigger: {error}", flush=True)
                state["error"] = error
                if self._cycle["armed"]:
                    self._cycle["message"] = f"{name.capitalize()} capture failed: {error}. Retrying"
                return
            state["error"] = None
            state["needExit"] = False
            state["captured"] = {"id": record["id"], "at": _now()}
            if name == "roof":
                self._roof_locked_until_reset = True
            if not self._cycle["armed"]:
                return
            remaining = [
                point
                for point in _calibrated(settings)
                if not self._cycle["points"][point]["captured"]
                and not self._cycle["points"][point].get("capturing")
            ]
            if remaining:
                self._cycle["message"] = f"{name.capitalize()} captured. Waiting for {' and '.join(remaining)}"
            else:
                self._cycle["armed"] = False
                self._cycle["waitingClear"] = True
                self._cycle["clearCount"] = 0
                self._cycle["message"] = "Roof captured. Waiting for reset"
        print(f"PLC {name} trigger fired: inspection {record['id']}", flush=True)


_service = PlcService()


def start_plc() -> None:
    _service.start()


def stop_plc() -> None:
    _service.stop()


def plc_status() -> dict[str, Any]:
    return _service.status()


def current_distance() -> float | None:
    """Latest PLC distance reading, or None when the tag has not been read yet."""
    return _service.current_distance()


def reset_plc_triggers() -> dict[str, Any]:
    return _service.reset_triggers()


def cycle_flags() -> dict[str, bool]:
    return _service.cycle_flags()


def note_vehicle_reset() -> bool:
    return _service.note_vehicle_reset()

