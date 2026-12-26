"""Loopback-only desktop prototype with an in-memory RouterOS simulator."""

import asyncio
import hmac
import json
import os
import re
import socket
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import URL, select

from app.desktop_backup import before_migration, restore, schema, snapshot, validate


class DemoRouter:
    def __init__(self):
        self.users = {}

    async def check_connection(self):
        return True

    async def list_users(self):
        return list(self.users.values())

    async def list_active_users(self):
        return []

    async def get_user(self, username):
        from app.services.mikrotik import RouterNotFoundError

        if username not in self.users:
            raise RouterNotFoundError("Demo user not found")
        return self.users[username]

    async def create_user(self, payload):
        username = payload["name"]
        self.users[username] = {"bytes-in": 0, "bytes-out": 0, **payload}
        self.users[username].pop("password", None)
        return self.users[username]

    async def update_user(self, username, payload):
        record = await self.get_user(username)
        del self.users[username]
        return await self.create_user({**record, **payload})

    async def delete_user(self, username):
        await self.get_user(username)
        del self.users[username]

    async def ensure_device_limit_profile(self, device_limit):
        return f"device-limit-{device_limit}"

    async def disconnect_user(self, username):
        await self.get_user(username)

    async def reset_counters(self, username):
        record = await self.get_user(username)
        record.update({"bytes-in": 0, "bytes-out": 0})


def emit(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


async def run(config):
    token = config["token"]
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise ValueError("Invalid launch configuration")
    data = Path(config["data"]).resolve()
    data.mkdir(parents=True, exist_ok=True)
    root = Path(config["frontend"]).resolve(strict=True)
    if not all((root / name).is_file() for name in ("index.html", "users.html", "404.html")):
        raise ValueError("Desktop export is incomplete")

    # Set before importing modules that construct the global SQLAlchemy engine.
    os.environ.update(
        DATABASE_URL=URL.create("sqlite", database=str(data / "desktop-demo.sqlite3"))
        .render_as_string(hide_password=False),
        ENVIRONMENT="test",
        USAGE_SNAPSHOT_ENABLED="false",
    )
    from app.api import dashboard, health, users
    from app.database.database import SessionLocal, engine, initialize_database
    from app.desktop_connection import router as connection_router
    from app.models.user import User
    from app.security import require_admin

    @asynccontextmanager
    async def lifespan(app):
        database = data / "desktop-demo.sqlite3"
        marker = data / "application-version"
        version = config.get("version")
        if version and database.exists() and (
            not marker.exists() or marker.read_text(encoding="utf-8") != version
        ):
            snapshot(database, data / "before-upgrade.sqlite3")
        before_migration(database)
        initialize_database()
        try:
            with SessionLocal() as db:
                for user in db.scalars(select(User)):
                    await app.state.mikrotik.create_user({
                        "name": user.mikrotik_username,
                        "limit-bytes-total": user.traffic_limit_bytes,
                        "disabled": not user.active,
                        "profile": f"device-limit-{user.device_limit}",
                    })
            if version:
                marker.write_text(version, encoding="utf-8")
            yield
        finally:
            engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_request, _error):
        return JSONResponse({"detail": "Check the connection fields."}, status_code=422)

    from app.config import get_settings

    app.state.settings = get_settings()
    app.state.mikrotik = DemoRouter()
    app.dependency_overrides[require_admin] = lambda: {"sub": "desktop"}
    for router in (dashboard.router, users.router, health.router):
        app.include_router(router, prefix="/api")
    app.include_router(connection_router, prefix="/api")
    # Exercise the actual frozen listener on loopback only in the packaging smoke test.
    if config.get("loopbackSmoke"):
        from app.services.mndp import discover_neighbors

        @app.get("/api/desktop/udp-smoke")
        async def udp_smoke():
            stats = {}
            rows = await discover_neighbors(1, bind="127.0.0.1", limited="127.0.0.1",
                                            port=config["loopbackSmoke"], stats=stats)
            return {"stats": stats, "count": len(rows)}

    @app.get("/api/auth/session")
    async def session():
        return {"authenticated": True, "csrf_token": None}

    @app.get("/api/local-ready")
    async def local_ready():
        return {"status": "ready", "router": "simulated"}

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        if request.headers.get("host") != authority:
            return JSONResponse({"detail": "Invalid host"}, status_code=400)
        origin = request.headers.get("origin")
        if origin is not None and origin != f"http://{authority}":
            return JSONResponse({"detail": "Invalid origin"}, status_code=403)
        if request.url.path == "/api" or request.url.path.startswith("/api/"):
            supplied = request.headers.get("x-desktop-launch", "").encode()
            if not hmac.compare_digest(supplied, token.encode()):
                return JSONResponse({"detail": "Unauthorized"}, status_code=401)
            if len(await request.body()) > 100_000:
                return JSONResponse({"detail": "Request too large"}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    @app.get("/{path:path}")
    async def assets(path: str):
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (root / (path.rstrip("/") or "index.html")).resolve()
        if candidate.is_relative_to(root):
            for file in (candidate, candidate.with_name(candidate.name + ".html")):
                if file.resolve().is_relative_to(root) and file.is_file():
                    return FileResponse(file)
        return FileResponse(root / "404.html", status_code=404)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        authority = f"127.0.0.1:{port}"
        server = uvicorn.Server(uvicorn.Config(
            app, proxy_headers=False, access_log=False, log_level="critical",
            timeout_graceful_shutdown=4,
        ))
        loop = asyncio.get_running_loop()
        # A shutdown command or EOF also covers loss of the Electron parent.
        threading.Thread(
            target=lambda: (sys.stdin.readline(), loop.call_soon_threadsafe(
                setattr, server, "should_exit", True
            )),
            daemon=True,
        ).start()
        task = asyncio.create_task(server.serve(sockets=[listener]))
        while not server.started and not task.done():
            await asyncio.sleep(0.02)
        if server.started and not server.should_exit:
            emit("ready", port=port)
        await task


def main():
    try:
        config = json.loads(sys.stdin.readline())
        operation = config.get("operation")
        if operation:
            target = Path(config["data"]) / "desktop-demo.sqlite3"
            if operation == "info":
                emit("result", schema=schema(target))
            elif operation == "snapshot":
                snapshot(target, config["destination"])
                emit("result")
            elif operation == "validate":
                validate(config["source"])
                emit("result")
            elif operation == "restore":
                restore(config["source"], target, config["safety"])
                emit("result")
            else:
                return 1
        else:
            asyncio.run(run(config))
    except Exception:  # noqa: BLE001 - never emit private launch configuration
        emit("error", code="backend-startup")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
