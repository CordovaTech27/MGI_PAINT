"""Hood reject gallery helpers, and one hood capture per vehicle until reset."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services import hood_reject  # noqa: E402


REF = hood_reject.bundled_dir() / "back_side.png"
REF_OPEN = hood_reject.bundled_dir() / "back_side_open.png"


class HoodRejectTests(unittest.TestCase):
    def setUp(self) -> None:
        hood_reject.clear_cache()

    def tearDown(self) -> None:
        hood_reject.clear_cache()

    def test_bundled_back_side_reference_exists(self):
        self.assertTrue(REF.is_file(), f"missing reject reference: {REF}")
        self.assertTrue(REF_OPEN.is_file(), f"missing reject reference: {REF_OPEN}")

    def test_same_image_is_rejected(self):
        frame = cv2.imread(str(REF), cv2.IMREAD_COLOR)
        self.assertIsNotNone(frame)
        match = hood_reject.best_match(frame)
        self.assertIsNotNone(match)
        self.assertTrue(match["matched"])
        self.assertEqual(match["name"], "back_side.png")
        self.assertGreaterEqual(match["score"], hood_reject.MATCH_THRESHOLD)

    def test_resized_same_scene_is_rejected(self):
        frame = cv2.imread(str(REF), cv2.IMREAD_COLOR)
        big = cv2.resize(frame, (frame.shape[1] * 3, frame.shape[0] * 3), interpolation=cv2.INTER_LINEAR)
        match = hood_reject.best_match(big)
        self.assertIsNotNone(match)
        self.assertGreaterEqual(match["score"], hood_reject.MATCH_THRESHOLD)

    def test_flat_paint_like_frame_is_not_rejected(self):
        flat = np.full((900, 1200, 3), 170, dtype=np.uint8)
        self.assertIsNone(hood_reject.best_match(flat))

    def test_empty_frame_is_not_rejected(self):
        self.assertIsNone(hood_reject.best_match(None))
        self.assertIsNone(hood_reject.best_match(np.zeros((0, 0, 3), dtype=np.uint8)))

    def test_station_folder_can_add_extra_reference(self):
        flat = np.full((200, 300, 3), 40, dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            station = Path(tmp) / "hood_reject"
            station.mkdir()
            path = station / "dark_panel.png"
            cv2.imwrite(str(path), flat)
            with mock.patch.object(hood_reject, "station_dir", return_value=station):
                hood_reject.clear_cache()
                names = [name for name, _ in hood_reject.loaded_references()]
                self.assertIn("dark_panel.png", names)
                self.assertIn("back_side.png", names)
                match = hood_reject.best_match(flat)
                self.assertIsNotNone(match)
                self.assertEqual(match["name"], "dark_panel.png")


class HoodRejectTriggerTests(unittest.TestCase):
    def test_hood_trigger_accepts_back_side_frame_and_runs_colour(self):
        """Hood reject is disabled: back-side looking frames are still accepted."""
        from app.services import triggers

        frame = cv2.imread(str(REF), cv2.IMREAD_COLOR)
        taken = {"folder": "X", "filename": "VIN_hood.bmp", "path": "X/VIN_hood.bmp"}

        with mock.patch.object(triggers, "capture", side_effect=lambda *_a, on_frame=None, **_k: (on_frame(frame) or taken)), \
                mock.patch.object(triggers.inspections, "insert"), \
                mock.patch.object(triggers.inspections, "set_image_saved"), \
                mock.patch.object(triggers.colour_hook, "submit") as submit, \
                mock.patch.object(triggers.inspections, "serialize", side_effect=lambda doc: {**doc, "id": doc["_id"]}):
            svc = triggers.TriggerService()
            record = svc._fire({"vin": "VIN1", "colour": "Ruby", "finish": "Candy", "position": "hood"}, "plc")

        self.assertFalse(record.get("hoodRejected"))
        self.assertEqual(record["status"], "pending")
        submit.assert_called_once()

    def test_roof_trigger_still_runs_colour(self):
        from app.services import triggers

        frame = cv2.imread(str(REF), cv2.IMREAD_COLOR)
        taken = {"folder": "X", "filename": "VIN_roof.bmp", "path": "X/VIN_roof.bmp"}

        with mock.patch.object(triggers, "capture", side_effect=lambda *_a, on_frame=None, **_k: (on_frame(frame) or taken)), \
                mock.patch.object(triggers.inspections, "insert"), \
                mock.patch.object(triggers.inspections, "set_image_saved"), \
                mock.patch.object(triggers.colour_hook, "submit") as submit, \
                mock.patch.object(triggers.inspections, "serialize", side_effect=lambda doc: {**doc, "id": doc["_id"]}):
            svc = triggers.TriggerService()
            record = svc._fire({"vin": "VIN1", "colour": "Ruby", "finish": "Candy", "position": "roof"}, "plc")

        self.assertFalse(record.get("hoodRejected"))
        self.assertEqual(record["status"], "pending")
        submit.assert_called_once()


class PlcOneHoodUntilResetTests(unittest.TestCase):
    def test_a_second_hood_does_not_capture_until_reset(self):
        """Hood is once for this vehicle. Another hood reading stays ignored."""
        from app.services import plc
        from app.services.plc_settings import serialize_plc_settings

        settings = serialize_plc_settings(
            {
                "ip": "10.0.0.5",
                "stableSamples": 3,
                "points": {
                    "hood": {"setpoint": 500, "tolMinus": 50, "tolPlus": 50},
                    "roof": {"setpoint": 1500, "tolMinus": 50, "tolPlus": 50},
                },
            }
        )
        svc = plc.PlcService()
        svc._settings = settings
        ready = mock.patch.object(plc, "trace_ready", return_value=True)
        values = mock.patch.object(
            plc,
            "_sample_values",
            return_value={"vin": "VIN1", "traceId": "VIN1", "mesApplied": True, "dualTone": True},
        )
        ready.start()
        values.start()
        self.addCleanup(ready.stop)
        self.addCleanup(values.stop)
        for _ in range(3):
            svc._sample(100.0, settings)
            svc.wait_fires()
        self.assertTrue(svc._cycle["armed"])
        first_vin = svc._cycle["values"]["vin"]

        fired: list[str] = []
        vins: list[str] = []

        def fake_fire(cycle_id, name, values, s):
            fired.append(name)
            vins.append(values.get("vin"))
            with svc._lock:
                state = svc._cycle["points"][name]
                state["capturing"] = False
                state["count"] = 0
                state["captured"] = {"id": f"{name}-{len(fired)}", "at": "now"}
                state["needExit"] = name == "hood"
                if name == "hood":
                    svc._cycle["message"] = "Hood captured. Waiting for roof"

        with mock.patch.object(svc, "_fire", side_effect=fake_fire):
            for _ in range(3):
                svc._sample(500.0, settings)
                svc.wait_fires()
            self.assertEqual(fired, ["hood"])
            self.assertIsNotNone(svc._cycle["points"]["hood"]["captured"])
            self.assertIn("roof", svc._cycle["message"].lower())
            # Still in the hood band, or leaving and coming back: this vehicle already has its hood.
            for _ in range(10):
                svc._sample(500.0, settings)
                svc.wait_fires()
            for _ in range(2):
                svc._sample(100.0, settings)
                svc.wait_fires()
            for _ in range(5):
                svc._sample(500.0, settings)
                svc.wait_fires()
            self.assertEqual(fired, ["hood"])
            self.assertEqual(svc._cycle["values"]["vin"], first_vin)
            self.assertIsNone(svc._cycle["points"]["roof"]["captured"])


if __name__ == "__main__":
    unittest.main()
