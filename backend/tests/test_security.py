import logging

import httpx
import pytest
from argon2 import PasswordHasher
from pydantic import ValidationError

from app.config import Settings
from app.logging_config import RedactingFilter
from app.main import app

pytest_plugins = ("tests.test_users_api",)


def test_logging_filter_redacts_sensitive_fields() -> None:
    record = logging.LogRecord(
        "test",
        logging.INFO,
        __file__,
        1,
        "payload=%s",
        ({"password": "plain", "Authorization": "Bearer secret", "cookie": "session=value"},),
        None,
    )
    RedactingFilter().filter(record)
    rendered = record.getMessage()
    assert "plain" not in rendered
    assert "Bearer secret" not in rendered
    assert "session=value" not in rendered
    assert rendered.count("[REDACTED]") == 3


@pytest.mark.asyncio
async def test_login_cookie_session_csrf_logout_and_security_headers(
    client: httpx.AsyncClient,
) -> None:
    login_response = await client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct horse battery staple"},
    )
    cookie = login_response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert login_response.headers["x-content-type-options"] == "nosniff"

    session = await client.get("/api/auth/session")
    assert session.json()["authenticated"] is True
    client.headers.pop("X-CSRF-Token")
    rejected = await client.post(
        "/api/users",
        json={"display_name": "Blocked", "mikrotik_username": "blocked"},
    )
    assert rejected.status_code == 403
    client.headers["X-CSRF-Token"] = session.json()["csrf_token"]
    logged_out = await client.post("/api/auth/logout")
    assert logged_out.status_code == 204
    assert (await client.get("/api/auth/session")).json()["authenticated"] is False


@pytest.mark.asyncio
async def test_request_body_limit_rejects_oversized_payload(client: httpx.AsyncClient) -> None:
    app.state.settings = Settings(
        **{**app.state.settings.model_dump(), "max_request_body_bytes": 1024}
    )
    response = await client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "x" * 2048},
    )
    assert response.status_code == 413


@pytest.mark.asyncio
async def test_login_rate_limit_returns_generic_errors(client: httpx.AsyncClient) -> None:
    app.state.settings = Settings(
        **{
            **app.state.settings.model_dump(),
            "login_rate_limit": 2,
            "rate_limit_window_seconds": 60,
        }
    )
    first = await client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "wrong"},
    )
    second = await client.post(
        "/api/auth/login",
        json={"username": "unknown", "password": "wrong"},
    )

    assert first.status_code == 401
    assert first.json() == {"detail": "Invalid credentials"}
    assert second.status_code == 429
    assert second.json() == {"detail": "Too many requests"}


@pytest.mark.asyncio
async def test_sensitive_actions_are_rate_limited_with_shared_database_state(
    client: httpx.AsyncClient,
) -> None:
    app.state.settings = Settings(
        **{
            **app.state.settings.model_dump(),
            "sensitive_rate_limit": 1,
            "rate_limit_window_seconds": 60,
        }
    )
    first = await client.post(
        "/api/users",
        json={"display_name": "One", "mikrotik_username": "one"},
    )
    second = await client.post(
        "/api/users",
        json={"display_name": "Two", "mikrotik_username": "two"},
    )

    assert first.status_code == 201
    assert second.status_code == 429
    assert second.json() == {"detail": "Too many requests"}


@pytest.mark.asyncio
async def test_api_requires_login_while_health_and_session_are_public() -> None:
    app.state.settings = Settings(
        environment="test",
        session_secret="test-session-secret-that-is-at-least-32-bytes",
        admin_password_hash=PasswordHasher().hash("correct horse battery staple"),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        protected = await client.get("/api/dashboard")
        health = await client.get("/api/health")
        session = await client.get("/api/auth/session")

    assert protected.status_code == 401
    assert health.status_code == 200
    assert session.status_code == 200
    assert session.json() == {"authenticated": False, "csrf_token": None}


def test_production_rejects_placeholder_secrets_and_insecure_router_transport() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            session_secret="CHANGE_ME",
            admin_password_hash="",
            mikrotik_password="CHANGE_ME",
            mikrotik_use_ssl=False,
            mikrotik_verify_ssl=False,
        )
