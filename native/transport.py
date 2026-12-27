import base64
import http.client
import ipaddress
import json
import re
import ssl
from typing import Protocol


def endpoint(host, port, user):
    host = host.strip()
    if (
        not user
        or ":" in user
        or any(ord(c) < 32 for c in user)
        or not 1 <= port <= 65535
        or "%" in host
    ):
        raise ValueError
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        host = host.encode("idna").decode().lower()
        if len(host) > 253 or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in host.split(".")
        ):
            raise ValueError
    return host, port, user


class Transport(Protocol):
    def open(self, host: str, port: int, user: str, password: str) -> str: ...
    def close(self) -> None: ...


class ConnectionFailure(Exception):
    pass


class Rest:
    def __init__(self, cafile=None):
        self.context = ssl.create_default_context(cafile=cafile)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.client = None
        self._authorization = None

    def open(self, host, port, user, password):
        self.close()
        host, port, user = endpoint(host, port, user)
        if not password:
            raise ConnectionFailure("auth")
        client = http.client.HTTPSConnection(
            host, port, timeout=8, context=self.context
        )
        try:
            client.connect()
            token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
            auth = "Basic " + token
            client.request(
                "GET",
                "/rest/system/identity",
                headers={"Authorization": auth, "Accept": "application/json"},
            )
            response = client.getresponse()
            if response.status in (401, 403):
                raise ConnectionFailure("auth")
            if response.status != 200:
                raise ConnectionFailure("response")
            raw = response.read(65537)
            if len(raw) > 65536:
                raise ConnectionFailure("response")
            data = json.loads(raw.decode("utf8"))
            if isinstance(data, list) and len(data) == 1:
                data = data[0]
            name = data.get("name") if isinstance(data, dict) else None
            if (
                not isinstance(name, str)
                or not name
                or len(name) > 256
                or not name.isprintable()
            ):
                raise ConnectionFailure("response")
            self.client = client
            self._authorization = auth
            return name
        except ssl.SSLError:
            raise ConnectionFailure("tls") from None
        except (ValueError, RecursionError):
            raise ConnectionFailure("response") from None
        except (OSError, http.client.HTTPException):
            raise ConnectionFailure("network") from None
        finally:
            if not self.client:
                client.close()

    def close(self):
        self._authorization = None
        if self.client:
            self.client.close()
            self.client = None
