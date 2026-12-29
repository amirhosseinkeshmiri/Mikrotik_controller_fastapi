"""Finite HotSpot mutations and read-back verification. No generic command path."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import accounting
from dataclasses import replace
import json, re, uuid
from threading import Event
from PySide6.QtCore import QLockFile
from hotspot import Access, Status, number, duration
from transport import ConnectionFailure

LIMITS = ("limit-bytes-total", "limit-bytes-in", "limit-bytes-out")
ALLOWED = {
    "name",
    "server",
    "profile",
    "password",
    "comment",
    "disabled",
    "limit-uptime",
    *LIMITS,
}
ACTIONS = ("add", "edit", "delete", "enable", "disable", "disconnect", "reset", "block")


def require(value, error="invalid"):
    if not value:
        raise ConnectionFailure(error)


def valid_id(uid):
    return isinstance(uid, str) and re.fullmatch(r"\*[0-9A-Fa-f]{1,16}", uid)


def quantity(text, unit):
    require(
        unit in ("B", "GB", "GiB")
        and re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,9})?", text)
    )
    n = Decimal(text) * {"B": 1, "GB": 10**9, "GiB": 2**30}[unit]
    require(n == int(n) and number(int(n)) is not None)
    return int(n)


def rate(upload, download):
    require(all(re.fullmatch(r"[1-9][0-9]{0,8}[kM]?", x) for x in (upload, download)))
    return upload + "/" + download


def route(action, uid, values):
    require(action in (*ACTIONS, "clone") and isinstance(values, dict))
    if action == "clone":
        require(
            not uid
            and set(values) == {"copy-from", "name", "rate-limit"}
            and valid_id(values["copy-from"])
        )
        require(re.fullmatch("HSM-[0-9a-f]{20}", values["name"]))
        require(
            re.fullmatch(
                r"(?:[1-9][0-9]{0,8}[kM]?/[1-9][0-9]{0,8}[kM]?)?", values["rate-limit"]
            )
        )
        return "PUT", "user/profile", values
    require(not uid if action == "add" else valid_id(uid))
    if action in ("reset", "disconnect", "delete"):
        require(not values)
        if action == "reset":
            return "POST", "user/reset-counters", {"numbers": uid}
        return "DELETE", ("active/" if action == "disconnect" else "user/") + uid, None
    if action in ("block", "disable", "enable"):
        require(values == {"disabled": "false" if action == "enable" else "true"})
    require(values and set(values) <= ALLOWED)
    for k, v in values.items():
        require(
            isinstance(v, str)
            and len(v.encode()) <= 512
            and v.replace("\u200c", "").isprintable()
        )
        if k not in ("comment", "password"):
            require(v and v.strip() == v)
        if k == "password":
            require(v and len(v.encode()) <= 255)
        if k in LIMITS:
            require(number(v) is not None)
        if k == "limit-uptime":
            require(duration(v) is not None)
        if k == "disabled":
            require(v in ("true", "false"))
    if action == "add":
        require(all(values.get(k) for k in ("name", "password", "profile", "server")))
        return "PUT", "user", values
    return "PATCH", "user/" + uid, values


def now():
    return datetime.now(timezone.utc).isoformat()


def public(u):
    if not u:
        return {}
    d = asdict(u)
    # Free text can contain secrets. Never journal comments.
    d.pop("comment", None)
    return d


def encode(d):
    return json.dumps(d, default=lambda v: v.name, ensure_ascii=False)


def config(u):
    return {
        "name": u.name,
        "profile": u.profile.name if u.profile else None,
        "server": u.server,
        "disabled": {Access.DISABLED: "true", Access.ENABLED: "false"}.get(u.access),
        "comment": u.comment,
        "limit-uptime": u.limits.uptime,
        **dict(zip(LIMITS, (u.limits.total, u.limits.upload, u.limits.download))),
    }


def matches(u, props):
    if not u:
        return False
    current = config(u)
    for k, v in props.items():
        if k == "password":
            continue
        expected = (
            number(v) if k in LIMITS else duration(v) if k == "limit-uptime" else v
        )
        if current[k] != expected:
            return False
    return True


def same_session(a, b):
    return (a.id, a.user, a.server, a.ip, a.mac, a.radius, a.domain) == (
        b.id,
        b.user,
        b.server,
        b.ip,
        b.mac,
        b.radius,
        b.domain,
    ) and (a.uptime is None or b.uptime is not None and b.uptime >= a.uptime)


def find(rows, uid):
    return next((r for r in rows if r.id == uid), None)


@dataclass
class Request:
    action: str
    target: object = None
    values: dict = field(default_factory=dict, repr=False)
    speed: str | None = None


@dataclass
class Result:
    outcome: str
    error: str = ""
    snapshot: object = None


def low_quota(u, values):
    if not u:
        return False
    return any(
        k in values and int(values[k]) and used is not None and int(values[k]) < used
        for k, used in zip(
            LIMITS, (u.traffic.total, u.traffic.upload, u.traffic.download)
        )
    )


def checked(snap, req):
    action = req.action
    if action == "add":
        return None
    target = req.target
    require(target and valid_id(target.id), "stale")
    if action == "disconnect":
        s = find(snap.sessions, target.id)
        require(s and same_session(target, s), "stale")
        return s
    u = find(snap.users, target.id)
    require(u and config(u) == config(target), "stale")
    if action in ("delete", "reset", "block"):
        require(
            u.status != Status.UNKNOWN
            and (action == "block" or u.traffic.total is not None),
            "unknown",
        )
        require(
            all(s in u.sessions for s in snap.sessions if s.user == u.name), "ambiguous"
        )
        if action == "block":
            require(
                all(
                    s.radius is False and s.server and s.mac and s.ip
                    for s in u.sessions
                ),
                "ambiguous",
            )
        if action == "delete":
            require(not u.sessions, "active")
    return u


def confirmed_sessions(before, after):
    return len(before.sessions) == len(after.sessions) and all(
        any(same_session(s, t) for t in after.sessions) for s in before.sessions
    )


def execute(path, session, token, router, req, confirm):
    lock = QLockFile(str(path) + ".write.lock")
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return Result("failed", "busy")
    db = None
    try:
        db = accounting.connect(path)
        return perform(db, session, token, router, req, confirm)
    except ConnectionFailure as exc:
        return Result("failed", str(exc))
    except Exception:
        return Result("uncertain", "database")
    finally:
        if db:
            db.close()
        lock.unlock()


def perform(db, session, token, router, req, confirm):
    action = req.action
    if getattr(session, "native_api", False) is True and (
        action == "reset" or req.speed is not None
    ):
        raise ConnectionFailure("unsupported")
    require(action in ACTIONS)

    def read():
        require(token and token == session.token and session.router == router, "stale")
        snap = session.snapshot(Event())
        require(snap.router == router and session.token == token, "stale")
        return snap

    snap = read()
    target = checked(snap, req)
    uid = target.id if target else ""
    props = dict(req.values)
    if action in ("enable", "disable", "block"):
        props = {"disabled": "false" if action == "enable" else "true"}
    if action not in ("add", "edit"):
        require(req.speed is None and not req.values)
    router_key = accounting.identity(router)
    legacy_key = encode(
        dict(host=router.host, port=router.port, identity=router.identity)
    )
    with accounting.WRITE_GATE, db:
        db.execute(
            "UPDATE operations SET outcome='uncertain',error='interrupted',finished=? WHERE outcome='pending'",
            (now(),),
        )
    if action == "reset":
        prior = db.execute(
            "SELECT id FROM operations WHERE router IN (?,?) AND target=? AND kind='reset' AND outcome IN ('uncertain','partial') AND reconciled IS NULL",
            (router_key, legacy_key, uid),
        ).fetchall()
        if prior:
            # Reconciliation never submits another command.
            if not target.sessions and target.traffic.total == 0 and target.uptime == 0:
                with accounting.WRITE_GATE, db:
                    db.execute("BEGIN IMMEDIATE")
                    history = accounting.apply(db, snap, strict=True)
                    db.executemany(
                        "UPDATE operations SET reconciled=?,observed=? WHERE id=?",
                        [(now(), encode(public(target)), x[0]) for x in prior],
                    )
                return Result(
                    "successful", "reconciled", replace(snap, history=history)
                )
            with accounting.WRITE_GATE, db:
                db.execute("BEGIN IMMEDIATE")
                history = accounting.apply(db, snap, strict=True)
            return Result("uncertain", "blocked", replace(snap, history=history))
    base = None
    clone = None
    if req.speed is not None:
        source = props.get("profile") or (
            target.profile.name if target and target.profile else None
        )
        base = next((p for p in snap.profiles if p.name == source), None)
        require(base and valid_id(base.id), "profile")
        name = "HSM-" + uuid.uuid4().hex[:20]
        require(not any(p.name == name for p in snap.profiles), "profile")
        clone = {"name": name, "copy-from": base.id, "rate-limit": req.speed}
        route("clone", "", clone)
        props["profile"] = name
    route(action, uid, props)

    def validate(state):
        if "name" in props:
            require(
                not any(
                    u.id != uid and u.name.casefold() == props["name"].casefold()
                    for u in state.users
                ),
                "duplicate",
            )
        if "server" in props:
            require(props["server"] in ("all", *state.servers))
        if "profile" in props and not clone:
            require(any(p.name == props["profile"] for p in state.profiles), "profile")
        if clone:
            require(
                base in state.profiles
                and not any(p.name == clone["name"] for p in state.profiles),
                "profile",
            )

    validate(snap)
    if not confirm(target, req):
        return Result("cancelled")
    snap = read()
    validate(snap)
    fresh = checked(snap, req)
    if action in ("reset", "delete", "block"):
        require(confirmed_sessions(target, fresh), "stale")
    if action == "edit" and low_quota(fresh, props) and not low_quota(target, props):
        require(False, "stale")
    if action == "reset":
        require(fresh.traffic.total > 0 or fresh.uptime, "empty")
    op = uuid.uuid4().hex
    requested = {k: v for k, v in props.items() if k not in ("comment", "password")}
    if "password" in props:
        requested["secret_changed"] = True
    if "comment" in props:
        requested["comment_changed"] = True
    if clone:
        requested["clone"] = clone
    with accounting.WRITE_GATE, db:
        db.execute("BEGIN IMMEDIATE")
        accounting.apply(db, snap, strict=True)
        db.execute(
            "INSERT INTO operations(id,router,target,kind,started,previous,requested,outcome) VALUES(?,?,?,?,?,?,?,'pending')",
            (
                op,
                router_key,
                uid or props["name"],
                action,
                now(),
                encode(public(fresh)),
                encode(requested),
            ),
        )
        if action != "disconnect":
            accounting.remember(db, snap, op, uid)
    applied = False
    sent = False
    outcome = "uncertain"
    error = ""
    after = None

    def write(kind, key, body):
        nonlocal applied, sent
        require(session.token == token and session.router == router, "stale")
        sent = True
        session.mutate(token, kind, key, body)
        applied = True

    try:
        if clone:
            write("clone", "", clone)
            interim = read()
            current = checked(interim, req)
            if (
                action == "edit"
                and low_quota(current, props)
                and not low_quota(target, props)
            ):
                require(False, "stale")
            require(
                any(
                    p.name == clone["name"]
                    and (p.speed or "") == req.speed
                    and p.timeout == base.timeout
                    for p in interim.profiles
                ),
                "profile",
            )
            if "name" in props:
                require(
                    not any(
                        u.id != uid and u.name.casefold() == props["name"].casefold()
                        for u in interim.users
                    ),
                    "duplicate",
                )
        write(action, uid, props)
        after = read()
        if action == "block":
            disabled = find(after.users, uid)
            require(
                disabled
                and disabled.name == fresh.name
                and disabled.access == Access.DISABLED,
                "verify",
            )
            for old in fresh.sessions:
                account = find(after.users, uid)
                require(
                    account
                    and account.name == fresh.name
                    and account.access == Access.DISABLED,
                    "stale",
                )
                current = find(after.sessions, old.id)
                if not current:
                    continue
                require(
                    current in account.sessions and same_session(old, current), "stale"
                )
                write("disconnect", old.id, {})
                after = read()
        actual = find(after.users, uid)
        if action == "add":
            actual = next((u for u in after.users if u.name == props["name"]), None)
        if action == "delete":
            ok = not actual and not any(u.name == fresh.name for u in after.users)
        elif action == "disconnect":
            ok = not find(after.sessions, uid)
        elif action == "reset":
            ok = (
                actual
                and actual.name == fresh.name
                and not fresh.sessions
                and not actual.sessions
                and actual.traffic.total == 0
                and actual.uptime == 0
            )
        else:
            ok = matches(actual, props) and actual.name == props.get(
                "name", fresh.name if fresh else None
            )
            if clone:
                ok = (
                    ok
                    and actual.profile
                    and actual.profile.id
                    and (actual.profile.speed or "") == req.speed
                    and actual.profile.timeout == base.timeout
                )
            if action == "block":
                ok = ok and not any(s.user == fresh.name for s in after.sessions)
        outcome = "successful" if ok else "partial"
        error = "" if ok else "verify"
        if ok and "password" in props:
            error = "accepted"
    except ConnectionFailure as exc:
        error = str(exc)
        outcome = (
            "uncertain"
            if error == "uncertain" or (action == "reset" and applied)
            else "partial"
            if applied
            else "failed"
        )
    except Exception:
        error = "verify"
        outcome = "uncertain" if sent else "failed"
    if outcome != "successful":
        try:
            after = read()
        except Exception:
            after = None
    record = None
    if after:
        record = find(after.sessions if action == "disconnect" else after.users, uid)
        if action == "add":
            record = next((u for u in after.users if u.name == props["name"]), None)
    with accounting.WRITE_GATE, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE operations SET outcome=?,error=?,finished=?,observed=?,target=? WHERE id=?",
            (
                outcome,
                error,
                now(),
                encode(public(record)),
                record.id if record else uid or props.get("name", ""),
                op,
            ),
        )
        if after:
            after = replace(after, history=accounting.apply(db, after, strict=True))
    return Result(outcome, error, after)
