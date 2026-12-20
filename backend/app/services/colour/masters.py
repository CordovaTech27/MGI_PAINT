"""Master colours in MongoDB (`colour_masters`). Only numbers are stored, never an image.

    {
      _id: ObjectId,
      name: "Ruby Red", nameKey: "ruby red",      # nameKey = lower case (lookup / sort); names need not be unique
      lab: [L, a, b], hex: "#7a1c26",              # measured values; never edited by hand
      active: true,                                # only active masters are used when identifying a colour
      appliesTo: "both",                           # hood | roof | both; missing/old documents count as both
      tolerance: null | 2.5,                       # overrides the global tolerance for this master
      aliases: ["RUBY RED", "RR01"],               # other names (e.g. from MES) for the same master
      samples: 1,
      createdAt, updatedAt, updatedBy
    }

A master is only a colour. Pearl / candy is measured separately (grain) and is not stored here.
The same display name may be used for different Lab / hex masters (for example two Whites).
Older documents that still have `kind` / `grain` are migrated by `ensure_indexes`.
"""

import threading
import time
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING

from app.database import get_db
from app.services.colour.engine import Master, lab_to_rgb8

RELOAD_SECONDS = 1.0
MAX_ALIASES = 20
APPLIES_TO = ("hood", "roof", "both")


class MasterError(ValueError):
    pass


def _collection():
    return get_db().colour_masters


def _merge_same_name_docs(docs: list[dict[str, Any]]) -> None:
    """Legacy migration only: keep the oldest kind/grain row and drop the rest."""
    if len(docs) < 2:
        return
    collection = _collection()
    keep, rest = docs[0], docs[1:]
    weights = [int(d.get("samples") or 1) for d in docs]
    total = sum(weights)
    lab = [sum(d["lab"][i] * w for d, w in zip(docs, weights)) / total for i in range(3)]
    aliases = list(keep.get("aliases") or [])
    for d in rest:
        for alias in [d["name"], *(d.get("aliases") or [])]:
            if alias.lower() != keep["name"].lower() and alias.lower() not in (a.lower() for a in aliases):
                aliases.append(alias)
    tolerance = next((d["tolerance"] for d in docs if d.get("tolerance") is not None), None)
    collection.update_one(
        {"_id": keep["_id"]},
        {"$set": {"lab": lab, "hex": _hex(lab), "samples": total, "aliases": aliases[:MAX_ALIASES], "tolerance": tolerance}},
    )
    collection.delete_many({"_id": {"$in": [d["_id"] for d in rest]}})


def _migrate_to_colour_only() -> None:
    """Masters used to be per pearl / candy. Merge same-name masters into one colour and drop `kind` / `grain`."""
    collection = _collection()
    if collection.count_documents({"$or": [{"kind": {"$exists": True}}, {"grain": {"$exists": True}}]}) == 0:
        return
    groups: dict[str, list[dict[str, Any]]] = {}
    for doc in collection.find().sort("createdAt", ASCENDING):
        groups.setdefault(doc["nameKey"], []).append(doc)
    for docs in groups.values():
        _merge_same_name_docs(docs)
    collection.update_many({}, {"$unset": {"kind": "", "grain": ""}})


def ensure_indexes() -> None:
    collection = _collection()
    for name in ("nameKey_1_kind_1", "nameKey_1"):
        try:
            collection.drop_index(name)
        except Exception:  # noqa: BLE001 - missing index is fine
            pass
    _migrate_to_colour_only()
    collection.update_many({"active": {"$exists": False}}, {"$set": {"active": True}})
    collection.update_many({"appliesTo": {"$exists": False}}, {"$set": {"appliesTo": "both"}})
    # Non-unique: the same name may map to different Lab / hex masters.
    collection.create_index([("nameKey", ASCENDING)], unique=False, name="nameKey_1")


def _hex(lab: list[float]) -> str:
    r, g, b = lab_to_rgb8(lab)
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat(timespec="milliseconds")
    return value


def _applies_to(value: Any) -> str:
    text = str(value or "both").strip().lower()
    return text if text in APPLIES_TO else "both"


def serialize(doc: dict[str, Any]) -> dict[str, Any]:
    data = {key: _iso(value) for key, value in doc.items() if key not in ("_id", "nameKey")}
    data["id"] = str(doc["_id"])
    data["active"] = bool(doc.get("active", True))  # documents from before the flag are active
    data["appliesTo"] = _applies_to(doc.get("appliesTo"))
    return data


def _object_id(master_id: str) -> ObjectId:
    try:
        return ObjectId(master_id)
    except (InvalidId, TypeError) as exc:
        raise MasterError("Master colour not found") from exc


