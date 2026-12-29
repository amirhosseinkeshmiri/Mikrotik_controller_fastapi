import base64
from hashlib import sha256
from dataclasses import replace
import http.client
import ipaddress
import json
import re
import ssl
import socket
import uuid
from threading import Event
import hotspot
from hotspot import FIELDS, Router, Snapshot, parse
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
    def mutate(self, token, action, uid, values): ...
    def snapshot(self, stop: Event) -> Snapshot: ...
    def close(self) -> None: ...


class ConnectionFailure(Exception):
    pass


class VerifiedConnection(http.client.HTTPSConnection):
    fingerprint = None

    def connect(self):
        super().connect()
        digest = sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
        if self.fingerprint is not None and digest != self.fingerprint:
            self.close()
            raise ConnectionFailure("stale")
        self.fingerprint = digest


class Rest:
    def __init__(self, cafile=None):
        self.timeout = 8
        self.detailed = False
        self.context = ssl.create_default_context(cafile=cafile)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.client = None
        self.token = None
        self._authorization = None

    def open(self, host, port, user, password):
        self.close()
        host, port, user = endpoint(host, port, user)
        if not password:
            raise ConnectionFailure("auth")
        client = VerifiedConnection(
            host, port, timeout=self.timeout, context=self.context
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
            if response.status == 403:
                raise ConnectionFailure("permission")
            if response.status == 401:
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
            self.token = uuid.uuid4().hex
            self.stream = uuid.uuid4().hex
            self.last_observed = None
            self.router = Router(host, port, name, client.fingerprint)
            self.client = client
            self._authorization = auth
            return name
        except (
            ssl.SSLError,
            ConnectionRefusedError,
            ConnectionResetError,
            http.client.BadStatusLine,
        ) as exc:
            from native_api import reason

            if isinstance(exc, ssl.SSLError) and not self.detailed:
                raise ConnectionFailure("tls") from None
            raise ConnectionFailure(
                "terminated"
                if isinstance(exc, http.client.RemoteDisconnected)
                else "protocol"
                if isinstance(exc, http.client.BadStatusLine)
                else reason(exc)
            ) from None
        except TimeoutError:
            raise ConnectionFailure("timeout") from None
        except (ValueError, RecursionError):
            raise ConnectionFailure("response") from None
        except (OSError, http.client.HTTPException):
            raise ConnectionFailure("network") from None
        finally:
            if not self.client:
                client.close()

    def read_version(self):
        client = self.client
        try:
            client.request(
                "GET",
                "/rest/system/resource?.proplist=version",
                headers={"Authorization": self._authorization},
            )
            response = client.getresponse()
            if response.status == 200:
                data = json.loads(response.read(65536))
                if isinstance(data, list):
                    data = data[0]
                value = data["version"]
                if isinstance(value, str) and value.isprintable() and len(value) <= 100:
                    self.version = value
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OSError,
            http.client.HTTPException,
            RecursionError,
        ):
            pass
        finally:
            if client:
                client.close()

    def snapshot(self, stop):
        client, auth, token = self.client, self._authorization, self.token
        if not client or not auth:
            raise ConnectionFailure("network")
        # Do not fabricate timestamps for fast consecutive pre/post checks.
        # Let a low-resolution clock tick before starting a distinct observation.
        for _ in range(50):
            if hotspot.utc_now() != self.last_observed:
                break
            if stop.wait(0.001):
                raise ConnectionFailure("cancel")
        else:
            raise ConnectionFailure("clock")
        data = {}
        try:
            for path, fields in FIELDS.items():
                if stop.is_set():
                    raise ConnectionFailure("cancel")
                url = (
                    "/rest/ip/hotspot"
                    + ("/" + path if path else "")
                    + "?.proplist="
                    + fields
                )
                client.request(
                    "GET",
                    url,
                    headers={"Authorization": auth, "Accept": "application/json"},
                )
                response = client.getresponse()
                if response.status != 200:
                    raise ConnectionFailure(
                        {
                            401: "auth",
                            403: "permission",
                            408: "timeout",
                            429: "busy_router",
                        }.get(response.status, "response")
                    )
                raw = response.read(8388609)
                if len(raw) > 8388608:
                    raise ConnectionFailure("response")
                result = json.loads(raw)
                if not isinstance(result, list) or any(
                    not isinstance(row, dict) for row in result
                ):
                    raise ConnectionFailure("response")
                keys = fields.split(",")
                data[path] = [{key: r[key] for key in keys if key in r} for r in result]
            if stop.is_set():
                raise ConnectionFailure("cancel")
            self._verify_identity(client, token, {"Authorization": auth})
            snapshot = replace(parse(self.router, data), stream=self.stream)
            self.last_observed = snapshot.observed
            return snapshot
        except TimeoutError:
            raise ConnectionFailure("timeout") from None
        except ssl.SSLError:
            raise ConnectionFailure("tls") from None
        except (ValueError, RecursionError, KeyError, TypeError):
            raise ConnectionFailure("response") from None
        except (OSError, http.client.HTTPException):
            raise ConnectionFailure("network") from None
        finally:
            client.close()

    def close(self):
        self.token = None
        self._authorization = None
        if self.client:
            sock = self.client.sock
            if sock:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            self.client.close()
            self.client = None

    def _verify_identity(self, client, token, headers):
        client.request("GET", "/rest/system/identity", headers=headers)
        response = client.getresponse()
        if response.status != 200:
            raise ConnectionFailure(
                "permission" if response.status in (401, 403) else "network"
            )
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ConnectionFailure("response")
        identity = json.loads(raw)
        if isinstance(identity, list) and len(identity) == 1:
            identity = identity[0]
        if (
            not isinstance(identity, dict)
            or identity.get("name") != self.router.identity
            or token != self.token
            or self.client is not client
        ):
            raise ConnectionFailure("stale")

    def mutate(self, token, action, uid, values):
        from changes import route

        method, path, body = route(action, uid, values)
        client = self.client
        if not token or token != self.token or not client:
            raise ConnectionFailure("stale")
        headers = {
            "Authorization": self._authorization,
            "Content-Type": "application/json",
        }
        sent = False
        try:
            self._verify_identity(client, token, headers)
            sent = True
            client.request(
                method,
                "/rest/ip/hotspot/" + path,
                body=json.dumps(body).encode() if body is not None else None,
                headers=headers,
            )
            response = client.getresponse()
            if response.status in (401, 403):
                raise ConnectionFailure("permission")
            if response.status in (400, 404, 405, 409, 422):
                raise ConnectionFailure("rejected")
            if not 200 <= response.status < 300:
                raise ConnectionFailure("uncertain")
            # RouterOS write replies can contain secrets. Never decode or log them.
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            raise ConnectionFailure("uncertain" if sent else "network") from None
        finally:
            client.close()
