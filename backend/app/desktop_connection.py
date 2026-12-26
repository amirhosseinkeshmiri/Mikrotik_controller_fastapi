import asyncio
import ssl
import sys
from ipaddress import IPv4Interface
from typing import Any

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from app.config import Settings
from app.services.mikrotik import MikroTikService, RouterError, RouterNotFoundError
from app.services.mndp import discover_neighbors

router = APIRouter(prefix="/desktop")
discovery_lock = asyncio.Lock()


class Connection(BaseModel):
    host: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}$")
    port: int = Field(default=443, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=255)
    password: SecretStr = Field(max_length=1024)
    ca: str = Field(default="", max_length=65536)


FIELDS = {
    "identity": ("name",),
    "resource": ("version", "board-name", "platform", "cpu-load", "free-memory",
                 "total-memory", "uptime"),
    "servers": ("name", "interface", "profile", "disabled"),
    "users": ("name", "profile", "disabled", "limit-bytes-total", "bytes-in", "bytes-out"),
    "profiles": ("name", "shared-users", "rate-limit"),
    "sessions": ("user", "address", "mac-address", "uptime", "bytes-in", "bytes-out"),
}
PATHS = {
    "identity": "/system/identity", "resource": "/system/resource",
    "servers": "/ip/hotspot", "users": "/ip/hotspot/user",
    "profiles": "/ip/hotspot/user/profile", "sessions": "/ip/hotspot/active",
}


async def read_router(connection: Connection, transport=None) -> dict[str, Any]:
    context = ssl.create_default_context(cadata=connection.ca or None)
    service = MikroTikService(Settings(
        mikrotik_host=connection.host, mikrotik_port=connection.port,
        mikrotik_username=connection.username,
        mikrotik_password=connection.password.get_secret_value(),
        mikrotik_use_ssl=True, mikrotik_verify_ssl=True,
    ), transport=transport, tls_context=context)
    snapshot = {}
    async with asyncio.timeout(18):
        for key in ("resource", "identity", "servers", "users", "profiles", "sessions"):
            result = await service.read_rest(PATHS[key], FIELDS[key])
            if key in {"resource", "identity"}:
                if isinstance(result, list) and len(result) == 1:
                    result = result[0]
                if not isinstance(result, dict):
                    raise ValueError("Invalid system information")
                if key == "resource" and not str(result.get("version", "")).startswith("7."):
                    raise LookupError("unsupported")
                snapshot[key] = {field: result[field] for field in FIELDS[key] if field in result}
            else:
                if not isinstance(result, list) or not all(isinstance(row, dict) for row in result):
                    raise ValueError("Invalid HotSpot information")
                snapshot[key] = [
                    {field: row[field] for field in FIELDS[key] if field in row} for row in result
                ]
    return snapshot


def connection_error(error: Exception) -> tuple[str, str]:
    current: BaseException | None = error
    while current is not None:
        if isinstance(current, ssl.SSLError):
            return "tls", "Check the router certificate name and import its trusted CA (PEM)."
        if isinstance(current, httpx.HTTPStatusError):
            if current.response.status_code == 401:
                return "credentials", "Check the RouterOS username and password."
            if current.response.status_code == 403:
                return "permissions", "Use a RouterOS account with REST and read permissions."
        current = current.__cause__
    if isinstance(error, RouterNotFoundError):
        return "rest-unavailable", "Check the HTTPS port and enable RouterOS www-ssl and REST."
    if isinstance(error, LookupError):
        return "unsupported", "RouterOS 7 is required."
    if isinstance(error, ValueError) or str(error) == "router returned invalid JSON":
        return "invalid-response", "The endpoint did not return valid RouterOS data."
    return "unreachable", "Check the address, HTTPS port, www-ssl, firewall and network route."


class Adapters(BaseModel):
    interfaces: list[IPv4Interface] = Field(max_length=128)


@router.get("/neighbors")
@router.post("/neighbors")
async def neighbors(request: Request, adapters: Adapters | None = None):
    if discovery_lock.locked():
        return JSONResponse({"detail": "Discovery already running."}, status_code=409)
    async with discovery_lock:
        interfaces = [] if adapters is None else adapters.interfaces
        stats = {"bound": False, "frozen": bool(getattr(sys, "frozen", False))}
        task = asyncio.create_task(discover_neighbors(interfaces=interfaces, stats=stats))
        try:
            while not task.done():
                await asyncio.wait([task], timeout=0.15)
                if await request.is_disconnected():
                    return JSONResponse({}, status_code=499)
            return {"routers": task.result(), "stats": stats}
        except OSError as exc:
            stats["error"] = exc.winerror if hasattr(exc, "winerror") else exc.errno
            return {"routers": [], "stats": stats, "warning": "UDP 5678 unavailable. Enter the router address manually."}
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


@router.post("/connect")
async def connect(connection: Connection):
    try:
        return await read_router(connection)
    except (RouterError, OSError, LookupError, ValueError) as error:
        code, message = connection_error(error)
        return JSONResponse({"code": code, "detail": message}, status_code=502)
