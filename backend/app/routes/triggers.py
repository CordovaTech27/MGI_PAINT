from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, status

from app.auth import get_current_user
from app.services.triggers import TriggerError, submit_trigger, trigger_state

router = APIRouter(prefix="/api/triggers", tags=["triggers"])


@router.get("/state")
def get_trigger_state(_user: dict = Depends(get_current_user)):
    return trigger_state()


def _submit(values: dict[str, Any], source: str) -> dict[str, Any]:
    try:
        return submit_trigger(values, source)
    except TriggerError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": str(exc)}) from exc


@router.post("/manual")
def post_manual_trigger(values: dict[str, Any] = Body(...), _user: dict = Depends(get_current_user)):
    """Trigger Manual form on Home: {"vin": "...", "colour": "...", "finish": "...", ...}."""
    return _submit(values, "manual")


@router.post("")
def post_trigger(values: dict[str, Any] = Body(...), _user: dict = Depends(get_current_user)):
    """Fire a trigger directly, e.g. from MES: {"vin": "...", "colour": "...", "finish": "...", ...}."""
    return _submit(values, "api")
