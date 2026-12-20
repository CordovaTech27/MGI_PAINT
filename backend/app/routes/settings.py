from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth import get_current_user, get_user_header_or_query, require_admin
from app.database import get_db
from app.services.auth_settings import (
    AUTH_SETTINGS_ID,
    serialize_auth_settings,
    validate_jwt_expiry_hours,
)
from app.services.camera_feed import reset_camera_params, update_camera_params
from app.services.camera_settings import (
    CAMERA_SETTINGS_ID,
    read_camera_settings,
    serialize_camera_settings,
    validate_camera_config,
)
from app.services.plc_settings import (
    DEFAULT_TAG,
    read_plc_settings,
    save_plc_settings,
    validate_plc_settings,
)
from app.services.light_settings import (
    LIGHT_SETTINGS_ID,
    read_light_settings,
    save_light_settings,
    validate_light_settings,
)
from app.services.light import apply_light_mode, status as light_runtime_status
from app.services.general_settings import (
    GENERAL_PATH_KEYS,
    GENERAL_SETTINGS_ID,
    serialize_general_settings,
    validate_folder_path,
)
from app.services.mes import MesError, align_mapping, map_xml, mes_status, restart_mes
from app.services.mes_settings import (
    MAPPING_KEYS,
    read_mes_settings,
    save_mes_settings,
    validate_mes_settings,
)
from app.services.trace_colours import TraceColourError, create as create_trace_colour
from app.services.trace_colours import delete as delete_trace_colour
from app.services.trace_colours import list_colour_names, list_mappings, read_reference, save_reference
from app.services.trace_excel import TraceExcelError, parse_reference_file
from app.services.trace_colours import set_active as set_trace_colour_active
from app.services.trace_colours import update as update_trace_colour
from app.services.trace_models import create as create_trace_model
from app.services.trace_models import delete as delete_trace_model
from app.services.trace_models import list_mappings as list_model_mappings
from app.services.trace_models import list_model_names
from app.services.trace_models import update as update_trace_model
from app.services.traceid import refresh_current_colour, restart_traceid
from app.services.traceid_serial import serial_status
from app.services.traceid_settings import (
    read_traceid_settings,
    save_traceid_settings,
    validate_traceid_settings,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


class AuthSettingsUpdate(BaseModel):
    jwtExpiryHours: float = Field(ge=1, le=8760)


@router.get("/auth")
def get_auth_settings(_user: dict = Depends(get_current_user)):
    doc = get_db().settings.find_one({"_id": AUTH_SETTINGS_ID})
    return serialize_auth_settings(doc)


@router.put("/auth")
def update_auth_settings(
    body: AuthSettingsUpdate,
    admin: dict = Depends(require_admin),
):
    validation_error = validate_jwt_expiry_hours(body.jwtExpiryHours)
    if validation_error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": validation_error},
        )

    payload = {
        "jwtExpiryHours": body.jwtExpiryHours,
        "updatedAt": datetime.now(timezone.utc),
        "updatedBy": admin["id"],
    }

    get_db().settings.update_one(
        {"_id": AUTH_SETTINGS_ID},
        {"$set": payload},
        upsert=True,
    )
    return serialize_auth_settings(payload)


class GeneralSettingsUpdate(BaseModel):
    captureDir: str = ""


@router.get("/general")
def get_general_settings(_user: dict = Depends(get_current_user)):
    doc = get_db().settings.find_one({"_id": GENERAL_SETTINGS_ID})
    return serialize_general_settings(doc)


@router.put("/general")
def update_general_settings(
    body: GeneralSettingsUpdate,
    admin: dict = Depends(require_admin),
):
    payload: dict = {key: getattr(body, key).strip() for key in GENERAL_PATH_KEYS}
    for key in GENERAL_PATH_KEYS:
        validation_error = validate_folder_path(payload[key])
        if validation_error:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"error": validation_error},
            )

    payload["updatedAt"] = datetime.now(timezone.utc)
    payload["updatedBy"] = admin["id"]
    get_db().settings.update_one(
        {"_id": GENERAL_SETTINGS_ID},
        {"$set": payload},
        upsert=True,
    )
    return serialize_general_settings(payload)


