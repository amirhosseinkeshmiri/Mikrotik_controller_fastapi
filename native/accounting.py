"""Append-only account observations. No GUI, network or reporting dependencies."""

import json
import sqlite3
from threading import RLock

# Serialize application commits including SQLite automatic WAL checkpoints.
# Never hold this lock across router I/O or a confirmation dialog.
WRITE_GATE = RLock()
from contextlib import closing
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from hashlib import sha256
from zoneinfo import ZoneInfo
from persiantools.jdatetime import JalaliDate

SCHEMA = (
    """CREATE TABLE devices(id INTEGER PRIMARY KEY, evidence TEXT UNIQUE NOT NULL, identity TEXT NOT NULL,
 endpoint TEXT NOT NULL, latest TEXT, stream TEXT, uncertain INTEGER NOT NULL)""",
    """CREATE TABLE accounts(id INTEGER PRIMARY KEY, device INTEGER NOT NULL REFERENCES devices,
 resource TEXT NOT NULL, name TEXT NOT NULL, server TEXT, opened TEXT NOT NULL, closed TEXT,
 quality TEXT NOT NULL, down TEXT DEFAULT '0', up TEXT DEFAULT '0', unplaced TEXT DEFAULT '0',
 samples INTEGER DEFAULT 0, gaps INTEGER DEFAULT 0)""",
    "CREATE UNIQUE INDEX current_account ON accounts(device,resource) WHERE closed IS NULL",
    "CREATE INDEX prior_resource ON accounts(device,resource)",
    "CREATE INDEX prior_name ON accounts(device,name)",
    """CREATE TABLE account_history(account INTEGER NOT NULL REFERENCES accounts, at TEXT NOT NULL,
 metadata TEXT NOT NULL, PRIMARY KEY(account,at)) WITHOUT ROWID""",
    """CREATE TABLE epochs(id INTEGER PRIMARY KEY,account INTEGER NOT NULL REFERENCES accounts,
 started TEXT NOT NULL, reason TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'hotspot.user',
 UNIQUE(account,started))""",
    """CREATE TABLE observations(id INTEGER PRIMARY KEY,account INTEGER NOT NULL REFERENCES accounts,
 epoch INTEGER NOT NULL REFERENCES epochs, at TEXT NOT NULL, down TEXT, up TEXT, uptime TEXT,
 quality TEXT NOT NULL, UNIQUE(account,at))""",
    """CREATE TABLE checkpoints(account INTEGER PRIMARY KEY REFERENCES accounts, epoch INTEGER NOT NULL REFERENCES epochs,
 valid INTEGER REFERENCES observations, latest INTEGER NOT NULL REFERENCES observations, zone TEXT NOT NULL)""",
    """CREATE TABLE intervals(last INTEGER PRIMARY KEY REFERENCES observations, first INTEGER NOT NULL REFERENCES observations,
 down TEXT,up TEXT,quality TEXT NOT NULL,zone TEXT NOT NULL,day TEXT,gregorian TEXT,persian TEXT)""",
    "CREATE INDEX intervals_start ON intervals(first)",
    """CREATE TABLE aggregates(account INTEGER NOT NULL REFERENCES accounts,zone TEXT NOT NULL,
 period TEXT NOT NULL,down TEXT NOT NULL,up TEXT NOT NULL,PRIMARY KEY(account,zone,period)) WITHOUT ROWID""",
    """CREATE TABLE boundaries(operation TEXT PRIMARY KEY REFERENCES operations,device INTEGER NOT NULL REFERENCES devices,
 account INTEGER REFERENCES accounts, before_id INTEGER REFERENCES observations, after_id INTEGER REFERENCES observations,
 handled INTEGER NOT NULL DEFAULT 0)""",
    "CREATE INDEX boundaries_pending ON boundaries(device,handled)",
    """CREATE TABLE coverage_events(device INTEGER NOT NULL REFERENCES devices,at TEXT NOT NULL,reason TEXT NOT NULL,
 PRIMARY KEY(device,at,reason)) WITHOUT ROWID""",
    "INSERT OR IGNORE INTO settings VALUES ('accounting_zone','Asia/Tehran')",
)


@dataclass(frozen=True)
class History:
    account: int
    today: int | None
    month: int | None
    persian_month: int | None
    total: int | None
    unplaced: int
    observed: str | None
    quality: str
    incomplete: bool
    zone: str
    baseline: int | None


