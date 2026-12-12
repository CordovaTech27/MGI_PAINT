"""Empty-floor spots reset the cycle only when enough of them match, and only once."""

import sys
import unittest
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services import vehicle_reset  # noqa: E402


def _floor() -> np.ndarray:
    image = np.full((240, 400, 3), 150, np.uint8)
    image[80:110, 30:160] = (40, 40, 180)  # red bar on the left
    image[160:190, 240:370] = (40, 140, 40)  # green bar on the right
    return image


def _rois() -> list[dict[str, float]]:
    return [
        {"cx": 95 / 399, "cy": 95 / 239, "size": 0.12},
        {"cx": 305 / 399, "cy": 175 / 239, "size": 0.12},
    ]


class SpotMatchTests(unittest.TestCase):
    def test_the_same_floor_matches_and_a_plain_panel_does_not(self):
        floor = _floor()
        same = vehicle_reset.measure(floor, floor, _rois(), 2)
        plain = vehicle_reset.measure(floor, np.full_like(floor, 150), _rois(), 2)
        self.assertTrue(same["reset"])
        self.assertEqual(same["valid"], 2)
        self.assertFalse(plain["reset"])
        self.assertEqual(plain["valid"], 0)

    def test_a_few_pixels_of_shift_still_match(self):
        floor = _floor()
        shifted = np.roll(floor, 3, axis=1)
        result = vehicle_reset.measure(floor, shifted, _rois(), 2)
        self.assertTrue(result["reset"])

    def test_one_spot_is_not_enough_when_two_are_required(self):
        floor = _floor()
        covered = floor.copy()
        covered[:, 200:] = 150
        result = vehicle_reset.measure(floor, covered, _rois(), 2)
        self.assertEqual(result["valid"], 1)
        self.assertFalse(result["reset"])
        self.assertTrue(vehicle_reset.measure(floor, covered, _rois(), 1)["reset"])

    def test_each_score_becomes_its_own_signal(self):
        spots = vehicle_reset.spots_from_scores([80, 20, 55, 10], 4)
        self.assertEqual(spots["total"], 4)
        self.assertEqual(spots["identified"], 2)
        self.assertEqual(
            [(point["n"], point["identified"]) for point in spots["points"]],
            [(1, True), (2, False), (3, True), (4, False)],
        )

    def test_a_spot_outside_the_picture_is_dropped(self):
        self.assertEqual(
            vehicle_reset.normalise_rois(
                [
                    {"cx": -0.1, "cy": 0.2, "size": 0.08},
                    {"cx": 0.4, "cy": 0.5, "size": 0.5},
                ]
            ),
            [{"cx": 0.4, "cy": 0.5, "size": 0.25}],
        )


class LatchTests(unittest.TestCase):
    def test_the_toast_fires_once_until_a_capture_and_the_floor_leaves(self):
        state = vehicle_reset.fresh_latch()
        fired = False
        for _ in range(3):
            state, fire = vehicle_reset.step_latch(state, True, False, False)
            fired = fired or fire
        self.assertTrue(fired)
        state, fire = vehicle_reset.step_latch(state, True, False, False)
        self.assertFalse(fire)
        # Floor flickers off before any hood or roof: stay quiet.
        state, _ = vehicle_reset.step_latch(state, False, False, False)
        state, fire = vehicle_reset.step_latch(state, False, False, False)
        self.assertFalse(state["announced"] is False and fire)
        self.assertTrue(state["announced"])
        for _ in range(3):
            state, fire = vehicle_reset.step_latch(state, True, False, False)
        self.assertFalse(fire)
        # A capture, then the floor leaves, then it comes back: reset again.
        state, _ = vehicle_reset.step_latch(state, False, True, False)
        state, _ = vehicle_reset.step_latch(state, False, False, False)
        self.assertFalse(state["announced"])
        fired = False
        for _ in range(3):
            state, fire = vehicle_reset.step_latch(state, True, False, False)
            fired = fired or fire
        self.assertTrue(fired)

    def test_a_stored_hood_resets_even_when_the_floor_stayed_green(self):
        state = vehicle_reset.fresh_latch()
        for _ in range(3):
            state, _ = vehicle_reset.step_latch(state, True, False, False)
        state, fire = vehicle_reset.step_latch(state, True, True, False)
        self.assertTrue(fire)
        state, fire = vehicle_reset.step_latch(state, True, False, False)
        self.assertFalse(fire)

    def test_a_busy_capture_does_not_reset(self):
        state = vehicle_reset.fresh_latch()
        for _ in range(3):
            state, fire = vehicle_reset.step_latch(state, True, False, True)
            self.assertFalse(fire)
        self.assertFalse(state["announced"])


if __name__ == "__main__":
    unittest.main()
