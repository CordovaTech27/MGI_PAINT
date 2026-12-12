import asyncio

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse

from app.auth import decode_token, get_current_user
from app.services.camera_feed import camera_status, preview_jpeg

router = APIRouter(prefix="/api/camera", tags=["camera"])

STREAM_FPS = 25
BOUNDARY = "frame"


@router.get("/status")
def get_camera_status(_user: dict = Depends(get_current_user)):
    return camera_status()


@router.get("/frame")
def get_camera_frame(_user: dict = Depends(get_current_user)):
    _frame_id, jpeg = preview_jpeg()
    if not jpeg:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/stream")
async def stream_camera(request: Request, token: str = Query(...)):
    # <img> tags cannot send an Authorization header, so the stream takes the JWT as a query parameter.
    decode_token(token)

    async def frames():
        last_id = -1
        loop = asyncio.get_running_loop()
        while not await request.is_disconnected():
            started = loop.time()
            frame_id, jpeg = await run_in_threadpool(preview_jpeg)
            if jpeg and frame_id != last_id:
                last_id = frame_id
                yield (
                    f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n".encode()
                    + jpeg
                    + b"\r\n"
                )
            await asyncio.sleep(max(0.005, 1 / STREAM_FPS - (loop.time() - started)))

    return StreamingResponse(
        frames(),
        media_type=f"multipart/x-mixed-replace; boundary={BOUNDARY}",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
