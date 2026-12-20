"""One colour + pearl check of a frame: measure, identify, compare with the expected values.

Pure functions (no MongoDB, no files), used by the trigger hook, the Settings test panel and recheck.
"""

import base64
import math
import time
from dataclasses import asdict
from typing import Any

import cv2
import numpy as np

from app.services.colour import engine
from app.services.colour.masters import named

ANALYSIS_HEIGHT = 300
FINISH = {"pearl": "Pearl", "candy": "Candy"}

LEGEND = [
    {"id": key, "label": text, "colour": "#%02x%02x%02x" % (col[2], col[1], col[0])}
    for key, (text, col) in engine.VALIDITY_CLASSES.items()
]


def decode_image(data: bytes) -> np.ndarray:
    """BGR frame from the bytes of a BMP / PNG / JPG file."""
    frame = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("This file is not a readable image (use BMP, PNG or JPG)")
    return frame


def encode_jpeg(image: np.ndarray, quality: int = 85) -> bytes:
    ok, data = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return data.tobytes()


def data_url(image: np.ndarray | None) -> str | None:
    if image is None:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(encode_jpeg(image)).decode("ascii")


def _rounded(values: Any, digits: int = 2) -> list[float]:
    return [round(float(v), digits) for v in values]


def _hex(rgb: tuple) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in rgb)


def circle_pixels(frame: np.ndarray, es: engine.Settings, circle: tuple | None = None) -> tuple[int, int, int]:
    return tuple(int(v) for v in circle) if circle else engine.roi_pixels(frame.shape, es)  # type: ignore[return-value]


def lab_dict(lab: Any) -> dict[str, float]:
    return {"L": round(float(lab[0]), 2), "a": round(float(lab[1]), 2), "b": round(float(lab[2]), 2)}


def lch_dict(lab: Any) -> dict[str, float]:
    L, C, h = engine.lab_to_lch(lab)
    return {"L": round(L, 2), "C": round(C, 2), "h": round(h, 2)}


def delta_dict(sample: Any, reference: Any) -> dict[str, float]:
    return {key: round(float(value), 2) + 0.0 for key, value in engine.colour_deltas(sample, reference).items()}  # + 0.0: no "-0.0"


def master_ranking(lab: Any, masters: list[engine.Master], es: engine.Settings) -> list[dict[str, Any]]:
    """Every master colour against the measured Lab, nearest first, with all the differences (measured minus master)."""
    rows = []
    for master in masters:
        tolerance = master.tolerance if master.tolerance is not None else es.tolerance_de
        delta = delta_dict(lab, master.lab)
        rows.append({
            "id": master.id,
            "name": master.name,
            "lab": lab_dict(master.lab),
            "lch": lch_dict(master.lab),
            "hex": _hex(engine.lab_to_rgb8(np.asarray(master.lab, dtype=np.float64))),
            "tolerance": None if master.tolerance is None else round(float(master.tolerance), 2),
            "toleranceUsed": round(float(tolerance), 2),
            "deltaE00": delta["E00"],
            "dL": delta["L"],
            "dC": delta["C"],
            "dH": delta["H"],
            "dh": delta["h"],
            "within": delta["E00"] <= tolerance,
        })
    return sorted(rows, key=lambda row: row["deltaE00"])


