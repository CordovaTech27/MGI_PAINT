"""Colour and pearl identification: settings, master colours, the Settings test panel, recheck.

Reading is open to every signed-in user; changing settings or masters needs an admin, like all other settings.
Test images (uploaded or the live frame) are kept in memory only (see services/colour/samples.py).
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.auth import get_current_user, get_user_header_or_query, require_admin
from app.services import inspections
from app.services.camera_feed import capture_frame
from app.services.colour import analysis as colour_analysis
from app.services.colour import check, engine, masters, samples
from app.services.colour.hook import apply_skip_outcome, run_check, store_analysis
from app.services.colour.settings import (
    POSITIONS,
    default_colour_settings,
    engine_settings,
    merge_colour_settings,
    read_colour_settings,
    save_colour_settings,
    serialize_colour_settings,
    validate_colour_settings,
)
from app.services import model_roi as model_roi_store
from app.services.traceid import refresh_stored_inspection

router = APIRouter(tags=["colour"])

MAX_UPLOAD_BYTES = 80 * 1024 * 1024
PREVIEW_MAX_SIDE = 1600


def _bad(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": message})


def _not_found(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"error": message})


# ---------------------------------------------------------------- settings


class CircleUpdate(BaseModel):
    cx: float | None = None
    cy: float | None = None
    r: float | None = None
    anchorToLight: bool | None = None
    lightDx: float | None = None
    lightDy: float | None = None


class ManualRoiPoint(BaseModel):
    cx: float
    cy: float


class ColourSettingsUpdate(BaseModel):
    """Only the fields sent are changed."""

    circles: dict[Literal["hood", "roof"], CircleUpdate] | None = None
    autoRoiAroundGlare: bool | None = None
    manualRois: list[ManualRoiPoint] | None = None
    glareThresh: int | None = None
    darkThresh: int | None = None
    maxGlarePct: float | None = None
    roiSizePct: float | None = None
    toleranceDe: float | None = None
    roiCount: int | None = None
    minValidRois: int | None = None
    maxChromaStd: float | None = None
    finishMasters: str | None = None
    finishMinDensity: float | None = None
    srgbEncoded: bool | None = None


def _merged(draft: ColourSettingsUpdate | None) -> dict[str, Any]:
    """Saved settings with a draft laid over them (the draft is not saved); raises 400 when it is invalid."""
    base = read_colour_settings()
    if draft is None:
        return base
    merged = serialize_colour_settings(merge_colour_settings(base, draft.model_dump(exclude_none=True)))
    error = validate_colour_settings(merged)
    if error:
        raise _bad(error)
    return merged


@router.get("/api/settings/colour")
def get_colour_settings(_user: dict = Depends(get_current_user)):
    return read_colour_settings()


@router.put("/api/settings/colour")
def update_colour_settings(body: ColourSettingsUpdate, admin: dict = Depends(require_admin)):
    merged = _merged(body)
    return save_colour_settings(merged, {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]})


@router.post("/api/settings/colour/reset")
def reset_colour_settings(admin: dict = Depends(require_admin)):
    return save_colour_settings(default_colour_settings(), {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]})


# ---------------------------------------------------------------- model ROI (saved for MES; live checks still use colour circles)


class ModelCircleUpdate(BaseModel):
    cx: float | None = None
    cy: float | None = None
    r: float | None = None


class ModelRoiEntryUpdate(BaseModel):
    useDefault: bool | None = None
    circles: dict[Literal["hood", "roof"], ModelCircleUpdate] | None = None


class ModelRoiUpdate(BaseModel):
    default: dict[Literal["hood", "roof"], ModelCircleUpdate] | None = None
    models: dict[str, ModelRoiEntryUpdate] | None = None


@router.get("/api/settings/model-roi")
def get_model_roi(_user: dict = Depends(get_current_user)):
    return model_roi_store.read_model_roi()


@router.put("/api/settings/model-roi")
def update_model_roi(body: ModelRoiUpdate, admin: dict = Depends(require_admin)):
    base = model_roi_store.read_model_roi()
    merged = model_roi_store.merge_model_roi(base, body.model_dump(exclude_none=True))
    error = model_roi_store.validate_model_roi(merged)
    if error:
        raise _bad(error)
    return model_roi_store.save_model_roi(
        merged, {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]}
    )


# ---------------------------------------------------------------- masters


class MasterBody(BaseModel):
    name: str = Field(max_length=60)
    lab: list[float]
    tolerance: float | None = None
    aliases: list[str] = []
    active: bool = True
    appliesTo: Literal["hood", "roof", "both"] = "both"


class MasterUpdate(BaseModel):
    """Lab and hex are measured values and cannot be changed here."""

    name: str | None = Field(default=None, max_length=60)
    active: bool | None = None
    tolerance: float | None = None
    aliases: list[str] | None = None
    appliesTo: Literal["hood", "roof", "both"] | None = None


@router.get("/api/colour/masters")
def list_master_colours(_user: dict = Depends(get_current_user)):
    return {"masters": masters.list_masters()}


@router.post("/api/colour/masters", status_code=status.HTTP_201_CREATED)
def create_master_colour(body: MasterBody, admin: dict = Depends(require_admin)):
    try:
        return masters.create(body.model_dump(), admin["id"])
    except masters.MasterError as exc:
        raise _bad(str(exc)) from exc


@router.put("/api/colour/masters/{master_id}")
def update_master_colour(master_id: str, body: MasterUpdate, admin: dict = Depends(require_admin)):
    changes = body.model_dump(exclude_unset=True)  # tolerance may be sent as null to clear the override
    try:
        return masters.update(master_id, changes, admin["id"])
    except masters.MasterError as exc:
        raise _bad(str(exc)) from exc


@router.delete("/api/colour/masters/{master_id}")
def delete_master_colour(master_id: str, _admin: dict = Depends(require_admin)):
    try:
        masters.delete(master_id)
    except masters.MasterError as exc:
        raise _not_found(str(exc)) from exc
    return {"deleted": master_id}


# ---------------------------------------------------------------- test images


def _frame(sample_id: str) -> np.ndarray:
    frame = samples.get(sample_id)
    if frame is None:
        raise _not_found("The test image is no longer available, load it again")
    return frame


def _sample_info(sample_id: str, frame: np.ndarray, source: str) -> dict[str, Any]:
    height, width = frame.shape[:2]
    return {"sampleId": sample_id, "width": width, "height": height, "source": source}


@router.post("/api/colour/sample")
async def upload_sample(request: Request, _user: dict = Depends(get_current_user)):
    """Send the image file as the raw request body (Content-Type image/*). It is kept in memory only."""
    data = await request.body()
    if not data:
        raise _bad("No image was sent")
    if len(data) > MAX_UPLOAD_BYTES:
        raise _bad("The image is larger than 80 MB")
    try:
        frame = await run_in_threadpool(check.decode_image, data)
    except ValueError as exc:
        raise _bad(str(exc)) from exc
    return _sample_info(samples.add(frame, "upload"), frame, "upload")


@router.post("/api/colour/sample/live")
def live_sample(_user: dict = Depends(get_current_user)):
    """Take the newest live camera frame as the test image."""
    _frame_id, frame = capture_frame()
    if frame is None:
        raise _bad("No live frame. Check that the camera is online.")
    return _sample_info(samples.add(frame, "live"), frame, "live")


@router.get("/api/colour/sample/{sample_id}/preview")
def sample_preview(sample_id: str, _user: dict = Depends(get_user_header_or_query)):
    frame = _frame(sample_id)
    height, width = frame.shape[:2]
    scale = min(1.0, PREVIEW_MAX_SIDE / max(height, width))
    if scale < 1.0:
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return Response(content=check.encode_jpeg(frame), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/api/colour/sample/{sample_id}/mask")
def sample_glare_mask(
    sample_id: str,
    glareThresh: int = Query(default=242, ge=0, le=255),
    darkThresh: int = Query(default=18, ge=0, le=255),
    _user: dict = Depends(get_user_header_or_query),
):
    """Full-frame glare / valid pixel mask (green = valid paint, red = glare, purple = dark)."""
    frame = _frame(sample_id)
    height, width = frame.shape[:2]
    scale = min(1.0, PREVIEW_MAX_SIDE / max(height, width))
    if scale < 1.0:
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    clean = cv2.GaussianBlur(frame, (3, 3), 0)
    s = engine.Settings(glare_thresh=glareThresh, dark_thresh=darkThresh)
    _, _, _, glare = engine.pixel_masks(clean, s)
    dark = clean.max(axis=2) <= s.dark_thresh
    mask_vis = np.zeros_like(clean)
    mask_vis[:, :] = (30, 160, 30)       # green = valid paint
    mask_vis[dark] = (140, 40, 140)      # purple = dark / shadow
    mask_vis[glare] = (30, 30, 230)      # red = specular glare
    return Response(content=check.encode_jpeg(mask_vis), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


class ExpectedBody(BaseModel):
    colour: str = ""
    finish: str = ""


class MeasureBody(BaseModel):
    position: Literal["hood", "roof"] = "hood"
    settings: ColourSettingsUpdate | None = None  # draft values laid over the saved settings, not saved
    expected: ExpectedBody | None = None  # when sent, the response also says pass or fail


@router.post("/api/colour/sample/{sample_id}/measure")
def measure_sample(sample_id: str, body: MeasureBody = Body(default_factory=MeasureBody), _user: dict = Depends(get_current_user)):
    frame = _frame(sample_id)
    settings = _merged(body.settings)
    es = engine_settings(settings, body.position)
    library = masters.masters_for_position(masters.current_masters(), body.position)
    reading = check.read_frame(frame, es, library, check_finish=body.position != "roof")
    out: dict[str, Any] = {
        "reading": reading,
        "images": {"paint": None, "grain": None, "validity": None},
        "legend": check.LEGEND,
        "position": body.position,
    }
    if body.expected is not None:
        verdict, result = check.evaluate(reading, body.expected.model_dump(), library, position=body.position)
        out["status"], out["result"] = verdict, result
    return out


class PickBody(BaseModel):
    x: int
    y: int
    r: int = Field(default=20, ge=4, le=400)
    settings: ColourSettingsUpdate | None = None


@router.post("/api/colour/sample/{sample_id}/pick")
def pick_sample(sample_id: str, body: PickBody, _user: dict = Depends(get_current_user)):
    frame = _frame(sample_id)
    es = engine_settings(_merged(body.settings))
    return check.pick_colour(frame, es, body.x, body.y, body.r)


class ViewBody(BaseModel):
    position: Literal["hood", "roof"] = "hood"
    settings: ColourSettingsUpdate | None = None
    mode: Literal["plain", "stretch", "grain", "validity"] = "stretch"
    centre: tuple[float, float]
    window: int = Field(default=400, ge=16, le=4096)
    out: int = Field(default=760, ge=64, le=1600)
    circle: tuple[float, float, float] | None = None  # image pixels
    reference: tuple[float, float, float] | None = None


@router.post("/api/colour/sample/{sample_id}/view")
def view_sample(sample_id: str, body: ViewBody, _user: dict = Depends(get_current_user)):
    """Zoom inspector picture. X-View-X0/-Y0/-Scale let the page map a click back to image pixels."""
    frame = _frame(sample_id)
    es = engine_settings(_merged(body.settings), body.position)
    image, x0, y0, scale = engine.zoom_view(frame, body.centre, body.window, body.out, body.mode, es, body.circle, body.reference)
    return Response(
        content=check.encode_jpeg(image, 90),
        media_type="image/jpeg",
        headers={"X-View-X0": str(x0), "X-View-Y0": str(y0), "X-View-Scale": f"{scale:.6f}", "Cache-Control": "no-store"},
    )


class TextureBody(BaseModel):
    position: Literal["hood", "roof"] = "hood"
    settings: ColourSettingsUpdate | None = None
    circle: tuple[float, float, float]  # image pixels
    reference: tuple[float, float, float] | None = None  # default: the ring around the circle


def _texture(t: engine.Texture) -> dict[str, Any]:
    return {
        "pixels": t.n,
        "grain": round(t.grain, 3),
        "kurtosis": round(t.kurtosis, 2),
        "lab": None if t.lab is None else [round(float(v), 2) for v in t.lab],
        "bands": [round(b, 3) for b in t.bands],
    }


@router.post("/api/colour/sample/{sample_id}/texture")
def texture_sample(sample_id: str, body: TextureBody, _user: dict = Depends(get_current_user)):
    """Texture by scale of the circle against a reference circle, or against the ring around it."""
    frame = _frame(sample_id)
    es = engine_settings(_merged(body.settings), body.position)
    selected = engine.texture_profile(frame, es, body.circle, "inside")
    reference = (
        engine.texture_profile(frame, es, body.reference, "inside")
        if body.reference
        else engine.texture_profile(frame, es, body.circle, "surround")
    )
    sigmas = (0.0, *engine.TEXTURE_SIGMAS)
    delta_e = engine.ciede2000(selected.lab, reference.lab) if selected.lab is not None and reference.lab is not None else None
    return {
        "scales": [f"{a:g}-{b:g}" for a, b in zip(sigmas, sigmas[1:])],
        "selected": _texture(selected),
        "reference": _texture(reference),
        "deltaE": None if delta_e is None else round(delta_e, 2),
        "threshold": es.sparkle_grain_threshold,
    }


# ---------------------------------------------------------------- stored inspections


def _stored_frame(image: dict[str, Any] | None) -> np.ndarray:
    path = Path((image or {}).get("path") or "")
    if not path.is_file():
        raise _not_found("The image file of this inspection is not on disk")
    frame = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise _bad("The image file of this inspection could not be read")
    return frame


@router.post("/api/colour/recheck/{inspection_id}")
def recheck_inspection(inspection_id: str, _admin: dict = Depends(require_admin)):
    """Run the colour check again on the stored image with the current settings and masters."""
    doc = inspections.get(inspection_id)
    if doc is None:
        raise _not_found("Inspection not found")
    image = doc.get("image")
    frame = _stored_frame(image)
    position = str((doc.get("details") or {}).get("position") or POSITIONS[0])
    position = position if position in POSITIONS else POSITIONS[0]
    previous = colour_analysis.get(inspection_id) or {}
    context = {
        "vin": doc.get("vin", ""),
        "source": "recheck",
        "image": image,
        "camera": (previous.get("frame") or {}).get("camera"),  # the camera values of the original capture
    }
    details = dict(doc.get("details") or {})
    refreshed = refresh_stored_inspection(doc)
    details.update(
        {
            "traceId": refreshed.get("traceId") or details.get("traceId") or "",
            "dualTone": bool(refreshed.get("dualTone")),
            "roofColour": str(refreshed.get("roofColour") or ""),
            "model": str(refreshed.get("model") or details.get("model") or ""),
            "mesError": str(refreshed.get("mesError") or ""),
            "skipColourCheck": bool(refreshed.get("skipColourCheck")),
            "unscanned": bool(refreshed.get("unscanned")),
            "finish": str(refreshed.get("finish") or ""),
        }
    )
    unscanned = bool(details.get("unscanned")) or str(details.get("mesError") or "") == "No TraceID has been scanned"
    # Reports re-run is an explicit colour check, including a single-tone roof that has a stored image.
    skip_colour_check = unscanned
    if not unscanned:
        details["skipColourCheck"] = False
    expected_colour = str(refreshed.get("colour") or doc.get("colour") or "")
    expected_finish = str(refreshed["finish"]) if "finish" in refreshed else str(doc.get("finish") or "")
    verdict, result, analysis = run_check(
        frame,
        position,
        {
            "colour": expected_colour,
            "finish": expected_finish,
            "mesError": details.get("mesError") or "",
        },
        context,
    )
    verdict, result = apply_skip_outcome(
        verdict,
        result,
        unscanned=unscanned,
        skip_colour_check=skip_colour_check,
        position=position,
    )
    if not unscanned:
        result["skipped"] = False
    result["recheckedAt"] = datetime.now(timezone.utc).isoformat()
    inspections.update_expected(inspection_id, expected_colour, expected_finish, details)
    inspections.set_result(inspection_id, verdict, result)
    store_analysis(inspection_id, analysis)
    return inspections.serialize(inspections.get(inspection_id))


def _analysis_file(inspection_id: str, key: str, revision: int | None) -> Path:
    """Path of a stored picture (`analysisStrip` or `circleCrop`) of the latest analysis or of an older revision."""
    stored = colour_analysis.get(inspection_id)
    if stored is None:
        raise _not_found("No analysis for this inspection")
    revisions = stored.get("revisions") or []
    if revision is not None and revision != stored.get("revision", len(revisions)):
        if not 0 <= revision < len(revisions):
            raise _not_found("No such revision")
        stored = revisions[revision]["analysis"]
    path = Path(((stored.get("images") or {}).get(key)) or "")
    if not path.is_file():
        raise _not_found("The picture is not on disk")
    return path


@router.get("/api/colour/analysis/{inspection_id}")
def inspection_analysis(inspection_id: str, revision: int | None = Query(default=None, ge=0), _user: dict = Depends(get_user_header_or_query)):
    """The analysis picture (Paint | Grain | Validity) of an inspection."""
    if colour_analysis.get(inspection_id) is None:  # inspections from before the analysis was kept
        doc = inspections.get(inspection_id)
        path = Path(((doc or {}).get("result") or {}).get("analysisImage") or "")
        if doc is None or not path.is_file():
            raise _not_found("No analysis image for this inspection")
    else:
        path = _analysis_file(inspection_id, "analysisStrip", revision)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/colour/crop/{inspection_id}")
def inspection_crop(inspection_id: str, revision: int | None = Query(default=None, ge=0), _user: dict = Depends(get_user_header_or_query)):
    """The raw circle crop at full resolution (lossless PNG, nothing drawn on it)."""
    path = _analysis_file(inspection_id, "circleCrop", revision)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/colour/analysis-data/{inspection_id}")
def inspection_analysis_data(inspection_id: str, _user: dict = Depends(get_current_user)):
    """The full stored measurement of an inspection (latest plus `revisions`), as used by the debug panel and its JSON download."""
    data = colour_analysis.serialize(colour_analysis.get(inspection_id))
    if data is None:
        raise _not_found("No analysis stored for this inspection")
    return data


@router.get("/api/colour/glare-mask/{inspection_id}")
def inspection_glare_mask(inspection_id: str, _user: dict = Depends(get_user_header_or_query)):
    """Full-frame glare / valid pixel mask of a stored inspection (green = valid paint, red = glare, purple = dark)."""
    doc = inspections.get(inspection_id)
    if doc is None:
        raise _not_found("Inspection not found")
    frame = _stored_frame(doc.get("image"))
    height, width = frame.shape[:2]
    scale = min(1.0, PREVIEW_MAX_SIDE / max(height, width))
    if scale < 1.0:
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    clean = cv2.GaussianBlur(frame, (3, 3), 0)
    es = engine_settings(read_colour_settings())
    _, _, _, glare = engine.pixel_masks(clean, es)
    dark = clean.max(axis=2) <= es.dark_thresh
    mask_vis = np.zeros_like(clean)
    mask_vis[:, :] = (30, 160, 30)       # green = valid paint
    mask_vis[dark] = (140, 40, 140)      # purple = dark / shadow
    mask_vis[glare] = (30, 30, 230)      # red = specular glare
    return Response(content=check.encode_jpeg(mask_vis), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
