"""Colour + pearl engine, settings, masters rules, check and hook. Run from `backend`:

    py -3.10 -m unittest discover -s tests -v

No MongoDB or camera is needed.
"""

import csv
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.colour import analysis as analysis_store  # noqa: E402
from app.services.colour import check, engine, hook, masters, samples  # noqa: E402
from app.services.colour import settings as colour_settings  # noqa: E402

REPO = BACKEND.parents[1]
PROTOTYPE_CSV = REPO / "testColor" / "batch_results.csv"
SAMPLE_IMAGES = REPO / "image"

RED_BGR = (38, 28, 122)  # a dark red in BGR


def flat_frame(bgr=RED_BGR, shape=(600, 800)) -> np.ndarray:
    return np.full((*shape, 3), bgr, np.uint8)


def lab_of(bgr) -> list[float]:
    return [float(v) for v in engine.bgr8_to_lab(np.array(bgr, np.uint8))]


def master(name, bgr=RED_BGR, **extra) -> engine.Master:
    return engine.Master(name, lab_of(bgr), **extra)


class DarkPaintTests(unittest.TestCase):
    """Near-black paint sits under dark_level; it must still be measurable (not 'no paint')."""

    def test_uniform_black_circle_is_readable(self):
        frame = flat_frame((8, 8, 8))
        es = engine.Settings(dark_level=20)
        m = engine.measure_circle(frame, es, (400, 300, 40))
        self.assertTrue(m.ok, m.message)
        self.assertLess(m.lab[0], 15)
        self.assertIn("dark paint", m.warning)

    def test_validity_accepts_uniform_black(self):
        frame = flat_frame((5, 5, 5))
        report = engine.validity_report(frame, engine.Settings(dark_level=20), (400, 300, 40))
        self.assertNotEqual(report["status"], "FAIL")
        self.assertGreaterEqual(report["pct"][6], 70)

    def test_full_glare_circle_still_rejects(self):
        glare = flat_frame((250, 250, 250))
        m = engine.measure_circle(glare, engine.Settings(), (400, 300, 40))
        self.assertFalse(m.ok)
        self.assertIn("glare", m.message.lower())


class AutoRoiGlareFallbackTests(unittest.TestCase):
    def _roof_with_top_light(self) -> np.ndarray:
        frame = flat_frame((90, 90, 90), shape=(600, 800))
        frame[30:110, 80:720] = (255, 255, 255)
        return frame

    def test_auto_roi_moves_below_the_light_when_above_is_on_glare(self):
        frame = self._roof_with_top_light()
        settings = engine.Settings(auto_roi_around_glare=True, roi_count=3, min_valid_rois=2, roi_size_pct=10.0)
        centers = engine.auto_rois_around_glare(frame, settings, 3)
        self.assertIsNotNone(centers)
        self.assertEqual(len(centers), 3)
        measurement = engine.measure_circle(frame, settings)
        self.assertTrue(all(spot.good for spot in measurement.spots), [spot.reject_reason for spot in measurement.spots])
        glare_bottom = 110 / 600
        self.assertTrue(any(cy > glare_bottom for _, cy in centers))
        self.assertFalse(any(abs(cy - 0.07) < 0.02 and 0.4 < cx < 0.6 for cx, cy in centers))

    def test_auto_roi_keeps_the_spot_above_the_light_when_that_paint_is_clean(self):
        frame = flat_frame((90, 90, 90), shape=(600, 800))
        frame[220:280, 200:600] = (255, 255, 255)
        settings = engine.Settings(auto_roi_around_glare=True, roi_count=3, min_valid_rois=2, roi_size_pct=10.0)
        centers = engine.auto_rois_around_glare(frame, settings, 3)
        self.assertIsNotNone(centers)
        above = min(centers, key=lambda item: item[1])
        self.assertLess(above[1], 220 / 600)
        measurement = engine.measure_circle(frame, settings)
        self.assertGreaterEqual(sum(1 for spot in measurement.spots if spot.good), 2)


