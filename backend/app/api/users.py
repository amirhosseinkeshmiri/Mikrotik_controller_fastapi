from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.models.usage import UsageReset, UsageSample
from app.models.user import User, utc_now
from app.security import require_admin, require_sensitive_rate_limit
from app.services.mikrotik import (
    RouterConflictError,
    RouterError,
    RouterNotFoundError,
    RouterUnavailableError,
    RouterValidationError,
)
from app.services.usage import UsageService

router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_admin), Depends(require_sensitive_rate_limit)],
)
DbSession = Annotated[Session, Depends(get_db)]
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=255)
]
UsageRangeQuery = Annotated[Literal["today", "7d", "30d"], Query(alias="range")]


class UserCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=255)
    mikrotik_username: str = Field(min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=1)
    traffic_limit_bytes: int = Field(default=0, ge=0)
    device_limit: int = Field(default=1, ge=1)
    active: bool = True


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=255)
    mikrotik_username: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=1)
    traffic_limit_bytes: int | None = Field(default=None, ge=0)
    device_limit: int | None = Field(default=None, ge=1)
    active: bool | None = None


class ActiveDevice(BaseModel):
    id: str
    address: str | None = None
    mac_address: str | None = None
    uptime: str | None = None
    bytes_in: int = 0
    bytes_out: int = 0


class UserView(BaseModel):
    display_name: str
    mikrotik_username: str
    traffic_limit_bytes: int
    device_limit: int
    active: bool
    online: bool
    bytes_in: int
    bytes_out: int
    total_bytes: int
    remaining_bytes: int
    usage_percentage: float
    active_device_count: int
    uptime: str | None
    sync_status: str
    sync_error: str | None


class UserDetail(UserView):
    active_devices: list[ActiveDevice]


class UsageSampleView(BaseModel):
    sampled_at: datetime
    bytes_in: int
    bytes_out: int
    total_bytes: int


