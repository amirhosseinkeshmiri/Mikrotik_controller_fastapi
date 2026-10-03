from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database.database import SessionLocal
from app.services.mikrotik import RouterError

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "degraded"]
    database: Literal["ready", "unavailable"]
    mikrotik: Literal["connected", "disconnected"]


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/readiness", response_model=ReadinessResponse)
async def readiness(request: Request, response: Response) -> ReadinessResponse:
    database_ready = False
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        database_ready = True
    except SQLAlchemyError:
        database_ready = False
    try:
        router_ready = await request.app.state.mikrotik.check_connection()
    except RouterError:
        router_ready = False
    ready = database_ready and router_ready
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if ready else "degraded",
        database="ready" if database_ready else "unavailable",
        mikrotik="connected" if router_ready else "disconnected",
    )
