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


@router.get("/vehicle-reset/image")
def get_vehicle_reset_image(_user: dict = Depends(get_user_header_or_query)):
    from app.services.vehicle_reset import reference_path

    path = reference_path()
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"error": "No floor image"})
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})

