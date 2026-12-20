"""MES XML mapping, simulator vehicles, and trigger lookup. Run from `backend`:

    py -3.10 -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services import mes  # noqa: E402
from app.services.mes_settings import DEFAULT_MAPPING, DEFAULT_SAMPLE_XML, default_mes_settings  # noqa: E402


class MesMappingTests(unittest.TestCase):
    def test_sample_xml_maps_vin_colour_trace_and_vsn(self):
        mapped = mes.map_xml(DEFAULT_SAMPLE_XML, DEFAULT_MAPPING)
        self.assertEqual(mapped["vin"], "MG1234567890")
        self.assertEqual(mapped["colour"], "White")
        self.assertEqual(mapped["traceId"], "TRC00012345")
        self.assertEqual(mapped["vsn"], "VSN67890")
        self.assertEqual(mapped["json"]["PaintDetection"]["VIN"], "MG1234567890")

    def test_missing_vin_is_rejected(self):
        xml_text = "<PaintDetection><Color>White</Color></PaintDetection>"
        with self.assertRaises(mes.MesError):
            mes.map_xml(xml_text, DEFAULT_MAPPING)

    def test_changed_sample_xml_realigns_missing_mapping_paths(self):
        xml_text = "<Vehicle><VIN>MG1</VIN><Colour>Blue</Colour><TraceId>T1</TraceId><VSN>V1</VSN><Model>Hector</Model></Vehicle>"
        aligned = mes.align_mapping(xml_text, DEFAULT_MAPPING)
        self.assertEqual(aligned["mapping"]["vin"], "Vehicle.VIN")
        self.assertEqual(aligned["mapping"]["colour"], "Vehicle.Colour")
        self.assertEqual(aligned["mapping"]["traceId"], "Vehicle.TraceId")
        self.assertEqual(aligned["mapping"]["vsn"], "Vehicle.VSN")
        self.assertIn({"path": "Vehicle.Model", "name": "Model", "value": "Hector"}, aligned["paths"])

    def test_existing_mapping_path_is_kept_when_it_is_still_in_the_sample(self):
        aligned = mes.align_mapping(DEFAULT_SAMPLE_XML, DEFAULT_MAPPING)
        self.assertEqual(aligned["mapping"], DEFAULT_MAPPING)

    def test_custom_mapping_path_is_used(self):
        xml_text = "<Job><Id>VIN1</Id><Paint>Blue</Paint></Job>"
        mapped = mes.map_xml(
            xml_text,
            {"vin": "Job.Id", "colour": "Job.Paint", "traceId": "", "vsn": ""},
        )
        self.assertEqual(mapped["vin"], "VIN1")
        self.assertEqual(mapped["colour"], "Blue")


class MesTriggerTests(unittest.TestCase):
    def test_simulator_vehicle_is_applied_to_the_trigger(self):
        service = mes.MesService()
        settings = default_mes_settings()
        with mock.patch.object(mes, "read_mes_settings", return_value=settings), mock.patch.object(
            mes, "_service", service
        ), mock.patch.object(service, "_master_names", return_value=["Candy White"]):
            first = mes.apply_mes({"position": "hood"})
            second = mes.apply_mes({"position": "roof", "mesApplied": True, "vin": first["vin"]})
        self.assertEqual(first["vin"], "MG1234567890")
        self.assertEqual(first["colour"], "White")
        self.assertEqual(first["traceId"], "TRC00012345")
        self.assertEqual(first["mes"]["vin"], "MG1234567890")
        self.assertTrue(first["mesApplied"])
        self.assertEqual(second["vin"], first["vin"])

    def test_live_mode_without_a_message_keeps_the_trigger_and_records_the_reason(self):
        service = mes.MesService()
        settings = {**default_mes_settings(), "source": "live"}
        with mock.patch.object(mes, "read_mes_settings", return_value=settings), mock.patch.object(mes, "_service", service):
            values = mes.apply_mes({"position": "hood"})
        self.assertEqual(values["vin"], "MES unavailable")
        self.assertIn("No MES vehicle", values["mesError"])
        self.assertTrue(values["mesApplied"])