class CameraSettingsUpdate(BaseModel):
    serialNumber: str = ""


@router.get("/camera")
def get_camera_settings(_user: dict = Depends(get_current_user)):
    doc = get_db().settings.find_one({"_id": CAMERA_SETTINGS_ID})
    return serialize_camera_settings(doc)


@router.put("/camera")
def update_camera_settings(
    body: CameraSettingsUpdate,
    admin: dict = Depends(require_admin),
):
    payload: dict = body.model_dump()
    payload["serialNumber"] = payload["serialNumber"].strip()
    validation_error = validate_camera_config(payload)
    if validation_error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": validation_error},
        )

    payload["updatedAt"] = datetime.now(timezone.utc)
    payload["updatedBy"] = admin["id"]
    get_db().settings.update_one(
        {"_id": CAMERA_SETTINGS_ID},
        {"$set": payload},
        upsert=True,
    )
    return read_camera_settings()


AutoMode = Literal["Off", "Once", "Continuous"]


class CameraParamsUpdate(BaseModel):
    """Only the fields sent are changed; null clears a saved value."""

    exposureAuto: AutoMode | None = None
    exposureUs: float | None = Field(default=None, ge=0, le=1e8)
    gainAuto: AutoMode | None = None
    gainDb: float | None = Field(default=None, ge=-100, le=100)
    balanceWhiteAuto: AutoMode | None = None
    balanceRed: float | None = Field(default=None, ge=0, le=100)
    balanceGreen: float | None = Field(default=None, ge=0, le=100)
    balanceBlue: float | None = Field(default=None, ge=0, le=100)
    gamma: float | None = Field(default=None, ge=0, le=10)
    blackLevel: float | None = Field(default=None, ge=-1000, le=10000)
    frameRateLimit: bool | None = None
    frameRate: float | None = Field(default=None, ge=0, le=10000)


@router.put("/camera/params")
def update_camera_params_route(body: CameraParamsUpdate, _admin: dict = Depends(require_admin)):
    result = update_camera_params(body.model_dump(exclude_unset=True))
    return {**read_camera_settings(), **result}


@router.post("/camera/params/reset")
def reset_camera_params_route(_admin: dict = Depends(require_admin)):
    result = reset_camera_params()
    return {**read_camera_settings(), **result}


class TriggerPointUpdate(BaseModel):
    setpoint: float | None = None
    tolMinus: float = Field(default=100, ge=0)
    tolPlus: float = Field(default=100, ge=0)


class PlcPointsUpdate(BaseModel):
    hood: TriggerPointUpdate | None = None
    roof: TriggerPointUpdate | None = None


class PlcSettingsUpdate(BaseModel):
    """Only the fields sent are changed, so the connection and the calibration can be saved separately."""

    ip: str | None = None
    slot: int | None = Field(default=None, ge=0, le=16)
    tag: str | None = None
    stableSamples: int | None = Field(default=None, ge=1, le=1000)
    points: PlcPointsUpdate | None = None


@router.get("/plc")
def get_plc_settings(_user: dict = Depends(get_current_user)):
    return read_plc_settings()


@router.put("/plc")
def update_plc_settings(body: PlcSettingsUpdate, admin: dict = Depends(require_admin)):
    changes = body.model_dump(exclude_none=True)
    payload = read_plc_settings()
    points = changes.pop("points", {})
    payload.update(changes)
    payload["points"] = {**payload["points"], **points}
    payload["ip"] = payload["ip"].strip()
    payload["tag"] = payload["tag"].strip() or DEFAULT_TAG
    validation_error = validate_plc_settings(payload)
    if validation_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": validation_error})
    return save_plc_settings(payload, {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]})


class ModelSettleUpdate(BaseModel):
    useDefault: bool | None = None
    settleSeconds: float | None = Field(default=None, ge=0, le=10)


