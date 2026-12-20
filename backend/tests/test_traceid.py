"""TraceID barcode normalize, colour lookup, and trigger attach."""

import sys
import unittest
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services import traceid  # noqa: E402
from app.services.trace_colours import colour_code, display_paint, paint_parts  # noqa: E402
from app.services.trace_models import model_code  # noqa: E402
from app.services.traceid_settings import default_traceid_settings  # noqa: E402


class TraceIdNormalizeTests(unittest.TestCase):
    def test_plain_and_star_wrapped_scans(self):
        self.assertEqual(traceid.normalize_trace_id("trc-0001"), "TRC0001")
        self.assertEqual(traceid.normalize_trace_id("*TRC00012345*"), "TRC00012345")

    def test_empty_scan_is_rejected(self):
        with self.assertRaises(traceid.TraceIdError):
            traceid.normalize_trace_id("   ")

    def test_colour_code_uses_configured_digits(self):
        self.assertEqual(colour_code("ABBE2510A06384SB000B", [15, 16]), "SB")
        self.assertEqual(colour_code("ABBP2510A07059AS000B", [15, 16]), "AS")
        self.assertEqual(colour_code("ABBN2510A05428PB000B", [15, 16]), "PB")
        self.assertEqual(colour_code("sb", [15, 16]), "SB")
        self.assertEqual(colour_code("ABBE2510A06384SB000B", [15, 16, 17]), "SB0")
        self.assertEqual(colour_code("TRC00012345", [15, 16]), "")
        self.assertEqual(colour_code("ABBE2510A06384SB000B", [3, 4]), "BE")
        self.assertEqual(model_code("ABBE2510A06384SB000B", [3, 4]), "BE")
        self.assertEqual(model_code("ABBE2510A06384SB000B", [4, 5]), "E2")

    def test_white_reference_keeps_pearl_or_candy_separate_from_the_master(self):
        self.assertEqual(paint_parts("Pearl White"), ("White", "Pearl"))
        self.assertEqual(paint_parts("White", "Candy"), ("White", "Candy"))
        self.assertEqual(display_paint("White", "Pearl"), "Pearl White")
        with self.assertRaises(Exception):
            paint_parts("White", required=True)