def stamp(dt):
    if dt.tzinfo is None:
        raise ValueError("UTC offset required")
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def periods(dt, zone):
    d = dt.astimezone(ZoneInfo(zone)).date()
    j = JalaliDate.to_jalali(d)
    return (
        "D" + d.isoformat(),
        f"G{d.year:04}-{d.month:02}",
        f"J{j.year:04}-{j.month:02}",
    )


def decimal(n):
    return str(n) if type(n) is int and 0 <= n < 2**64 else None


def identity(router):
    if router.ledger:
        return router.ledger
    if not router.fingerprint:
        raise ValueError("No verified connection identity")
    return sha256(
        json.dumps([router.identity, router.fingerprint]).encode()
    ).hexdigest()


def connect(path):
    db = sqlite3.connect(path, timeout=3)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        return db
    except Exception:
        db.close()
        raise


def ingest(path, snapshot, stop=None):
    with WRITE_GATE, closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        try:
            result = apply(db, snapshot)
        except ClockError:
            db.commit()
            raise
        if stop and stop.is_set():
            raise InterruptedError
        return result


def zone_name(db):
    return db.execute(
        "SELECT value FROM settings WHERE key='accounting_zone'"
    ).fetchone()[0]


def device(db, router):
    evidence = identity(router)
    endpoint = json.dumps([router.host, router.port])
    row = db.execute(
        "SELECT id,latest FROM devices WHERE evidence=?", (evidence,)
    ).fetchone()
    if row:
        db.execute("UPDATE devices SET endpoint=? WHERE id=?", (endpoint, row[0]))
        return row
    conflict = db.execute(
        "SELECT 1 FROM devices WHERE identity=? OR endpoint=? LIMIT 1",
        (router.identity, endpoint),
    ).fetchone()
    key = db.execute(
        "INSERT INTO devices(evidence,identity,endpoint,uncertain) VALUES(?,?,?,?)",
        (evidence, router.identity, endpoint, int(bool(conflict))),
    ).lastrowid
    return key, None


def remember(db, snap, operation, uid):
    dev = db.execute(
        "SELECT id FROM devices WHERE evidence=?", (identity(snap.router),)
    ).fetchone()[0]
    row = db.execute(
        """SELECT a.id,c.latest FROM accounts a JOIN checkpoints c ON c.account=a.id
    WHERE a.device=? AND a.resource=? AND a.closed IS NULL""",
        (dev, uid),
    ).fetchone()
    db.execute(
        "INSERT INTO boundaries(operation,device,account,before_id) VALUES(?,?,?,?)",
        (operation, dev, *(row or (None, None))),
    )


def event_map(db, dev):
    return db.execute(
        """SELECT b.operation,b.account,o.kind,o.outcome,o.requested,o.target FROM boundaries b
     JOIN operations o ON o.id=b.operation WHERE b.device=? AND b.handled=0 ORDER BY o.started""",
        (dev,),
    ).fetchall()


