"""TraceID colour reference in MongoDB.

Colour digits are configurable (1 to 8 positions). Default is digits 15 and 16:

    ABBE2510A06384SB000B
                  ^^
                  15 16  →  SB  →  Starry Black

Mappings live in `trace_colours`. Digit positions live in `settings` `_id: traceid_reference`.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING

from app.database import get_db

REFERENCE_ID = "traceid_reference"
DEFAULT_SAMPLE = "ABBE2510A06384SB000B"
DEFAULT_DIGITS = [15, 16]
DEFAULT_MODEL_DIGITS = [3, 4]
MAX_DIGITS = 8
_CODE_RE = re.compile(r"^[A-Z0-9]{1,8}$")

DEFAULT_CODES = {
    "TG": "Turquoise green",
    "PW": "Pearl White",
    "SB": "Starry Black",
    "AS": "Aurora Silver",
    "PB": "Pearl White",
    "CW": "Candy White",
}
DEFAULT_DUAL_TONE = {"PB"}
DUAL_TONE_ROOF_COLOUR = "Starry Black"
WHITE_MASTER = "White"
_WHITE_NAMES = {
    "pearl white": "Pearl",
    "pearlwhite": "Pearl",
    "candy white": "Candy",
    "candywhite": "Candy",
}


class TraceColourError(ValueError):
    pass


def _collection():
    return get_db().trace_colours


def _clean_trace(raw: str) -> str:
    cleaned = re.sub(r"[\s\-]", "", str(raw or "").strip().upper())
    if cleaned.startswith("*") and cleaned.endswith("*") and len(cleaned) > 2:
        cleaned = cleaned[1:-1]
    return cleaned


def default_reference() -> dict[str, Any]:
    return {
        "sampleTraceId": DEFAULT_SAMPLE,
        "digits": list(DEFAULT_DIGITS),
        "modelDigits": list(DEFAULT_MODEL_DIGITS),
    }


def normalize_digits(raw: Any) -> list[int]:
    if not isinstance(raw, list) or not raw:
        return list(DEFAULT_DIGITS)
    digits: list[int] = []
    for item in raw:
        try:
            value = int(item)
        except (TypeError, ValueError) as exc:
            raise TraceColourError("Digit numbers must be whole numbers") from exc
        if value < 1:
            raise TraceColourError("Digit numbers start at 1")
        if value in digits:
            raise TraceColourError("Each digit number can be used only once")
        digits.append(value)
    if not 1 <= len(digits) <= MAX_DIGITS:
        raise TraceColourError(f"Use 1 to {MAX_DIGITS} digit numbers")
    return digits


def read_reference() -> dict[str, Any]:
    try:
        doc = get_db().settings.find_one({"_id": REFERENCE_ID})
    except Exception:
        doc = None
    data = default_reference()
    if not doc:
        return data
    sample = _clean_trace(str(doc.get("sampleTraceId") or data["sampleTraceId"])) or data["sampleTraceId"]
    try:
        digits = normalize_digits(doc.get("digits"))
    except TraceColourError:
        digits = list(DEFAULT_DIGITS)
    try:
        model_digits = normalize_digits(doc.get("modelDigits")) if doc.get("modelDigits") else list(DEFAULT_MODEL_DIGITS)
    except TraceColourError:
        model_digits = list(DEFAULT_MODEL_DIGITS)
    return {"sampleTraceId": sample, "digits": digits, "modelDigits": model_digits}


def save_reference(
    sample_trace_id: str,
    digits: Any,
    user_id: str,
    model_digits: Any = None,
) -> dict[str, Any]:
    current = read_reference()
    sample = _clean_trace(sample_trace_id) or current["sampleTraceId"] or DEFAULT_SAMPLE
    clean_digits = normalize_digits(digits) if digits else list(current["digits"])
    clean_model = normalize_digits(model_digits) if model_digits is not None else list(current["modelDigits"])
    if any(pos > len(sample) for pos in [*clean_digits, *clean_model]):
        raise TraceColourError("A digit number is past the end of the reference TraceID")
    stored = {
        "sampleTraceId": sample,
        "digits": clean_digits,
        "modelDigits": clean_model,
        "updatedAt": datetime.now(timezone.utc),
        "updatedBy": user_id,
    }
    get_db().settings.update_one({"_id": REFERENCE_ID}, {"$set": stored}, upsert=True)
    return {"sampleTraceId": sample, "digits": clean_digits, "modelDigits": clean_model}


def colour_code(raw: str, digits: list[int] | None = None) -> str:
    """Return the colour code from a TraceID using the configured digit positions."""
    cleaned = _clean_trace(raw)
    if not cleaned:
        return ""
    positions = digits if digits is not None else read_reference()["digits"]
    if _CODE_RE.fullmatch(cleaned) and len(cleaned) == len(positions):
        return cleaned
    chars: list[str] = []
    for pos in positions:
        if pos < 1 or pos > len(cleaned):
            return ""
        chars.append(cleaned[pos - 1])
    code = "".join(chars)
    return code if _CODE_RE.fullmatch(code) else ""


def ensure_indexes() -> None:
    collection = _collection()
    try:
        migrate_to_codes()
        seed_default_codes()
        migrate_dual_tone()
        migrate_white_finishes()
        if get_db().settings.find_one({"_id": REFERENCE_ID}) is None:
            save_reference(DEFAULT_SAMPLE, DEFAULT_DIGITS, "system")
        collection.create_index([("codeKey", ASCENDING)], unique=True)
    except Exception as exc:
        print(f"Could not index TraceID colours: {exc}", flush=True)


def migrate_to_codes() -> None:
    collection = _collection()
    docs = list(collection.find())
    if not docs:
        return
    digits = read_reference()["digits"]
    keep: dict[str, dict[str, Any]] = {}
    drop_ids = []
    for doc in docs:
        raw = str(doc.get("code") or doc.get("traceId") or "")
        code = colour_code(raw, digits)
        if not code:
            drop_ids.append(doc["_id"])
            continue
        if code not in keep:
            keep[code] = doc
        else:
            drop_ids.append(doc["_id"])
    if drop_ids:
        collection.delete_many({"_id": {"$in": drop_ids}})
    now = datetime.now(timezone.utc)
    reference = read_reference()
    for code, doc in keep.items():
        collection.update_one(
            {"_id": doc["_id"]},
            {
                "$set": {
                    "code": code,
                    "codeKey": code.lower(),
                    "traceId": code,
                    "traceKey": code.lower(),
                    "sampleTraceId": str(doc.get("sampleTraceId") or reference["sampleTraceId"]),
                    "digits": list(doc.get("digits") or reference["digits"]),
                    "colour": str(doc.get("colour") or DEFAULT_CODES.get(code) or "").strip(),
                    "dualTone": bool(doc.get("dualTone")) or code in DEFAULT_DUAL_TONE,
                    "roofColour": str(doc.get("roofColour") or "").strip()
                    or (DUAL_TONE_ROOF_COLOUR if (bool(doc.get("dualTone")) or code in DEFAULT_DUAL_TONE) else ""),
                    "updatedAt": doc.get("updatedAt") or now,
                }
            },
        )


def migrate_dual_tone() -> None:
    collection = _collection()
    for doc in collection.find():
        code = str(doc.get("code") or doc.get("traceId") or "")
        colour = str(doc.get("colour") or "").strip()
        dual = bool(doc.get("dualTone")) or code in DEFAULT_DUAL_TONE or "black roof" in colour.lower()
        changes: dict[str, Any] = {}
        if bool(doc.get("dualTone")) != dual:
            changes["dualTone"] = dual
        if dual and "black roof" in colour.lower():
            body = colour.split("+")[0].strip()
            changes["colour"] = body or DEFAULT_CODES.get(code, colour)
        if dual and not str(doc.get("roofColour") or "").strip():
            changes["roofColour"] = DUAL_TONE_ROOF_COLOUR
        if changes:
            collection.update_one({"_id": doc["_id"]}, {"$set": changes})


def split_white_name(raw: str) -> tuple[str, str] | None:
    """Pearl White / Candy White → (White, Pearl|Candy)."""
    key = " ".join(str(raw or "").strip().lower().split())
    finish = _WHITE_NAMES.get(key) or _WHITE_NAMES.get(key.replace(" ", ""))
    if not finish:
        return None
    return WHITE_MASTER, finish


def plain_white(name: str) -> bool:
    """True for a master colour that still needs a Pearl or Candy choice."""
    key = str(name or "").strip().lower()
    return bool(key) and "white" in key and "pearl" not in key and "candy" not in key


def normalize_finish(raw: str) -> str:
    key = str(raw or "").strip().lower()
    if key == "pearl":
        return "Pearl"
    if key == "candy":
        return "Candy"
    return ""


def display_paint(colour: str, finish: str = "") -> str:
    """Operator-facing name. White + Pearl is shown as Pearl White."""
    base = str(colour or "").strip()
    chosen = normalize_finish(finish)
    split = split_white_name(base)
    if split:
        base, chosen = split[0], chosen or split[1]
    if chosen and plain_white(base):
        return f"{chosen} White" if base.lower() == "white" else f"{chosen} {base}"
    return str(colour or "").strip()


def paint_parts(colour: str, finish: str = "", *, required: bool = False) -> tuple[str, str]:
    """Master colour and Pearl/Candy finish. White must choose a finish when saving."""
    raw = str(colour or "").strip()
    chosen = normalize_finish(finish)
    split = split_white_name(raw)
    if split:
        names = {name.lower() for name in list_colour_names()}
        if split[0].lower() in names or raw.lower() not in names:
            raw = split[0]
        chosen = chosen or split[1]
    elif plain_white(raw):
        if not chosen and required:
            raise TraceColourError("Choose Pearl White or Candy White")
    else:
        chosen = ""
    if plain_white(raw) and required and not chosen:
        raise TraceColourError("Choose Pearl White or Candy White")
    return raw, chosen


def migrate_white_finishes() -> None:
    """Older rows stored Pearl White / Candy White as the colour name."""
    collection = _collection()
    for doc in collection.find():
        colour, finish = paint_parts(str(doc.get("colour") or ""), str(doc.get("finish") or ""))
        changes: dict[str, Any] = {}
        if colour and colour != str(doc.get("colour") or "").strip():
            changes["colour"] = colour
        if finish != normalize_finish(str(doc.get("finish") or "")):
            changes["finish"] = finish
        if bool(doc.get("dualTone")):
            roof, roof_finish = paint_parts(str(doc.get("roofColour") or ""), str(doc.get("roofFinish") or ""))
            if roof and roof != str(doc.get("roofColour") or "").strip():
                changes["roofColour"] = roof
            if roof_finish != normalize_finish(str(doc.get("roofFinish") or "")):
                changes["roofFinish"] = roof_finish
        elif doc.get("roofFinish"):
            changes["roofFinish"] = ""
        if changes:
            collection.update_one({"_id": doc["_id"]}, {"$set": changes})


def seed_default_codes() -> None:
    collection = _collection()
    now = datetime.now(timezone.utc)
    reference = read_reference()
    for code, colour in DEFAULT_CODES.items():
        if collection.find_one({"codeKey": code.lower()}):
            continue
        collection.insert_one(
            {
                "code": code,
                "codeKey": code.lower(),
                "traceId": code,
                "traceKey": code.lower(),
                "sampleTraceId": reference["sampleTraceId"],
                "digits": list(reference["digits"]),
                "colour": paint_parts(colour)[0],
                "finish": paint_parts(colour)[1],
                "dualTone": code in DEFAULT_DUAL_TONE,
                "roofColour": DUAL_TONE_ROOF_COLOUR if code in DEFAULT_DUAL_TONE else "",
                "roofFinish": "",
                "active": True,
                "updatedAt": now,
                "updatedBy": "system",
            }
        )


def _serialize(doc: dict[str, Any]) -> dict[str, Any]:
    updated = doc.get("updatedAt")
    if isinstance(updated, datetime):
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        updated = updated.isoformat()
    code = str(doc.get("code") or doc.get("traceId") or "")
    digits = doc.get("digits") if isinstance(doc.get("digits"), list) else read_reference()["digits"]
    colour, finish = paint_parts(str(doc.get("colour") or ""), str(doc.get("finish") or ""))
    dual = bool(doc.get("dualTone"))
    roof_raw = str(doc.get("roofColour") or (DUAL_TONE_ROOF_COLOUR if dual else ""))
    roof, _roof_finish = paint_parts(roof_raw, str(doc.get("roofFinish") or "")) if dual else ("", "")
    return {
        "id": str(doc["_id"]),
        "code": code,
        "traceId": code,
        "sampleTraceId": str(doc.get("sampleTraceId") or ""),
        "digits": [int(item) for item in digits],
        "colour": colour,
        "finish": finish,
        "displayColour": display_paint(colour, finish),
        "dualTone": dual,
        "roofColour": roof,
        "roofFinish": "",
        "displayRoofColour": roof if dual else "",
        "active": doc.get("active") is not False,
        "updatedAt": updated,
    }


def list_colour_names() -> list[str]:
    names: set[str] = set()
    try:
        for doc in get_db().colour_masters.find({"active": {"$ne": False}}, {"name": 1}):
            name = str(doc.get("name") or "").strip()
            if name:
                names.add(name)
    except Exception:
        pass
    return sorted(names, key=str.lower)


def list_mappings() -> list[dict[str, Any]]:
    docs = list(_collection().find().sort("codeKey", ASCENDING))
    return [_serialize(doc) for doc in docs]


def _mapping_for(trace_id: str) -> dict[str, Any] | None:
    code = colour_code(trace_id)
    if not code:
        return None
    return _collection().find_one({"codeKey": code.lower()})


def _mapping_active(doc: dict[str, Any] | None) -> bool:
    return bool(doc) and doc.get("active") is not False


def mapping_active_for(trace_id: str) -> bool | None:
    """True/False when a mapping exists. None when the colour code is not in Reference."""
    try:
        doc = _mapping_for(trace_id)
    except Exception:
        return None
    if doc is None:
        return None
    return _mapping_active(doc)


def colour_error_for(trace_id: str) -> str:
    try:
        code = colour_code(trace_id)
    except Exception:
        code = ""
    if mapping_active_for(trace_id) is False:
        return f"TraceID reference {code} is inactive" if code else "TraceID reference is inactive"
    if not code:
        return f"No colour code in TraceID {trace_id}"
    return f"No colour mapped for code {code}"


def _mapped_paint(trace_id: str) -> tuple[str, str]:
    doc = _mapping_for(trace_id)
    if doc:
        if not _mapping_active(doc):
            return "", ""
        return paint_parts(str(doc.get("colour") or ""), str(doc.get("finish") or ""))
    code = colour_code(trace_id)
    return paint_parts(DEFAULT_CODES.get(code, ""))


def colour_for(trace_id: str) -> str:
    code = colour_code(trace_id)
    if not code:
        return ""
    colour, finish = _mapped_paint(trace_id)
    return display_paint(colour, finish)


def finish_for(trace_id: str) -> str:
    if not colour_code(trace_id):
        return ""
    try:
        return _mapped_paint(trace_id)[1]
    except Exception:
        return ""


def dual_tone_for(trace_id: str) -> bool:
    doc = _mapping_for(trace_id)
    if doc is not None:
        if not _mapping_active(doc):
            return False
        return bool(doc.get("dualTone"))
    code = colour_code(trace_id)
    return code in DEFAULT_DUAL_TONE


def roof_colour_for(trace_id: str) -> str:
    """Dual tone uses the configured rooftop colour. Roof checks compare the paint colour only."""
    if dual_tone_for(trace_id):
        colour, _finish = _mapped_roof(trace_id)
        return colour
    return ""


def _mapped_roof(trace_id: str) -> tuple[str, str]:
    doc = _mapping_for(trace_id)
    if doc:
        stored = str(doc.get("roofColour") or "").strip() or DUAL_TONE_ROOF_COLOUR
        return paint_parts(stored, str(doc.get("roofFinish") or ""))
    return DUAL_TONE_ROOF_COLOUR, ""


def roof_finish_for(trace_id: str) -> str:
    if not dual_tone_for(trace_id):
        return ""
    try:
        return _mapped_roof(trace_id)[1]
    except Exception:
        return ""


def _clean_roof_colour(dual_tone: bool, roof_colour: str, roof_finish: str = "") -> tuple[str, str]:
    if not dual_tone:
        return "", ""
    cleaned = str(roof_colour or "").strip() or DUAL_TONE_ROOF_COLOUR
    if len(cleaned) > 80:
        raise TraceColourError("Roof colour must be 80 characters or less")
    colour, _finish = paint_parts(cleaned, roof_finish, required=False)
    return colour, ""


def _clean(raw: str, colour: str, digits: list[int] | None = None) -> tuple[str, str, str]:
    positions = digits if digits is not None else read_reference()["digits"]
    code = colour_code(raw, positions)
    cleaned_colour = str(colour or "").strip()
    if not code:
        raise TraceColourError("Enter a TraceID that contains the configured colour digits")
    if not cleaned_colour:
        raise TraceColourError("Enter a colour")
    if len(cleaned_colour) > 80:
        raise TraceColourError("Colour must be 80 characters or less")
    return code, code.lower(), cleaned_colour


def create(
    raw: str,
    colour: str,
    user_id: str,
    sample_trace_id: str = "",
    digits: Any = None,
    dual_tone: bool = False,
    roof_colour: str = "",
    finish: str = "",
    roof_finish: str = "",
    active: bool = True,
) -> dict[str, Any]:
    reference = read_reference()
    positions = normalize_digits(digits) if digits else reference["digits"]
    sample = _clean_trace(sample_trace_id or raw) or reference["sampleTraceId"]
    code, key, cleaned_colour = _clean(raw or sample, colour, positions)
    cleaned_colour, cleaned_finish = paint_parts(cleaned_colour, finish, required=True)
    roof, roof_chosen = _clean_roof_colour(bool(dual_tone), roof_colour, roof_finish)
    if _collection().find_one({"codeKey": key}):
        raise TraceColourError(f"Colour code {code} already has a colour")
    now = datetime.now(timezone.utc)
    doc = {
        "code": code,
        "codeKey": key,
        "traceId": code,
        "traceKey": key,
        "sampleTraceId": sample,
        "digits": positions,
        "colour": cleaned_colour,
        "finish": cleaned_finish,
        "dualTone": bool(dual_tone),
        "roofColour": roof,
        "roofFinish": roof_chosen,
        "active": bool(active),
        "updatedAt": now,
        "updatedBy": user_id,
    }
    result = _collection().insert_one(doc)
    doc["_id"] = result.inserted_id
    save_reference(sample, positions, user_id)
    return _serialize(doc)


def update(
    mapping_id: str,
    raw: str,
    colour: str,
    user_id: str,
    sample_trace_id: str = "",
    digits: Any = None,
    dual_tone: bool | None = None,
    roof_colour: str | None = None,
    finish: str | None = None,
    roof_finish: str | None = None,
    active: bool | None = None,
) -> dict[str, Any]:
    try:
        object_id = ObjectId(mapping_id)
    except (InvalidId, TypeError) as exc:
        raise TraceColourError("Colour mapping not found") from exc
    existing = _collection().find_one({"_id": object_id})
    if existing is None:
        raise TraceColourError("Colour mapping not found")
    reference = read_reference()
    positions = normalize_digits(digits) if digits else list(existing.get("digits") or reference["digits"])
    sample = _clean_trace(sample_trace_id or raw) or str(existing.get("sampleTraceId") or reference["sampleTraceId"])
    code, key, cleaned_colour = _clean(raw or sample, colour, positions)
    cleaned_colour, cleaned_finish = paint_parts(
        cleaned_colour,
        str(existing.get("finish") or "") if finish is None else finish,
        required=True,
    )
    dual = bool(existing.get("dualTone")) if dual_tone is None else bool(dual_tone)
    roof, roof_chosen = _clean_roof_colour(
        dual,
        str(existing.get("roofColour") or "") if roof_colour is None else roof_colour,
        str(existing.get("roofFinish") or "") if roof_finish is None else roof_finish,
    )
    clash = _collection().find_one({"codeKey": key, "_id": {"$ne": object_id}})
    if clash:
        raise TraceColourError(f"Colour code {code} already has a colour")
    changes = {
        "code": code,
        "codeKey": key,
        "traceId": code,
        "traceKey": key,
        "sampleTraceId": sample,
        "digits": positions,
        "colour": cleaned_colour,
        "finish": cleaned_finish,
        "dualTone": dual,
        "roofColour": roof,
        "roofFinish": roof_chosen,
        "active": existing.get("active") is not False if active is None else bool(active),
        "updatedAt": datetime.now(timezone.utc),
        "updatedBy": user_id,
    }
    _collection().update_one({"_id": object_id}, {"$set": changes})
    save_reference(sample, positions, user_id)
    return _serialize({**existing, **changes})


def set_active(mapping_id: str, active: bool, user_id: str) -> dict[str, Any]:
    try:
        object_id = ObjectId(mapping_id)
    except (InvalidId, TypeError) as exc:
        raise TraceColourError("Colour mapping not found") from exc
    existing = _collection().find_one({"_id": object_id})
    if existing is None:
        raise TraceColourError("Colour mapping not found")
    changes = {
        "active": bool(active),
        "updatedAt": datetime.now(timezone.utc),
        "updatedBy": user_id,
    }
    _collection().update_one({"_id": object_id}, {"$set": changes})
    return _serialize({**existing, **changes})


def delete(mapping_id: str) -> None:
    try:
        object_id = ObjectId(mapping_id)
    except (InvalidId, TypeError) as exc:
        raise TraceColourError("Colour mapping not found") from exc
    if _collection().delete_one({"_id": object_id}).deleted_count == 0:
        raise TraceColourError("Colour mapping not found")
