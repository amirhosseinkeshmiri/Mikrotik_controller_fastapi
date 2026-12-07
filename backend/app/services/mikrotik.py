import logging
import ssl
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class RouterError(Exception):
    """Base error for RouterOS operations."""


class RouterUnavailableError(RouterError):
    pass


class RouterNotFoundError(RouterError):
    pass


class RouterConflictError(RouterError):
    pass


class RouterValidationError(RouterError):
    pass


_NUMERIC_FIELDS = {
    "bytes-in",
    "bytes-out",
    "limit-bytes-total",
    "shared-users",
    "uptime-secs",
}
_BOOLEAN_FIELDS = {"disabled", "dynamic", "blocked", "authorized"}


def _parse_record(record: dict[str, Any]) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for key, value in record.items():
        if (
            key in _BOOLEAN_FIELDS
            and isinstance(value, str)
            and value.lower() in {"true", "false"}
        ):
            parsed[key] = value.lower() == "true"
        elif key in _NUMERIC_FIELDS and isinstance(value, str):
            try:
                parsed[key] = int(value)
            except ValueError as exc:
                raise RouterError(
                    f"router returned invalid numeric field: {key}"
                ) from exc
        else:
            parsed[key] = value
    return parsed


def _record(value: Any, *, require_id: bool = False) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RouterError("router returned an invalid record")
    if require_id and not value.get(".id"):
        raise RouterError("router record is missing .id")
    return _parse_record(value)


def _records(value: Any, *, require_id: bool = False) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise RouterError("router returned an invalid record list")
    return [_record(item, require_id=require_id) for item in value]


class MikroTikService:
    """Async RouterOS REST client for HotSpot users and sessions."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        tls_context: ssl.SSLContext | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._tls_context = tls_context

    @property
    def _base_url(self) -> str:
        scheme = "https" if self._settings.mikrotik_use_ssl else "http"
        return f"{scheme}://{self._settings.mikrotik_host}:{self._settings.mikrotik_port}"

    def _client(self) -> httpx.AsyncClient:
        timeout = httpx.Timeout(connect=3.0, read=3.0, write=3.0, pool=3.0)
        return httpx.AsyncClient(
            base_url=self._base_url,
            auth=(self._settings.mikrotik_username, self._settings.mikrotik_password),
            timeout=timeout,
            verify=self._tls_context or self._settings.mikrotik_verify_ssl,
            transport=self._transport,
            trust_env=self._tls_context is None,
        )

    async def read_rest(self, resource: str, fields: tuple[str, ...]) -> Any:
        return await self._request("GET", f"/rest{resource}?.proplist={','.join(fields)}")

    async def _request(
        self, method: str, path: str, *, json: dict[str, Any] | None = None
    ) -> Any:
        try:
            async with self._client() as client:
                response = await client.request(method, path, json=json)
        except (httpx.HTTPError, OSError) as exc:
            logger.info("MikroTik request failed")
            raise RouterUnavailableError("router unavailable") from exc
        if response.status_code == 404:
            raise RouterNotFoundError("router resource not found")
        if response.status_code == 409:
            raise RouterConflictError("router resource conflict")
        if response.status_code in {400, 422}:
            raise RouterValidationError("router rejected request")
        if response.status_code >= 500:
            raise RouterUnavailableError("router unavailable")
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise RouterError("router request failed") from exc
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise RouterError("router returned invalid JSON") from exc

    async def check_connection(self) -> bool:
        try:
            await self._request("GET", "/rest/system/resource")
            return True
        except RouterError:
            return False

    async def list_users(self) -> list[dict[str, Any]]:
        result = await self._request("GET", "/rest/ip/hotspot/user")
        return _records(result, require_id=True)

    async def get_user(self, username: str) -> dict[str, Any]:
        for user in await self.list_users():
            if user.get("name") == username:
                return user
        raise RouterNotFoundError("hotspot user not found")

    async def create_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self._request("PUT", "/rest/ip/hotspot/user", json=payload)
        return _record(result, require_id=True)

    async def update_user(
        self, username: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        user = await self.get_user(username)
        if not payload:
            return user
        path = self._resource_path("/rest/ip/hotspot/user", str(user[".id"]))
        result = await self._request("PATCH", path, json=payload)
        return _record(result, require_id=True) if result else {**user, **payload}

    async def delete_user(self, username: str) -> None:
        user = await self.get_user(username)
        path = self._resource_path("/rest/ip/hotspot/user", str(user[".id"]))
        await self._request("DELETE", path)

    async def list_active_users(self) -> list[dict[str, Any]]:
        result = await self._request("GET", "/rest/ip/hotspot/active")
        return _records(result, require_id=True)

    async def disconnect_user(self, username: str) -> None:
        sessions = [
            session
            for session in await self.list_active_users()
            if session.get("user") == username
        ]
        if not sessions:
            raise RouterNotFoundError("active session not found")
        for session in sessions:
            path = self._resource_path(
                "/rest/ip/hotspot/active", str(session[".id"])
            )
            await self._request("DELETE", path)

    async def reset_counters(self, username: str) -> None:
        user = await self.get_user(username)
        await self._request(
            "POST", "/rest/ip/hotspot/user/reset-counters", json={".id": user[".id"]}
        )

    async def ensure_device_limit_profile(self, device_limit: int) -> str:
        if device_limit < 1:
            raise RouterValidationError("device limit must be positive")
        name = f"device-limit-{device_limit}"
        profiles = _records(
            await self._request("GET", "/rest/ip/hotspot/user/profile"),
            require_id=True,
        )
        if not any(profile.get("name") == name for profile in profiles):
            created = await self._request(
                "PUT",
                "/rest/ip/hotspot/user/profile",
                json={"name": name, "shared-users": str(device_limit)},
            )
            _record(created, require_id=True)
        return name

    async def assign_device_limit(self, username: str, device_limit: int) -> None:
        profile = await self.ensure_device_limit_profile(device_limit)
        await self.update_user(username, {"profile": profile})

    @staticmethod
    def _resource_path(base: str, resource_id: str) -> str:
        return f"{base}/{quote(resource_id, safe='')}"
