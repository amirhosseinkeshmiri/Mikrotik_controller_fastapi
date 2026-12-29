"""RouterOS HotSpot domain. None is unknown, never an implicit zero."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from collections import defaultdict

FIELDS = {
    "user": ".id,name,comment,uptime,server,profile,dynamic,disabled,address,mac-address,bytes-in,bytes-out,limit-bytes-in,limit-bytes-out,limit-bytes-total,limit-uptime",
    "active": ".id,user,server,radius,domain,address,mac-address,uptime,idle-time,session-time-left,bytes-in,bytes-out",
    "user/profile": ".id,name,rate-limit,session-timeout",
    "": "name",
}


class Access(Enum):
    ENABLED = 0
    DISABLED = 1
    UNKNOWN = 2


class Status(Enum):
    OFFLINE = 0
    ONLINE = 1
    UNKNOWN = 2


def number(v):
    if type(v) not in (int, str) or not re.fullmatch(r"[0-9]{1,20}", str(v)):
        return None
    n = int(v)
    return n if n < 2**64 else None


def duration(v):
    if number(v) is not None:
        return number(v)
    if not isinstance(v, str) or not v or len(v) > 64:
        return None
    clock = re.fullmatch(r"(?:(\d+)w)?(?:(\d+)d)?(\d+):([0-5]\d):([0-5]\d)", v)
    parts = clock or re.fullmatch(
        r"(?:(\d+)w)?(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", v
    )
    if parts:
        return number(
            sum(
                int(x or 0) * scale
                for x, scale in zip(parts.groups(), (604800, 86400, 3600, 60, 1))
            )
        )


def field(row, key, required=False):
    v = row.get(key)
    if (
        isinstance(v, str)
        and v
        and len(v) <= 512
        and v.replace("\u200c", "").isprintable()
    ):
        return v
    if required or v not in (None, ""):
        raise ValueError(key)
    return None


@dataclass(frozen=True)
class Router:
    host: str
    port: int
    identity: str
    fingerprint: str = ""
    ledger: str = ""


@dataclass(frozen=True)
class Counters:
    download: int | None
    upload: int | None

    @property
    def total(self):
        if self.download is not None and self.upload is not None:
            return self.download + self.upload

    @classmethod
    def read(cls, row):
        return cls(number(row.get("bytes-out")), number(row.get("bytes-in")))


@dataclass(frozen=True)
class Limits:
    total: int | None
    download: int | None
    upload: int | None
    uptime: int | None


@dataclass(frozen=True)
class Profile:
    name: str
    speed: str | None
    id: str | None = None
    timeout: str | None = None


@dataclass(frozen=True)
class Session:
    id: str
    user: str
    server: str | None
    ip: str | None
    mac: str | None
    uptime: int | None
    idle: int | None
    left: int | None
    traffic: Counters
    radius: bool | None = None
    domain: str | None = None


@dataclass(frozen=True)
class User:
    id: str
    name: str
    server: str | None
    profile: Profile | None
    access: Access
    ip: str | None
    mac: str | None
    traffic: Counters
    limits: Limits
    sessions: tuple[Session, ...]
    status: Status
    comment: str = ""
    uptime: int | None = None


@dataclass(frozen=True)
class Snapshot:
    router: Router
    observed: datetime
    users: tuple[User, ...]
    sessions: tuple[Session, ...]
    servers: tuple[str, ...]
    profiles: tuple[Profile, ...] = ()
    history: dict | None = None
    stream: str = ""

    @property
    def counts(self):
        return (
            len(self.users),
            sum(u.status == Status.ONLINE for u in self.users),
            sum(u.status == Status.OFFLINE for u in self.users),
            sum(u.access == Access.DISABLED for u in self.users),
            len(self.sessions),
        )


def rows(data, key, unique):
    result = data[key]
    if not isinstance(result, list):
        raise ValueError(key)
    seen = set()
    for r in result:
        if not isinstance(r, dict):
            raise ValueError(key)
        uid = field(r, unique, True)
        if uid in seen:
            raise ValueError(key)
        seen.add(uid)
        yield r


def utc_now():
    return datetime.now(timezone.utc)


def parse(router, data):
    profiles = {
        r["name"]: Profile(
            r["name"],
            field(r, "rate-limit"),
            field(r, ".id"),
            field(r, "session-timeout"),
        )
        for r in rows(data, "user/profile", "name")
    }
    servers = tuple(r["name"] for r in rows(data, "", "name"))
    sessions = []
    for r in rows(data, "active", ".id"):
        s = Session(
            r[".id"],
            field(r, "user", True),
            field(r, "server"),
            field(r, "address"),
            field(r, "mac-address"),
            *[duration(r.get(k)) for k in ("uptime", "idle-time", "session-time-left")],
            Counters.read(r),
            {"true": True, "false": False, "yes": True, "no": False}.get(
                str(r.get("radius")).lower()
            ),
            field(r, "domain"),
        )
        sessions.append(s)
    users = []
    accounts = [
        r
        for r in rows(data, "user", ".id")
        if str(r.get("dynamic", "false")).lower() not in ("true", "yes", "1")
    ]
    candidates = defaultdict(list)
    for r in accounts:
        candidates[field(r, "name", True)].append((r[".id"], field(r, "server")))
    matches = defaultdict(list)
    ambiguous = set()
    for s in sessions:
        if s.radius or s.domain:
            continue
        options = [
            (uid, server)
            for uid, server in candidates.get(s.user, ())
            if not s.server or server in (None, "all", s.server)
        ]
        if len(options) == 1 and (options[0][1] in (None, "all") or s.server):
            matches[options[0][0]].append(s)
        else:
            ambiguous.update(uid for uid, _ in options)
    for r in accounts:
        uid = r[".id"]
        profile = field(r, "profile")
        disabled = str(r.get("disabled")).lower()
        access = (
            Access.DISABLED
            if disabled in ("true", "yes", "1")
            else Access.ENABLED
            if disabled in ("false", "no", "0")
            else Access.UNKNOWN
        )
        limits = Limits(
            *[number(r.get("limit-bytes-" + k)) for k in ("total", "out", "in")],
            duration(r.get("limit-uptime")),
        )
        active = tuple(matches[uid])
        status = (
            Status.ONLINE
            if active
            else Status.UNKNOWN
            if uid in ambiguous
            else Status.OFFLINE
        )
        users.append(
            User(
                uid,
                r["name"],
                field(r, "server"),
                profiles.get(profile, Profile(profile, None)) if profile else None,
                access,
                field(r, "address"),
                field(r, "mac-address"),
                Counters.read(r),
                limits,
                active,
                status,
                field(r, "comment") or "",
                duration(r.get("uptime")),
            )
        )
    return Snapshot(
        router,
        utc_now(),
        tuple(users),
        tuple(sessions),
        servers,
        tuple(profiles.values()),
    )
