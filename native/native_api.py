"""RouterOS 7 synchronous sentences, one in-flight request, bounded I/O, no payload logging."""

import hashlib, socket, ssl, time, uuid
from dataclasses import replace
from threading import Event
from hotspot import Router, FIELDS, parse
from transport import ConnectionFailure as Failure, endpoint

PORTS = (443, 8729, 8728)
METHODS = ("https", "api-ssl", "api")


def reason(e):
    if isinstance(e, Failure):
        return str(e)
    if isinstance(e, ssl.SSLCertVerificationError):
        return {62: "mismatch", 64: "mismatch", 10: "expired"}.get(
            e.verify_code, "trust"
        )
    if isinstance(e, ssl.SSLError):
        return "protocol" if e.reason == "WRONG_VERSION_NUMBER" else "handshake"
    if isinstance(e, TimeoutError):
        return "timeout"
    if isinstance(e, ConnectionRefusedError):
        return "refused"
    if isinstance(e, (ConnectionResetError, BrokenPipeError, EOFError)):
        return "terminated"
    return "network"


def context(ca):
    ctx = ssl.create_default_context()
    if ca:
        try:
            ctx.load_verify_locations(cafile=ca)
        except (ValueError, OSError):
            raise Failure("trust") from None
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def probe(host, port, tls, timeout, ca, stop):
    if stop.is_set():
        return "cancel"
    try:
        with socket.create_connection((host, port), timeout) as raw:
            if not tls:
                return "tcp"
            with context(ca).wrap_socket(raw, server_hostname=host):
                return "tls_ok"
    except Exception as e:
        return reason(e)


def length(n):
    if n < 128:
        return bytes([n])
    if n < 16384:
        return (n | 0x8000).to_bytes(2)
    if n < 2097152:
        return (n | 0xC00000).to_bytes(3)
    if n <= 8388608:
        return (n | 0xE0000000).to_bytes(4)
    raise Failure("protocol")


def encode(words):
    return b"".join(length(len(b)) + b for b in (w.encode() for w in words)) + b"\0"


class Api:
    native_api = True
    token = None
    sock = None

    def __init__(self, secure=True, timeout=8, ca="", ack=False):
        self.secure, self.timeout, self.ca, self.ack = secure, timeout, ca, ack
        self.stop = Event()

    def close(self):
        self.stop.set()
        self.token = None
        s, self.sock = self.sock, None
        if s:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()

    def call(self, path, attrs=None, stop=None, write=False):
        deadline = time.monotonic() + self.timeout
        remaining = 8388608
        s = self.sock

        def read(n):
            nonlocal remaining
            remaining -= n
            if remaining < 0:
                raise Failure("protocol")
            buf = bytearray()
            while len(buf) < n:
                if self.stop.is_set() or (stop and stop.is_set()):
                    raise Failure("cancel")
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                s.settimeout(min(0.25, left))
                try:
                    data = s.recv(n - len(buf))
                except socket.timeout:
                    continue
                if not data:
                    raise EOFError
                buf.extend(data)
            return bytes(buf)

        if not s or self.stop.is_set() or (stop and stop.is_set()):
            raise Failure("cancel")
        try:
            s.settimeout(self.timeout)
            s.sendall(
                encode([path, *["=" + k + "=" + v for k, v in (attrs or {}).items()]])
            )
            rows = []
            trap = None
            while True:
                words = []
                while True:
                    a = read(1)[0]
                    if not a:
                        break
                    count = (
                        0
                        if a < 128
                        else 1
                        if a < 192
                        else 2
                        if a < 224
                        else 3
                        if a < 240
                        else 4
                    )
                    if a > 240 or len(words) >= 256:
                        raise Failure("protocol")
                    n = ((a & (127 >> count)) << (8 * count)) + int.from_bytes(
                        read(count)
                    )
                    if not n:
                        raise Failure("protocol")
                    words.append(read(n).decode())
                if not words:
                    raise Failure("protocol")
                fields = {}
                for w in words[1:]:
                    k, sep, v = w[1:].partition("=")
                    if not w.startswith("=") or not sep or not k or k in fields:
                        raise Failure("protocol")
                    fields[k] = v
                kind = words[0]
                if kind == "!done":
                    if trap:
                        raise Failure(trap)
                    if path == "/login" and "ret" in fields:
                        raise Failure("protocol")
                    return rows
                if kind == "!re":
                    if len(rows) >= 100000:
                        raise Failure("response")
                    rows.append(fields)
                elif kind == "!trap":
                    msg = fields.get("message", "").lower()
                    trap = (
                        "permission"
                        if "permission" in msg or "not enough" in msg
                        else "auth"
                        if path == "/login"
                        else "rejected"
                    )
                elif kind == "!fatal":
                    raise Failure("terminated")
                elif kind != "!empty":
                    raise Failure("protocol")
        except Exception as e:
            code = "protocol" if isinstance(e, UnicodeError) else reason(e)
            if code not in ("auth", "permission", "rejected"):
                self.close()
                if write:
                    code = "uncertain"
            raise Failure(code) from None

    def single(self, menu, key, stop=None):
        rows = self.call("/system/" + menu + "/print", {".proplist": key}, stop)
        v = rows[0].get(key) if len(rows) == 1 else None
        if not v or not v.isprintable() or len(v) > 256:
            raise Failure("response")
        return v

    def open(self, host, port, user, password):
        if not self.secure and not self.ack:
            raise Failure("consent")
        if not password:
            raise Failure("auth")
        host, port, user = endpoint(host, port, user)
        try:
            self.sock = socket.create_connection((host, port), self.timeout)
            if self.stop.is_set():
                raise Failure("cancel")
            fp = ""
            if self.secure:
                self.sock = context(self.ca).wrap_socket(
                    self.sock, server_hostname=host
                )
                fp = hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
            self.call("/login", {"name": user, "password": password})
            name = self.single("identity", "name")
            self.version = self.single("resource", "version")
            self.router = Router(host, port, name, fp)
            self.stream = uuid.uuid4().hex
            self.token = uuid.uuid4().hex
            return name
        except Exception as e:
            self.close()
            raise Failure(reason(e)) from None

    def check(self, stop=None):
        if (
            not self.token
            or self.single("identity", "name", stop) != self.router.identity
        ):
            self.close()
            raise Failure("stale")

    def snapshot(self, stop):
        data = {}
        for menu, fields in FIELDS.items():
            path = "/ip/hotspot" + ("/" + menu if menu else "") + "/print"
            data[menu] = self.call(path, {".proplist": fields}, stop)
        self.check(stop)
        return replace(parse(self.router, data), stream=self.stream)

    def mutate(self, token, action, uid, values):
        from changes import route

        if not token or token != self.token:
            raise Failure("stale")
        route(action, uid, values)
        if action in ("clone", "reset"):
            raise Failure("unsupported")
        command = {
            "add": "user/add",
            "edit": "user/set",
            "enable": "user/set",
            "disable": "user/set",
            "block": "user/set",
            "disconnect": "active/remove",
            "delete": "user/remove",
        }.get(action)
        if not command:
            raise Failure("unsupported")
        self.check()
        self.call(
            "/ip/hotspot/" + command,
            {**values, **({".id": uid} if uid else {})},
            write=True,
        )
