"""Everything the colour check measured on one frame, kept inside the inspection document (`inspections.analysis`).

The summary the operator sees lives in `inspections.result`; this is the long version (pixel statistics, texture
by scale, the ranking of every master colour, the settings and masters in force, camera values, picture paths).
Both sit in the SAME document as the trigger values (vin, expected colour, source, time, image), so one record
holds the whole story of a trigger. See `check.analysis_document` for the layout.

The list, search and live-state reads leave `analysis` out (see `inspections.LIGHT`); it is only read here.

A re-run (recheck) never overwrites: the previous analysis is moved into `analysis.revisions` first, so every
measurement ever made on a frame stays. Nothing is deleted.
"""

from datetime import datetime, timezone
from typing import Any

from app.database import get_db

NOT_PART_OF_ANALYSIS = ("_id", "revisions")


def _collection():
    return get_db().inspections


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)  # pymongo returns naive UTC datetimes
        return value.isoformat(timespec="milliseconds")
    if isinstance(value, dict):
        return {key: _iso(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_iso(item) for item in value]
    return value


def serialize(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    data = {key: _iso(value) for key, value in doc.items() if key != "_id"}
    data["inspectionId"] = str(doc["_id"])
    data.setdefault("revisions", [])
    return data


def get(inspection_id: str) -> dict[str, Any] | None:
    """The analysis of an inspection (with its `revisions`), or None when it has none."""
    doc = _collection().find_one({"_id": inspection_id}, {"analysis": 1})
    if not doc or not doc.get("analysis"):
        return None
    return {"_id": inspection_id, **doc["analysis"]}


def next_revision(inspection_id: str) -> int:
    """0 for the first analysis of an inspection, then 1, 2, ... for every re-run (used to name the picture files)."""
    existing = get(inspection_id)
    return 0 if existing is None else len(existing.get("revisions") or []) + 1


def save(inspection_id: str, analysis: dict[str, Any]) -> int:
    """Store the analysis in the inspection; an earlier one moves into `revisions`. Returns the revision number."""
    now = datetime.now(timezone.utc)
    existing = get(inspection_id)
    revisions: list[dict[str, Any]] = []
    created = now
    if existing is not None:
        revisions = list(existing.get("revisions") or [])
        previous = {key: value for key, value in existing.items() if key not in NOT_PART_OF_ANALYSIS}
        revisions.append({"replacedAt": now, "analysis": previous})
        created = existing.get("createdAt") or now
    document = {**analysis, "createdAt": created, "updatedAt": now, "revision": len(revisions), "revisions": revisions}
    if _collection().update_one({"_id": inspection_id}, {"$set": {"analysis": document}}).matched_count == 0:
        raise LookupError(f"Inspection {inspection_id} not found")
    return len(revisions)