def apply(db, snap, strict=False):
    """Caller owns BEGIN IMMEDIATE. Consume journal boundaries in the same commit."""
    if not db.in_transaction:
        raise RuntimeError("transaction required")
    at = stamp(snap.observed)
    dev, last = device(db, snap.router)
    zone = zone_name(db)
    if last and at <= last:
        if at < last:
            db.execute(
                "INSERT OR IGNORE INTO coverage_events VALUES(?,?,'clock')", (dev, at)
            )
        if strict:
            raise ValueError("non-monotonic operation")
        if at < last:
            raise ClockError("out-of-order")
        return summaries(db, dev, snap.observed, zone)
    previous_stream = db.execute(
        "SELECT stream FROM devices WHERE id=?", (dev,)
    ).fetchone()[0]
    resumed = bool(last and previous_stream != snap.stream)
    current = {
        r[1]: r
        for r in db.execute(
            "SELECT id,resource,name,server FROM accounts WHERE device=? AND closed IS NULL",
            (dev,),
        )
    }
    incoming = {u.id: u for u in snap.users}
    if len(incoming) != len(snap.users):
        raise ValueError("duplicate resource")
    events = event_map(db, dev)
    barriers = (
        {a[0]: "restore" for a in current.values()}
        if previous_stream == "restore"
        else {}
    )
    changes = {}
    retire = set()
    for op, account, kind, state, requested, target in events:
        if state == "failed":
            continue
        if kind == "reset" and account:
            barriers[account] = "reset" if state == "successful" else "uncertain_reset"
        if kind == "edit" and state == "successful":
            changes[account] = json.loads(requested)
        if kind == "delete" and state != "failed":
            retire.add(account)
        if kind == "add" and target in current:
            retire.add(current[target][0])
    # A resumed connection with a regression may represent an unseen recreation.
    if resumed:
        for resource, (uid, _, _, _) in current.items():
            user = incoming.get(resource)
            if not user or (uid in barriers and barriers[uid] != "restore"):
                continue
            last_valid = db.execute(
                """SELECT o.down,o.up,o.uptime FROM observations o
                JOIN checkpoints c ON c.valid=o.id WHERE c.account=?""",
                (uid,),
            ).fetchone()
            if last_valid and any(
                old is not None and decimal(n) is not None and n < int(old)
                for n, old in zip(
                    (user.traffic.download, user.traffic.upload, user.uptime),
                    last_valid,
                )
            ):
                retire.add(uid)
    for key, (account, _, name, server) in list(current.items()):
        u = incoming.get(key)
        approved = changes.get(account, {})
        if (
            not u
            or account in retire
            or (u.name, u.server)
            != (approved.get("name", name), approved.get("server", server))
        ):
            db.execute("UPDATE accounts SET closed=? WHERE id=?", (at, account))
            db.execute("DELETE FROM settings WHERE key=?", (f"live:{account}",))
            del current[key]
    keys = periods(snap.observed, zone)
    buckets = {}
    for u in snap.users:
        if u.id in current:
            account = current[u.id][0]
            if current[u.id][2:] != (u.name, u.server):
                db.execute(
                    "UPDATE accounts SET name=?,server=? WHERE id=?",
                    (u.name, u.server, account),
                )
        else:
            prior = db.execute(
                "SELECT 1 FROM accounts WHERE device=? AND (resource=? OR name=?) LIMIT 1",
                (dev, u.id, u.name),
            ).fetchone()
            uncertain = bool(
                prior
                or db.execute(
                    "SELECT uncertain FROM devices WHERE id=?", (dev,)
                ).fetchone()[0]
            )
            account = db.execute(
                """INSERT INTO accounts(device,resource,name,server,opened,quality)
             VALUES(?,?,?,?,?,?)""",
                (
                    dev,
                    u.id,
                    u.name,
                    u.server,
                    at,
                    "identity" if uncertain else "baseline",
                ),
            ).lastrowid
        meta = json.dumps(
            dict(
                name=u.name,
                server=u.server,
                profile=asdict(u.profile) if u.profile else None,
                limits=asdict(u.limits),
                access=u.access.name,
            ),
            ensure_ascii=False,
        )
        old = db.execute(
            "SELECT metadata FROM account_history WHERE account=? ORDER BY at DESC LIMIT 1",
            (account,),
        ).fetchone()
        if not old or old[0] != meta:
            db.execute("INSERT INTO account_history VALUES(?,?,?)", (account, at, meta))
        observe(db, account, u, at, zone, keys, barriers.get(account), resumed, buckets)
    for op, account, kind, state, _, target in events:
        db.execute(
            """UPDATE boundaries SET handled=1, after_id=(SELECT c.latest FROM checkpoints c JOIN accounts a ON c.account=a.id
        WHERE a.device=? AND a.resource=? AND a.closed IS NULL) WHERE operation=?""",
            (dev, target, op),
        )
    db.execute(
        "UPDATE devices SET latest=?,stream=? WHERE id=?", (at, snap.stream, dev)
    )
    return summaries(db, dev, snap.observed, zone)


class ClockError(ValueError):
    pass


