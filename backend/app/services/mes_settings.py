"""MES settings in MongoDB (`settings`, _id "mes").

    {
      source: "simulator" | "live",
      host: "0.0.0.0",
      port: 8765,
      mapping: { vin, colour, traceId, vsn },   # dotted XML paths
      sampleXml: "<PaintDetection>...</PaintDetection>",
    }
"""

from typing import Any

from app.config import MES_RECEIVER_PORT
from app.database import get_db

MES_SETTINGS_ID = "mes"

DEFAULT_SAMPLE_XML = """<PaintDetection>
  <VIN>MG1234567890</VIN>
  <Color>White</Color>
  <TraceID>TRC00012345</TraceID>
  <VSN>VSN67890</VSN>
</PaintDetection>"""

DEFAULT_MAPPING = {
    "vin": "PaintDetection.VIN",
    "colour": "PaintDetection.Color",
    "traceId": "PaintDetection.TraceID",
    "vsn": "PaintDetection.VSN",
}

MAPPING_KEYS = ("vin", "colour", "traceId", "vsn")


def default_mes_settings() -> dict[str, Any]:
    return {
        "source": "simulator",
        "host": "0.0.0.0",
        "port": int(MES_RECEIVER_PORT),
        "mapping": dict(DEFAULT_MAPPING),
        "sampleXml": DEFAULT_SAMPLE_XML,
    }


def serialize_mes_settings(doc: dict[str, Any] | None) -> dict[str, Any]:
    defaults = default_mes_settings()
    data = doc or {}
    source = str(data.get("source") or defaults["source"]).strip().lower()
    if source not in ("simulator", "live"):
        source = "simulator"
    mapping_in = data.get("mapping") if isinstance(data.get("mapping"), dict) else {}
    mapping = {
        key: str(mapping_in.get(key) or defaults["mapping"][key]).strip() or defaults["mapping"][key]
        for key in MAPPING_KEYS
    }
    try:
        port = int(data.get("port", defaults["port"]))
    except (TypeError, ValueError):
        port = defaults["port"]
    sample = data.get("sampleXml")
    return {
        "source": source,
        "host": str(data.get("host") or defaults["host"]).strip() or defaults["host"],
        "port": port,
        "mapping": mapping,
        "sampleXml": sample if isinstance(sample, str) and sample.strip() else defaults["sampleXml"],
    }


def read_mes_settings() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": MES_SETTINGS_ID})
    except Exception:
        doc = None
    return serialize_mes_settings(doc)


def validate_mes_settings(payload: dict[str, Any]) -> str | None:
    if payload.get("source") not in ("simulator", "live"):
        return "MES source must be simulator or live"
    host = str(payload.get("host") or "").strip()
    if not host:
        return "Enter the MES listen host"
    try:
        port = int(payload.get("port"))
    except (TypeError, ValueError):
        return "MES port must be a number"
    if not 1 <= port <= 65535:
        return "MES port must be between 1 and 65535"
    mapping = payload.get("mapping") if isinstance(payload.get("mapping"), dict) else {}
    for key in MAPPING_KEYS:
        path = str(mapping.get(key) or "").strip()
        if key in ("vin", "colour") and not path:
            return f"Enter the XML path for {key}"
        if len(path) > 200:
            return f"XML path for {key} is too long"
    sample = str(payload.get("sampleXml") or "")
    if len(sample) > 20000:
        return "Sample XML must be 20000 characters or less"
    return None


def save_mes_settings(payload: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    stored = serialize_mes_settings(payload)
    if extra:
        stored = {**stored, **extra}
    get_db().settings.update_one({"_id": MES_SETTINGS_ID}, {"$set": stored}, upsert=True)
    return serialize_mes_settings(stored)