def _raise_router_http(exc: RouterError) -> None:
    if isinstance(exc, RouterUnavailableError):
        raise HTTPException(status_code=503, detail="MikroTik router unavailable") from exc
    if isinstance(exc, RouterNotFoundError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, RouterConflictError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, RouterValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    raise HTTPException(status_code=502, detail="MikroTik request failed") from exc


def _usage_values(total: int, limit: int) -> tuple[int, float]:
    if limit <= 0:
        return 0, 0.0
    remaining = max(limit - total, 0)
    percentage = min(round(total / limit * 100, 2), 100.0)
    return remaining, percentage


def _active_devices(
    username: str, sessions: list[dict[str, Any]]
) -> list[ActiveDevice]:
    return [
        ActiveDevice(
            id=str(session.get(".id", "")),
            address=session.get("address"),
            mac_address=session.get("mac-address"),
            uptime=session.get("uptime"),
            bytes_in=int(session.get("bytes-in", 0) or 0),
            bytes_out=int(session.get("bytes-out", 0) or 0),
        )
        for session in sessions
        if session.get("user") == username
    ]


def _build_view(
    user: User,
    router_user: dict[str, Any] | None,
    sessions: list[dict[str, Any]],
) -> UserView:
    router_user = router_user or {}
    devices = _active_devices(user.mikrotik_username, sessions)
    bytes_in, bytes_out = UsageService.raw_counters(router_user)
    total = bytes_in + bytes_out
    remaining, percentage = _usage_values(total, user.traffic_limit_bytes)
    return UserView(
        display_name=user.display_name,
        mikrotik_username=user.mikrotik_username,
        traffic_limit_bytes=user.traffic_limit_bytes,
        device_limit=user.device_limit,
        active=user.active,
        online=bool(devices),
        bytes_in=bytes_in,
        bytes_out=bytes_out,
        total_bytes=total,
        remaining_bytes=remaining,
        usage_percentage=percentage,
        active_device_count=len(devices),
        uptime=devices[0].uptime if devices else None,
        sync_status=user.sync_status,
        sync_error=user.sync_error,
    )


def _db_failure() -> HTTPException:
    return HTTPException(status_code=502, detail="database synchronization failed")


def _set_sync_error(db: Session, username: str, message: str) -> None:
    db.rollback()
    user = db.scalar(select(User).where(User.mikrotik_username == username))
    if user is None:
        return
    user.sync_status = "error"
    user.sync_error = message
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()


def _raise_user_router_http(
    exc: RouterError, db: Session, username: str
) -> None:
    if isinstance(exc, RouterNotFoundError):
        _set_sync_error(db, username, "local user is missing from router")
        raise HTTPException(
            status_code=502, detail="user synchronization error"
        ) from exc
    _raise_router_http(exc)


def _reconcile_router_presence(
    db: Session, users: list[User], router_users: dict[str, dict[str, Any]]
) -> None:
    changed = False
    for user in users:
        if user.mikrotik_username not in router_users:
            status_value = ("error", "local user is missing from router")
        elif user.sync_error == "local user is missing from router":
            status_value = ("in_sync", None)
        else:
            status_value = (user.sync_status, user.sync_error)
        if (user.sync_status, user.sync_error) != status_value:
            user.sync_status, user.sync_error = status_value
            changed = True
    if changed:
        try:
            db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise _db_failure() from exc


@router.post("", response_model=UserView, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    request: Request,
    db: DbSession,
) -> UserView:
    existing = db.scalar(
        select(User).where(User.mikrotik_username == payload.mikrotik_username)
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="user already exists")

    user = User(
        display_name=payload.display_name,
        mikrotik_username=payload.mikrotik_username,
        traffic_limit_bytes=payload.traffic_limit_bytes,
        device_limit=payload.device_limit,
        active=payload.active,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="user already exists") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise _db_failure() from exc

    profile = f"device-limit-{payload.device_limit}"
    try:
        profile = await request.app.state.mikrotik.ensure_device_limit_profile(
            payload.device_limit
        )
        router_payload: dict[str, Any] = {
            "name": payload.mikrotik_username,
            "disabled": not payload.active,
            "limit-bytes-total": str(payload.traffic_limit_bytes),
            "profile": profile,
        }
        if payload.password is not None:
            router_payload["password"] = payload.password
        router_user = await request.app.state.mikrotik.create_user(router_payload)
    except RouterError as exc:
        db.rollback()
        _raise_router_http(exc)
        raise AssertionError("unreachable")

    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        try:
            await request.app.state.mikrotik.delete_user(payload.mikrotik_username)
        except RouterError:
            db.add(
                User(
                    display_name=payload.display_name,
                    mikrotik_username=payload.mikrotik_username,
                    traffic_limit_bytes=payload.traffic_limit_bytes,
                    device_limit=payload.device_limit,
                    active=payload.active,
                    sync_status="error",
                    sync_error="router user created but database commit failed",
                )
            )
            try:
                db.commit()
            except SQLAlchemyError:
                db.rollback()
        raise _db_failure() from exc
    db.refresh(user)
    return _build_view(user, router_user, [])


@router.get("", response_model=list[UserView])
async def list_users(
    request: Request,
    db: DbSession,
    search: str = "",
) -> list[UserView]:
    query = select(User).order_by(User.display_name, User.mikrotik_username)
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        query = query.where(
            User.display_name.ilike(pattern, escape="\\")
            | User.mikrotik_username.ilike(pattern, escape="\\")
        )
    users = list(db.scalars(query))
    try:
        router_users = {
            str(item.get("name")): item
            for item in await request.app.state.mikrotik.list_users()
        }
        sessions = await request.app.state.mikrotik.list_active_users()
    except RouterError as exc:
        _raise_router_http(exc)
        raise AssertionError("unreachable")
    _reconcile_router_presence(db, users, router_users)
    return [
        _build_view(user, router_users.get(user.mikrotik_username), sessions)
        for user in users
    ]


@router.get("/{username}", response_model=UserDetail)
async def get_user_detail(
    username: str,
    request: Request,
    db: DbSession,
) -> UserDetail:
    user = db.scalar(select(User).where(User.mikrotik_username == username))
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    try:
        router_user = await request.app.state.mikrotik.get_user(username)
        sessions = await request.app.state.mikrotik.list_active_users()
    except RouterNotFoundError as exc:
        _set_sync_error(db, username, "local user is missing from router")
        raise HTTPException(
            status_code=502, detail="user synchronization error"
        ) from exc
    except RouterError as exc:
        _raise_router_http(exc)
        raise AssertionError("unreachable")
    view = _build_view(user, router_user, sessions)
    return UserDetail(
        **view.model_dump(),
        active_devices=_active_devices(username, sessions),
    )


@router.patch("/{username}", response_model=UserView)
async def update_user(
    username: str,
    payload: UserUpdate,
    request: Request,
    db: DbSession,
) -> UserView:
    user = db.scalar(select(User).where(User.mikrotik_username == username))
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    changes = payload.model_dump(exclude_unset=True)
    new_username = changes.get("mikrotik_username")
    if new_username and new_username != username:
        duplicate = db.scalar(
            select(User).where(User.mikrotik_username == new_username)
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail="user already exists")

    original_values = {
        field: getattr(user, field)
        for field in (
            "display_name",
            "mikrotik_username",
            "traffic_limit_bytes",
            "device_limit",
            "active",
        )
    }
    for field in original_values:
        if field in changes:
            setattr(user, field, changes[field])
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="user already exists") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise _db_failure() from exc

    router_payload: dict[str, Any] = {}
    if "mikrotik_username" in changes:
        router_payload["name"] = changes["mikrotik_username"]
    if "password" in changes:
        router_payload["password"] = changes["password"]
    if "traffic_limit_bytes" in changes:
        router_payload["limit-bytes-total"] = str(changes["traffic_limit_bytes"])
    if "active" in changes:
        router_payload["disabled"] = not changes["active"]

    router_mutated = False
    original_router: dict[str, Any] | None = None
    try:
        if "device_limit" in changes:
            router_payload["profile"] = (
                await request.app.state.mikrotik.ensure_device_limit_profile(
                    changes["device_limit"]
                )
            )
        if router_payload:
            original_router = dict(
                await request.app.state.mikrotik.get_user(username)
            )
            router_user = await request.app.state.mikrotik.update_user(
                username, router_payload
            )
            router_mutated = True
        else:
            router_user = await request.app.state.mikrotik.get_user(username)
    except RouterError as exc:
        db.rollback()
        _raise_user_router_http(exc, db, username)
        raise AssertionError("unreachable")

    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        compensated = not router_mutated
        if router_mutated and original_router is not None and "password" not in changes:
            restore: dict[str, Any] = {}
            for request_key, router_key in (
                ("mikrotik_username", "name"),
                ("traffic_limit_bytes", "limit-bytes-total"),
                ("active", "disabled"),
                ("device_limit", "profile"),
            ):
                if request_key in changes and router_key in original_router:
                    restore[router_key] = original_router[router_key]
            try:
                current_name = str(changes.get("mikrotik_username", username))
                await request.app.state.mikrotik.update_user(current_name, restore)
                compensated = True
            except RouterError:
                compensated = False
        if not compensated:
            _set_sync_error(
                db,
                username,
                "router update succeeded but database commit failed",
            )
        raise _db_failure() from exc
    db.refresh(user)
    try:
        sessions = await request.app.state.mikrotik.list_active_users()
    except RouterError as exc:
        _raise_router_http(exc)
        raise AssertionError("unreachable")
    return _build_view(user, router_user, sessions)


