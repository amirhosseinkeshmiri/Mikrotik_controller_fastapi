from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.users import (
    UserView,
    _build_view,
    _raise_router_http,
    _reconcile_router_presence,
)
from app.database.database import get_db
from app.models.user import User
from app.security import require_admin
from app.services.mikrotik import RouterError
from app.services.usage import UsageService

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(require_admin)])
DbSession = Annotated[Session, Depends(get_db)]


class DashboardResponse(BaseModel):
    total_users: int
    online_users: int
    traffic_today_bytes: int
    traffic_today_complete: bool
    total_traffic_bytes: int
    users: list[UserView]


@router.get("", response_model=DashboardResponse)
async def dashboard(
    request: Request, db: DbSession
) -> DashboardResponse:
    users = list(db.scalars(select(User).order_by(User.display_name)))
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
    views = [
        _build_view(user, router_users.get(user.mikrotik_username), sessions)
        for user in users
    ]
    usage = UsageService()
    lifetime_totals = [
        sum(usage.lifetime_counters(user, router_users.get(user.mikrotik_username) or {}))
        for user in users
    ]
    total_traffic = sum(lifetime_totals)
    today_results = [
        usage.today_usage(db, user, lifetime_total)
        for user, lifetime_total in zip(users, lifetime_totals, strict=True)
    ]
    traffic_today = sum(amount for amount, _complete in today_results)
    return DashboardResponse(
        total_users=len(views),
        online_users=sum(1 for view in views if view.online),
        traffic_today_bytes=traffic_today,
        traffic_today_complete=all(complete for _amount, complete in today_results),
        total_traffic_bytes=total_traffic,
        users=views,
    )
