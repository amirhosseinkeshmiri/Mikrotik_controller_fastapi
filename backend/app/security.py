import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database.database import get_db
from app.models.security import RateLimitEvent

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_session(settings: Settings, now: int | None = None) -> tuple[str, str]:
    issued = int(time.time() if now is None else now)
    csrf_token = secrets.token_urlsafe(32)
    payload = {"sub": settings.admin_username, "iat": issued, "exp": issued + settings.session_ttl_seconds, "csrf": csrf_token}
    encoded = _encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = _encode(hmac.new(settings.session_secret.encode(), encoded.encode(), hashlib.sha256).digest())
    return f"{encoded}.{signature}", csrf_token


def read_session(token: str | None, settings: Settings, now: int | None = None) -> dict[str, Any] | None:
    if not token or not settings.session_secret:
        return None
    try:
        encoded, signature = token.split(".", 1)
        expected = _encode(hmac.new(settings.session_secret.encode(), encoded.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(_decode(encoded))
        current = int(time.time() if now is None else now)
        if payload.get("sub") != settings.admin_username or int(payload["exp"]) <= current:
            return None
        return payload
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def request_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or Settings()


def require_admin(request: Request) -> dict[str, Any]:
    settings = request_settings(request)
    session = read_session(request.cookies.get(settings.session_cookie_name), settings)
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    if request.method in MUTATING_METHODS:
        supplied = request.headers.get("X-CSRF-Token", "")
        if not supplied or not hmac.compare_digest(supplied, str(session["csrf"])):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    return session


def enforce_rate_limit(
    db: Session,
    *,
    scope: str,
    identity: str,
    limit: int,
    window_seconds: int,
    now: datetime | None = None,
    commit: bool = True,
) -> None:
    current = now or datetime.now(UTC)
    cutoff = current - timedelta(seconds=window_seconds)
    db.execute(delete(RateLimitEvent).where(RateLimitEvent.created_at < cutoff))
    used = db.scalar(
        select(func.count(RateLimitEvent.id)).where(
            RateLimitEvent.scope == scope,
            RateLimitEvent.identity == identity,
            RateLimitEvent.created_at >= cutoff,
        )
    ) or 0
    if used >= limit:
        if commit:
            db.commit()
        raise HTTPException(status_code=429, detail="Too many requests")
    db.add(RateLimitEvent(scope=scope, identity=identity, created_at=current))
    if commit:
        db.commit()
    else:
        db.flush()


def require_sensitive_rate_limit(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> None:
    if request.method not in MUTATING_METHODS:
        return
    settings = request_settings(request)
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit(
        db,
        scope=f"sensitive:{request.method}:{request.url.path}",
        identity=client_ip,
        limit=settings.sensitive_rate_limit,
        window_seconds=settings.rate_limit_window_seconds,
        commit=False,
    )