def reconcile(db, account, user, epoch, at, delta, boundary, resumed):
    """Match per-direction increments, never sums of two lifetime readings.

    A positive balance is already booked session traffic awaiting settlement.
    A negative one is an account advance while the same sessions are open.
    """
    key = f"live:{account}"
    record = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    state = json.loads(record[0]) if record and not boundary else {}
    if state.get("epoch") != epoch:
        state = {}
    old = state.get("sessions", {})
    current = {}
    growth = [0, 0]
    balance = state.get("balance", [0, 0])
    skipped = state.get("excluded", [0, 0])
    uncertain = user.status.name == "UNKNOWN"
    elapsed = (
        (
            datetime.fromisoformat(at) - datetime.fromisoformat(state["at"])
        ).total_seconds()
        if state
        else 0
    )
    known = False
    for s in user.sessions:
        sid = sha256(json.dumps([s.id, s.server, s.mac, s.ip]).encode()).hexdigest()
        pair = [s.traffic.download, s.traffic.upload]
        prev = old.get(sid)
        if any(decimal(n) is None for n in pair):
            uncertain = True
            if prev:
                current[sid] = prev
            continue
        if prev and (
            any(x < y for x, y in zip(pair, prev[:2]))
            or (s.uptime is not None and prev[2] is not None and s.uptime < prev[2])
        ):
            prev = None
            uncertain = True
        if prev:
            base = prev[:2]
            initial = prev[3:]
            known = True
        elif (
            state
            and not resumed
            and not uncertain
            and s.uptime is not None
            and s.uptime <= elapsed
        ):
            base = initial = [0, 0]
            known = True
        else:
            base = initial = pair
            uncertain = True
        current[sid] = [*pair, s.uptime, *initial]
        for i in range(2):
            growth[i] += pair[i] - base[i]
    for sid in old.keys() - current.keys():
        for i in range(2):
            skipped[i] += old[sid][3 + i]
    result = []
    for i, inc in enumerate(delta):
        raw = inc or 0
        # A terminated session may post its pre-monitoring prefix as well.
        # Only withhold excess beyond the already measured live increments.
        exclude = min(skipped[i], max(0, raw - max(0, balance[i]) - growth[i]))
        skipped[i] -= exclude
        raw -= exclude
        uncertain |= bool(exclude)
        extra = max(0, raw - max(balance[i], 0), growth[i] + min(balance[i], 0))
        result.append(extra)
        balance[i] += growth[i] - raw
        if not current or old.keys().isdisjoint(current):
            balance[i] = max(0, balance[i])
    payload = dict(
        epoch=epoch, at=at, sessions=current, balance=balance, excluded=skipped
    )
    db.execute(
        "INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(payload))
    )
    if boundary or not state and delta[0] is None:
        return delta, False
    if delta[0] is None and (not known or not any(result)):
        return delta, uncertain
    if (
        uncertain
        and not any(result)
        and not known
        and state
        and (user.sessions or user.status.name == "UNKNOWN")
    ):
        return (None, None), True
    return tuple(result), uncertain or any(x > 0 for x in balance)


