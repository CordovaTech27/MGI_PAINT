"""PLC automatic triggering: no button press is needed once the PLC is connected and calibrated. Run from `backend`:

    py -3.10 -m unittest discover -s tests -v

No PLC, camera or MongoDB is needed: samples are fed to the service directly.
"""

import sys
import time
import unittest
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.routes import plc as plc_routes  # noqa: E402
from app.services import plc  # noqa: E402
from app.services.plc_settings import serialize_plc_settings  # noqa: E402
from app.services.traceid_settings import default_traceid_settings  # noqa: E402

# hood at 500 +-50, roof at 1500 +-50: the empty station is on the side below 450
CALIBRATED = {
    "ip": "10.0.0.5",
    "stableSamples": 3,
    "points": {
        "hood": {"setpoint": 500, "tolMinus": 50, "tolPlus": 50},
        "roof": {"setpoint": 1500, "tolMinus": 50, "tolPlus": 50},
    },
}
CLEAR, HOOD, ROOF, BETWEEN = 100.0, 500.0, 1500.0, 1000.0


def service(**overrides) -> tuple[plc.PlcService, dict]:
    settings = serialize_plc_settings({**CALIBRATED, **overrides})
    svc = plc.PlcService()
    svc._settings = settings
    return svc, settings


def feed(svc: plc.PlcService, settings: dict, value: float, times: int) -> None:
    for _ in range(times):
        svc._sample(value, settings)
        svc.wait_fires()


