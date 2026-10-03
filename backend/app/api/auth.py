from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.security import (
    create_session,
    enforce_rate_limit,
    read_session,
    request_settings,
    require_admin,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
password_hasher = PasswordHasher()


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=4096)


class SessionResponse(BaseModel):
    authenticated: bool
    csrf_token: str | None = None


@router.post("/login", response_model=SessionResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> SessionResponse:
    settings = request_settings(request)
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit(
        db,
        scope="login",
        identity=client_ip,
        limit=settings.login_rate_limit,
        window_seconds=settings.rate_limit_window_seconds,
    )
    valid = payload.username == settings.admin_username and bool(settings.admin_password_hash)
    if valid:
        try:
            valid = password_hasher.verify(settings.admin_password_hash, payload.password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            valid = False
    if not valid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    token, csrf_token = create_session(settings)
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.environment == "production",
        samesite="strict",
        path="/",
    )
    return SessionResponse(authenticated=True, csrf_token=csrf_token)


@router.get("/session", response_model=SessionResponse)
def session(request: Request) -> SessionResponse:
    settings = request_settings(request)
    payload = read_session(request.cookies.get(settings.session_cookie_name), settings)
    return SessionResponse(
        authenticated=payload is not None,
        csrf_token=str(payload["csrf"]) if payload is not None else None,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
def logout(request: Request, response: Response) -> None:
    settings = request_settings(request)
    response.delete_cookie(settings.session_cookie_name, path="/")
