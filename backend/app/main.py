import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import SessionLocal, init_db
from .mqtt_client import start_mqtt_client, stop_mqtt_client
from .routers import (
    activity,
    alerts,
    auth,
    cameras,
    care,
    cats,
    devices,
    events,
    health,
    recordings,
    sensor_nodes,
    telemetry,
    ws,
)
from .routers import settings as settings_router
from .seed import seed_demo_data
from .services.activity_manager import close_open_activity_records
from .services.monitor import monitor_loop, recording_cleanup_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with SessionLocal() as db:
        seed_demo_data(db)
        close_open_activity_records(db)
    start_mqtt_client()
    monitor_task = asyncio.create_task(monitor_loop())
    cleanup_task = asyncio.create_task(recording_cleanup_loop())
    try:
        yield
    finally:
        monitor_task.cancel()
        cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await asyncio.gather(monitor_task, cleanup_task)
        stop_mqtt_client()


app = FastAPI(
    title="PurrWatch Backend",
    description="基于嵌入式 AI 的多宠物居家智能监测与远程管理系统后端框架",
    version=settings.version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(cameras.router)
app.include_router(sensor_nodes.router)
app.include_router(cats.router)
app.include_router(care.router)
app.include_router(events.router)
app.include_router(activity.router)
app.include_router(telemetry.router)
app.include_router(recordings.router)
app.include_router(devices.router)
app.include_router(devices.rules_router)
app.include_router(settings_router.router)
app.include_router(alerts.router)
app.include_router(ws.router)


@app.get("/")
def root():
    return {
        "service": settings.app_name,
        "version": settings.version,
        "docs": "/docs",
        "health": "/health",
    }