class TraceIdTriggerTests(unittest.TestCase):
    def test_live_scan_colour_is_applied_to_the_trigger(self):
        settings = {**default_traceid_settings(), "source": "live", "scanner": "hid"}
        current = {
            "traceId": "TRC00012345",
            "colour": "Candy White",
            "source": "usb-hid",
            "receivedAt": None,
            "error": "",
        }
        with mock.patch.object(traceid, "read_traceid_settings", return_value=settings), mock.patch.object(
            traceid, "current", return_value=current
        ), mock.patch.object(traceid, "colour_for", return_value="Candy White"), mock.patch.object(
            traceid, "dual_tone_for", return_value=False
        ), mock.patch.object(traceid, "model_for", return_value="Hector"):
            values = traceid.apply_traceid({"position": "hood"})
        self.assertEqual(values["vin"], "TRC00012345")
        self.assertEqual(values["traceId"], "TRC00012345")
        self.assertEqual(values["colour"], "Candy White")
        self.assertEqual(values["finish"], "Candy")
        self.assertEqual(values["model"], "Hector")
        self.assertFalse(values["skipColourCheck"])
        self.assertEqual(values["mesError"], "")

    def test_dual_tone_roof_expects_black(self):
        settings = {**default_traceid_settings(), "source": "live", "scanner": "hid"}
        current = {
            "traceId": "ABBN2510A05428PB000B",
            "colour": "Pearl White",
            "dualTone": True,
            "roofColour": "Starry Black",
            "source": "usb-hid",
            "receivedAt": None,
            "error": "",
        }
        with mock.patch.object(traceid, "read_traceid_settings", return_value=settings), mock.patch.object(
            traceid, "current", return_value=current
        ), mock.patch.object(traceid, "colour_for", return_value="Pearl White"), mock.patch.object(
            traceid, "dual_tone_for", return_value=True
        ), mock.patch.object(traceid, "roof_colour_for", return_value="Starry Black"), mock.patch.object(
            traceid, "model_for", return_value=""
        ):
            values = traceid.apply_traceid({"position": "roof"})
        self.assertEqual(values["colour"], "Starry Black")
        self.assertEqual(values["finish"], "")
        self.assertTrue(values["dualTone"])
        self.assertFalse(values["skipColourCheck"])

        applied = {
            **current,
            "vin": current["traceId"],
            "mesApplied": True,
            "position": "roof",
            "colour": "Pearl White",
        }
        with mock.patch.object(traceid, "dual_tone_for", return_value=True), mock.patch.object(
            traceid, "colour_for", return_value="Pearl White"
        ), mock.patch.object(traceid, "roof_colour_for", return_value="Starry Black"), mock.patch.object(
            traceid, "model_for", return_value=""
        ):
            roof = traceid.apply_traceid(applied)
        self.assertEqual(roof["colour"], "Starry Black")
        self.assertFalse(roof["skipColourCheck"])

    def test_stale_unmapped_error_is_cleared_when_the_code_is_now_mapped(self):
        applied = {
            "vin": "AACF2612A07230TP000B",
            "traceId": "AACF2612A07230TP000B",
            "colour": "",
            "dualTone": False,
            "roofColour": "",
            "model": "",
            "mesApplied": True,
            "mesError": "No colour mapped for code TP",
            "position": "hood",
        }
        with mock.patch.object(traceid, "colour_for", return_value="Turquoise Green"), mock.patch.object(
            traceid, "dual_tone_for", return_value=True
        ), mock.patch.object(traceid, "roof_colour_for", return_value="Pearl White"), mock.patch.object(
            traceid, "finish_for", return_value=""
        ), mock.patch.object(traceid, "model_for", return_value="Tomhawk"):
            values = traceid.apply_traceid(applied)
        self.assertEqual(values["colour"], "Turquoise Green")
        self.assertTrue(values["dualTone"])
        self.assertEqual(values["roofColour"], "Pearl White")
        self.assertEqual(values["mesError"], "")
        self.assertFalse(values["skipColourCheck"])

    def test_dual_tone_roof_uses_the_paint_colour_without_pearl_or_candy(self):
        applied = {
            "vin": "AACF2612A07230TP000B",
            "traceId": "AACF2612A07230TP000B",
            "colour": "Turquoise Green",
            "dualTone": True,
            "roofColour": "Pearl White",
            "model": "Tomhawk",
            "mesApplied": True,
            "position": "roof",
        }
        with mock.patch.object(traceid, "colour_for", return_value="Turquoise Green"), mock.patch.object(
            traceid, "dual_tone_for", return_value=True
        ), mock.patch.object(traceid, "roof_colour_for", return_value="Pearl White"), mock.patch.object(
            traceid, "finish_for", return_value="Pearl"
        ), mock.patch.object(traceid, "model_for", return_value="Tomhawk"):
            values = traceid.apply_traceid(applied)
        self.assertEqual(values["colour"], "White")
        self.assertEqual(values["finish"], "")
        self.assertFalse(values["skipColourCheck"])

    def test_single_tone_roof_skips_the_colour_check(self):
        settings = {**default_traceid_settings(), "source": "live", "scanner": "hid"}
        current = {
            "traceId": "ABBE2510A06384SB000B",
            "colour": "Starry Black",
            "dualTone": False,
            "roofColour": "",
            "source": "usb-hid",
            "receivedAt": None,
            "error": "",
        }
        with mock.patch.object(traceid, "read_traceid_settings", return_value=settings), mock.patch.object(
            traceid, "current", return_value=current
        ), mock.patch.object(traceid, "colour_for", return_value="Starry Black"), mock.patch.object(
            traceid, "dual_tone_for", return_value=False
        ), mock.patch.object(traceid, "model_for", return_value=""):
            values = traceid.apply_traceid({"position": "roof"})
        self.assertTrue(values["skipColourCheck"])
        self.assertEqual(values["colour"], "Starry Black")
        self.assertFalse(values["dualTone"])

    def test_live_mode_without_a_scan_records_the_reason(self):
        settings = {**default_traceid_settings(), "source": "live"}
        current = {"traceId": "", "colour": "", "source": "", "receivedAt": None, "error": ""}
        with mock.patch.object(traceid, "read_traceid_settings", return_value=settings), mock.patch.object(
            traceid, "current", return_value=current
        ):
            values = traceid.apply_traceid({"position": "hood"})
        self.assertEqual(values["vin"], "TraceID unavailable")
        self.assertIn("No TraceID", values["mesError"])
        self.assertTrue(values["skipColourCheck"])
        self.assertTrue(values["unscanned"])

    def test_inactive_traceid_records_crossed_without_scanning(self):
        settings = {**default_traceid_settings(), "source": "inactive"}
        with mock.patch.object(traceid, "read_traceid_settings", return_value=settings):
            values = traceid.apply_traceid({"position": "hood"})
        self.assertEqual(values["vin"], "TraceID unavailable")
        self.assertTrue(values["unscanned"])
        self.assertFalse(traceid.trace_ready())


