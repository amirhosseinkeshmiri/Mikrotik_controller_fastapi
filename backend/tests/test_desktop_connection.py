import ssl

import httpx
import pytest

from app.desktop_connection import Connection, connection_error, read_router
from app.services.mikrotik import RouterError


@pytest.mark.asyncio
async def test_read_only_snapshot_omits_router_passwords():
    paths = []

    def respond(request):
        assert request.method == "GET"
        assert request.url.scheme == "https"
        assert ".proplist" in request.url.params
        paths.append(request.url.path)
        if request.url.path.endswith("/resource"):
            return httpx.Response(200, json={"version": "7.23", "cpu-load": "5"})
        if request.url.path.endswith("/identity"):
            return httpx.Response(200, json={"name": "lab"})
        return httpx.Response(200, json=[{"name": "sample", "password": "discard"}])

    result = await read_router(
        Connection(host="router.example", username="reader", password="sample"),
        httpx.MockTransport(respond),
    )
    assert len(paths) == 6
    assert result["identity"] == {"name": "lab"}
    assert result["users"] == [{"name": "sample"}]


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "code"), [(401, "credentials"), (403, "permissions"), (404, "rest-unavailable")])
async def test_http_errors(status, code):
    with pytest.raises(RouterError) as error:
        await read_router(
            Connection(host="router.example", username="reader", password="sample"),
            httpx.MockTransport(lambda _: httpx.Response(status)),
        )
    assert connection_error(error.value)[0] == code


@pytest.mark.asyncio
async def test_invalid_ca_stops_before_transport():
    with pytest.raises(ssl.SSLError) as error:
        await read_router(Connection(host="router.example", username="reader", password="sample", ca="garbage"))
    assert connection_error(error.value)[0] == "tls"
