from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.services.plc import plc_status, reset_plc_triggers

# PLC triggering stays automatic. Manual reset only clears hood/roof so the station can wait for hood again.
router = APIRouter(prefix="/api/plc", tags=["plc"])


@router.get("/status")
def get_plc_status(_user: dict = Depends(get_current_user)):
    return plc_status()


@router.post("/reset")
def post_plc_reset(_user: dict = Depends(get_current_user)):
    """Clear hood/roof capture state and roof lock; arm waiting for hood (same as a far-sensor reset)."""
    return reset_plc_triggers()
