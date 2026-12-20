"""Inspection records in MongoDB, one document per trigger.

    {
      _id: "20261129_151331_040",
      vin, colour, finish,            # expected values from the trigger
      details: {...},                 # any other trigger fields, as sent (PLC: distance, position, model)
      source: "manual" | "api" | "plc",   # plc: details.position is "hood" or "roof"
      triggeredAt: <UTC datetime>,
      status: "pending" | "pass" | "fail" | "unscanned",
      result: null | {...},           # colour check summary, or hood-reject reason (result.rejected)
      analysis: {...},                # full colour measurement for debugging, see colour/analysis.py
      image: {path, previewPath, thumbPath, filename, folder, width, height, camera, saved, saveError, ...},
      captureError: null | "...",
    }
"""

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from pymongo import DESCENDING

from app.database import get_db

STATUSES = ("pending", "pass", "fail", "unscanned")
MAX_PAGE = 200
# Reads for lists, search and the 1 s live poll leave the long colour analysis out (read it with colour.analysis.get)
LIGHT = {"analysis": 0}


def _collection():
    return get_db().inspections


def ensure_indexes() -> None:
    _collection().create_index([("triggeredAt", DESCENDING)])
    _collection().create_index([("vin", 1), ("triggeredAt", DESCENDING)])
    _collection().create_index([("status", 1), ("triggeredAt", DESCENDING)])


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)  # pymongo returns naive UTC datetimes
        return value.isoformat(timespec="milliseconds")
    return value


def serialize(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    data = {key: _iso(value) for key, value in doc.items() if key not in ("_id", "analysis")}
    data["id"] = str(doc["_id"])
    return data


def insert(doc: dict[str, Any]) -> None:
    _collection().insert_one(doc)


def set_image_saved(inspection_id: str, error: str | None) -> None:
    _collection().update_one(
        {"_id": inspection_id},
        {"$set": {"image.saved": error is None, "image.saveError": error}},
    )


def set_result(inspection_id: str, status: str, result: dict[str, Any]) -> None:
    """Store the colour check: `status` is "pass", "fail", or "unscanned"."""
    if status not in STATUSES:
        raise ValueError(f"Unknown inspection status {status!r}")
    _collection().update_one({"_id": inspection_id}, {"$set": {"status": status, "result": result}})


def update_expected(inspection_id: str, colour: str, finish: str, details: dict[str, Any]) -> None:
    """Keep the stored expected colour and TraceID details in sync after a re-check."""
    _collection().update_one(
        {"_id": inspection_id},
        {"$set": {"colour": colour, "finish": finish, "details": details}},
    )


def get(inspection_id: str) -> dict[str, Any] | None:
    return _collection().find_one({"_id": inspection_id}, LIGHT)


def latest() -> dict[str, Any] | None:
    return _collection().find_one(projection=LIGHT, sort=[("triggeredAt", DESCENDING)])


def recent(limit: int = 8) -> list[dict[str, Any]]:
    return list(_collection().find(projection=LIGHT, sort=[("triggeredAt", DESCENDING)]).limit(limit))


def _local_day_start(day: date) -> datetime:
    """Midnight of `day` on the station clock, in UTC."""
    return datetime.combine(day, time.min).astimezone().astimezone(timezone.utc)


def _counts(match: dict[str, Any]) -> dict[str, int]:
    counts = {"total": 0, **{status: 0 for status in STATUSES}}
    for row in _collection().aggregate([{"$match": match}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}]):
        if row["_id"] in counts:
            counts[row["_id"]] = row["n"]
        counts["total"] += row["n"]
    return counts


def today_counts() -> dict[str, int]:
    today = datetime.now().date()
    return _counts(
        {
            "triggeredAt": {
                "$gte": _local_day_start(today),
                "$lt": _local_day_start(today + timedelta(days=1)),
            }
        }
    )


def distinct_colours() -> list[str]:
    """All distinct detected colour names stored in `inspections.result.colour`, sorted."""
    raw = _collection().distinct("result.colour")
    return sorted({str(c).strip() for c in raw if isinstance(c, str) and c.strip()})


def _type_expr() -> dict[str, Any]:
    """Report type taken from the stored document.

    A record with `details.falseHood` true is "false hood". Every other record uses the
    position that was stored on the trigger (`details.position`, for example hood or roof).
    """
    position = {
        "$trim": {
            "input": {"$convert": {"input": "$details.position", "to": "string", "onError": "", "onNull": ""}},
        }
    }
    return {"$cond": {"if": {"$eq": ["$details.falseHood", True]}, "then": "false hood", "else": position}}


def distinct_models() -> list[str]:
    """Every vehicle model stored on an inspection, sorted."""
    raw = _collection().distinct("details.model")
    return sorted({str(item).strip() for item in raw if isinstance(item, str) and item.strip()}, key=str.casefold)


def distinct_types() -> list[str]:
    """Every type currently stored, sorted. Empty positions are left out."""
    found: set[str] = set()
    for row in _collection().aggregate([{"$project": {"type": _type_expr()}}, {"$group": {"_id": "$type"}}]):
        value = row.get("_id")
        if isinstance(value, str) and value.strip():
            found.add(value.strip())
    return sorted(found, key=str.casefold)


def search(
    from_day: date | None,
    to_day: date | None,
    status: str | None,
    vin: str | None,
    colour: str | None,
    offset: int,
    limit: int,
    panel_type: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Records between two station-local dates (both inclusive), newest first."""
    match: dict[str, Any] = {}
    window: dict[str, datetime] = {}
    if from_day:
        window["$gte"] = _local_day_start(from_day)
    if to_day:
        window["$lt"] = _local_day_start(to_day + timedelta(days=1))
    if window:
        match["triggeredAt"] = window
    if vin:
        match["vin"] = {"$regex": re.escape(vin.strip()), "$options": "i"}
    if colour and colour.strip():
        match["result.colour"] = colour.strip()
    if panel_type and panel_type.strip() and panel_type.strip().lower() != "all":
        match["$expr"] = {"$eq": [_type_expr(), panel_type.strip()]}
    if model and model.strip() and model.strip().lower() != "all":
        match["details.model"] = {"$regex": f"^{re.escape(model.strip())}$", "$options": "i"}

    if status in STATUSES:
        match["status"] = status
    counts = _counts(match)  # the tiles follow every applied filter, including result
    limit = max(1, min(limit, MAX_PAGE))
    cursor = _collection().find(match, LIGHT).sort("triggeredAt", DESCENDING).skip(max(0, offset)).limit(limit)
    items = [serialize(doc) for doc in cursor]
    matched = counts["total"]
    return {
        "items": items,
        "counts": counts,
        "matched": matched,
        "offset": offset,
        "limit": limit,
        "hasMore": offset + len(items) < matched,
        "colours": distinct_colours(),
        "types": distinct_types(),
        "models": distinct_models(),
    }
