import json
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
    )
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
        self.db = sqlite3.connect(directory / "hotspot.sqlite3")
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                version = self.db.execute("PRAGMA user_version").fetchone()[0]
                if not 0 <= version <= len(MIGRATIONS):
                    raise ValueError("Unsupported database version")
                for i in range(version, len(MIGRATIONS)):
                    for statement in MIGRATIONS[i]:
                        self.db.execute(statement)
                    self.db.execute(f"PRAGMA user_version={i + 1}")
        except Exception:
            self.db.close()
            raise

    def language(self):
        row = self.db.execute(
            "SELECT value FROM settings WHERE key='language'"
        ).fetchone()
        return int(bool(row and row[0] == "en"))

    def set_language(self, en):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO settings VALUES ('language',?)",
                ("en" if en else "fa",),
            )

    def profiles(self):
        return self.db.execute(
            "SELECT id,host,port,username FROM routers WHERE method='https' ORDER BY host,username"
        ).fetchall()

    def save(self, host, port, user):
        with self.db:
            self.db.execute(
                "INSERT INTO routers VALUES (?,?,?,?,'https') ON CONFLICT(host,port,username,method) DO NOTHING",
                (uuid.uuid4().hex, host, port, user),
            )
            return self.db.execute(
                "SELECT id FROM routers WHERE host=? AND port=? AND username=? AND method='https'",
                (host, port, user),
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