class LightSettingsUpdate(BaseModel):
    enabled: bool | None = None
    port: str | None = None
    addr: int | None = Field(default=None, ge=0, le=15)
    nch: int | None = Field(default=None, ge=2, le=4)
    levels: list[int] | None = None
    settleSeconds: float | None = Field(default=None, ge=0, le=10)
    modelSettle: dict[str, ModelSettleUpdate] | None = None


@router.get("/light")
def get_light_settings(_user: dict = Depends(get_current_user)):
    return {**read_light_settings(), **{k: v for k, v in light_runtime_status().items() if k in ("connected", "on", "message")}}


@router.put("/light")
def update_light_settings(body: LightSettingsUpdate, admin: dict = Depends(require_admin)):
    changes = body.model_dump(exclude_none=True)
    if "port" in changes:
        changes["port"] = str(changes["port"]).strip()
    if "levels" in changes and changes["levels"] is not None:
        changes["levels"] = [max(0, min(255, int(v))) for v in changes["levels"][:4]]
    payload = {**read_light_settings(), **changes}
    validation_error = validate_light_settings(payload)
    if validation_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": validation_error})
    saved = save_light_settings(payload)
    get_db().settings.update_one(
        {"_id": LIGHT_SETTINGS_ID},
        {"$set": {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]}},
        upsert=True,
    )
    apply_light_mode(saved)
    return {**saved, **{k: v for k, v in light_runtime_status().items() if k in ("connected", "on", "message")}}


class VehicleModelsUpdate(BaseModel):
    models: list[str]


@router.get("/models")
def get_vehicle_models(_user: dict = Depends(get_current_user)):
    from app.services.vehicle_models import read_models

    return {"models": read_models()}


@router.put("/models")
def update_vehicle_models(body: VehicleModelsUpdate, admin: dict = Depends(require_admin)):
    from app.services.vehicle_models import save_models

    try:
        saved = save_models(body.models, {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]})
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    return {"models": saved}


class VehicleResetRoi(BaseModel):
    cx: float
    cy: float
    size: float


class VehicleResetUpdate(BaseModel):
    enabled: bool = False
    minValid: int = Field(default=4, ge=1, le=12)
    matchScore: int = Field(default=55, ge=1, le=100)
    holdSeconds: float = Field(default=2, ge=0.5, le=30)
    rois: list[VehicleResetRoi] = Field(default_factory=list, max_length=12)


def _vehicle_reset_error(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)})


@router.get("/vehicle-reset")
def get_vehicle_reset(_user: dict = Depends(get_current_user)):
    from app.services.vehicle_reset import public_settings

    return public_settings()


@router.put("/vehicle-reset")
def update_vehicle_reset(body: VehicleResetUpdate, admin: dict = Depends(require_admin)):
    from app.services.vehicle_reset import save_settings

    try:
        return save_settings(
            body.enabled,
            body.minValid,
            [roi.model_dump() for roi in body.rois],
            admin["id"],
            body.matchScore,
            body.holdSeconds,
        )
    except ValueError as exc:
        raise _vehicle_reset_error(exc) from exc


@router.post("/vehicle-reset/check")
def check_vehicle_reset(body: VehicleResetUpdate, _user: dict = Depends(get_current_user)):
    from app.services.vehicle_reset import check_live

    try:
        return check_live([roi.model_dump() for roi in body.rois], body.minValid, body.matchScore)
    except ValueError as exc:
        raise _vehicle_reset_error(exc) from exc


@router.post("/vehicle-reset/image")
async def upload_vehicle_reset_image(request: Request, admin: dict = Depends(require_admin)):
    from app.services.vehicle_reset import save_image

    data = await request.body()
    if len(data) > 40 * 1024 * 1024:
        raise _vehicle_reset_error(ValueError("The image is larger than 40 MB."))
    try:
        return save_image(data)
    except ValueError as exc:
        raise _vehicle_reset_error(exc) from exc


class MesMappingUpdate(BaseModel):
    vin: str = ""
    colour: str = ""
    traceId: str = ""
    vsn: str = ""


