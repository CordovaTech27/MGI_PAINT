from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import PORT
from app.database import close_mongo, connect_mongo
from app.paths import get_web_dir
from app.routes import auth, camera, colour, inspections, plc, settings, traceid, triggers
from app.seed import seed_users
from app.services.camera_feed import start_camera_feed, stop_camera_feed
from app.services.colour.hook import start_colour_hook, stop_colour_hook
from app.services.colour.masters import ensure_indexes as ensure_master_indexes
from app.services.light import start_light_service, stop_light_service
from app.services.plc import start_plc, stop_plc
from app.services.vehicle_reset import start_vehicle_reset, stop_vehicle_reset
from app.services.traceid import start_traceid, stop_traceid
from app.services.triggers import start_triggers
from app.spa_static import SPAStaticFiles


@asynccontextmanager
async def lifespan(_app: FastAPI):
    connect_mongo()
    seed_users()
    ensure_master_indexes()
    start_light_service()  # pulse: lamp off; pulse unchecked: hold the lamp on
    start_camera_feed()
    start_colour_hook()
    start_triggers()
    start_traceid()
    start_plc()
    start_vehicle_reset()
    yield
    stop_vehicle_reset()
    stop_traceid()
    stop_plc()
    stop_colour_hook()
    stop_camera_feed()
    stop_light_service()
    close_mongo()


app = FastAPI(title="MG Paint Inspection API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict):
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    return JSONResponse(status_code=exc.status_code, content={"error": str(exc.detail)})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    if request.url.path.endswith("/login"):
        return JSONResponse(
            status_code=400,
            content={"error": "Email and password are required"},
        )
    return JSONResponse(status_code=422, content={"error": "Invalid request"})


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(settings.router)
app.include_router(camera.router)
app.include_router(triggers.router)
app.include_router(inspections.router)
app.include_router(colour.router)
app.include_router(plc.router)
app.include_router(traceid.router)

_web_dir = get_web_dir()
if _web_dir is not None:
    app.mount("/", SPAStaticFiles(directory=str(_web_dir), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=PORT, reload=True)
