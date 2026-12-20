from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.services.traceid import TraceIdError, accept_scan, clear_manual, current, current_buffer, last_scan_reject
from app.services.traceid_serial import list_com_ports, serial_status
from app.services.traceid_settings import read_traceid_settings

router = APIRouter(prefix="/api/traceid", tags=["traceid"])


class ScanBody(BaseModel):
    code: str = Field(..., min_length=1, max_length=256)


@router.get("/current")
def get_current(_user: dict = Depends(get_current_user)):
    settings = read_traceid_settings()
    return {
        "current": current(),
        "buffer": current_buffer(),
        "settings": settings,
        "serial": serial_status(),
        "scanReject": last_scan_reject(),
    }


@router.get("/ports")
def get_ports(_user: dict = Depends(get_current_user)):
    return {"ports": list_com_ports(), "status": serial_status()}


@router.post("/scan")
def post_scan(body: ScanBody, _user: dict = Depends(get_current_user)):
    """USB keyboard-mode barcode scanner: TraceID typed into the Home scan box."""
    try:
        accept_scan(body.code, "usb-hid")
        return {"current": current(), "buffer": current_buffer()}
    except TraceIdError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc


@router.post("/clear")
def post_clear(_user: dict = Depends(get_current_user)):
    """Drop the locked TraceID. A buffered TraceID becomes the current one."""
    clear_manual()
    return {"current": current(), "buffer": current_buffer()}
