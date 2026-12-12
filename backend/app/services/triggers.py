"""Inspection triggers: VIN, colour, finish, and any other details.

Triggers come from the Trigger Manual button on Home, from MES through the API, or from
the PLC distance sensor (see plc.py, with `position` hood or roof). Every
trigger captures a frame and is stored in MongoDB (`inspections`) with the image paths.
Keys other than the required ones are kept under `details`, so new fields can be added at
any time. PLC triggers store `details.distance`, the sensor reading that fired the point.
"""

import threading
import time
from datetime import datetime, timezone
from typing import Any

from app.services import inspections
from app.services.captures import capture
from app.services.colour import hook as colour_hook
from app.services.colour.settings import POSITIONS

REQUIRED_KEYS = ("vin", "colour", "finish")


class TriggerError(ValueError):
    pass


def _new_id() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]


def _clean_values(values: dict[str, Any]) -> dict[str, Any]:
    cleaned = {str(key).strip(): value for key, value in values.items() if str(key).strip()}
    for key, value in cleaned.items():
        if isinstance(value, str):
            cleaned[key] = value.strip()
    return cleaned


def _missing(values: dict[str, Any]) -> list[str]:
    return [key for key in REQUIRED_KEYS if not str(values.get(key) or "").strip()]


def _with_distance(values: dict[str, Any]) -> dict[str, Any]:
    """Keep a distance already on the trigger. Otherwise attach the latest PLC reading."""
    if values.get("distance") is not None:
        return values
    try:
        from app.services.plc import current_distance

        distance = current_distance()
    except Exception:
        return values
    if distance is None:
        return values
    return {**values, "distance": round(float(distance), 2)}


def checked_values(values: dict[str, Any]) -> dict[str, Any]:
    """Cleaned trigger values; raises TriggerError when a required one is empty."""
    cleaned = _clean_values(values)
    missing = _missing(cleaned)
    if missing:
        raise TriggerError(f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} required")
    return cleaned


class TriggerService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest: dict[str, Any] | None = None

    def start(self) -> None:
        try:
            inspections.ensure_indexes()
            latest = inspections.serialize(inspections.latest())
        except Exception as exc:
            print(f"Could not load the latest inspection: {exc}", flush=True)
            latest = None
        with self._lock:
            self._latest = latest

    def submit(self, values: dict[str, Any], source: str = "api") -> dict[str, Any]:
        return self._fire(checked_values(values), source)

    def _fire(self, values: dict[str, Any], source: str) -> dict[str, Any]:
        values = _with_distance(values)
        trigger_id = _new_id()
        vin = str(values["vin"])
        stored = threading.Event()

        def on_saved(error: str | None) -> None:
            if stored.wait(timeout=10):
                inspections.set_image_saved(trigger_id, error)

        position = str(values.get("position") or "").strip()
        model = str(values.get("model") or "").strip() or None
        frames: list[Any] = []
        taken = capture(f"{vin}_{position}" if position else vin, on_saved, on_frame=frames.append, model=model)
        # Always accept hood (including back-side at hood height). PLC restarts the cycle
        # when a second hood arrives while waiting for roof (new vehicle).
        doc: dict[str, Any] = {
            "_id": trigger_id,
            "vin": vin,
            "colour": str(values["colour"]),
            "finish": str(values["finish"]),
            "details": {key: value for key, value in values.items() if key not in REQUIRED_KEYS},
            "source": source,
            "triggeredAt": datetime.now(timezone.utc),
            "status": "pending",
            "result": None,
            "image": {**taken, "saved": False, "saveError": None} if taken else None,
            "captureError": None if taken else "No live frame. Check that the camera is online.",
        }
        store_error = None
        try:
            inspections.insert(doc)
        except Exception as exc:
            store_error = f"Not stored in MongoDB: {exc}"
            print(f"Trigger {trigger_id}: {store_error}", flush=True)
        finally:
            stored.set()

        record = inspections.serialize(doc) or {}
        record["storeError"] = store_error
        with self._lock:
            self._latest = record
        if taken and frames and store_error is None:
            # colour and pearl check: queued, so the trigger does not wait for it
            colour_hook.submit(
                trigger_id,
                position if position in POSITIONS else POSITIONS[0],
                {"colour": values["colour"], "finish": values["finish"]},
                frames[0],
                taken,
                self.refresh_latest,
                {"vin": vin, "source": source},
            )
        print(f"Trigger {trigger_id} ({source}) VIN {vin}", flush=True)
        return record

    def refresh_latest(self, inspection_id: str) -> None:
        """Re-read an inspection (its colour result just arrived) and show it if it is still the latest."""
        record = inspections.serialize(inspections.get(inspection_id))
        if record is None:
            return
        with self._lock:
            if self._latest is not None and self._latest.get("id") == inspection_id:
                self._latest = {**record, "storeError": self._latest.get("storeError")}

    def state(self) -> dict[str, Any]:
        try:
            today = inspections.today_counts()
        except Exception:
            today = None
        with self._lock:
            latest = self._latest
        return {"latest": latest, "today": today, "serverTime": time.time()}


_service = TriggerService()


def start_triggers() -> None:
    _service.start()


def submit_trigger(values: dict[str, Any], source: str = "api") -> dict[str, Any]:
    return _service.submit(values, source)


def trigger_state() -> dict[str, Any]:
    return _service.state()
