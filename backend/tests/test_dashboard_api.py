from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.main import app
from app.models.usage import UsageSample
from app.models.user import User

pytest_plugins = ("tests.test_users_api",)


@pytest.mark.asyncio
async def test_dashboard_returns_summary_and_enriched_users(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    await client.post(
        "/api/users",
        json={"display_name": "Bob", "mikrotik_username": "bob", "active": False},
    )
    app.state.mikrotik.users["alice"]["bytes-in"] = 40
    app.state.mikrotik.users["alice"]["bytes-out"] = 60
    app.state.mikrotik.users["bob"]["bytes-in"] = 10
    app.state.mikrotik.active = [{".id": "*S", "user": "alice", "uptime": "5m"}]

    response = await client.get("/api/dashboard")

    assert response.status_code == 200
    body = response.json()
    assert body["total_users"] == 2
    assert body["online_users"] == 1
    assert body["traffic_today_bytes"] == 110
    assert body["traffic_today_complete"] is True
    assert body["total_traffic_bytes"] == 110
    assert len(body["users"]) == 2
    assert body["users"][0]["mikrotik_username"] == "alice"


@pytest.mark.asyncio
async def test_dashboard_separates_utc_today_traffic_from_lifetime_total(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with app.state.testing_session() as db:
        user = db.scalar(select(User).where(User.mikrotik_username == "alice"))
        assert user is not None
        user.created_at = day_start - timedelta(days=1)
        user.usage_offset_in = 100
        db.add(
            UsageSample(
                user_id=user.id,
                bytes_in=100,
                bytes_out=0,
                total_bytes=100,
                sampled_at=day_start - timedelta(seconds=1),
            )
        )
        db.commit()
    app.state.mikrotik.users["alice"]["bytes-in"] = 25

    response = await client.get("/api/dashboard")

    assert response.status_code == 200
    assert response.json()["traffic_today_bytes"] == 25
    assert response.json()["traffic_today_complete"] is False
    assert response.json()["total_traffic_bytes"] == 125


@pytest.mark.asyncio
async def test_dashboard_total_uses_lifetime_counters_after_router_reset(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    app.state.mikrotik.users["alice"]["bytes-in"] = 70
    app.state.mikrotik.users["alice"]["bytes-out"] = 30
    reset = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "reset-one"}
    )
    assert reset.status_code == 204
    app.state.mikrotik.users["alice"]["bytes-in"] = 10
    app.state.mikrotik.users["alice"]["bytes-out"] = 5

    response = await client.get("/api/dashboard")

    assert response.status_code == 200
    assert response.json()["users"][0]["total_bytes"] == 15
    assert response.json()["total_traffic_bytes"] == 115