class MesSettingsUpdate(BaseModel):
    source: str = "simulator"
    host: str = "0.0.0.0"
    port: int = 8765
    mapping: MesMappingUpdate = MesMappingUpdate()
    sampleXml: str = ""


class MesPreviewBody(BaseModel):
    xml: str = ""
    mapping: MesMappingUpdate | None = None


@router.get("/mes")
def get_mes_settings(_user: dict = Depends(get_current_user)):
    return {**read_mes_settings(), "runtime": mes_status()}


@router.put("/mes")
def update_mes_settings(body: MesSettingsUpdate, admin: dict = Depends(require_admin)):
    payload = {
        "source": body.source.strip().lower(),
        "host": body.host.strip(),
        "port": body.port,
        "mapping": {key: getattr(body.mapping, key).strip() for key in MAPPING_KEYS},
        "sampleXml": body.sampleXml,
    }
    validation_error = validate_mes_settings(payload)
    if validation_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": validation_error})
    try:
        payload["mapping"] = align_mapping(payload["sampleXml"], payload["mapping"])["mapping"]
    except MesError:
        pass
    saved = save_mes_settings(
        payload,
        {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]},
    )
    restart_mes()
    return {**saved, "runtime": mes_status()}


@router.post("/mes/align")
def align_mes_mapping(body: MesPreviewBody, _user: dict = Depends(get_current_user)):
    settings = read_mes_settings()
    mapping = (
        {key: getattr(body.mapping, key).strip() for key in MAPPING_KEYS}
        if body.mapping is not None
        else settings["mapping"]
    )
    xml_text = body.xml.strip() or settings["sampleXml"]
    try:
        return align_mapping(xml_text, mapping)
    except MesError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc


@router.post("/mes/preview")
def preview_mes_mapping(body: MesPreviewBody, _user: dict = Depends(get_current_user)):
    settings = read_mes_settings()
    mapping = (
        {key: getattr(body.mapping, key).strip() for key in MAPPING_KEYS}
        if body.mapping is not None
        else settings["mapping"]
    )
    xml_text = body.xml.strip() or settings["sampleXml"]
    try:
        mapped = map_xml(xml_text, mapping)
    except MesError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    return {"mapped": mapped["mapped"], "json": mapped["json"], "xml": mapped["xml"]}


class TraceIdSettingsUpdate(BaseModel):
    source: str = "simulator"
    scanner: str = "hid"
    comPort: str = ""
    baudRate: int = 9600


class TraceColourBody(BaseModel):
    colour: str = Field(..., min_length=1, max_length=80)
    code: str = ""
    traceId: str = ""
    sampleTraceId: str = ""
    digits: list[int] = []
    dualTone: bool = False
    roofColour: str = ""
    finish: str = ""
    roofFinish: str = ""
    active: bool | None = None


class TraceColourActiveBody(BaseModel):
    active: bool


class TraceReferenceBody(BaseModel):
    sampleTraceId: str = ""
    digits: list[int] = []
    modelDigits: list[int] = []


class TraceModelBody(BaseModel):
    model: str = Field(..., min_length=1, max_length=40)
    code: str = ""
    traceId: str = ""
    sampleTraceId: str = ""
    digits: list[int] = []


@router.get("/traceid")
def get_traceid_settings(_user: dict = Depends(get_current_user)):
    return {**read_traceid_settings(), "serial": serial_status()}


@router.put("/traceid")
def update_traceid_settings(body: TraceIdSettingsUpdate, admin: dict = Depends(require_admin)):
    payload = {
        "source": body.source.strip().lower(),
        "scanner": body.scanner.strip().lower(),
        "comPort": body.comPort.strip().upper(),
        "baudRate": body.baudRate,
    }
    validation_error = validate_traceid_settings(payload)
    if validation_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": validation_error})
    saved = save_traceid_settings(
        payload,
        {"updatedAt": datetime.now(timezone.utc), "updatedBy": admin["id"]},
    )
    restart_traceid()
    return {**saved, "serial": serial_status()}