class ColourMathTests(unittest.TestCase):
    def test_ciede2000_matches_the_published_reference_pair(self):
        # Sharma, Wu, Dalal (2005) test data, pair 1
        self.assertAlmostEqual(engine.ciede2000((50, 2.6772, -79.7751), (50, 0, -82.7485)), 2.0425, places=3)

    def test_lab_round_trip(self):
        for bgr in ((10, 200, 30), (200, 100, 50), (128, 128, 128)):
            rgb = engine.lab_to_rgb8(lab_of(bgr))
            self.assertEqual(rgb, bgr[::-1])


    def test_lch_of_lab(self):
        L, C, h = engine.lab_to_lch((60, 3, 4))
        self.assertEqual((L, round(C, 6)), (60, 5.0))
        self.assertAlmostEqual(h, 53.1301, places=3)
        self.assertAlmostEqual(engine.lab_to_lch((50, 0, -10))[2], 270.0)  # negative b -> 180..360
        self.assertAlmostEqual(engine.lab_to_lch((50, 10, -0.0001))[2], 360.0, places=2)

    def test_deltas_are_sample_minus_reference_and_wrap_the_hue(self):
        d = engine.colour_deltas((55, 20, 5), (50, 18, 5))
        self.assertAlmostEqual(d["L"], 5.0)
        self.assertGreater(d["C"], 0)
        self.assertAlmostEqual(d["E00"], engine.ciede2000((50, 18, 5), (55, 20, 5)))
        around = engine.colour_deltas((50, 20, -1), (50, 20, 1))  # hue 357 vs 3: 6 degrees apart, not 354
        self.assertAlmostEqual(around["h"], -5.72, places=1)
        self.assertLess(around["H"], 0)
        same = engine.colour_deltas((50, 20, 5), (50, 20, 5))
        self.assertTrue(all(abs(v) < 1e-9 for v in same.values()))

    def test_colour_stats_and_frame_brightness_of_a_flat_frame(self):
        frame, es = flat_frame(), engine.Settings()
        stats = engine.colour_stats(frame, es)
        self.assertEqual(stats["rgbMedian"], [122.0, 28.0, 38.0])  # RGB order, BGR input
        self.assertLess(max(stats["labStd"]), 1e-6)
        self.assertGreater(stats["pixels"], 1000)
        bright = engine.frame_brightness(frame, es)
        self.assertEqual(bright["clippedPct"], 0.0)
        self.assertEqual(sorted(bright), ["clippedPct", "meanGrey", "p99"])


