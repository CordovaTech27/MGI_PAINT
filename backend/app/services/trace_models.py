"""TraceID model reference in MongoDB.

Model digits are configurable, like colour digits. Default is digits 3 and 4:

    ABBE2510A06384SB000B
      ^^
      3 4  →  BE

Mappings live in `trace_models`. Digit positions live on `settings` `_id: traceid_reference`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING

from app.database import get_db
from app.services.trace_colours import (
    DEFAULT_MODEL_DIGITS,
    DEFAULT_SAMPLE,
    TraceColourError,
    _clean_trace,
    colour_code,
    normalize_digits,
    read_reference,
    save_reference,
)
from app.services.vehicle_models import MAX_MODEL_NAME, read_models


def _collection():
    return get_db().trace_models


def model_code(raw: str, digits: list[int] | None = None) -> str:
    positions = digits if digits is not None else read_reference()["modelDigits"]
    return colour_code(raw, positions)


def ensure_indexes() -> None:
    try:
        _collection().create_index([("codeKey", ASCENDING)], unique=True)
    except Exception as exc:
        print(f"Could not index TraceID models: {exc}", flush=True)


def _serialize(doc: dict[str, Any]) -> dict[str, Any]:
    updated = doc.get("updatedAt")
    if isinstance(updated, datetime):
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        updated = updated.isoformat()
    code = str(doc.get("code") or "")
    digits = doc.get("digits") if isinstance(doc.get("digits"), list) else read_reference()["modelDigits"]
    return {
        "id": str(doc["_id"]),
        "code": code,
        "traceId": code,
        "sampleTraceId": str(doc.get("sampleTraceId") or ""),
        "digits": [int(item) for item in digits],
        "model": str(doc.get("model") or ""),
        "updatedAt": updated,
    }


def list_mappings() -> list[dict[str, Any]]:
    docs = list(_collection().find().sort("codeKey", ASCENDING))
    return [_serialize(doc) for doc in docs]


def list_model_names() -> list[str]:
    return read_models()


def _mapping_for(trace_id: str) -> dict[str, Any] | None:
    code = model_code(trace_id)
    if not code:
        return None
    return _collection().find_one({"codeKey": code.lower()})


def model_for(trace_id: str) -> str:
    doc = _mapping_for(trace_id)
    if doc:
        return str(doc.get("model") or "").strip()
    return ""


def _clean(raw: str, model: str, digits: list[int] | None = None) -> tuple[str, str, str]:
    positions = digits if digits is not None else read_reference()["modelDigits"]
    code = model_code(raw, positions)
    cleaned_model = str(model or "").strip()
    if not code:
        raise TraceColourError("Enter a TraceID that contains the configured model digits")
    if not cleaned_model:
        raise TraceColourError("Enter a model")
    if len(cleaned_model) > MAX_MODEL_NAME:
        raise TraceColourError(f"Model must be {MAX_MODEL_NAME} characters or less")
    return code, code.lower(), cleaned_model


def create(
    raw: str,
    model: str,
    user_id: str,
    sample_trace_id: str = "",
    digits: Any = None,
) -> dict[str, Any]:
    reference = read_reference()
    positions = normalize_digits(digits) if digits else list(reference["modelDigits"] or DEFAULT_MODEL_DIGITS)
    sample = _clean_trace(sample_trace_id or raw) or reference["sampleTraceId"] or DEFAULT_SAMPLE
    code, key, cleaned_model = _clean(raw or sample, model, positions)
    if _collection().find_one({"codeKey": key}):
        raise TraceColourError(f"Model code {code} already has a model")
    now = datetime.now(timezone.utc)
    doc = {
        "code": code,
        "codeKey": key,
        "traceId": code,
        "traceKey": key,
        "sampleTraceId": sample,
        "digits": positions,
        "model": cleaned_model,
        "updatedAt": now,
        "updatedBy": user_id,
    }
    result = _collection().insert_one(doc)
    doc["_id"] = result.inserted_id
    save_reference(sample, reference["digits"], user_id, positions)
    return _serialize(doc)


def update(
    mapping_id: str,
    raw: str,
    model: str,
    user_id: str,
    sample_trace_id: str = "",
    digits: Any = None,
) -> dict[str, Any]:
    try:
        object_id = ObjectId(mapping_id)
    except (InvalidId, TypeError) as exc:
        raise TraceColourError("Model mapping not found") from exc
    existing = _collection().find_one({"_id": object_id})
    if existing is None:
        raise TraceColourError("Model mapping not found")
    reference = read_reference()
    positions = normalize_digits(digits) if digits else list(existing.get("digits") or reference["modelDigits"])
    sample = _clean_trace(sample_trace_id or raw) or str(existing.get("sampleTraceId") or reference["sampleTraceId"])
    code, key, cleaned_model = _clean(raw or sample, model, positions)
    clash = _collection().find_one({"codeKey": key, "_id": {"$ne": object_id}})
    if clash:
        raise TraceColourError(f"Model code {code} already has a model")
    changes = {
        "code": code,
        "codeKey": key,
        "traceId": code,
        "traceKey": key,
        "sampleTraceId": sample,
        "digits": positions,
        "model": cleaned_model,
        "updatedAt": datetime.now(timezone.utc),
        "updatedBy": user_id,
    }
    _collection().update_one({"_id": object_id}, {"$set": changes})
    save_reference(sample, reference["digits"], user_id, positions)
    return _serialize({**existing, **changes})


def delete(mapping_id: str) -> None:
    try:
        object_id = ObjectId(mapping_id)
    except (InvalidId, TypeError) as exc:
        raise TraceColourError("Model mapping not found") from exc
    if _collection().delete_one({"_id": object_id}).deleted_count == 0:
        raise TraceColourError("Model mapping not found")
