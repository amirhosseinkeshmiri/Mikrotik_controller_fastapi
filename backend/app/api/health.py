from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
    mikrotik: Literal["connected", "disconnected"]


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    connected = await request.app.state.mikrotik.check_connection()
    return HealthResponse(
        status="ok",
        mikrotik="connected" if connected else "disconnected",
    )

