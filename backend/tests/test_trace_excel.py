"""TraceID reference Excel and CSV parsing."""

import io
import sys
import unittest
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.trace_excel import TraceExcelError, parse_reference_file  # noqa: E402


def _xlsx_bytes(rows: list[list[str]]) -> bytes:
    shared: list[str] = []
    index: dict[str, int] = {}

    def sid(value: str) -> int:
        if value not in index:
            index[value] = len(shared)
            shared.append(value)
        return index[value]

    sheet_rows = []
    for row_number, row in enumerate(rows, start=1):
        cells = []
        for col, value in enumerate(row):
            letter = chr(ord("A") + col)
            cells.append(f'<c r="{letter}{row_number}" t="s"><v>{sid(value)}</v></c>')
        sheet_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    shared_xml = "".join(f"<si><t>{escape(value)}</t></si>" for value in shared)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>
</Types>""",
        )
        archive.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>""",
        )
        archive.writestr(
            "xl/workbook.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Reference" sheetId="1" r:id="rId1"/></sheets>
</workbook>""",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>""",
        )
        archive.writestr(
            "xl/sharedStrings.xml",
            f"""<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(shared)}" uniqueCount="{len(shared)}">{shared_xml}</sst>""",
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f"""<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>""",
        )
    return buffer.getvalue()


class TraceExcelTests(unittest.TestCase):
    def test_xlsx_headers_fill_trace_colour_model_and_tone(self):
        data = _xlsx_bytes(
            [
                ["TraceID", "Colour", "Model", "Tone", "Roof colour"],
                ["ABBE2510A06384SB000B", "Starry Black", "Hector", "Single tone", ""],
                ["ABBE2510A06384PB000B", "Pearl White", "Hector", "Dual tone", "Starry Black"],
            ]
        )
        rows = parse_reference_file(data, "reference.xlsx")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["traceId"], "ABBE2510A06384SB000B")
        self.assertEqual(rows[0]["colour"], "Starry Black")
        self.assertEqual(rows[0]["model"], "Hector")
        self.assertFalse(rows[0]["dualTone"])
        self.assertTrue(rows[1]["dualTone"])
        self.assertEqual(rows[1]["roofColour"], "Starry Black")

    def test_csv_without_known_headers_still_finds_traceid(self):
        data = "ABBE2510A06384CW000B,Candy White,Hector\n".encode("utf-8")
        rows = parse_reference_file(data, "reference.csv")
        self.assertEqual(rows[0]["traceId"], "ABBE2510A06384CW000B")

    def test_empty_file_is_rejected(self):
        with self.assertRaises(TraceExcelError):
            parse_reference_file(b"", "reference.xlsx")