async def _set_active(
    username: str, active: bool, request: Request, db: Session
) -> UserView:
    user = db.scalar(select(User).where(User.mikrotik_username == username))
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    original_active = user.active
    user.active = active
    try:
        db.flush()
    except SQLAlchemyError as exc:
        db.rollback()
        raise _db_failure() from exc
    try:
        router_user = await request.app.state.mikrotik.update_user(
            username, {"disabled": not active}
        )
    except RouterError as exc:
        db.rollback()
        _raise_user_router_http(exc, db, username)
        raise AssertionError("unreachable")
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        try:
            await request.app.state.mikrotik.update_user(
                username, {"disabled": not original_active}
            )
        except RouterError:
            _set_sync_error(
                db,
                username,
                "router active state changed but database commit failed",
            )
        raise _db_failure() from exc
    db.refresh(user)
    try:
        sessions = await request.app.state.mikrotik.list_active_users()
    except RouterError as exc:
        _raise_router_http(exc)
        raise AssertionError("unreachable")
    return _build_view(user, router_user, sessions)


@router.post("/{username}/enable", response_model=UserView)
async def enable_user(
    username: str, request: Request, db: DbSession
) -> UserView:
    return await _set_active(username, True, request, db)


@router.post("/{username}/disable", response_model=UserView)
async def disable_user(
    username: str, request: Request, db: DbSession
) -> UserView:
    return await _set_active(username, False, request, db)


