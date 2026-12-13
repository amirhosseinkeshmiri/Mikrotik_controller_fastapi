"""SQLite snapshots and validation shared by desktop startup and maintenance."""

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

SCHEMA_VERSION = 3
TABLES = {"users", "usage_samples", "usage_resets", "usage_collections",
          "daily_usage_baselines", "rate_limit_events", "schema_migrations"}


def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def schema(path):
    with closing(readonly(path)) as db:
        return db.execute("SELECT max(version) FROM schema_migrations").fetchone()[0]


def validate(path):
    with closing(readonly(path)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )}
        extra = db.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('trigger','view')").fetchone()
        versions = [row[0] for row in db.execute("SELECT version FROM schema_migrations ORDER BY version")]
        if tables != TABLES or extra or versions != list(range(1, SCHEMA_VERSION + 1)):
            raise ValueError("Incompatible desktop database schema")
        import app.models  # noqa: F401
        from app.database.database import Base

        for table in Base.metadata.tables.values():
            columns = {row[1] for row in db.execute(f'PRAGMA table_info("{table.name}")')}
            if columns != set(table.columns.keys()):
                raise ValueError("Invalid database columns")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Database integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Database contains invalid references")


def snapshot(source, destination):
    destination = Path(destination)
    fd, temporary = tempfile.mkstemp(dir=destination.parent)
    os.close(fd)
    try:
        with closing(readonly(source)) as src, closing(sqlite3.connect(temporary)) as dst:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE").fetchone()
        with closing(readonly(temporary)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Snapshot integrity check failed")
        os.replace(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)


def restore(source, target, safety):
    validate(source)
    snapshot(target, safety)
    with closing(sqlite3.connect(target)) as db:
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise ValueError("Database is still in use")
        if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise ValueError("Database journal is still active")
    snapshot(source, target)


def before_migration(path):
    if not path.exists():
        return
    try:
        version = schema(path)
    except sqlite3.OperationalError as error:
        if "no such table: schema_migrations" not in str(error):
            raise
        version = None
    if version is not None and version > SCHEMA_VERSION:
        raise ValueError("Database requires a newer application")
    if version != SCHEMA_VERSION:
        snapshot(path, path.with_name("before-migration.sqlite3"))