def observe(db, account, u, at, zone, keys, boundary, resumed, buckets):
    row = db.execute(
        """SELECT c.epoch,c.valid,c.latest,c.zone,o.at,o.down,o.up,o.uptime FROM checkpoints c
      LEFT JOIN observations o ON c.valid=o.id WHERE c.account=?""",
        (account,),
    ).fetchone()
    epoch, valid, latest, prevzone, then, down, up, uptime = row or (None,) * 8
    a, b = decimal(u.traffic.download), decimal(u.traffic.upload)
    run = decimal(u.uptime)
    complete = a is not None and b is not None
    if valid and not boundary:
        if (
            (a is not None and int(a) < int(down))
            or (b is not None and int(b) < int(up))
            or (run is not None and uptime is not None and int(run) < int(uptime))
        ):
            boundary = "decrease"
    if not epoch or boundary:
        epoch = db.execute(
            "INSERT INTO epochs(account,started,reason) VALUES(?,?,?)",
            (account, at, boundary or "baseline"),
        ).lastrowid
    quality = boundary or (
        "missing" if not complete else "baseline" if not valid else "measured"
    )
    delta = (None, None)
    matched = (None, None, None)
    if valid and complete and not boundary:
        start = datetime.fromisoformat(then)
        gap = (datetime.fromisoformat(at) - start).total_seconds()
        if resumed or valid != latest or gap > 90:
            quality = "gap"
        if zone == prevzone:
            matched = tuple(
                k if k == old else None for k, old in zip(keys, periods(start, zone))
            )
        else:
            quality = "zone"
        delta = (int(a) - int(down), int(b) - int(up))
        if not matched[0] and quality == "measured":
            quality = "spanning"
    delta, uncertain = reconcile(db, account, u, epoch, at, delta, boundary, resumed)
    if uncertain and quality == "measured":
        quality = "gap"
    first = valid
    if not complete and delta[0] is not None:
        first = latest
        start = datetime.fromisoformat(
            db.execute("SELECT at FROM observations WHERE id=?", (latest,)).fetchone()[
                0
            ]
        )
        if zone == prevzone:
            matched = tuple(
                k if k == old else None for k, old in zip(keys, periods(start, zone))
            )
    obs = db.execute(
        """INSERT INTO observations(account,epoch,at,down,up,uptime,quality) VALUES(?,?,?,?,?,?,?)""",
        (account, epoch, at, a, b, run, quality),
    ).lastrowid
    if first and (complete or boundary or delta[0] is not None):
        key = (zone, *(k or "" for k in matched))
        if key not in buckets:
            db.execute(
                "INSERT OR IGNORE INTO period_keys(zone,day,gregorian,persian) VALUES (?,?,?,?)",
                key,
            )
            buckets[key] = db.execute(
                "SELECT id FROM period_keys WHERE zone=? AND day=? AND gregorian=? AND persian=?",
                key,
            ).fetchone()[0]
        db.execute(
            "INSERT INTO intervals(last,first,down,up,quality,zone,bucket) VALUES(?,?,?,?,?,'',?)",
            (
                obs,
                first,
                *[str(x) if x is not None else None for x in delta],
                quality,
                buckets[key],
            ),
        )
    if boundary:
        valid = None
    db.execute(
        "INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?,?)",
        (
            account,
            epoch,
            obs if complete else valid,
            obs,
            zone if complete or not valid else prevzone,
        ),
    )
    if quality not in ("measured", "baseline"):
        db.execute("UPDATE accounts SET gaps=gaps+1 WHERE id=?", (account,))
    if delta[0] is None:
        return
    d, v = delta
    old = db.execute(
        "SELECT down,up,unplaced FROM accounts WHERE id=?", (account,)
    ).fetchone()
    db.execute(
        "UPDATE accounts SET down=?,up=?,unplaced=?,samples=samples+1 WHERE id=?",
        (
            str(int(old[0]) + d),
            str(int(old[1]) + v),
            str(int(old[2]) + (0 if matched[0] else d + v)),
            account,
        ),
    )
    for key in matched:
        if key:
            old = db.execute(
                "SELECT down,up FROM aggregates WHERE account=? AND zone=? AND period=?",
                (account, zone, key),
            ).fetchone() or (0, 0)
            if (d or v) or old == (0, 0):
                db.execute(
                    "INSERT OR REPLACE INTO aggregates VALUES(?,?,?,?,?)",
                    (account, zone, key, str(int(old[0]) + d), str(int(old[1]) + v)),
                )


def summaries(db, dev, observed, zone):
    keys = periods(observed, zone)
    result = {}
    for row in db.execute(
        """SELECT a.resource,a.id,a.down,a.up,a.unplaced,a.samples,a.gaps,a.quality,o.at,l.quality
        FROM accounts a JOIN checkpoints c ON c.account=a.id JOIN observations l ON l.id=c.latest
        LEFT JOIN observations o ON o.id=c.valid WHERE a.device=? AND a.closed IS NULL""",
        (dev,),
    ):
        resource, uid, d, u, unplaced, count, gaps, identity_status, at, quality = row
        periods_now = {
            k: int(a) + int(b)
            for k, a, b in db.execute(
                "SELECT period,down,up FROM aggregates WHERE account=? AND zone=? AND period IN (?,?,?)",
                (uid, zone, *keys),
            )
        }
        first = db.execute(
            "SELECT down,up FROM observations WHERE account=? AND down IS NOT NULL AND up IS NOT NULL ORDER BY at LIMIT 1",
            (uid,),
        ).fetchone()
        result[resource] = History(
            uid,
            *(periods_now.get(k) for k in keys),
            int(d) + int(u) if count else None,
            int(unplaced),
            at,
            identity_status
            if identity_status == "identity" and quality in ("measured", "baseline")
            else quality,
            bool(gaps or identity_status == "identity"),
            zone,
            int(first[0]) + int(first[1]) if first else None,
        )
    return result