@router.post("/{username}/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_user(username: str, request: Request) -> None:
    try:
        await request.app.state.mikrotik.disconnect_user(username)
    except RouterError as exc:
        _raise_router_http(exc)


@router.delete("/{username}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    username: str, request: Request, db: DbSession
) -> None:
    user = db.scalar(select(User).where(User.mikrotik_username == username))
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    db.delete(user)
    try:
        db.flush()
    except SQLAlchemyError as exc:
        db.rollback()
        raise _db_failure() from exc
    try:
        await request.app.state.mikrotik.delete_user(username)
    except RouterError as exc:
        db.rollback()
        _raise_user_router_http(exc, db, username)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        _set_sync_error(
            db,
            username,
            "router user deleted but database delete failed",
        )
        raise _db_failure() from exc


@router.post("/{username}/reset-usage", status_code=status.HTTP_204_NO_CONTENT)
async def reset_usage(
    username: str,
    request: Request,
    idempotency_key: IdempotencyKey,
    db: DbSession,
) -> None:
    """Reset current RouterOS counters; Idempotency-Key is required."""
    user = db.scalar(select(User).where(User.mikrotik_username == username))
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")

    audit = db.scalar(
        select(UsageReset).where(UsageReset.idempotency_key == idempotency_key)
    )
    if audit is not None:
        if audit.user_id != user.id:
            raise HTTPException(
                status_code=409, detail="idempotency key belongs to another reset"
            )
        if audit.status == "completed":
            return

    service = UsageService()
    try:
        router_user = await request.app.state.mikrotik.get_user(username)
    except RouterError as exc:
        _raise_user_router_http(exc, db, username)
        raise AssertionError("unreachable")
    current_in, current_out = service.raw_counters(router_user)

    if audit is None:
        audit = UsageReset(
            idempotency_key=idempotency_key,
            user_id=user.id,
            status="pending",
            pre_reset_raw_in=current_in,
            pre_reset_raw_out=current_out,
            prior_offset_in=user.usage_offset_in,
            prior_offset_out=user.usage_offset_out,
        )
        db.add(audit)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            audit = db.scalar(
                select(UsageReset).where(
                    UsageReset.idempotency_key == idempotency_key
                )
            )
            if audit is None or audit.user_id != user.id:
                raise HTTPException(status_code=409, detail="idempotency key conflict")
            if audit.status == "completed":
                return
        except SQLAlchemyError as exc:
            db.rollback()
            raise _db_failure() from exc
        db.refresh(audit)

    reset_observed = (
        audit.reset_attempted_at is not None
        and current_in <= audit.pre_reset_raw_in
        and current_out <= audit.pre_reset_raw_out
        and (
            current_in < audit.pre_reset_raw_in
            or current_out < audit.pre_reset_raw_out
            or audit.pre_reset_raw_in + audit.pre_reset_raw_out == 0
        )
    )
    post_in, post_out = current_in, current_out
    if not reset_observed:
        audit.reset_attempted_at = utc_now()
        audit.error = None
        try:
            db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise _db_failure() from exc
        try:
            await request.app.state.mikrotik.reset_counters(username)
            post_router_user = await request.app.state.mikrotik.get_user(username)
        except RouterError as exc:
            audit = db.scalar(
                select(UsageReset).where(UsageReset.idempotency_key == idempotency_key)
            )
            if audit is not None:
                audit.error = str(exc)
                try:
                    db.commit()
                except SQLAlchemyError:
                    db.rollback()
            _raise_user_router_http(exc, db, username)
            raise AssertionError("unreachable")
        post_in, post_out = service.raw_counters(post_router_user)
        verified = (
            post_in <= audit.pre_reset_raw_in
            and post_out <= audit.pre_reset_raw_out
            and (
                post_in < audit.pre_reset_raw_in
                or post_out < audit.pre_reset_raw_out
                or audit.pre_reset_raw_in + audit.pre_reset_raw_out == 0
            )
        )
        if not verified:
            audit.error = "router reset could not be verified from post-reset counters"
            try:
                db.commit()
            except SQLAlchemyError:
                db.rollback()
            raise HTTPException(status_code=502, detail="router counter reset verification failed")

    # Assign from the durable pre-state rather than incrementing, so retrying the
    # final transaction can never double-count the reset.
    user.usage_offset_in = audit.prior_offset_in + audit.pre_reset_raw_in
    user.usage_offset_out = audit.prior_offset_out + audit.pre_reset_raw_out
    user.last_router_bytes_in = post_in
    user.last_router_bytes_out = post_out
    existing_sample = db.scalar(
        select(UsageSample).where(UsageSample.usage_reset_id == audit.id)
    )
    if existing_sample is None:
        lifetime_in = audit.prior_offset_in + audit.pre_reset_raw_in
        lifetime_out = audit.prior_offset_out + audit.pre_reset_raw_out
        db.add(
            UsageSample(
                user_id=user.id,
                usage_reset_id=audit.id,
                bytes_in=lifetime_in,
                bytes_out=lifetime_out,
                total_bytes=lifetime_in + lifetime_out,
            )
        )
    audit.status = "completed"
    audit.post_reset_raw_in = post_in
    audit.post_reset_raw_out = post_out
    audit.error = None
    audit.completed_at = utc_now()
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise _db_failure() from exc


@router.get("/{username}/usage-history", response_model=list[UsageSampleView])
def usage_history(
    username: str,
    range_name: UsageRangeQuery,
    db: DbSession,
) -> list[UsageSampleView]:
    user = db.scalar(select(User).where(User.mikrotik_username == username))
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    samples = UsageService().history(db, username, range_name)
    return [
        UsageSampleView(
            sampled_at=sample.sampled_at,
            bytes_in=sample.bytes_in,
            bytes_out=sample.bytes_out,
            total_bytes=sample.total_bytes,
        )
        for sample in samples
    ]