@router.get("/trace-colours")
def get_trace_colours(_user: dict = Depends(get_current_user)):
    return {
        "mappings": list_mappings(),
        "modelMappings": list_model_mappings(),
        "reference": read_reference(),
        "colours": list_colour_names(),
        "models": list_model_names(),
    }


@router.post("/trace-reference/excel")
async def upload_trace_reference_excel(request: Request, _admin: dict = Depends(require_admin)):
    """Read TraceID rows from an uploaded Excel or CSV so the Add form can fill from them."""
    data = await request.body()
    filename = request.headers.get("x-filename") or "reference.xlsx"
    try:
        rows = parse_reference_file(data, filename)
    except TraceExcelError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    return {"rows": rows, "count": len(rows), "filename": filename}


@router.put("/trace-reference")
def update_trace_reference(body: TraceReferenceBody, admin: dict = Depends(require_admin)):
    try:
        saved = save_reference(body.sampleTraceId, body.digits, admin["id"], body.modelDigits or None)
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return saved


@router.post("/trace-colours")
def add_trace_colour(body: TraceColourBody, admin: dict = Depends(require_admin)):
    try:
        created = create_trace_colour(
            body.sampleTraceId or body.code or body.traceId,
            body.colour,
            admin["id"],
            sample_trace_id=body.sampleTraceId or body.traceId,
            digits=body.digits or None,
            dual_tone=body.dualTone,
            roof_colour=body.roofColour,
            finish=body.finish,
            roof_finish=body.roofFinish,
            active=True if body.active is None else body.active,
        )
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return created


@router.put("/trace-colours/{mapping_id}")
def edit_trace_colour(mapping_id: str, body: TraceColourBody, admin: dict = Depends(require_admin)):
    try:
        saved = update_trace_colour(
            mapping_id,
            body.sampleTraceId or body.code or body.traceId,
            body.colour,
            admin["id"],
            sample_trace_id=body.sampleTraceId or body.traceId,
            digits=body.digits or None,
            dual_tone=body.dualTone,
            roof_colour=body.roofColour,
            finish=body.finish,
            roof_finish=body.roofFinish,
            active=body.active,
        )
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return saved


@router.put("/trace-colours/{mapping_id}/active")
def edit_trace_colour_active(mapping_id: str, body: TraceColourActiveBody, admin: dict = Depends(require_admin)):
    try:
        saved = set_trace_colour_active(mapping_id, body.active, admin["id"])
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return saved


@router.delete("/trace-colours/{mapping_id}")
def remove_trace_colour(mapping_id: str, _admin: dict = Depends(require_admin)):
    try:
        delete_trace_colour(mapping_id)
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return {"ok": True}


@router.post("/trace-models")
def add_trace_model(body: TraceModelBody, admin: dict = Depends(require_admin)):
    try:
        created = create_trace_model(
            body.sampleTraceId or body.code or body.traceId,
            body.model,
            admin["id"],
            sample_trace_id=body.sampleTraceId or body.traceId,
            digits=body.digits or None,
        )
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return created


@router.put("/trace-models/{mapping_id}")
def edit_trace_model(mapping_id: str, body: TraceModelBody, admin: dict = Depends(require_admin)):
    try:
        saved = update_trace_model(
            mapping_id,
            body.sampleTraceId or body.code or body.traceId,
            body.model,
            admin["id"],
            sample_trace_id=body.sampleTraceId or body.traceId,
            digits=body.digits or None,
        )
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return saved


@router.delete("/trace-models/{mapping_id}")
def remove_trace_model(mapping_id: str, _admin: dict = Depends(require_admin)):
    try:
        delete_trace_model(mapping_id)
    except TraceColourError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc
    refresh_current_colour()
    return {"ok": True}


@router.get("/vehicle-reset/image")
def get_vehicle_reset_image(_user: dict = Depends(get_user_header_or_query)):
    from app.services.vehicle_reset import reference_path

    path = reference_path()
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"error": "No floor image"})
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})

