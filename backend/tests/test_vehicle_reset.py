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

    def test_reset_cannot_require_more_spots_than_were_placed(self):
        self.assertEqual(vehicle_reset.spots_needed(4, 2), 2)
        self.assertEqual(vehicle_reset.spots_needed(4, 4), 4)
        self.assertEqual(vehicle_reset.spots_needed(1, 3), 1)
        floor = _floor()
        result = vehicle_reset.measure(floor, floor, _rois(), vehicle_reset.spots_needed(4, 2))
        self.assertTrue(result["reset"])
        self.assertEqual(result["valid"], 2)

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


def _step(state, matched, captured=False, busy=False, now=0.0, hold=2.0, trace_waiting=False):
    return vehicle_reset.step_latch(state, matched, captured, busy, now, hold, trace_waiting)


class LatchTests(unittest.TestCase):
    def test_all_green_must_last_the_hold_time(self):
        state = vehicle_reset.fresh_latch()
        state, fire = _step(state, True, now=0)
        self.assertFalse(fire)
        state, fire = _step(state, True, now=1.9)
        self.assertFalse(fire)
        state, fire = _step(state, True, now=2)
        self.assertTrue(fire)
        state, fire = _step(state, True, now=5)
        self.assertFalse(fire)

    def test_a_break_in_green_starts_the_hold_again(self):
        state = vehicle_reset.fresh_latch()
        state, _ = _step(state, True, now=0)
        state, _ = _step(state, False, now=1.5)
        state, fire = _step(state, True, now=1.6)
        self.assertFalse(fire)
        state, fire = _step(state, True, now=3.6)
        self.assertTrue(fire)

    def test_the_toast_fires_once_until_a_capture_and_the_floor_leaves(self):
        state, _ = _step(vehicle_reset.fresh_latch(), True, now=0)
        state, fire = _step(state, True, now=2)
        self.assertTrue(fire)
        # Floor flickers off before any hood or roof: stay quiet.
        state, _ = _step(state, False, now=3)
        state, fire = _step(state, False, now=4)
        self.assertTrue(state["announced"])
        self.assertFalse(fire)
        state, fire = _step(state, True, now=4.1)
        state, fire = _step(state, True, now=7)
        self.assertFalse(fire)
        # A capture, then the floor leaves, then it comes back: reset again.
        state, _ = _step(state, False, captured=True, now=8)
        state, _ = _step(state, False, now=9)
        self.assertFalse(state["announced"])
        state, fire = _step(state, True, now=9.1)
        self.assertFalse(fire)
        state, fire = _step(state, True, now=11.1)
        self.assertTrue(fire)

    def test_a_seen_hood_resets_even_when_the_photo_was_not_taken(self):
        state, _ = _step(vehicle_reset.fresh_latch(), True, now=0)
        state, _ = _step(state, True, now=2)
        state, fire = _step(state, True, captured=True, now=2.2)
        self.assertTrue(fire)

    def test_a_stored_hood_resets_even_when_the_floor_stayed_green(self):
        state, _ = _step(vehicle_reset.fresh_latch(), True, now=0)
        state, _ = _step(state, True, now=2)
        state, fire = _step(state, True, captured=True, now=2.2)
        self.assertTrue(fire)
        state, fire = _step(state, True, now=2.4)
        self.assertFalse(fire)

    def test_a_waiting_traceid_resets_after_the_floor_leaves_even_without_a_capture(self):
        state, _ = _step(vehicle_reset.fresh_latch(), True, now=0)
        state, fire = _step(state, True, now=2)
        self.assertTrue(fire)
        state, _ = _step(state, False, now=3, trace_waiting=True)
        state, _ = _step(state, False, now=4, trace_waiting=True)
        self.assertFalse(state["announced"])
        state, fire = _step(state, True, now=4.1, trace_waiting=True)
        self.assertFalse(fire)
        state, fire = _step(state, True, now=6.1, trace_waiting=True)
        self.assertTrue(fire)

    def test_a_busy_capture_does_not_reset(self):
        state, _ = _step(vehicle_reset.fresh_latch(), True, busy=True, now=0)
        state, fire = _step(state, True, busy=True, now=2)
        self.assertFalse(fire)
        self.assertFalse(state["announced"])


if __name__ == "__main__":
    unittest.main()