def read_frame(
    frame: np.ndarray,
    es: engine.Settings,
    masters: list[engine.Master],
    circle: tuple | None = None,
    *,
    check_finish: bool = True,
) -> dict[str, Any]:
    """Multi-ROI colour + finish (Pearl/Candy for configured masters) check.

    Roof checks pass `check_finish=False`: they compare the paint colour only.
    """
    measurement = engine.measure_circle(frame, es, circle)
    match = engine.identify(masters, measurement, es)
    first = next((sp for sp in measurement.spots if sp.good), measurement.spots[0] if measurement.spots else None)
    cx, cy, r = (first.x, first.y, max(8, first.size // 2)) if first is not None else circle_pixels(frame, es, circle)
    ok = bool(measurement.ok)
    valid_rois = sum(1 for sp in measurement.spots if sp.good)
    total_rois = len(measurement.spots)
    check_finish = bool(check_finish) and ok and match.status in ("MATCH", "AMBIGUOUS") and engine.should_check_finish(match.name, es)
    pearl = bool(
        check_finish
        and engine.is_pearl_finish(
            0.0,
            float(measurement.density),
            es,
            density_fine=float(measurement.density_fine),
            noise_sigma=float(measurement.noise_sigma),
            lightness=float(measurement.lab[0]) if measurement.lab is not None else None,
        )
    )
    finish_text = FINISH["pearl" if pearl else "candy"] if check_finish else ""
    return {
        "measured": {
            "lab": lab_dict(measurement.lab),
            "lch": lch_dict(measurement.lab),
            "hex": _hex(measurement.rgb8),
            "rgb8": [int(v) for v in measurement.rgb8],
        } if ok else None,
        "ranking": master_ranking(measurement.lab, masters, es) if ok else [],
        "ok": ok,
        "message": measurement.message,
        "warning": measurement.warning,
        "circle": {"cx": cx, "cy": cy, "r": r},
        "rois": [
            {
                "x": sp.x,
                "y": sp.y,
                "size": sp.size,
                "good": sp.good,
                "reason": sp.reject_reason or "OK",
                "glarePct": round(sp.clipped_fraction * 100.0, 1),
                "fineFlakes": round(float(sp.sparkle.density_fine), 1),
                "coarseFlakes": round(float(sp.sparkle.density), 1),
                "noiseSigma": round(float(sp.sparkle.noise_sigma), 2),
                "lab": _rounded(sp.lab) if sp.lab is not None else None,
            }
            for sp in measurement.spots
        ],
        "validRoiCount": valid_rois,
        "totalRoiCount": total_rois,
        "minValidRois": int(es.min_valid_rois),
        "flakeDensityMin": float(es.finish_min_density),
        "sparkle": pearl if check_finish else None,
        "finish": finish_text,
        "finishChecked": check_finish,
        "flakeDensity": round(float(measurement.density), 2) if ok else None,
        "flakeDensityFine": round(float(measurement.density_fine), 2) if ok else None,
        "noiseSigma": round(float(measurement.noise_sigma), 2) if ok else None,
        "lab": _rounded(measurement.lab) if ok else None,
        "hex": _hex(measurement.rgb8) if ok else None,
        "match": {
            "status": match.status,
            "name": match.name,
            "deltaE": round(float(match.delta_e), 2),
            "tolerance": round(float(match.tolerance), 2),
            "candidates": [{"name": n, "deltaE": d} for n, d in match.candidates],
            "note": match.note,
        },
    }


def _mes_colour_matches(
    expected: str,
    derived: str,
    masters: list[engine.Master],
    expected_masters: list[engine.Master],
) -> bool:
    """True when the derived master is the MES colour, by name or by alias."""
    expected_key = expected.strip().lower()
    derived_key = (derived or "").strip().lower()
    if not expected_key or not derived_key:
        return False
    if expected_key == derived_key:
        return True
    if any(master.name == derived for master in expected_masters):
        return True
    for master in masters:
        names = {master.name.lower(), *(alias.lower() for alias in master.aliases)}
        if derived_key in names and expected_key in names:
            return True
    return False


def _white_expected(colour: str, finish: str, masters: list[engine.Master]) -> tuple[str, str]:
    """Pearl White / Candy White match the White master; the finish is Pearl or Candy."""
    key = " ".join(colour.strip().lower().split())
    inferred = ""
    if key in ("pearl white", "pearlwhite"):
        inferred = "Pearl"
    elif key in ("candy white", "candywhite"):
        inferred = "Candy"
    if inferred and not named(masters, colour):
        colour = "White"
        if finish.strip().lower() not in FINISH:
            finish = inferred
    elif inferred and finish.strip().lower() not in FINISH:
        finish = inferred
    return colour, finish


def _roof_colour_only(colour: str) -> str:
    """Roof paint is stored and compared without Pearl or Candy."""
    key = " ".join(colour.strip().lower().split())
    if key in ("pearl white", "pearlwhite", "candy white", "candywhite"):
        return "White"
    return colour.strip()


def evaluate(
    reading: dict[str, Any],
    expected: dict[str, Any] | None,
    masters: list[engine.Master],
    position: str = "hood",
) -> tuple[str, dict[str, Any]]:
    """`(status, result)` for an inspection. status is "pass" or "fail"; `result.reason` says why it failed."""
    expected = expected or {}
    roof = str(position or "").strip().lower() == "roof"
    shown_colour = str(expected.get("colour") or "").strip()
    if roof:
        shown_colour = _roof_colour_only(shown_colour) or shown_colour
    exp_colour, exp_finish = _white_expected(
        shown_colour,
        "" if roof else str(expected.get("finish") or "").strip(),
        masters,
    )
    if roof:
        exp_finish = ""
        reading = {**reading, "finish": "", "finishChecked": False, "sparkle": None}
    mes_error = str(expected.get("mesError") or "").strip()
    finish_known = (not roof) and exp_finish.lower() in FINISH
    colour_masters = named(masters, exp_colour)
    colour_known = bool(colour_masters)

    match_info = reading["match"]
    identified = match_info["status"] in ("MATCH", "AMBIGUOUS")
    name = match_info["name"] if identified else ""
    master_matched = bool(identified and reading["ok"])

    reasons: list[str] = []
    matches: dict[str, bool | None] = {"colour": None, "finish": None}
    if mes_error:
        reasons.append(mes_error)
    if not reading["ok"]:
        reasons.append(reading["message"] or "Not enough valid ROIs to read colour")
    else:
        if not identified:
            reasons.append(match_info["note"] or "No master colour within tolerance")
        white_check = "white" in exp_colour.lower() or "white" in (name or "").lower() or bool(reading.get("finishChecked"))
        if finish_known and white_check and not reading["finish"]:
            matches["finish"] = False
            reasons.append(f"Expected {FINISH[exp_finish.lower()]}, finish was not measured")
        elif finish_known and reading["finish"]:
            matches["finish"] = exp_finish.lower() == reading["finish"].lower()
            if not matches["finish"]:
                reasons.append(f"Expected {FINISH[exp_finish.lower()]}, measured {reading['finish']}")
        if not exp_colour:
            matches["colour"] = False
            reasons.append("Expected colour is missing")
        else:
            same = identified and _mes_colour_matches(exp_colour, name, masters, colour_masters)
            matches["colour"] = bool(same)
            if not same:
                measured = name or "no match"
                expected_name = shown_colour or (colour_masters[0].name if colour_masters else exp_colour)
                reasons.append(f"Expected {expected_name}, measured {measured}")

    status = "fail" if reasons else "pass"
    nearest = reading["ranking"][0] if reading.get("ranking") else None
    result: dict[str, Any] = {
        "measured": reading.get("measured"),
        "master": None if nearest is None else {
            key: nearest[key] for key in ("id", "name", "lab", "lch", "hex", "tolerance", "toleranceUsed", "within")
        },
        "delta": None if nearest is None else {
            "E00": nearest["deltaE00"], "L": nearest["dL"], "C": nearest["dC"], "H": nearest["dH"], "h": nearest["dh"],
        },
        "colour": name or ("No match" if reading["ok"] else ""),
        "finish": reading["finish"],
        "finishChecked": bool(reading.get("finishChecked")),
        "actualColour": reading["hex"] or "",
        "swatch": reading["hex"] or "",
        "sparkle": reading["sparkle"],
        "flakeDensity": reading.get("flakeDensity"),
        "flakeDensityFine": reading.get("flakeDensityFine"),
        "noiseSigma": reading.get("noiseSigma"),
        "flakeDensityMin": reading.get("flakeDensityMin"),
        "lab": reading["lab"],
        "deltaE": match_info["deltaE"] if reading["ok"] else None,
        "tolerance": match_info["tolerance"],
        "matchStatus": match_info["status"],
        "masterMatched": master_matched,
        "candidates": match_info["candidates"],
        "note": match_info["note"],
        "expected": {
            "colour": shown_colour or exp_colour,
            "finish": exp_finish,
            "colourKnown": colour_known,
            "finishKnown": finish_known,
        },
        "matches": matches,
        "valid": bool(reading["ok"]),
        "warning": reading["warning"],
        "reason": "; ".join(reasons),
        "rois": reading.get("rois") or [],
        "validRoiCount": int(reading.get("validRoiCount", 0)),
        "totalRoiCount": int(reading.get("totalRoiCount", 0)),
        "minValidRois": int(reading.get("minValidRois", 0)),
        "algorithmVersion": engine.ALGORITHM_VERSION,
    }
    return status, result


def images(frame: np.ndarray, es: engine.Settings, circle: tuple, size: int = 300) -> dict[str, np.ndarray | None]:
    """Paint, grain and validity pictures of the circle (BGR)."""
    paint, grain = engine.grain_images(frame, es, circle, size)
    return {"paint": paint, "grain": grain, "validity": engine.validity_image(frame, es, circle, size)}


def analysis_strip(frame: np.ndarray, es: engine.Settings, circle: tuple, height: int = ANALYSIS_HEIGHT) -> np.ndarray | None:
    """Paint | grain | validity side by side, labelled; stored with the inspection as its analysis image."""
    pics = images(frame, es, circle, height)
    parts = []
    for label, pic in (("Paint", pics["paint"]), ("Grain", pics["grain"]), ("Validity", pics["validity"])):
        if pic is None:
            return None
        pic = cv2.copyMakeBorder(pic, 26, 0, 0, 0, cv2.BORDER_CONSTANT, value=(34, 34, 34))
        cv2.putText(pic, label, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 235, 235), 1, cv2.LINE_AA)
        parts.append(cv2.copyMakeBorder(pic, 0, 0, 0, 4, cv2.BORDER_CONSTANT, value=(34, 34, 34)))
    width = max(p.shape[0] for p in parts)
    parts = [cv2.copyMakeBorder(p, 0, width - p.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(34, 34, 34)) for p in parts]
    return cv2.hconcat(parts)


def circle_crop(frame: np.ndarray, circle: tuple) -> np.ndarray | None:
    """The raw pixels of the circle's bounding box at full resolution (BGR), nothing drawn on it: stored as lossless PNG."""
    h, w = frame.shape[:2]
    cx, cy, r = (int(v) for v in circle)
    box = frame[max(0, cy - r) : min(h, cy + r + 1), max(0, cx - r) : min(w, cx + r + 1)]
    return box.copy() if box.size else None


def encode_png(image: np.ndarray) -> bytes:
    ok, data = cv2.imencode(".png", image, [int(cv2.IMWRITE_PNG_COMPRESSION), 3])
    if not ok:
        raise RuntimeError("PNG encoding failed")
    return data.tobytes()


PIXEL_CLASS_NAMES = {
    1: "usedForColourAndGrain",
    2: "usedBlueSaturated",
    3: "edgeMargin",
    4: "excludedGreenRedSaturated",
    5: "glare",
    6: "dark",
}


def plain(value: Any, digits: int = 3) -> Any:
    """Copy of `value` with numpy numbers turned into Python ones and floats rounded, so MongoDB and JSON accept it."""
    if isinstance(value, dict):
        return {str(k): plain(v, digits) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v, digits) for v in value]
    if isinstance(value, np.ndarray):
        return plain(value.tolist(), digits)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return round(number, digits) if math.isfinite(number) else None
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _texture_block(t: engine.Texture) -> dict[str, Any]:
    scales = (0.0, *engine.TEXTURE_SIGMAS)
    return {
        "pixels": int(t.n),
        "meanGrey": round(float(t.mean), 2),
        "grain": round(float(t.grain), 3),
        "kurtosis": round(float(t.kurtosis), 2),
        "lab": None if t.lab is None else lab_dict(t.lab),
        "bands": [{"scale": f"{a:g}-{b:g}", "std": round(float(v), 3)} for (a, b), v in zip(zip(scales, scales[1:]), t.bands)],
    }