class PrototypeParityTests(unittest.TestCase):
    """The port must give the prototype's numbers (std estimator, same grid) on the sample frames."""

    @unittest.skipUnless(PROTOTYPE_CSV.exists() and SAMPLE_IMAGES.is_dir(), "prototype data not in the repo")
    def test_grid_measurements_match_batch_results(self):
        with PROTOTYPE_CSV.open(encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        checked = 0
        # batch_results.csv was written with the glare level at 238 (set in the prototype UI), grid mode, std grain
        es = engine.Settings(grain_estimator="std", sparkle_grain_threshold=1.90, clip_level=238)
        for row in rows[::9]:
            path = SAMPLE_IMAGES / row["file"]
            if not path.exists() or row["L"] == "nan":
                continue
            frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
            m = engine.measure_frame(frame, engine.auto_points(frame.shape), es)
            if not m.ok:
                continue
            self.assertAlmostEqual(m.lab[0], float(row["L"]), delta=0.15, msg=row["file"])
            self.assertAlmostEqual(m.lab[1], float(row["a"]), delta=0.15, msg=row["file"])
            self.assertAlmostEqual(m.lab[2], float(row["b"]), delta=0.15, msg=row["file"])
            self.assertAlmostEqual(m.grain, float(row["grain"]), delta=0.011, msg=row["file"])
            checked += 1
        self.assertGreaterEqual(checked, 3)


class GrainEstimatorTests(unittest.TestCase):
    def patch(self, with_line: bool) -> np.ndarray:
        rng = np.random.default_rng(1)
        g = np.clip(120 + rng.normal(0, 2.0, (200, 200)), 0, 255)
        if with_line:
            g[:, 100:102] += 60  # a thin reflection line crossing the circle
        return np.repeat(np.clip(g, 0, 254).astype(np.uint8)[..., None], 3, axis=2)

    def grain(self, patch, estimator):
        s = engine.Settings(grain_estimator=estimator)
        return engine.measure_sparkle(patch, np.ones(patch.shape[:2], bool), s).grain

    def test_estimators_agree_on_plain_noise(self):
        plain = self.patch(False)
        self.assertAlmostEqual(self.grain(plain, "std"), self.grain(plain, "robust"), delta=0.1 * self.grain(plain, "std"))

    def test_a_line_inflates_std_but_barely_the_robust_grain(self):
        plain, line = self.patch(False), self.patch(True)
        std_jump = self.grain(line, "std") - self.grain(plain, "std")
        robust_jump = self.grain(line, "robust") - self.grain(plain, "robust")
        self.assertGreater(std_jump, 0.3)
        self.assertLess(robust_jump, 0.1)


class SettingsTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        self.assertIsNone(colour_settings.validate_colour_settings(colour_settings.default_colour_settings()))

    def test_broken_values_fall_back_to_defaults(self):
        got = colour_settings.serialize_colour_settings({"toleranceDe": "abc", "circles": {"hood": {"cx": None}}, "grainEstimator": "x"})
        self.assertEqual(got["toleranceDe"], 3.0)
        self.assertEqual(got["circles"]["hood"]["cx"], 0.5)
        self.assertEqual(got["grainEstimator"], "robust")

    def test_merge_changes_one_circle_value_only(self):
        base = colour_settings.default_colour_settings()
        merged = colour_settings.merge_colour_settings(base, {"circles": {"roof": {"r": 0.1}}, "toleranceDe": 2.0})
        self.assertEqual(merged["circles"]["roof"], {"cx": 0.5, "cy": 0.35, "r": 0.1})
        self.assertEqual(merged["circles"]["hood"], base["circles"]["hood"])
        self.assertEqual(merged["toleranceDe"], 2.0)

    def test_validation_messages(self):
        base = colour_settings.default_colour_settings()
        bad = {**base, "toleranceDe": 99.0}
        self.assertIn("Colour tolerance must be between", colour_settings.validate_colour_settings(bad))
        bad = {**base, "sparkleKernel": 8}
        self.assertIn("odd", colour_settings.validate_colour_settings(bad))
        bad = colour_settings.merge_colour_settings(base, {"circles": {"hood": {"cx": 1.5}}})
        self.assertIn("hood circle centre", colour_settings.validate_colour_settings(bad))

    def test_engine_settings_use_the_circle_of_the_position(self):
        s = colour_settings.merge_colour_settings(
            colour_settings.default_colour_settings(), {"circles": {"roof": {"cx": 0.2, "cy": 0.7, "r": 0.09}}, "clipLevel": 250}
        )
        es = colour_settings.engine_settings(s, "roof")
        self.assertEqual((es.roi_cx, es.roi_cy, es.roi_r, es.clip_level), (0.2, 0.7, 0.09, 250))
        self.assertEqual(colour_settings.engine_settings(s, "hood").roi_cx, 0.5)


class MasterRulesTests(unittest.TestCase):
    base = {"name": " Ruby Red ", "lab": [30, 40, 20], "aliases": "RR01, ruby red, RR01, RR02"}

    def test_clean_trims_and_dedupes_aliases(self):
        clean = masters._clean(self.base)
        self.assertEqual(clean["name"], "Ruby Red")
        self.assertEqual(clean["nameKey"], "ruby red")
        self.assertEqual(clean["aliases"], ["RR01", "RR02"])
        self.assertRegex(clean["hex"], r"^#[0-9a-f]{6}$")

    def test_clean_rejects_bad_input(self):
        for change, text in (
            ({"name": " "}, "name"),
            ({"lab": [120, 0, 0]}, "out of range"),
            ({"lab": [1, 2]}, "three numbers"),
            ({"tolerance": 50}, "Tolerance"),
        ):
            with self.assertRaisesRegex(masters.MasterError, text):
                masters._clean({**self.base, **change})

    def test_a_master_has_no_finish(self):
        clean = masters._clean({**self.base, "kind": "pearl", "grain": 2.0})  # old fields are ignored
        self.assertNotIn("kind", clean)
        self.assertNotIn("grain", clean)

    def test_a_master_is_active_unless_switched_off(self):
        self.assertTrue(masters._clean(self.base)["active"])
        self.assertFalse(masters._clean({**self.base, "active": False})["active"])
        self.assertTrue(masters.serialize({"_id": "1", "name": "Old", "lab": [1, 2, 3]})["active"])  # before the flag existed
        self.assertEqual(masters.serialize({"_id": "1", "name": "Old", "lab": [1, 2, 3]})["appliesTo"], "both")

    def test_a_master_applies_to_both_unless_hood_or_roof_is_chosen(self):
        self.assertEqual(masters._clean(self.base)["appliesTo"], "both")
        self.assertEqual(masters._clean({**self.base, "appliesTo": "Roof"})["appliesTo"], "roof")
        with self.assertRaisesRegex(masters.MasterError, "Used for"):
            masters._clean({**self.base, "appliesTo": "door"})

    def test_matching_uses_only_masters_for_that_position(self):
        library = [
            master("Hood White", applies_to="hood"),
            master("Roof White", applies_to="roof"),
            master("Shared White", applies_to="both"),
            master("Old White"),
        ]
        self.assertEqual([m.name for m in masters.masters_for_position(library, "hood")], ["Hood White", "Shared White", "Old White"])
        self.assertEqual([m.name for m in masters.masters_for_position(library, "roof")], ["Roof White", "Shared White", "Old White"])

    def test_only_active_masters_are_used_for_matching(self):
        docs = [
            {"_id": 1, "name": "On", "lab": [50, 0, 0], "active": True},
            {"_id": 2, "name": "Off", "lab": [60, 0, 0], "active": False},
            {"_id": 3, "name": "Old", "lab": [70, 0, 0]},  # saved before the flag: active
        ]

        class FakeCollection:
            def find(self):
                return list(docs)

        masters.invalidate()
        try:
            with mock.patch.object(masters, "_collection", lambda: FakeCollection()):
                self.assertEqual([m.name for m in masters.current_masters()], ["On", "Old"])
        finally:
            masters.invalidate()

    def test_lab_and_hex_cannot_be_edited(self):
        existing = {"_id": 1, "name": "Ruby", "nameKey": "ruby", "lab": [30, 40, 20], "hex": "#aa0000", "aliases": [], "tolerance": None}

        class FakeCollection:
            def __init__(self):
                self.changes = None

            def update_one(self, _query, update):
                self.changes = update["$set"]

        fake = FakeCollection()
        with mock.patch.object(masters, "_collection", lambda: fake), mock.patch.object(masters, "get", lambda _id: existing):
            masters.update("1", {"lab": [99, 0, 0], "hex": "#ffffff", "name": "Ruby 2", "active": False}, "u")
        self.assertEqual(fake.changes["lab"], [30.0, 40.0, 20.0])
        self.assertEqual(fake.changes["name"], "Ruby 2")
        self.assertFalse(fake.changes["active"])

    def test_named_finds_name_and_alias(self):
        library = [master("Blue", aliases=["B1"]), master("Red")]
        self.assertEqual([m.name for m in masters.named(library, "blue")], ["Blue"])
        self.assertEqual([m.name for m in masters.named(library, "b1")], ["Blue"])
        self.assertEqual(masters.named(library, "Sample"), [])


class EvaluateTests(unittest.TestCase):
    """A flat red frame has no texture, so it reads as Candy."""

    def run_check(self, frame, library, expected, position="hood", **settings):
        es = engine.Settings(**settings)
        reading = check.read_frame(frame, es, library, check_finish=position != "roof")
        return check.evaluate(reading, expected, library, position=position)

    def test_candy_match_passes(self):
        status, result = self.run_check(flat_frame(), [master("Ruby")], {"colour": "Ruby", "finish": "Candy"})
        self.assertEqual(status, "pass", result["reason"])
        self.assertEqual((result["finish"], result["colour"]), ("Candy", "Ruby"))
        self.assertEqual(result["matches"], {"colour": True, "finish": True})
        self.assertRegex(result["swatch"], r"^#[0-9a-f]{6}$")

    def test_a_roof_master_is_used_only_on_roof_checks(self):
        library = [master("Ruby", applies_to="roof")]
        hood_status, hood = self.run_check(flat_frame(), masters.masters_for_position(library, "hood"), {"colour": "Ruby", "finish": "Candy"})
        roof_status, roof = self.run_check(flat_frame(), masters.masters_for_position(library, "roof"), {"colour": "Ruby", "finish": "Candy"})
        self.assertEqual(hood_status, "fail")
        self.assertIn("no active master colours", hood["reason"].lower())
        self.assertEqual(roof_status, "pass", roof["reason"])
        self.assertEqual(roof["colour"], "Ruby")

    def test_wrong_finish_fails_with_a_reason(self):
        status, result = self.run_check(flat_frame(), [master("Ruby")], {"colour": "Ruby", "finish": "Pearl"})
        self.assertEqual(status, "fail")
        self.assertIn("Expected Pearl, measured Candy", result["reason"])

    def test_pearl_white_matches_the_white_master_and_fails_on_candy(self):
        white = (220, 220, 220)
        library = [master("White", bgr=white)]
        status, result = self.run_check(flat_frame(white), library, {"colour": "Pearl White", "finish": ""})
        self.assertEqual(status, "fail")
        self.assertEqual(result["colour"], "White")
        self.assertEqual(result["finish"], "Candy")
        self.assertIn("Expected Pearl, measured Candy", result["reason"])
        self.assertTrue(result["matches"]["colour"])

    def test_roof_compares_white_and_skips_pearl_or_candy(self):
        white = (220, 220, 220)
        library = [master("White", bgr=white)]
        status, result = self.run_check(
            flat_frame(white),
            library,
            {"colour": "Pearl White", "finish": "Pearl"},
            position="roof",
        )
        self.assertEqual(status, "pass", result["reason"])
        self.assertEqual(result["colour"], "White")
        self.assertEqual(result["finish"], "")
        self.assertFalse(result["finishChecked"])
        self.assertEqual(result["expected"]["colour"], "White")
        self.assertEqual(result["expected"]["finish"], "")
        self.assertIsNone(result["matches"]["finish"])
        self.assertNotIn("Pearl", result["reason"])
        self.assertNotIn("Candy", result["reason"])

    def test_candy_white_passes_when_the_white_paint_has_no_pearl_flakes(self):
        white = (220, 220, 220)
        library = [master("White", bgr=white)]
        status, result = self.run_check(flat_frame(white), library, {"colour": "White", "finish": "Candy"})
        self.assertEqual(status, "pass", result["reason"])
        self.assertEqual((result["finish"], result["colour"]), ("Candy", "White"))
        self.assertEqual(result["matches"], {"colour": True, "finish": True})

    def test_alias_counts_as_the_expected_colour(self):
        status, _ = self.run_check(flat_frame(), [master("Ruby", aliases=["RR01"])], {"colour": "rr01", "finish": "Candy"})
        self.assertEqual(status, "pass")

    def test_wrong_colour_fails(self):
        library = [master("Ruby"), master("Ocean", bgr=(150, 90, 20))]
        status, result = self.run_check(flat_frame(), library, {"colour": "Ocean", "finish": "Candy"})
        self.assertEqual(status, "fail")
        self.assertIn("Expected Ocean, measured Ruby", result["reason"])

    def test_no_master_within_tolerance_fails(self):
        status, result = self.run_check(flat_frame(), [master("Ocean", bgr=(150, 90, 20))], {"colour": "", "finish": ""})
        self.assertEqual(status, "fail")
        self.assertEqual(result["colour"], "No match")

    def test_unknown_expected_colour_fails_when_it_does_not_match(self):
        status, result = self.run_check(flat_frame(), [master("Ruby")], {"colour": "Sample", "finish": "Sample"})
        self.assertEqual(status, "fail")
        self.assertEqual(result["expected"]["colourKnown"], False)
        self.assertEqual(result["expected"]["finishKnown"], False)
        self.assertEqual(result["matches"]["colour"], False)
        self.assertTrue(result["masterMatched"])

    def test_master_match_badge_is_independent_of_the_mes_colour(self):
        library = [master("Ruby"), master("Ocean", bgr=(150, 90, 20))]
        status, result = self.run_check(flat_frame(), library, {"colour": "Ocean", "finish": ""})
        self.assertEqual(status, "fail")
        self.assertTrue(result["masterMatched"])
        self.assertEqual(result["colour"], "Ruby")

    def test_glare_frame_fails_with_the_validity_reason(self):
        status, result = self.run_check(flat_frame((255, 255, 255)), [master("Ruby")], {"colour": "Ruby", "finish": "Candy"})
        self.assertEqual(status, "fail")
        self.assertFalse(result["valid"])
        self.assertTrue(result["reason"])

    def test_no_masters_gives_a_failed_check_with_a_reason(self):
        status, result = self.run_check(flat_frame(), [], {"colour": "Ruby", "finish": "Candy"})
        self.assertEqual(status, "fail")
        self.assertIn("no active master", result["reason"].lower())

    def test_the_same_colour_matches_whatever_the_finish(self):
        """The master is only a colour: finish comes from flakes (or legacy grain when density gate is off)."""
        library = [master("Ruby")]
        for density_min, threshold, finish in ((99.0, 99.0, "Candy"), (0.0, 0.0, "Pearl")):
            status, result = self.run_check(
                flat_frame(),
                library,
                {"colour": "Ruby", "finish": finish},
                sparkle_min_flake_density=density_min,
                sparkle_grain_threshold=threshold,
            )
            self.assertEqual((status, result["finish"], result["colour"]), ("pass", finish, "Ruby"), result["reason"])

    def test_result_carries_lab_lch_hex_the_nearest_master_and_every_difference(self):
        library = [master("Ruby"), master("Ocean", bgr=(150, 90, 20))]
        _, result = self.run_check(flat_frame(), library, {"colour": "Ruby", "finish": "Candy"})
        measured = result["measured"]
        self.assertEqual(set(measured), {"lab", "lch", "hex", "rgb8"})
        self.assertAlmostEqual(measured["lch"]["C"], (measured["lab"]["a"] ** 2 + measured["lab"]["b"] ** 2) ** 0.5, places=1)
        self.assertEqual(measured["rgb8"], [122, 28, 38])
        self.assertEqual(result["master"]["name"], "Ruby")
        self.assertTrue(result["master"]["within"])
        self.assertEqual(set(result["delta"]), {"E00", "L", "C", "H", "h"})
        self.assertLess(result["delta"]["E00"], 0.1)
        self.assertEqual(result["grainThreshold"], engine.Settings().sparkle_grain_threshold)

    def test_a_colour_with_no_match_still_reports_the_nearest_master_and_how_far_it_is(self):
        status, result = self.run_check(flat_frame(), [master("Ocean", bgr=(150, 90, 20))], {"colour": "", "finish": ""})
        self.assertEqual((status, result["colour"]), ("fail", "No match"))
        self.assertEqual(result["master"]["name"], "Ocean")
        self.assertFalse(result["master"]["within"])
        self.assertGreater(result["delta"]["E00"], result["master"]["toleranceUsed"])

    def test_ranking_lists_every_master_nearest_first(self):
        library = [master("Ocean", bgr=(150, 90, 20)), master("Ruby"), master("Wine", bgr=(60, 20, 100), tolerance=9)]
        reading = check.read_frame(flat_frame(), engine.Settings(), library)
        names = [row["name"] for row in reading["ranking"]]
        self.assertEqual(names[0], "Ruby")
        self.assertEqual(sorted(names), ["Ocean", "Ruby", "Wine"])
        deltas = [row["deltaE00"] for row in reading["ranking"]]
        self.assertEqual(deltas, sorted(deltas))
        wine = next(row for row in reading["ranking"] if row["name"] == "Wine")
        self.assertEqual((wine["tolerance"], wine["toleranceUsed"]), (9.0, 9.0))
        self.assertRegex(wine["hex"], r"^#[0-9a-f]{6}$")

    def test_pearl_when_the_threshold_is_below_the_grain(self):
        status, result = self.run_check(
            flat_frame(),
            [master("Ruby")],
            {"colour": "Ruby", "finish": "Pearl"},
            sparkle_min_flake_density=0.0,
            sparkle_grain_threshold=0.0,
        )
        self.assertEqual((status, result["finish"]), ("pass", "Pearl"))

    def test_high_grain_without_flakes_stays_candy(self):
        """Noisy solid paint can exceed the old grain threshold but has almost no discrete flakes."""
        status, result = self.run_check(
            flat_frame(),
            [master("Ruby")],
            {"colour": "Ruby", "finish": "Candy"},
            sparkle_grain_threshold=0.0,
            sparkle_min_flake_density=2.0,
        )
        self.assertEqual((status, result["finish"]), ("pass", "Candy"))

    def test_validity_grain_pct_blocks_pearl(self):
        """Even with flake gate off and grain forced Pearl, low Validity grain % stays Candy."""
        status, result = self.run_check(
            flat_frame(),
            [master("Ruby")],
            {"colour": "Ruby", "finish": "Candy"},
            sparkle_min_flake_density=0.0,
            sparkle_grain_threshold=0.0,
            sparkle_min_grain_pct=101.0,  # impossible — Validity can never unlock Pearl
        )
        self.assertEqual((status, result["finish"]), ("pass", "Candy"))
        self.assertEqual(result.get("minGrainPctForPearl"), 101.0)

    def test_fine_pearl_path_needs_quiet_midlight_surface(self):
        """Fine-flake path must not fire on a flat frame (no flakes at either threshold)."""
        status, result = self.run_check(
            flat_frame(),
            [master("Ruby")],
            {"colour": "Ruby", "finish": "Candy"},
            sparkle_min_flake_density=2.0,
        )
        self.assertEqual((status, result["finish"]), ("pass", "Candy"))
        self.assertEqual(result.get("flakeDensityFine"), 0.0)


class HookTests(unittest.TestCase):
    def test_run_check_uses_saved_settings_and_masters_and_writes_the_analysis_picture(self):
        library = [master("Ruby")]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(hook, "current_settings", colour_settings.default_colour_settings), \
                mock.patch.object(hook, "current_masters", lambda: library):
            path = Path(tmp) / "analysis" / "x.jpg"
            status, result, _analysis = hook.run_check(flat_frame(), "roof", {"colour": "Ruby", "finish": "Candy"}, path)
            self.assertEqual(status, "pass", result["reason"])
            self.assertEqual(result["position"], "roof")
            self.assertEqual(result["analysisImage"], str(path))
            picture = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
            self.assertIsNotNone(picture)
            self.assertGreater(picture.shape[1], picture.shape[0])  # three pictures side by side

    def test_run_check_keeps_the_circle_crop_and_the_full_analysis(self):
        library = [master("Ruby"), master("Ocean", bgr=(150, 90, 20))]
        context = {"vin": "VIN1", "source": "plc", "camera": {"current": {"exposureUs": 9000}}, "image": {"path": "C:/cap/x.bmp"}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(hook, "current_settings", colour_settings.default_colour_settings), \
                mock.patch.object(hook, "current_masters", lambda: library):
            path = Path(tmp) / "analysis" / "x.jpg"
            _, result, analysis = hook.run_check(flat_frame(), "hood", {"colour": "Ruby", "finish": "Candy"}, path, context)
            crop = cv2.imdecode(np.fromfile(result["circleCropImage"], dtype=np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(Path(result["circleCropImage"]), hook.crop_path_for(path))
            self.assertEqual(crop.shape[0], crop.shape[1])
            self.assertTrue((crop == RED_BGR).all())  # raw pixels, nothing drawn on them
        self.assertEqual((analysis["vin"], analysis["source"], analysis["position"]), ("VIN1", "plc", "hood"))
        self.assertEqual(analysis["frame"]["camera"], {"current": {"exposureUs": 9000}})
        self.assertEqual((analysis["frame"]["width"], analysis["frame"]["height"]), (800, 600))
        self.assertEqual(analysis["images"]["circleCrop"], result["circleCropImage"])
        self.assertEqual([row["name"] for row in analysis["match"]["ranking"]], ["Ruby", "Ocean"])
        self.assertEqual(analysis["texture"]["decision"], "candy")
        self.assertEqual(analysis["mastersUsed"][0]["name"], "Ruby")
        self.assertIn("sparkle_grain_threshold", analysis["settingsUsed"])
        self.assertEqual(len(analysis["texture"]["circle"]["bands"]), len(engine.TEXTURE_SIGMAS))
        self.assertEqual(set(analysis["timings"]), {"measureMs", "imagesMs", "detailsMs"})
        for value in analysis["colour"]["stats"]["labStd"]:
            self.assertLess(value, 0.5)  # a flat frame has no spread

    def test_a_glare_frame_is_still_analysed_so_the_failure_can_be_debugged(self):
        with mock.patch.object(hook, "current_settings", colour_settings.default_colour_settings), \
                mock.patch.object(hook, "current_masters", lambda: [master("Ruby")]):
            status, _, analysis = hook.run_check(flat_frame((255, 255, 255)), "hood", {"colour": "Ruby", "finish": "Candy"}, None)
        self.assertEqual(status, "fail")
        self.assertIsNone(analysis["colour"]["measured"])
        self.assertGreater(analysis["pixels"]["classesPct"]["glare"], 90)
        self.assertTrue(analysis["reason"])

    def test_a_rerun_gets_its_own_picture_files(self):
        image = {"folder": "D:/captures/2026-12-07", "filename": "VIN1_hood.bmp"}
        first, second = hook.analysis_path_for(image), hook.analysis_path_for(image, 2)
        self.assertEqual((first.name, second.name), ("VIN1_hood.jpg", "VIN1_hood_r2.jpg"))
        self.assertEqual(hook.crop_path_for(second).name, "VIN1_hood_r2_crop.png")

    def test_submit_stores_the_result_and_calls_back(self):
        stored, done = {}, threading.Event()

        def set_result(inspection_id, status, result):
            stored.update(id=inspection_id, status=status, result=result)

        analyses = {}
        with mock.patch.object(hook, "current_settings", colour_settings.default_colour_settings), \
                mock.patch.object(hook, "current_masters", lambda: [master("Ruby")]), \
                mock.patch.object(hook.inspections, "set_result", set_result), \
                mock.patch.object(hook.colour_analysis, "save", lambda i, a: analyses.update({i: a})):
            self.assertTrue(hook.submit("T1", "hood", {"colour": "Ruby", "finish": "Candy"}, flat_frame(), None, lambda _id: done.set(),
                                        {"vin": "V9", "source": "manual"}))
            self.assertTrue(done.wait(10))
        self.assertEqual((stored["id"], stored["status"]), ("T1", "pass"))
        self.assertEqual((analyses["T1"]["vin"], analyses["T1"]["source"]), ("V9", "manual"))

    def test_an_analysis_that_cannot_be_stored_does_not_lose_the_result(self):
        stored, done = {}, threading.Event()
        with mock.patch.object(hook, "current_settings", colour_settings.default_colour_settings), \
                mock.patch.object(hook, "current_masters", lambda: [master("Ruby")]), \
                mock.patch.object(hook.inspections, "set_result", lambda i, s, r: stored.update(status=s)), \
                mock.patch.object(hook.colour_analysis, "save", side_effect=RuntimeError("db down")):
            hook.submit("T3", "hood", {"colour": "Ruby", "finish": "Candy"}, flat_frame(), None, lambda _id: done.set())
            self.assertTrue(done.wait(10))
        self.assertEqual(stored["status"], "pass")

    def test_a_crashing_check_is_stored_as_a_failed_result(self):
        stored, done = {}, threading.Event()
        with mock.patch.object(hook, "run_check", side_effect=RuntimeError("boom")), \
                mock.patch.object(hook.inspections, "set_result", lambda i, s, r: stored.update(status=s, result=r)):
            hook.submit("T2", "hood", {}, flat_frame(), None, lambda _id: done.set())
            self.assertTrue(done.wait(10))
        self.assertEqual(stored["status"], "fail")
        self.assertIn("boom", stored["result"]["reason"])

    def test_a_full_queue_marks_the_inspection_instead_of_growing(self):
        stored = {}
        gate = threading.Event()
        started = threading.Event()

        def slow(*_args, **_kwargs):
            started.set()
            gate.wait(10)
            return "pass", {"finish": "", "colour": ""}, {}

        with mock.patch.object(hook, "run_check", slow), mock.patch.object(hook.inspections, "set_result", lambda i, s, r: stored.update({i: (s, r)})):
            hook.submit("busy-0", "hood", {}, flat_frame(shape=(50, 50)), None)
            self.assertTrue(started.wait(10))
            accepted = [hook.submit(f"busy-{n}", "hood", {}, flat_frame(shape=(50, 50)), None) for n in range(1, hook.QUEUE_SIZE + 3)]
            gate.set()
            hook._jobs.join()  # the worker must finish while the stand-ins are still in place
        self.assertEqual(accepted.count(False), 2)
        rejected = [v for k, v in stored.items() if v[0] == "fail" and "busy" in v[1].get("reason", "")]
        self.assertEqual(len(rejected), 2)


class FakeCollection:
    """Just enough of the pymongo `inspections` collection for the analysis store."""

    def __init__(self, ids):
        self.docs = {i: {"_id": i, "vin": f"VIN-{i}", "colour": "Ruby", "result": {"finish": "Candy"}} for i in ids}

    def find_one(self, query, projection=None):
        doc = self.docs.get(query["_id"])
        if doc is None:
            return None
        if projection:
            doc = {k: v for k, v in doc.items() if k == "_id" or projection.get(k) == 1}
        return dict(doc)

    def update_one(self, query, update):
        doc = self.docs.get(query["_id"])
        if doc is not None:
            doc.update(update["$set"])
        return mock.Mock(matched_count=int(doc is not None))


class AnalysisStoreTests(unittest.TestCase):
    def setUp(self):
        self.collection = FakeCollection(["I1", "I2", "I3", "I4"])
        patcher = mock.patch.object(analysis_store, "_collection", lambda: self.collection)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_analysis_is_stored_in_the_same_document_as_the_trigger(self):
        self.assertEqual(analysis_store.next_revision("I1"), 0)
        self.assertIsNone(analysis_store.get("I1"))
        self.assertEqual(analysis_store.save("I1", {"vin": "V1", "status": "pass"}), 0)
        doc = self.collection.docs["I1"]
        self.assertEqual((doc["vin"], doc["colour"], doc["result"]), ("VIN-I1", "Ruby", {"finish": "Candy"}))  # untouched
        self.assertEqual((doc["analysis"]["revision"], doc["analysis"]["revisions"]), (0, []))
        self.assertEqual(analysis_store.get("I1")["status"], "pass")
        self.assertEqual(analysis_store.next_revision("I1"), 1)

    def test_an_inspection_that_does_not_exist_cannot_get_an_analysis(self):
        with self.assertRaises(LookupError):
            analysis_store.save("missing", {"status": "pass"})

    def test_lists_and_the_live_state_do_not_carry_the_long_analysis(self):
        from app.services import inspections

        analysis_store.save("I1", {"status": "pass"})
        shown = inspections.serialize(self.collection.docs["I1"])
        self.assertNotIn("analysis", shown)
        self.assertEqual((shown["id"], shown["vin"]), ("I1", "VIN-I1"))
        self.assertEqual(inspections.LIGHT, {"analysis": 0})

    def test_a_rerun_moves_the_old_analysis_into_revisions_and_nothing_is_lost(self):
        analysis_store.save("I2", {"status": "fail", "reason": "glare"})
        analysis_store.save("I2", {"status": "pass", "reason": ""})
        analysis_store.save("I2", {"status": "pass", "reason": "third"})
        stored = self.collection.docs["I2"]["analysis"]
        self.assertEqual((stored["reason"], stored["revision"]), ("third", 2))
        self.assertEqual([r["analysis"]["reason"] for r in stored["revisions"]], ["glare", ""])
        self.assertTrue(all("revisions" not in r["analysis"] for r in stored["revisions"]))
        self.assertEqual(stored["createdAt"], stored["revisions"][0]["analysis"]["createdAt"])

    def test_serialize_gives_iso_dates_and_the_inspection_id(self):
        analysis_store.save("I3", {"status": "pass"})
        analysis_store.save("I3", {"status": "fail"})
        data = analysis_store.serialize(analysis_store.get("I3"))
        self.assertEqual(data["inspectionId"], "I3")
        self.assertNotIn("_id", data)
        self.assertIsInstance(data["createdAt"], str)
        self.assertIsInstance(data["revisions"][0]["replacedAt"], str)
        self.assertIsNone(analysis_store.serialize(None))

    def test_picture_lookup_finds_the_latest_run_and_older_revisions(self):
        from fastapi import HTTPException

        from app.routes import colour as routes

        with tempfile.TemporaryDirectory() as tmp:
            files = [Path(tmp) / name for name in ("a_crop.png", "a_r1_crop.png")]
            for file in files:
                file.write_bytes(b"x")
            analysis_store.save("I4", {"images": {"circleCrop": str(files[0])}})
            analysis_store.save("I4", {"images": {"circleCrop": str(files[1])}})
            self.assertEqual(routes._analysis_file("I4", "circleCrop", None), files[1])  # latest by default
            self.assertEqual(routes._analysis_file("I4", "circleCrop", 1), files[1])
            self.assertEqual(routes._analysis_file("I4", "circleCrop", 0), files[0])  # the first run is kept
            for missing in (("I4", "circleCrop", 7), ("nope", "circleCrop", None), ("I4", "analysisStrip", None)):
                with self.assertRaises(HTTPException) as caught:
                    routes._analysis_file(*missing)
                self.assertEqual(caught.exception.status_code, 404)

    def test_plain_makes_numpy_values_storable_and_drops_nan(self):
        value = check.plain({"a": np.float64(1.23456), "b": np.int64(3), "c": [np.bool_(True)], "d": float("nan"), "e": np.array([1.5, 2.5])})
        self.assertEqual(value, {"a": 1.235, "b": 3, "c": [True], "d": None, "e": [1.5, 2.5]})
        self.assertIs(type(value["b"]), int)


class SampleStoreTests(unittest.TestCase):
    def test_keeps_only_the_newest_few_and_returns_none_for_unknown_ids(self):
        ids = [samples.add(flat_frame(shape=(10, 10)), "upload") for _ in range(samples.MAX_SAMPLES + 2)]
        self.assertIsNone(samples.get(ids[0]))
        self.assertIsNotNone(samples.get(ids[-1]))
        self.assertIsNone(samples.get("nope"))


if __name__ == "__main__":
    unittest.main()
