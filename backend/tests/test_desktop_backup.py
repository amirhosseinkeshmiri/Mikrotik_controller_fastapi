import sqlite3
from contextlib import closing

import pytest

from app import desktop_backup
from app.database import database
from app.desktop_backup import before_migration, restore, schema, snapshot, validate


def create_database(path, monkeypatch):
    engine = database._create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(database, "engine", engine)
    database.initialize_database()
    engine.dispose()


def test_online_snapshot_ignores_uncommitted_wal_and_restores(tmp_path, monkeypatch):
    live = tmp_path / "live.db"
    create_database(live, monkeypatch)
    archive = tmp_path / "archive.db"
    safety = tmp_path / "safety.db"
    with closing(sqlite3.connect(live)) as writer:
        writer.execute("INSERT INTO rate_limit_events VALUES (1, 'login', 'test', CURRENT_TIMESTAMP)")
        snapshot(live, archive)
        writer.commit()
    restore(archive, live, safety)
    for path, count in [(live, 0), (safety, 1)]:
        validate(path)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT count(*) FROM rate_limit_events").fetchone() == (count,)


def test_invalid_restore_preserves_live_database(tmp_path, monkeypatch):
    live = tmp_path / "live.db"
    create_database(live, monkeypatch)
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"corrupt")
    with pytest.raises(sqlite3.DatabaseError):
        restore(broken, live, tmp_path / "safety.db")
    assert schema(live) == 3
    snapshot(live, broken)
    with closing(sqlite3.connect(broken)) as db:
        db.execute("INSERT INTO schema_migrations(version) VALUES (99)")
        db.commit()
    with pytest.raises(ValueError, match="Incompatible"):
        restore(broken, live, tmp_path / "safety.db")
    assert schema(live) == 3


def test_pre_migration_snapshot_preserves_old_version(tmp_path, monkeypatch):
    live = tmp_path / "live.db"
    create_database(live, monkeypatch)
    with closing(sqlite3.connect(live)) as db:
        db.execute("DELETE FROM schema_migrations WHERE version=3")
        db.commit()
    before_migration(live)
    assert schema(tmp_path / "before-migration.sqlite3") == 2


def test_failed_atomic_replace_keeps_original_and_safety_copy(tmp_path, monkeypatch):
    live = tmp_path / "live.db"
    create_database(live, monkeypatch)
    archive = tmp_path / "archive.db"
    safety = tmp_path / "safety.db"
    snapshot(live, archive)
    with closing(sqlite3.connect(live)) as db:
        db.execute("INSERT INTO rate_limit_events VALUES (1, 'login', 'test', CURRENT_TIMESTAMP)")
        db.commit()
    replace = desktop_backup.os.replace

    def fail_live_only(source, destination):
        if destination == live:
            raise PermissionError("test replacement failure")
        replace(source, destination)

    monkeypatch.setattr(desktop_backup.os, "replace", fail_live_only)
    with pytest.raises(PermissionError):
        restore(archive, live, safety)
    for path in (live, safety):
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT count(*) FROM rate_limit_events").fetchone() == (1,)
