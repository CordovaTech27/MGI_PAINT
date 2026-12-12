"""Per-model ROI settings (save-only for now)."""

import unittest
from unittest import mock

from app.services import model_roi


class ModelRoiTests(unittest.TestCase):
    def test_serialize_fills_all_models_following_default(self):
        settings = model_roi.serialize_model_roi(
            None,
            default_circles={
                "hood": {"cx": 0.4, "cy": 0.2, "r": 0.05},
                "roof": {"cx": 0.5, "cy": 0.3, "r": 0.04},
            },
        )
        self.assertEqual(settings["modelNames"], list(model_roi.VEHICLE_MODELS))
        for name in model_roi.VEHICLE_MODELS:
            self.assertTrue(settings["models"][name]["useDefault"])
            self.assertEqual(settings["models"][name]["circles"]["hood"]["cx"], 0.4)

    def test_merge_can_give_a_model_its_own_roi(self):
        base = model_roi.serialize_model_roi(
            None,
            default_circles={
                "hood": {"cx": 0.4, "cy": 0.2, "r": 0.05},
                "roof": {"cx": 0.5, "cy": 0.3, "r": 0.04},
            },
        )
        merged = model_roi.merge_model_roi(
            base,
            {
                "models": {
                    "Hector": {
                        "useDefault": False,
                        "circles": {"hood": {"cx": 0.33, "cy": 0.22, "r": 0.06}},
                    }
                }
            },
        )
        self.assertFalse(merged["models"]["Hector"]["useDefault"])
        self.assertAlmostEqual(merged["models"]["Hector"]["circles"]["hood"]["cx"], 0.33)
        self.assertTrue(merged["models"]["Comet"]["useDefault"])

    def test_circles_for_model_respects_use_default(self):
        stored = {
            "default": {"hood": {"cx": 0.4, "cy": 0.2, "r": 0.05}, "roof": {"cx": 0.5, "cy": 0.3, "r": 0.04}},
            "models": {
                "Hector": {
                    "useDefault": False,
                    "circles": {
                        "hood": {"cx": 0.1, "cy": 0.2, "r": 0.05},
                        "roof": {"cx": 0.2, "cy": 0.3, "r": 0.05},
                    },
                },
                "Comet": {"useDefault": True, "circles": {"hood": {"cx": 0.9, "cy": 0.9, "r": 0.05}, "roof": {"cx": 0.9, "cy": 0.9, "r": 0.05}}},
            },
        }
        with mock.patch.object(model_roi, "read_model_roi", return_value=model_roi.serialize_model_roi(stored)):
            hector = model_roi.circles_for_model("Hector")
            comet = model_roi.circles_for_model("Comet")
            unknown = model_roi.circles_for_model("Unknown")
        self.assertAlmostEqual(hector["hood"]["cx"], 0.1)
        self.assertAlmostEqual(comet["hood"]["cx"], 0.4)
        self.assertAlmostEqual(unknown["hood"]["cx"], 0.4)


if __name__ == "__main__":
    unittest.main()