def _clean(values: dict[str, Any]) -> dict[str, Any]:
    """Validated fields of a master; raises MasterError with a message for the operator."""
    name = str(values.get("name") or "").strip()
    if not name:
        raise MasterError("Enter a name for the colour")
    if len(name) > 60:
        raise MasterError("Name must be 60 characters or less")
    try:
        lab = [float(v) for v in values.get("lab") or []]
    except (TypeError, ValueError) as exc:
        raise MasterError("Lab must be three numbers") from exc
    if len(lab) != 3 or any(v != v for v in lab):
        raise MasterError("Lab must be three numbers")
    if not 0 <= lab[0] <= 100 or any(abs(v) > 128 for v in lab[1:]):
        raise MasterError("Lab out of range (L 0-100, a and b -128 to 128)")
    tolerance = values.get("tolerance")
    if tolerance in (None, ""):
        tolerance = None
    else:
        try:
            tolerance = float(tolerance)
        except (TypeError, ValueError) as exc:
            raise MasterError("Tolerance must be a number or empty") from exc
        if not 0.5 <= tolerance <= 15:
            raise MasterError("Tolerance must be between 0.5 and 15")
    raw_aliases = values.get("aliases") or []
    if isinstance(raw_aliases, str):
        raw_aliases = raw_aliases.split(",")
    aliases: list[str] = []
    for alias in raw_aliases:
        alias = str(alias).strip()
        if alias and alias.lower() != name.lower() and alias.lower() not in (a.lower() for a in aliases):
            aliases.append(alias[:60])
    if len(aliases) > MAX_ALIASES:
        raise MasterError(f"At most {MAX_ALIASES} aliases")
    applies = str(values.get("appliesTo") or "both").strip().lower()
    if applies not in APPLIES_TO:
        raise MasterError("Used for must be Hood, Roof, or Both")
    return {
        "name": name,
        "nameKey": name.lower(),
        "lab": lab,
        "hex": _hex(lab),
        "tolerance": tolerance,
        "aliases": aliases,
        "active": bool(values.get("active", True)),
        "appliesTo": applies,
    }


def list_masters() -> list[dict[str, Any]]:
    cursor = _collection().find().sort([("nameKey", ASCENDING)])
    return [serialize(doc) for doc in cursor]


def get(master_id: str) -> dict[str, Any] | None:
    return _collection().find_one({"_id": _object_id(master_id)})


def create(values: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Add a master. The same name may be used again when Lab / hex differ."""
    clean = _clean(values)
    now = datetime.now(timezone.utc)
    doc = {**clean, "samples": 1, "createdAt": now, "updatedAt": now, "updatedBy": user_id}
    _collection().insert_one(doc)
    invalidate()
    return serialize(doc)


def update(master_id: str, values: dict[str, Any], user_id: str) -> dict[str, Any]:
    existing = get(master_id)
    if existing is None:
        raise MasterError("Master colour not found")
    values = {key: value for key, value in values.items() if key not in ("lab", "hex")}  # measured, not editable
    clean = _clean({**existing, **values})
    changes = {**clean, "updatedAt": datetime.now(timezone.utc), "updatedBy": user_id}
    _collection().update_one({"_id": existing["_id"]}, {"$set": changes})
    invalidate()
    return serialize({**existing, **changes})


def delete(master_id: str) -> None:
    if _collection().delete_one({"_id": _object_id(master_id)}).deleted_count == 0:
        raise MasterError("Master colour not found")
    invalidate()


def _to_engine(doc: dict[str, Any]) -> Master:
    return Master(
        name=doc["name"],
        lab=[float(v) for v in doc["lab"]],
        tolerance=doc.get("tolerance"),
        aliases=list(doc.get("aliases") or []),
        id=str(doc["_id"]),
        applies_to=_applies_to(doc.get("appliesTo")),
    )


_lock = threading.Lock()
_cache: tuple[float, list[Master]] | None = None


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def current_masters() -> list[Master]:
    """Masters for the live pipeline, re-read from MongoDB at most once a second."""
    global _cache
    now = time.monotonic()
    with _lock:
        if _cache is not None and now - _cache[0] < RELOAD_SECONDS:
            return _cache[1]
    try:
        masters = [_to_engine(doc) for doc in _collection().find() if doc.get("active", True)]  # inactive ones never count
    except RuntimeError:
        masters = []
    with _lock:
        _cache = (now, masters)
    return masters


def masters_for_position(library: list[Master], position: str) -> list[Master]:
    """Active masters that apply to this inspection position. Both is used on hood and roof."""
    pos = position if position in ("hood", "roof") else "hood"
    return [master for master in library if (master.applies_to or "both") in ("both", pos)]


def named(masters: list[Master], text: str | None) -> list[Master]:
    """The master whose name or alias is `text` (case-insensitive), as a list (empty when unknown)."""
    key = (text or "").strip().lower()
    if not key:
        return []
    return [m for m in masters if m.name.lower() == key or any(alias.lower() == key for alias in m.aliases)]