class TraceIdBufferTests(unittest.TestCase):
    def setUp(self):
        traceid._latest = None
        traceid._buffer = None
        traceid._scan_reject = None
        traceid._scan_reject_seq = 0
        self.settings = {**default_traceid_settings(), "source": "live", "scanner": "hid"}
        self.patches = [
            mock.patch.object(traceid, "read_traceid_settings", return_value=self.settings),
            mock.patch.object(traceid, "get_db", side_effect=RuntimeError("no db")),
            mock.patch.object(traceid, "colour_for", return_value="Starry Black"),
            mock.patch.object(traceid, "dual_tone_for", return_value=False),
            mock.patch.object(traceid, "roof_colour_for", return_value=""),
            mock.patch.object(traceid, "model_for", return_value="Hector"),
            mock.patch.object(
                traceid,
                "read_reference",
                return_value={"digits": [15, 16], "modelDigits": [3, 4], "sampleTraceId": "ABBE2510A06384SB000B"},
            ),
            mock.patch.object(traceid, "_notify_plc_trace_ready"),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_first_scan_locks_current_and_the_next_scan_goes_to_the_buffer(self):
        first = traceid.accept_scan("ABBE2510A06384SB000B", "usb-hid")
        self.assertEqual(first["traceId"], "ABBE2510A06384SB000B")
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06384SB000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "")
        traceid.accept_scan("ABBE2510A06385RD000B", "usb-hid")
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06384SB000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "ABBE2510A06385RD000B")

    def test_a_third_barcode_is_rejected_while_the_buffer_is_full(self):
        traceid.accept_scan("ABBE2510A06384SB000B", "usb-hid")
        traceid.accept_scan("ABBE2510A06385RD000B", "usb-hid")
        with self.assertRaises(traceid.TraceIdError) as raised:
            traceid.accept_scan("ABBE2510A06386AS000B", "usb-hid")
        self.assertIn("already have one TraceID in buffer", str(raised.exception))
        self.assertIn("wait for current car", str(raised.exception).lower())
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06384SB000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "ABBE2510A06385RD000B")
        reject = traceid.last_scan_reject()
        self.assertEqual(reject["reason"], "buffer_full")
        self.assertEqual(reject["traceId"], "ABBE2510A06386AS000B")
        self.assertGreater(reject["id"], 0)

    def test_reset_promotes_the_buffer_to_current(self):
        traceid.accept_scan("ABBE2510A06384SB000B", "usb-hid")
        traceid.accept_scan("ABBE2510A06385RD000B", "usb-hid")
        promoted = traceid.advance_after_vehicle()
        self.assertEqual(promoted["traceId"], "ABBE2510A06385RD000B")
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06385RD000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "")

    def test_reset_with_an_empty_buffer_clears_the_current_traceid(self):
        traceid.accept_scan("ABBE2510A06384SB000B", "usb-hid")
        cleared = traceid.advance_after_vehicle()
        self.assertEqual(cleared["traceId"], "")
        self.assertEqual(traceid.current()["traceId"], "")

    def test_manual_clear_promotes_the_buffer_to_current(self):
        traceid.accept_scan("ABBE2510A06384SB000B", "usb-hid")
        traceid.accept_scan("ABBE2510A06385RD000B", "usb-hid")
        with mock.patch.object(traceid, "_notify_plc_trace_ready"):
            promoted = traceid.clear_manual()
        self.assertEqual(promoted["traceId"], "ABBE2510A06385RD000B")
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06385RD000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "")
        traceid.accept_scan("ABBE2510A06386AS000B", "usb-hid")
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06385RD000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "ABBE2510A06386AS000B")

    def test_manual_clear_with_an_empty_buffer_clears_the_current_traceid(self):
        traceid.accept_scan("ABBE2510A06384SB000B", "usb-hid")
        with mock.patch.object(traceid, "_notify_plc_trace_cleared"):
            cleared = traceid.clear_manual()
        self.assertEqual(cleared["traceId"], "")
        self.assertEqual(traceid.current()["traceId"], "")
        self.assertEqual(traceid.current_buffer()["traceId"], "")

    def test_concatenated_third_scan_is_rejected_while_the_buffer_is_full(self):
        with self.assertRaises(traceid.TraceIdError) as raised:
            traceid.accept_scan(
                "ABBE2510A06384SB000BABBE2510A06385RD000BABBE2510A06386AS000B",
                "usb-hid",
            )
        self.assertIn("already have one TraceID in buffer", str(raised.exception))
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06384SB000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "ABBE2510A06385RD000B")

    def test_concatenated_scans_are_split_into_current_then_buffer(self):
        traceid.accept_scan(
            "ABBE2510A06693CW000BABBE2510A06693CW000BABBN2510A07053SB000B",
            "usb-hid",
        )
        self.assertEqual(traceid.current()["traceId"], "ABBE2510A06693CW000B")
        self.assertEqual(traceid.current_buffer()["traceId"], "ABBN2510A07053SB000B")

    def test_inactive_reference_clears_the_expected_colour(self):
        applied = {
            "vin": "AACF2612A07230TP000B",
            "traceId": "AACF2612A07230TP000B",
            "colour": "Turquoise Green",
            "dualTone": True,
            "roofColour": "Pearl White",
            "model": "Tomhawk",
            "mesApplied": True,
            "position": "hood",
        }
        with mock.patch.object(traceid, "colour_for", return_value=""), mock.patch.object(
            traceid, "mapping_active_for", return_value=False
        ), mock.patch.object(
            traceid, "colour_error_for", return_value="TraceID reference TP is inactive"
        ), mock.patch.object(traceid, "dual_tone_for", return_value=False), mock.patch.object(
            traceid, "roof_colour_for", return_value=""
        ), mock.patch.object(traceid, "finish_for", return_value=""), mock.patch.object(
            traceid, "model_for", return_value="Tomhawk"
        ):
            values = traceid.apply_traceid(applied)
        self.assertEqual(values["colour"], "")
        self.assertEqual(values["mesError"], "TraceID reference TP is inactive")

    def test_recheck_refreshes_a_stored_unmapped_error_from_reference(self):
        doc = {
            "vin": "AACF2612A07230TP000B",
            "colour": "Turquoise Green",
            "finish": "",
            "details": {
                "traceId": "AACF2612A07230TP000B",
                "dualTone": True,
                "roofColour": "Pearl White",
                "model": "Tomhawk",
                "mesApplied": True,
                "mesError": "No colour mapped for code TP",
                "position": "hood",
                "skipColourCheck": False,
                "unscanned": False,
            },
        }
        with mock.patch.object(traceid, "colour_for", return_value="Turquoise Green"), mock.patch.object(
            traceid, "dual_tone_for", return_value=True
        ), mock.patch.object(traceid, "roof_colour_for", return_value="Pearl White"), mock.patch.object(
            traceid, "finish_for", return_value=""
        ), mock.patch.object(traceid, "model_for", return_value="Tomhawk"), mock.patch.object(
            traceid, "mapping_active_for", return_value=True
        ):
            values = traceid.refresh_stored_inspection(doc)
        self.assertEqual(values["colour"], "Turquoise Green")
        self.assertEqual(values["mesError"], "")
        self.assertTrue(values["dualTone"])
