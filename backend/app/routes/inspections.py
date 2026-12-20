from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, Response

from app.auth import get_current_user, get_user_header_or_query
from app.services import inspections
from app.services.captures import image_jpeg

router = APIRouter(prefix="/api/inspections", tags=["inspections"])


def _not_found(message: str = "Inspection not found") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"error": message})


@router.get("")
def list_inspections(
    from_date: date | None = Query(None, alias="from"),
    to_date: date | None = Query(None, alias="to"),
    result: Literal["all", "pending", "pass", "fail", "unscanned"] = "all",
    vin: str | None = Query(None, max_length=40),
    colour: str | None = Query(None, max_length=60),
    panel_type: str | None = Query(None, alias="type", max_length=40),
    model: str | None = Query(None, max_length=40),
    offset: int = Query(0, ge=0),
    limit: int = Query(60, ge=1, le=inspections.MAX_PAGE),
    _user: dict = Depends(get_current_user),
):
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"error": "From date is after To date"})
    return inspections.search(
        from_date,
        to_date,
        None if result == "all" else result,
        vin,
        None if not colour or colour == "all" else colour,
        offset,
        limit,
        None if not panel_type or panel_type == "all" else panel_type,
        None if not model or model == "all" else model,
    )


@router.get("/{inspection_id}")
def get_inspection(inspection_id: str, _user: dict = Depends(get_current_user)):
    doc = inspections.get(inspection_id)
    if doc is None:
        raise _not_found()
    return inspections.serialize(doc)


@router.get("/{inspection_id}/image")
def get_inspection_image(
    inspection_id: str,
    size: Literal["thumb", "preview", "full"] = "preview",
    _user: dict = Depends(get_user_header_or_query),
):
    doc = inspections.get(inspection_id)
    if doc is None:
        raise _not_found()
    image = doc.get("image")
    if not image:
        raise _not_found("No image was captured for this inspection")
    if size == "full":
        path = Path(image.get("path") or "")
        if not path.is_file():
            raise _not_found("The image file is not on disk")
        return FileResponse(path, media_type="image/png", filename=path.name)
    jpeg = image_jpeg(image, size)
    if jpeg is None:
        raise _not_found("The image file is not on disk")
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
