from collections.abc import AsyncIterator, Generator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from argon2 import PasswordHasher
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.database.database import Base, get_db
from app.main import app
from app.models.usage import UsageReset
from app.models.user import User
from app.services.mikrotik import RouterNotFoundError, RouterUnavailableError

TEST_PASSWORD = "correct horse battery staple"
TEST_SETTINGS = Settings(
    environment="test",
    session_secret="test-session-secret-that-is-at-least-32-bytes",
    admin_password_hash=PasswordHasher().hash(TEST_PASSWORD),
)


async def authenticate(client: httpx.AsyncClient) -> None:
    app.state.settings = TEST_SETTINGS
    response = await client.post(
        "/api/auth/login",
        json={"username": "admin", "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]


class FakeMikroTik:
    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.active: list[dict[str, Any]] = []
        self.update_calls: list[tuple[str, dict[str, Any]]] = []
        self.delete_calls: list[str] = []
        self.reset_calls: list[str] = []

    async def create_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        username = payload["name"]
        if username in self.users:
            raise AssertionError("duplicate test user")
        record = {".id": f"*{len(self.users) + 1}", **payload, "bytes-in": 0, "bytes-out": 0}
        self.users[username] = record
        return record

    async def list_users(self) -> list[dict[str, Any]]:
        return list(self.users.values())

    async def get_user(self, username: str) -> dict[str, Any]:
        try:
            return self.users[username]
        except KeyError as exc:
            raise RouterNotFoundError("hotspot user not found") from exc

    async def list_active_users(self) -> list[dict[str, Any]]:
        return self.active

    async def ensure_device_limit_profile(self, device_limit: int) -> str:
        return f"device-limit-{device_limit}"

    async def update_user(self, username: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.update_calls.append((username, payload))
        record = self.users[username]
        new_name = payload.get("name", username)
        record.update(payload)
        if new_name != username:
            self.users[new_name] = self.users.pop(username)
        return record

    async def delete_user(self, username: str) -> None:
        self.delete_calls.append(username)
        del self.users[username]

    async def assign_device_limit(self, username: str, device_limit: int) -> None:
        self.users[username]["profile"] = f"device-limit-{device_limit}"

    async def disconnect_user(self, username: str) -> None:
        self.active = [item for item in self.active if item.get("user") != username]

    async def reset_counters(self, username: str) -> None:
        self.reset_calls.append(username)
        self.users[username]["bytes-in"] = 0
        self.users[username]["bytes-out"] = 0


@pytest_asyncio.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.state.testing_session = TestingSession
    app.state.mikrotik = FakeMikroTik()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as test_client:
        await authenticate(test_client)
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


@pytest_asyncio.fixture
async def failure_client() -> AsyncIterator[tuple[httpx.AsyncClient, dict[str, bool]]]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    failure = {"commit": False}

    class FailingSession(Session):
        def commit(self) -> None:
            if failure["commit"]:
                failure["commit"] = False
                raise SQLAlchemyError("forced commit failure")
            super().commit()

    TestingSession = sessionmaker(
        bind=engine, class_=FailingSession, expire_on_commit=False
    )
    Base.metadata.create_all(engine)

    def override_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.state.testing_session = TestingSession
    app.state.mikrotik = FakeMikroTik()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as test_client:
        await authenticate(test_client)
        yield test_client, failure
    app.dependency_overrides.clear()
    engine.dispose()


@pytest_asyncio.fixture
async def reset_commit_failure_client() -> AsyncIterator[httpx.AsyncClient]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    commit_number = 0

    class FailingFinalResetSession(Session):
        def commit(self) -> None:
            nonlocal commit_number
            commit_number += 1
            if commit_number == 4:
                raise SQLAlchemyError("forced final reset commit failure")
            super().commit()

    TestingSession = sessionmaker(
        bind=engine, class_=FailingFinalResetSession, expire_on_commit=False
    )
    Base.metadata.create_all(engine)

    def override_db() -> Generator[Session, None, None]:
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.state.testing_session = TestingSession
    app.state.mikrotik = FakeMikroTik()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as test_client:
        await authenticate(test_client)
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.mark.asyncio
async def test_create_user_returns_enriched_view_without_password(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/api/users",
        json={
            "display_name": "Alice A",
            "mikrotik_username": "alice",
            "password": "private",
            "traffic_limit_bytes": 100,
            "device_limit": 2,
            "active": True,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body == {
        "display_name": "Alice A",
        "mikrotik_username": "alice",
        "traffic_limit_bytes": 100,
        "device_limit": 2,
        "active": True,
        "online": False,
        "bytes_in": 0,
        "bytes_out": 0,
        "total_bytes": 0,
        "remaining_bytes": 100,
        "usage_percentage": 0.0,
        "active_device_count": 0,
        "uptime": None,
        "sync_status": "in_sync",
        "sync_error": None,
    }
    assert "password" not in body


@pytest.mark.asyncio
async def test_list_search_and_detail_return_enriched_active_device_data(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={
            "display_name": "Alice A",
            "mikrotik_username": "alice",
            "traffic_limit_bytes": 100,
        },
    )
    await client.post(
        "/api/users",
        json={"display_name": "Bob B", "mikrotik_username": "bob"},
    )
    fake = app.state.mikrotik
    fake.users["alice"]["bytes-in"] = 25
    fake.users["alice"]["bytes-out"] = 25
    fake.active = [
        {
            ".id": "*S1",
            "user": "alice",
            "address": "10.0.0.2",
            "mac-address": "AA:BB",
            "uptime": "1h",
            "bytes-in": 5,
            "bytes-out": 6,
        }
    ]

    listed = await client.get("/api/users", params={"search": "ali"})
    detail = await client.get("/api/users/alice")

    assert listed.status_code == 200
    assert [item["mikrotik_username"] for item in listed.json()] == ["alice"]
    assert listed.json()[0]["total_bytes"] == 50
    assert listed.json()[0]["remaining_bytes"] == 50
    assert listed.json()[0]["usage_percentage"] == 50.0
    assert listed.json()[0]["active_device_count"] == 1
    assert detail.status_code == 200
    assert detail.json()["active_devices"] == [
        {
            "id": "*S1",
            "address": "10.0.0.2",
            "mac_address": "AA:BB",
            "uptime": "1h",
            "bytes_in": 5,
            "bytes_out": 6,
        }
    ]


@pytest.mark.asyncio
async def test_search_treats_sql_like_wildcards_as_literals(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Percent % User", "mikrotik_username": "percent"},
    )
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )

    response = await client.get("/api/users", params={"search": "%"})

    assert response.status_code == 200
    assert [item["mikrotik_username"] for item in response.json()] == ["percent"]


@pytest.mark.asyncio
async def test_patch_enable_disable_disconnect_and_delete_user(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    patched = await client.patch(
        "/api/users/alice",
        json={
            "display_name": "Alice Updated",
            "traffic_limit_bytes": 500,
            "device_limit": 3,
            "password": "new-private",
        },
    )
    disabled = await client.post("/api/users/alice/disable")
    enabled = await client.post("/api/users/alice/enable")
    app.state.mikrotik.active = [{".id": "*S", "user": "alice"}]
    disconnected = await client.post("/api/users/alice/disconnect")
    deleted = await client.delete("/api/users/alice")

    assert patched.status_code == 200
    assert patched.json()["display_name"] == "Alice Updated"
    assert patched.json()["traffic_limit_bytes"] == 500
    assert patched.json()["device_limit"] == 3
    assert "password" not in patched.json()
    assert disabled.status_code == 200 and disabled.json()["active"] is False
    assert enabled.status_code == 200 and enabled.json()["active"] is True
    assert disconnected.status_code == 204
    assert deleted.status_code == 204
    assert (await client.get("/api/users/alice")).status_code == 404


@pytest.mark.asyncio
async def test_display_name_only_and_empty_updates_do_not_patch_router(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    fake = app.state.mikrotik

    display_only = await client.patch(
        "/api/users/alice", json={"display_name": "Alice Local"}
    )
    empty = await client.patch("/api/users/alice", json={})

    assert display_only.status_code == 200
    assert display_only.json()["display_name"] == "Alice Local"
    assert empty.status_code == 200
    assert fake.update_calls == []


@pytest.mark.asyncio
async def test_missing_router_user_is_exposed_as_degraded_sync_state(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    del app.state.mikrotik.users["alice"]

    listed = await client.get("/api/users")
    detail = await client.get("/api/users/alice")

    assert listed.status_code == 200
    assert listed.json()[0]["sync_status"] == "error"
    assert "missing from router" in listed.json()[0]["sync_error"]
    assert detail.status_code == 502


@pytest.mark.asyncio
async def test_post_router_db_failures_never_report_success_and_compensate_or_degrade(
    failure_client: tuple[httpx.AsyncClient, dict[str, bool]],
) -> None:
    client, failure = failure_client
    fake = app.state.mikrotik

    failure["commit"] = True
    create = await client.post(
        "/api/users",
        json={"display_name": "Create", "mikrotik_username": "create"},
    )
    assert create.status_code == 502
    assert "create" not in fake.users

    created = await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    assert created.status_code == 201

    failure["commit"] = True
    update = await client.patch(
        "/api/users/alice", json={"traffic_limit_bytes": 500}
    )
    assert update.status_code == 502
    assert fake.users["alice"]["limit-bytes-total"] == "0"

    failure["commit"] = True
    disable = await client.post("/api/users/alice/disable")
    assert disable.status_code == 502
    assert fake.users["alice"]["disabled"] is False

    failure["commit"] = True
    delete = await client.delete("/api/users/alice")
    assert delete.status_code == 502
    assert "alice" not in fake.users
    detail = await client.get("/api/users/alice")
    assert detail.status_code == 502


@pytest.mark.asyncio
async def test_failed_update_compensation_persists_explicit_sync_error(
    failure_client: tuple[httpx.AsyncClient, dict[str, bool]],
) -> None:
    client, failure = failure_client
    fake = app.state.mikrotik
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    real_update = fake.update_user
    calls = 0

    async def fail_compensation(
        username: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RouterUnavailableError("offline")
        return await real_update(username, payload)

    fake.update_user = fail_compensation
    failure["commit"] = True
    response = await client.patch(
        "/api/users/alice", json={"traffic_limit_bytes": 500}
    )
    listed = await client.get("/api/users")

    assert response.status_code == 502
    assert listed.json()[0]["sync_status"] == "error"
    assert "database commit failed" in listed.json()[0]["sync_error"]


@pytest.mark.asyncio
async def test_reset_usage_shows_current_cycle_and_preserves_lifetime_history(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={
            "display_name": "Alice",
            "mikrotik_username": "alice",
            "traffic_limit_bytes": 1000,
        },
    )
    await client.post(
        "/api/users",
        json={"display_name": "Bob", "mikrotik_username": "bob"},
    )
    app.state.mikrotik.users["alice"]["bytes-in"] = 70
    app.state.mikrotik.users["alice"]["bytes-out"] = 30
    app.state.mikrotik.users["bob"]["bytes-in"] = 99

    first_reset = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "first-reset"}
    )
    immediately_after_reset = await client.get("/api/users/alice")
    app.state.mikrotik.users["alice"]["bytes-in"] = 10
    app.state.mikrotik.users["alice"]["bytes-out"] = 5
    detail = await client.get("/api/users/alice")
    second_reset = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "second-reset"}
    )
    alice_history = await client.get(
        "/api/users/alice/usage-history", params={"range": "today"}
    )
    bob_history = await client.get(
        "/api/users/bob/usage-history", params={"range": "today"}
    )

    assert first_reset.status_code == 204
    assert immediately_after_reset.json()["total_bytes"] == 0
    assert immediately_after_reset.json()["remaining_bytes"] == 1000
    assert immediately_after_reset.json()["usage_percentage"] == 0.0
    assert detail.json()["bytes_in"] == 10
    assert detail.json()["bytes_out"] == 5
    assert detail.json()["total_bytes"] == 15
    assert second_reset.status_code == 204
    assert [item["total_bytes"] for item in alice_history.json()] == [100, 115]
    assert all(item["total_bytes"] >= 0 for item in alice_history.json())
    assert bob_history.json() == []


@pytest.mark.asyncio
async def test_failed_reset_rolls_back_snapshot_and_offsets(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    app.state.mikrotik.users["alice"]["bytes-in"] = 50

    async def fail_reset(username: str) -> None:
        raise RouterUnavailableError("offline")

    app.state.mikrotik.reset_counters = fail_reset
    reset = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "failed-reset"}
    )
    history = await client.get(
        "/api/users/alice/usage-history", params={"range": "today"}
    )

    assert reset.status_code == 503
    assert history.json() == []
    with app.state.testing_session() as db:
        audit = db.scalar(select(UsageReset))
        assert audit is not None
        assert audit.status == "pending"
        assert audit.pre_reset_raw_in == 50
        assert audit.error is not None


@pytest.mark.asyncio
async def test_reset_usage_requires_key_and_duplicate_key_never_resets_twice(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    app.state.mikrotik.users["alice"]["bytes-in"] = 50

    missing = await client.post("/api/users/alice/reset-usage")
    first = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "same-key"}
    )
    duplicate = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "same-key"}
    )

    assert missing.status_code == 422
    assert first.status_code == 204
    assert duplicate.status_code == 204
    assert app.state.mikrotik.reset_calls == ["alice"]
    with app.state.testing_session() as db:
        audit = db.scalar(select(UsageReset))
        assert audit is not None
        assert audit.status == "completed"
        assert audit.pre_reset_raw_in == 50
        assert audit.prior_offset_in == 0