def analysis_document(
    frame: np.ndarray,
    es: engine.Settings,
    masters: list[engine.Master],
    reading: dict[str, Any],
    status: str,
    result: dict[str, Any],
    expected: dict[str, Any] | None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Finalized multi-ROI colour & finish measurement stored in MongoDB (`inspections.analysis`)."""
    context = context or {}
    height, width = frame.shape[:2]
    image = context.get("image") or {}
    ranking = reading.get("ranking") or []
    match = reading["match"]
    measured = reading.get("measured")
    document: dict[str, Any] = {
        "vin": context.get("vin", ""),
        "position": context.get("position", ""),
        "source": context.get("source", ""),
        "status": status,
        "reason": result.get("reason", ""),
        "algorithmVersion": engine.ALGORITHM_VERSION,
        "frame": {
            "file": image.get("path", ""),
            "filename": image.get("filename", ""),
            "width": int(width),
            "height": int(height),
            "camera": context.get("camera"),
        },
        "measured": measured,
        "rois": reading.get("rois") or [],
        "roiSummary": {
            "validCount": int(reading.get("validRoiCount", 0)),
            "totalCount": int(reading.get("totalRoiCount", 0)),
            "minValidRois": int(es.min_valid_rois),
            "autoRoiAroundGlare": bool(es.auto_roi_around_glare),
            "roiSizePct": float(es.roi_size_pct),
        },
        "finish": {
            "value": reading.get("finish") or "",
            "checked": bool(reading.get("finishChecked")),
            "isPearl": reading.get("sparkle"),
            "coarseDensityPer10k": reading.get("flakeDensity"),
            "fineDensityPer10k": reading.get("flakeDensityFine"),
            "noiseSigma": reading.get("noiseSigma"),
            "finishMinDensity": float(es.finish_min_density),
            "finishMasters": str(es.finish_masters),
        },
        "match": {
            "status": match["status"],
            "name": match["name"],
            "deltaE": match["deltaE"],
            "tolerance": match["tolerance"],
            "note": match["note"],
            "ranking": ranking,
        },
        "evaluation": {
            "expected": result.get("expected"),
            "matches": result.get("matches"),
            "valid": result.get("valid"),
            "warning": result.get("warning", ""),
        },
        "settingsUsed": {
            "autoRoiAroundGlare": bool(es.auto_roi_around_glare),
            "roiCount": int(es.roi_count),
            "minValidRois": int(es.min_valid_rois),
            "roiSizePct": float(es.roi_size_pct),
            "glareThresh": int(es.glare_thresh),
            "darkThresh": int(es.dark_thresh),
            "maxGlarePct": float(es.max_glare_pct),
            "maxChromaStd": float(es.max_chroma_std),
            "toleranceDe": float(es.tolerance_de),
            "finishMasters": str(es.finish_masters),
            "finishMinDensity": float(es.finish_min_density),
            "srgbEncoded": bool(es.srgb_encoded),
            "manualRois": [{"cx": float(cx), "cy": float(cy)} for cx, cy in es.manual_rois],
        },
        "mastersUsed": [
            {"id": m.id, "name": m.name, "lab": lab_dict(m.lab), "tolerance": m.tolerance, "aliases": list(m.aliases), "appliesTo": m.applies_to}
            for m in masters
        ],
    }
    return plain(document)


def pick_colour(frame: np.ndarray, es: engine.Settings, x: int, y: int, r: int) -> dict[str, Any]:
    """Colour and grain of a circle at (x, y) in image pixels: what the colour picker returns."""
    measurement = engine.measure_circle(frame, es, (int(x), int(y), max(4, int(r))))
    if not measurement.ok:
        return {"ok": False, "message": measurement.message}
    return {
        "ok": True,
        "message": "",
        "lab": _rounded(measurement.lab),
        "hex": _hex(measurement.rgb8),
        "grain": round(float(measurement.grain), 3),
        "sparkle": bool(measurement.sparkle),
        "finish": FINISH["pearl" if measurement.sparkle else "candy"],
        "warning": measurement.warning,
    }


def timed(fn, *args, **kwargs):
    """(result, milliseconds)"""
    start = time.perf_counter()
    value = fn(*args, **kwargs)
    return value, int((time.perf_counter() - start) * 1000)
