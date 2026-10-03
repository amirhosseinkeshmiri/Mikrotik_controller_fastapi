import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse

from app.api import auth, dashboard, health, users
from app.config import Settings, get_settings
from app.database.database import SessionLocal, engine, initialize_database
from app.logging_config import configure_redaction
from app.security import request_settings
from app.services.mikrotik import MikroTikService, RouterError
from app.services.usage import UsageService

logger = logging.getLogger(__name__)
configure_redaction()
settings = get_settings()


async def _collect_usage_snapshot(app: FastAPI) -> None:
    with SessionLocal() as db:
        try:
            interval = settings.usage_snapshot_interval_seconds
            bucket = int(datetime.now(UTC).timestamp()) // interval
            await UsageService().snapshot(
                db,
                app.state.mikrotik,
                collection_key=f"snapshot:{interval}:{bucket}",
            )
        except RouterError:
            logger.info("Scheduled MikroTik usage snapshot failed")


async def _capture_daily_usage_baselines(app: FastAPI) -> None:
    with SessionLocal() as db:
        try:
            await UsageService().capture_daily_baselines(db, app.state.mikrotik)
        except RouterError:
            logger.info("Scheduled MikroTik daily baseline capture failed")


def build_usage_scheduler(
    app: FastAPI, app_settings: Settings
) -> AsyncIOScheduler | None:
    if not app_settings.usage_snapshot_enabled:
        return None
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _collect_usage_snapshot,
        "interval",
        seconds=app_settings.usage_snapshot_interval_seconds,
        args=[app],
        id="usage-snapshot",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _capture_daily_usage_baselines,
        "cron",
        hour=0,
        minute=0,
        second=0,
        timezone="UTC",
        args=[app],
        id="daily-usage-baseline",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    return scheduler


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    initialize_database()
    app.state.settings = settings
    app.state.mikrotik = MikroTikService(settings)
    scheduler = build_usage_scheduler(app, settings)
    app.state.usage_scheduler = scheduler
    if scheduler is not None:
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)
        engine.dispose()


app = FastAPI(
    title="MikroTik HotSpot Manager API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled and settings.environment != "production" else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.docs_enabled and settings.environment != "production" else None,
)
app.state.settings = settings
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key"],
)


@app.middleware("http")
async def security_controls(request: Request, call_next):
    active_settings = request_settings(request)
    content_length = request.headers.get("content-length")
    try:
        if content_length and int(content_length) > active_settings.max_request_body_bytes:
            return JSONResponse(status_code=413, content={"detail": "Request body too large"})
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})
    body = await request.body()
    if len(body) > active_settings.max_request_body_bytes:
        return JSONResponse(status_code=413, content={"detail": "Request body too large"})
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if active_settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(users.router, prefix="/api")