@pytest.mark.asyncio
async def test_reset_usage_rejects_unverified_post_reset_counters(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    app.state.mikrotik.users["alice"]["bytes-in"] = 50

    async def no_op_reset(username: str) -> None:
        app.state.mikrotik.reset_calls.append(username)

    app.state.mikrotik.reset_counters = no_op_reset
    response = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "unverified"}
    )

    assert response.status_code == 502
    with app.state.testing_session() as db:
        audit = db.scalar(select(UsageReset))
        assert audit is not None
        assert audit.status == "pending"
        assert audit.error is not None


@pytest.mark.asyncio
async def test_reset_usage_final_db_failure_is_finalized_on_same_key_retry(
    reset_commit_failure_client: httpx.AsyncClient,
) -> None:
    client = reset_commit_failure_client
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    app.state.mikrotik.users["alice"]["bytes-in"] = 50

    failed = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "retry-key"}
    )
    retried = await client.post(
        "/api/users/alice/reset-usage", headers={"Idempotency-Key": "retry-key"}
    )

    assert failed.status_code == 502
    assert retried.status_code == 204
    assert app.state.mikrotik.reset_calls == ["alice"]
    with app.state.testing_session() as db:
        audit = db.scalar(select(UsageReset))
        assert audit is not None and audit.status == "completed"
        user = db.scalar(select(User).where(User.mikrotik_username == "alice"))
        assert user is not None and user.usage_offset_in == 50