class SimulatorTraceMixin:
    def setUp(self):
        self._vin = 0

        def sample():
            self._vin += 1
            vin = f"VIN{self._vin}"
            return {"vin": vin, "traceId": vin, "mesApplied": True, "dualTone": True}

        patcher = mock.patch(
            "app.services.traceid.read_traceid_settings",
            return_value={**default_traceid_settings(), "source": "simulator"},
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        ready = mock.patch.object(plc, "trace_ready", return_value=True)
        ready.start()
        self.addCleanup(ready.stop)
        values = mock.patch.object(plc, "_sample_values", side_effect=sample)
        values.start()
        self.addCleanup(values.stop)


class NoStopTests(SimulatorTraceMixin, unittest.TestCase):
    def test_there_is_no_auto_setting_to_turn_off(self):
        self.assertNotIn("auto", serialize_plc_settings(None))
        self.assertNotIn("auto", serialize_plc_settings({**CALIBRATED, "auto": False}))  # stale value from an old version

    def test_no_way_to_stop_or_arm_from_the_service_or_the_api(self):
        for name in ("arm", "disarm"):
            self.assertFalse(hasattr(plc.PlcService, name), name)
        for name in ("arm_plc_cycle", "disarm_plc_cycle"):
            self.assertFalse(hasattr(plc, name), name)
        self.assertNotIn("auto", service()[0].status())
        routes = {(route.path, tuple(sorted(route.methods))) for route in plc_routes.router.routes}
        self.assertEqual(
            routes,
            {("/api/plc/status", ("GET",)), ("/api/plc/reset", ("POST",))},
        )

    def test_manual_reset_clears_hood_and_roof_and_waits_for_hood(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        svc._cycle["points"]["hood"]["captured"] = {"id": "hood-1", "at": "now"}
        svc._cycle["points"]["roof"]["captured"] = {"id": "roof-1", "at": "now"}
        svc._roof_locked_until_reset = True
        svc._cycle["armed"] = False
        status = svc.reset_triggers()
        self.assertTrue(svc._cycle["armed"])
        self.assertFalse(svc._roof_locked_until_reset)
        self.assertIsNone(svc._cycle["points"]["hood"]["captured"])
        self.assertIsNone(svc._cycle["points"]["roof"]["captured"])
        self.assertIn("hood", svc._cycle["message"].lower())
        self.assertTrue(status["cycle"]["armed"])

    def test_a_stale_stored_stop_does_not_pause_triggering(self):
        svc, settings = service(auto=False)
        feed(svc, settings, CLEAR, 3)
        self.assertTrue(svc._cycle["armed"])


class AutoTriggerTests(SimulatorTraceMixin, unittest.TestCase):
    def test_arms_itself_when_the_station_is_clear_without_any_button(self):
        svc, settings = service()
        self.assertFalse(svc._cycle["armed"])
        feed(svc, settings, CLEAR, 2)
        self.assertFalse(svc._cycle["armed"])  # not yet: needs stableSamples clear readings in a row
        feed(svc, settings, CLEAR, 1)
        self.assertTrue(svc._cycle["armed"])
        self.assertTrue(svc._cycle["values"]["vin"])
        self.assertTrue(svc._cycle["values"].get("mesApplied"))

    def test_stores_the_distance_that_fired_the_point(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        seen = []

        def fake_fire(cycle_id, name, values, s):
            seen.append((name, values.get("distance")))
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["count"] = 0

        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
        self.assertEqual(seen, [("hood", HOOD)])

    def test_fires_hood_and_roof_then_waits_for_the_vehicle_to_leave_and_rearms(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        fired = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["count"] = 0
                if name == "roof":
                    svc._roof_locked_until_reset = True
                    svc._cycle["armed"] = False
                    svc._cycle["waitingClear"] = True
                    svc._cycle["clearCount"] = 0

        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
        self.assertEqual(fired, ["hood", "roof"])
        first_vin = svc._cycle["values"]["vin"]
        # both images taken: stay there. Distance must not start the next hood.
        self.assertFalse(svc._cycle["armed"])
        feed(svc, settings, BETWEEN, 10)
        feed(svc, settings, plc.STATION_RESET_VALUE, 5)
        self.assertFalse(svc._cycle["armed"])
        self.assertEqual(svc._cycle["values"]["vin"], first_vin)
        self.assertIn("reset", svc._cycle["message"].lower())
        svc.note_vehicle_reset()
        self.assertTrue(svc._cycle["armed"])
        self.assertNotEqual(svc._cycle["values"]["vin"], first_vin)
        self.assertIn("awaiting new vehicle", svc._cycle["message"].lower())

    def test_a_vehicle_already_standing_there_at_startup_is_not_captured(self):
        svc, settings = service()
        feed(svc, settings, HOOD, 20)
        self.assertFalse(svc._cycle["armed"])
        self.assertIn("clear", svc._cycle["message"])

    def test_without_calibration_it_waits_and_tells_the_operator(self):
        svc, settings = service(points={})
        feed(svc, settings, CLEAR, 10)
        self.assertFalse(svc._cycle["armed"])
        self.assertIn("Calibrate", svc._cycle["message"])

    def test_far_reading_after_hood_keeps_hood_and_waits_for_roof(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        self.assertTrue(svc._cycle["armed"])
        with mock.patch.object(svc, "_fire", lambda *args, **kwargs: None):
            feed(svc, settings, HOOD, 3)
        # Simulate hood already captured (as after a successful fire), roof still waiting
        svc._cycle["points"]["hood"]["captured"] = {"id": "hood-1", "at": "now"}
        svc._cycle["points"]["hood"]["capturing"] = False
        svc._cycle["points"]["hood"]["count"] = 0
        svc._cycle["message"] = "Hood captured. Waiting for roof"
        feed(svc, settings, plc.STATION_RESET_VALUE, 5)
        self.assertTrue(svc._cycle["armed"])
        self.assertIsNotNone(svc._cycle["points"]["hood"]["captured"])
        self.assertIsNone(svc._cycle["points"]["roof"]["captured"])
        self.assertIn("roof", svc._cycle["message"].lower())
        self.assertNotIn("waiting for hood", svc._cycle["message"].lower())

    def test_reset_value_counts_as_station_clear_to_rearm(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        first_vin = svc._cycle["values"]["vin"]
        svc._cycle["armed"], svc._cycle["waitingClear"], svc._cycle["clearCount"] = False, True, 0
        time.sleep(0.05)  # Windows clock is coarse; keep cycle ids / VINs distinct
        feed(svc, settings, plc.STATION_RESET_VALUE, 3)
        self.assertTrue(svc._cycle["armed"])
        self.assertNotEqual(svc._cycle["values"]["vin"], first_vin)

    def test_after_roof_capture_further_roof_hits_are_ignored_until_reset(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        fired: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["count"] = 0
                if name == "roof":
                    svc._roof_locked_until_reset = True
                remaining = [p for p in ("hood", "roof") if not svc._cycle["points"][p]["captured"]]
                if remaining:
                    svc._cycle["message"] = f"Waiting for {' and '.join(remaining)}"
                else:
                    svc._cycle["armed"] = False
                    svc._cycle["waitingClear"] = True
                    svc._cycle["clearCount"] = 0

        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
            self.assertEqual(fired, ["hood", "roof"])
            self.assertTrue(svc._roof_locked_until_reset)
            # Sunroof / second roof peak while still mid-station: must not fire roof again
            feed(svc, settings, ROOF, 10)
            self.assertEqual(fired, ["hood", "roof"])
            # Distance, including the far reading, must not start the next hood.
            feed(svc, settings, CLEAR, 10)
            feed(svc, settings, plc.STATION_RESET_VALUE, 5)
            self.assertFalse(svc._cycle["armed"])
            self.assertTrue(svc._roof_locked_until_reset)
            self.assertIn("reset", svc._cycle["message"].lower())
            time.sleep(0.05)
            svc.note_vehicle_reset()
            self.assertFalse(svc._roof_locked_until_reset)
            self.assertTrue(svc._cycle["armed"])
            self.assertIn("awaiting new vehicle", svc._cycle["message"].lower())
            feed(svc, settings, ROOF, 10)
            self.assertEqual(fired, ["hood", "roof"])  # roof alone must not fire
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
            self.assertEqual(fired, ["hood", "roof", "hood", "roof"])

    def test_a_second_hood_does_not_capture_until_reset(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        fired: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-{len(fired)}", "at": "now"}
                point["count"] = 0
                if name == "roof":
                    svc._roof_locked_until_reset = True
                    svc._cycle["armed"] = False
                    svc._cycle["waitingClear"] = True
                    svc._cycle["message"] = "Roof captured. Waiting for reset"
                else:
                    svc._cycle["message"] = "Hood captured. Waiting for roof"

        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, HOOD, 8)
            feed(svc, settings, BETWEEN, 3)
            feed(svc, settings, HOOD, 8)
            self.assertEqual(fired, ["hood"])
            self.assertIsNotNone(svc._cycle["points"]["hood"]["captured"])
            feed(svc, settings, ROOF, 3)
            self.assertEqual(fired, ["hood", "roof"])
            feed(svc, settings, HOOD, 8)
            feed(svc, settings, ROOF, 8)
            self.assertEqual(fired, ["hood", "roof"])
            self.assertIn("reset", svc._cycle["message"].lower())
            svc.note_vehicle_reset()
            self.assertIsNone(svc._cycle["points"]["hood"]["captured"])
            self.assertIsNone(svc._cycle["points"]["roof"]["captured"])
            self.assertIn("awaiting new vehicle", svc._cycle["message"].lower())
            feed(svc, settings, HOOD, 3)
            self.assertEqual(fired, ["hood", "roof", "hood"])

    def test_roof_does_not_fire_before_hood(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        fired: list[str] = []
        with mock.patch.object(svc, "_fire", lambda cycle_id, name, values, s: fired.append(name)):
            feed(svc, settings, ROOF, 10)
        self.assertEqual(fired, [])
        self.assertIsNone(svc._cycle["points"]["roof"]["captured"])


class ResetWaitTests(unittest.TestCase):
    def setUp(self):
        self.state = {"current": "CAR1", "buffer": ""}
        ready = mock.patch.object(plc, "trace_ready", side_effect=lambda: bool(self.state["current"]))
        ready.start()
        self.addCleanup(ready.stop)

        def advance():
            self.state["current"] = self.state["buffer"]
            self.state["buffer"] = ""
            return {"traceId": self.state["current"]}

        promote = mock.patch.object(plc, "advance_after_vehicle", side_effect=advance)
        promote.start()
        self.addCleanup(promote.stop)
        sample = mock.patch.object(
            plc,
            "_sample_values",
            side_effect=lambda: {
                "vin": self.state["current"] or "TraceID unavailable",
                "traceId": self.state["current"],
                "mesApplied": True,
                "dualTone": bool(self.state["current"]),
                "unscanned": not bool(self.state["current"]),
            },
        )
        sample.start()
        self.addCleanup(sample.stop)

    def _finish_cycle(self, svc, settings, fired):
        def fake_fire(cycle_id, name, values, s):
            fired.append((name, values.get("vin")))
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-{len(fired)}", "at": "now"}
                point["count"] = 0
                if name == "roof":
                    svc._roof_locked_until_reset = True
                    svc._cycle["armed"] = False
                    svc._cycle["waitingClear"] = True
                    svc._cycle["message"] = "Roof captured. Waiting for reset"

        feed(svc, settings, CLEAR, 3)
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
        return fake_fire

    def test_next_hood_after_roof_capture_waits_for_the_reset_point(self):
        svc, settings = service()
        fired: list[tuple[str, str]] = []
        fake_fire = self._finish_cycle(svc, settings, fired)
        self.assertEqual(fired, [("hood", "CAR1"), ("roof", "CAR1")])
        self.state["buffer"] = "CAR2"
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 8)
            feed(svc, settings, BETWEEN, 3)
            feed(svc, settings, HOOD, 8)
        self.assertEqual(fired, [("hood", "CAR1"), ("roof", "CAR1")])
        self.assertEqual(self.state["current"], "CAR1")
        self.assertEqual(self.state["buffer"], "CAR2")
        self.assertTrue(svc._roof_locked_until_reset)
        self.assertFalse(svc._cycle["armed"])
        self.assertIn("reset", svc._cycle["message"].lower())
        svc.note_vehicle_reset()
        self.assertEqual(self.state["current"], "CAR2")
        self.assertEqual(self.state["buffer"], "")
        self.assertFalse(svc._roof_locked_until_reset)
        self.assertTrue(svc._cycle["armed"])
        self.assertEqual(svc._cycle["values"]["vin"], "CAR2")
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
        self.assertEqual(fired[-1], ("hood", "CAR2"))

    def test_next_hood_after_roof_crossed_does_not_capture_until_reset(self):
        svc, settings = service()
        fired: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["count"] = 0

        self.state["current"] = "CAR1"
        feed(svc, settings, CLEAR, 3)
        svc._cycle["values"] = {**svc._cycle["values"], "dualTone": False, "unscanned": False}
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
            self.assertEqual(fired, ["hood"])
            self.assertTrue(svc._cycle["points"]["roof"]["skippedCapture"])
            feed(svc, settings, HOOD, 8)
            feed(svc, settings, BETWEEN, 3)
            feed(svc, settings, HOOD, 8)
        self.assertEqual(fired, ["hood"])
        self.assertTrue(svc._roof_locked_until_reset)
        self.assertFalse(svc._cycle["armed"])
        self.assertIn("reset", svc._cycle["message"].lower())
        svc.note_vehicle_reset()
        self.assertFalse(svc._roof_locked_until_reset)
        self.assertTrue(svc._cycle["armed"])
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
        self.assertEqual(fired, ["hood", "hood"])

    def test_vehicle_reset_after_a_capture_clears_an_empty_buffer_traceid(self):
        svc, settings = service()
        fired: list[tuple[str, str]] = []
        self._finish_cycle(svc, settings, fired)
        self.assertEqual(self.state["current"], "CAR1")
        svc.note_vehicle_reset()
        self.assertEqual(self.state["current"], "")
        self.assertIsNone(svc._cycle["points"]["hood"]["captured"])
        self.assertIsNone(svc._cycle["points"]["roof"]["captured"])
        self.assertTrue(svc._cycle["armed"])
        self.assertIn("awaiting new vehicle", svc._cycle["message"].lower())

    def test_vehicle_reset_after_a_capture_promotes_the_buffer(self):
        svc, settings = service()
        fired: list[tuple[str, str]] = []
        self._finish_cycle(svc, settings, fired)
        self.state["buffer"] = "CAR2"
        svc.note_vehicle_reset()
        self.assertEqual(self.state["current"], "CAR2")
        self.assertEqual(self.state["buffer"], "")
        self.assertEqual(svc._cycle["values"]["vin"], "CAR2")
        self.assertIsNone(svc._cycle["points"]["hood"]["captured"])

    def test_vehicle_reset_after_only_the_hood_still_advances_the_traceid(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        svc._cycle["points"]["hood"]["captured"] = {"id": "hood-1", "at": "now"}
        svc._cycle["points"]["hood"]["capturing"] = False
        svc.note_vehicle_reset()
        self.assertEqual(self.state["current"], "")
        self.assertIsNone(svc._cycle["points"]["hood"]["captured"])
        self.assertTrue(svc._cycle["armed"])

    def test_hood_without_a_scan_is_captured_and_a_later_scan_continues_at_the_roof(self):
        svc, settings = service()
        fired: list[tuple[str, str]] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append((name, values.get("vin")))
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["passed"] = True
                point["unscanned"] = not values.get("traceId")
                point["count"] = 0
                if name == "roof":
                    svc._roof_locked_until_reset = True
                    svc._cycle["armed"] = False
                    svc._cycle["message"] = "Roof captured. Waiting for reset"

        self.state["current"] = ""
        feed(svc, settings, CLEAR, 3)
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            self.assertEqual(fired, [("hood", "TraceID unavailable")])
            self.assertTrue(svc._cycle["points"]["hood"]["passed"])
            self.assertTrue(svc._cycle["points"]["hood"]["unscanned"])
            self.assertIsNotNone(svc._cycle["points"]["hood"]["captured"])
            feed(svc, settings, BETWEEN, 2)
            self.state["current"] = "CAR1"
            svc.note_traceid_ready()
            self.assertIn("roof", svc._cycle["message"].lower())
            self.assertNotIn("waiting for hood", svc._cycle["message"].lower())
            feed(svc, settings, ROOF, 3)
        self.assertEqual(fired, [("hood", "TraceID unavailable"), ("roof", "CAR1")])
        self.assertIsNotNone(svc._cycle["points"]["hood"]["captured"])
        self.assertIsNotNone(svc._cycle["points"]["roof"]["captured"])

    def test_vehicle_reset_after_the_hood_passed_clears_an_empty_buffer_traceid(self):
        svc, settings = service()
        fired: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["passed"] = True
                point["unscanned"] = True
                point["count"] = 0

        self.state["current"] = ""
        feed(svc, settings, CLEAR, 3)
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, BETWEEN, 2)
        self.assertEqual(fired, ["hood"])
        self.assertTrue(svc._cycle["points"]["hood"]["passed"])
        self.assertIsNotNone(svc._cycle["points"]["hood"]["captured"])
        self.state["current"] = "CAR1"
        svc.note_traceid_ready()
        svc.note_vehicle_reset()
        self.assertEqual(self.state["current"], "")
        self.assertFalse(svc._cycle["points"]["hood"]["passed"])
        self.assertTrue(svc._cycle["armed"])

    def test_vehicle_reset_before_any_capture_clears_the_scanned_traceid(self):
        svc, settings = service()
        feed(svc, settings, CLEAR, 3)
        svc.note_vehicle_reset()
        self.assertEqual(self.state["current"], "")
        self.assertEqual(svc._cycle["values"]["vin"], "TraceID unavailable")
        self.assertTrue(svc._cycle["armed"])

    def test_a_second_hood_before_roof_does_not_promote_the_buffer(self):
        svc, settings = service()
        fired: list[tuple[str, str]] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append((name, values.get("vin")))
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["count"] = 0

        self.state["buffer"] = "CAR2"
        feed(svc, settings, CLEAR, 3)
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, HOOD, 8)
        self.assertEqual(fired, [("hood", "CAR1")])
        self.assertEqual(self.state["current"], "CAR1")
        self.assertEqual(self.state["buffer"], "CAR2")
        self.assertFalse(svc._roof_locked_until_reset)

    def test_single_tone_roof_trigger_is_seen_without_a_capture(self):
        svc, settings = service()
        fired: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["count"] = 0

        self.state["current"] = "CAR1"
        feed(svc, settings, CLEAR, 3)
        svc._cycle["values"] = {**svc._cycle["values"], "dualTone": False, "unscanned": False}
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
        self.assertEqual(fired, ["hood"])
        self.assertTrue(svc._cycle["points"]["roof"]["passed"])
        self.assertTrue(svc._cycle["points"]["roof"]["skippedCapture"])
        self.assertIsNone(svc._cycle["points"]["roof"]["captured"])
        self.assertTrue(svc._roof_locked_until_reset)
        self.assertIn("single tone", svc._cycle["message"].lower())

    def test_stale_single_tone_cycle_still_captures_roof_when_reference_is_dual(self):
        svc, settings = service()
        fired: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["count"] = 0

        self.state["current"] = "CAR1"
        feed(svc, settings, CLEAR, 3)
        svc._cycle["values"] = {
            **svc._cycle["values"],
            "vin": "AACF2612A07230TP000B",
            "traceId": "AACF2612A07230TP000B",
            "dualTone": False,
            "unscanned": False,
        }
        with mock.patch.object(plc, "dual_tone_for", return_value=True), mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
        self.assertEqual(fired, ["hood", "roof"])
        self.assertIsNotNone(svc._cycle["points"]["roof"]["captured"])

    def test_unscanned_roof_trigger_is_seen_without_a_capture(self):
        svc, settings = service()
        fired: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            with svc._lock:
                point = svc._cycle["points"][name]
                point["capturing"] = False
                point["captured"] = {"id": f"{name}-1", "at": "now"}
                point["unscanned"] = True
                point["count"] = 0

        self.state["current"] = ""
        feed(svc, settings, CLEAR, 3)
        with mock.patch.object(svc, "_fire", fake_fire):
            feed(svc, settings, HOOD, 3)
            feed(svc, settings, ROOF, 3)
        self.assertEqual(fired, ["hood"])
        self.assertTrue(svc._cycle["points"]["roof"]["passed"])
        self.assertTrue(svc._cycle["points"]["roof"]["skippedCapture"])
        self.assertTrue(svc._cycle["points"]["roof"]["unscanned"])
        self.assertIsNone(svc._cycle["points"]["roof"]["captured"])
        self.assertTrue(svc._roof_locked_until_reset)


if __name__ == "__main__":
    unittest.main()
