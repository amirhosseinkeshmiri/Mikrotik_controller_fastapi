import httpx
import pytest

from app.config import Settings
from app.services.mikrotik import MikroTikService, RouterError


@pytest.mark.asyncio
async def test_list_users_parses_routeros_numeric_and_boolean_fields() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/rest/ip/hotspot/user"
        return httpx.Response(
            200,
            json=[
                {
                    ".id": "*1",
                    "name": "alice",
                    "disabled": "false",
                    "bytes-in": "12",
                    "bytes-out": "30",
                    "limit-bytes-total": "100",
                }
            ],
        )

    service = MikroTikService(
        Settings(mikrotik_password="secret"),
        transport=httpx.MockTransport(handler),
    )

    users = await service.list_users()

    assert users == [
        {
            ".id": "*1",
            "name": "alice",
            "disabled": False,
            "bytes-in": 12,
            "bytes-out": 30,
            "limit-bytes-total": 100,
        }
    ]


@pytest.mark.asyncio
async def test_router_parser_only_converts_declared_boolean_fields() -> None:
    service = MikroTikService(
        Settings(mikrotik_password="secret"),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json=[
                    {
                        ".id": "*1",
                        "name": "true",
                        "comment": "false",
                        "disabled": "true",
                    }
                ],
            )
        ),
    )

    users = await service.list_users()

    assert users[0]["name"] == "true"
    assert users[0]["comment"] == "false"
    assert users[0]["disabled"] is True


@pytest.mark.asyncio
async def test_user_crud_targets_routeros_hotspot_user_resources() -> None:
    requests: list[tuple[str, str, dict | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = httpx.Response(200, content=request.content).json() if request.content else None
        requests.append((request.method, request.url.path, body))
        if request.method == "GET":
            return httpx.Response(200, json=[{".id": "*A", "name": "alice"}])
        return httpx.Response(200, json={".id": "*A", "name": "alice"})

    service = MikroTikService(
        Settings(mikrotik_password="secret"),
        transport=httpx.MockTransport(handler),
    )

    created = await service.create_user({"name": "alice", "password": "private"})
    fetched = await service.get_user("alice")
    unchanged = await service.update_user("alice", {})
    await service.update_user("alice", {"disabled": True})
    await service.delete_user("alice")

    assert created["name"] == "alice"
    assert fetched[".id"] == "*A"
    assert unchanged == fetched
    assert requests == [
        ("PUT", "/rest/ip/hotspot/user", {"name": "alice", "password": "private"}),
        ("GET", "/rest/ip/hotspot/user", None),
        ("GET", "/rest/ip/hotspot/user", None),
        ("GET", "/rest/ip/hotspot/user", None),
        ("PATCH", "/rest/ip/hotspot/user/*A", {"disabled": True}),
        ("GET", "/rest/ip/hotspot/user", None),
        ("DELETE", "/rest/ip/hotspot/user/*A", None),
    ]


@pytest.mark.asyncio
async def test_session_reset_and_device_profile_operations_use_router_ids() -> None:
    requests: list[tuple[str, str, dict | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = httpx.Response(200, content=request.content).json() if request.content else None
        requests.append((request.method, request.url.path, body))
        if request.url.path == "/rest/ip/hotspot/active":
            return httpx.Response(200, json=[{".id": "*S", "user": "alice", "bytes-in": "9"}])
        if request.url.path == "/rest/ip/hotspot/user":
            return httpx.Response(200, json=[{".id": "*U", "name": "alice"}])
        if request.url.path == "/rest/ip/hotspot/user/profile":
            if request.method == "GET":
                return httpx.Response(200, json=[])
            return httpx.Response(200, json={".id": "*P", "name": "device-limit-3"})
        return httpx.Response(200, json={})

    service = MikroTikService(
        Settings(mikrotik_password="secret"),
        transport=httpx.MockTransport(handler),
    )

    active = await service.list_active_users()
    await service.disconnect_user("alice")
    await service.reset_counters("alice")
    profile = await service.ensure_device_limit_profile(3)
    await service.assign_device_limit("alice", 3)

    assert active[0]["bytes-in"] == 9
    assert profile == "device-limit-3"
    assert ("DELETE", "/rest/ip/hotspot/active/*S", None) in requests
    assert ("POST", "/rest/ip/hotspot/user/reset-counters", {".id": "*U"}) in requests
    assert (
        "PUT",
        "/rest/ip/hotspot/user/profile",
        {"name": "device-limit-3", "shared-users": "3"},
    ) in requests
    assert ("PATCH", "/rest/ip/hotspot/user/*U", {"profile": "device-limit-3"}) in requests


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "response"),
    [
        ("list", httpx.Response(200, json={".id": "*1"})),
        ("create", httpx.Response(200, json={"name": "alice"})),
        ("invalid-json", httpx.Response(200, text="not-json")),
        (
            "invalid-number",
            httpx.Response(
                200, json=[{".id": "*1", "name": "alice", "bytes-in": "bad"}]
            ),
        ),
    ],
)
async def test_successful_router_responses_with_invalid_json_shapes_raise_router_error(
    operation: str, response: httpx.Response
) -> None:
    service = MikroTikService(
        Settings(mikrotik_password="secret"),
        transport=httpx.MockTransport(lambda request: response),
    )

    with pytest.raises(RouterError):
        if operation == "create":
            await service.create_user({"name": "alice"})
        else:
            await service.list_users()