@pytest.mark.asyncio
async def test_api_maps_validation_missing_conflict_and_router_unavailable(
    client: httpx.AsyncClient,
) -> None:
    invalid = await client.post(
        "/api/users",
        json={
            "display_name": "Invalid",
            "mikrotik_username": "invalid",
            "device_limit": 0,
        },
    )
    missing = await client.get("/api/users/missing")
    await client.post(
        "/api/users",
        json={"display_name": "Alice", "mikrotik_username": "alice"},
    )
    conflict = await client.post(
        "/api/users",
        json={"display_name": "Other", "mikrotik_username": "alice"},
    )
    await client.post(
        "/api/users",
        json={"display_name": "Bob", "mikrotik_username": "bob"},
    )
    fake = app.state.mikrotik
    update_count = len(fake.update_calls)
    update_conflict = await client.patch(
        "/api/users/bob", json={"mikrotik_username": "alice"}
    )

    async def unavailable() -> list[dict[str, Any]]:
        raise RouterUnavailableError("offline")

    app.state.mikrotik.list_users = unavailable
    unavailable_response = await client.get("/api/users")

    assert invalid.status_code == 422
    assert missing.status_code == 404
    assert conflict.status_code == 409
    assert update_conflict.status_code == 409
    assert len(fake.update_calls) == update_count
    assert unavailable_response.status_code == 503
