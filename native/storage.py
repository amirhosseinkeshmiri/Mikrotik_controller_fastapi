import json
from contextlib import closing
from accounting import SCHEMA, connect, WRITE_GATE
import os
import sqlite3
import sys
import uuid
from hashlib import sha256
from pathlib import Path

MIGRATIONS = [
    (
        "CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        """CREATE TABLE routers(id TEXT PRIMARY KEY, host TEXT NOT NULL, port INTEGER NOT NULL,
           username TEXT NOT NULL, method TEXT NOT NULL, UNIQUE(host,port,username,method))""",
        """CREATE TABLE user_metadata(router_id TEXT NOT NULL REFERENCES routers(id) ON DELETE CASCADE,
           username TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', PRIMARY KEY(router_id,username))""",
    ),
    (
        """CREATE TABLE operations(
    id TEXT PRIMARY KEY, router TEXT NOT NULL, target TEXT NOT NULL, kind TEXT NOT NULL,
    started TEXT NOT NULL, finished TEXT, previous TEXT NOT NULL, requested TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('pending','successful','partial','failed','uncertain')),
    error TEXT, observed TEXT, reconciled TEXT)""",
        "CREATE INDEX operation_target ON operations(router,target,kind)",
        "CREATE UNIQUE INDEX one_write ON operations(router) WHERE outcome='pending'",
    ),
    SCHEMA,
    (
        """CREATE TABLE period_keys(id INTEGER PRIMARY KEY, zone TEXT NOT NULL, day TEXT NOT NULL,
           gregorian TEXT NOT NULL,persian TEXT NOT NULL, UNIQUE(zone,day,gregorian,persian))""",
        "ALTER TABLE intervals ADD COLUMN bucket INTEGER REFERENCES period_keys",
        """CREATE VIEW interval_periods AS SELECT i.last,i.first,i.down,i.up,i.quality,
        coalesce(p.zone,i.zone) AS zone,coalesce(nullif(p.day,''),i.day) AS day,
        coalesce(nullif(p.gregorian,''),i.gregorian) AS gregorian,
        coalesce(nullif(p.persian,''),i.persian) AS persian
        FROM intervals i LEFT JOIN period_keys p ON p.id=i.bucket""",
    ),
]


def data_dir():
    if sys.platform == "win32":
        root = Path(os.environ["LOCALAPPDATA"])
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        if not root.is_absolute():
            root = Path.home() / ".local/share"
    return root / "HotSpotManagerV2"


class Store:
    def __init__(self, base=None):
        directory = base or data_dir()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "hotspot.sqlite3"
        self.db = connect(self.path)
        try:
            if self.db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
                raise sqlite3.DatabaseError("Integrity check failed")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if 0 < version < len(MIGRATIONS):
                dest = (
                    directory
                    / f"hotspot.before-v{version + 1}-{uuid.uuid4().hex}.sqlite3"
                )
                with closing(sqlite3.connect(dest)) as backup:
                    self.db.backup(backup)
                    if backup.execute("PRAGMA quick_check").fetchone() != ("ok",):
                        raise sqlite3.DatabaseError("Backup integrity")
            if version <= len(MIGRATIONS):
                self.db.execute("PRAGMA journal_mode=WAL")
            with WRITE_GATE, self.db:
                self.db.execute("BEGIN IMMEDIATE")
                version = self.db.execute("PRAGMA user_version").fetchone()[0]
                if not 0 <= version <= len(MIGRATIONS):
                    raise ValueError("Unsupported database version")
                for i in range(version, len(MIGRATIONS)):
                    for statement in MIGRATIONS[i]:
                        self.db.execute(statement)
                    self.db.execute(f"PRAGMA user_version={i + 1}")
                if self.db.execute("PRAGMA foreign_key_check").fetchone():
                    raise sqlite3.IntegrityError("Broken reference")
        except Exception:
            self.db.close()
            raise

    def language(self):
        row = self.db.execute(
            "SELECT value FROM settings WHERE key='language'"
        ).fetchone()
        return int(bool(row and row[0] == "en"))

    def set_language(self, en):
        with WRITE_GATE, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO settings VALUES ('language',?)",
                ("en" if en else "fa",),
            )

    def profiles(self):
        return self.db.execute(
            "SELECT id,host,port,username FROM routers WHERE method='https' ORDER BY host,username"
        ).fetchall()

    def entries(self):
        return self.db.execute(
            "SELECT id,host,port,username,method FROM routers WHERE method IN ('https','api','api-ssl') ORDER BY host,username,method"
        ).fetchall()

    def save(self, host, port, user, method="https"):
        if method not in ("https", "api", "api-ssl"):
            raise ValueError
        with WRITE_GATE, self.db:
            self.db.execute(
                "INSERT INTO routers VALUES (?,?,?,?,?) ON CONFLICT(host,port,username,method) DO NOTHING",
                (uuid.uuid4().hex, host, port, user, method),
            )
            return self.db.execute(
                "SELECT id FROM routers WHERE host=? AND port=? AND username=? AND method=?",
                (host, port, user, method),
            ).fetchone()[0]


class Vault:
    def __init__(self, backend=None):
        if backend is None:
            if sys.platform == "win32":
                from keyring.backends.Windows import WinVaultKeyring

                backend = WinVaultKeyring()
            elif sys.platform == "linux":
                from keyring.backends.SecretService import Keyring

                backend = Keyring()
            else:
                raise RuntimeError("Unavailable")
        self.backend = backend

    def access(self, profile, operation, password=None):
        key = sha256(json.dumps(profile).encode()).hexdigest()
        service = "HotSpotManagerV2/" + key
        if operation == "save":
            self.backend.set_password(service, key, password)
        elif operation == "read":
            return self.backend.get_password(service, key)
        elif operation == "forget":
            if self.backend.get_password(service, key) is not None:
                self.backend.delete_password(service, key)
