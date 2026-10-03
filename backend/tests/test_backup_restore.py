import sqlite3
import subprocess
import sys
from pathlib import Path


def test_sqlite_backup_restore_verifies_integrity_and_refuses_overwrite(tmp_path: Path) -> None:
    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    restored = tmp_path / "restored.db"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE records(value TEXT NOT NULL)")
        db.execute("INSERT INTO records VALUES ('preserved')")
        db.commit()

    repo = Path(__file__).resolve().parents[2]
    backup_script = repo / "scripts" / "backup_sqlite.py"
    restore_script = repo / "scripts" / "restore_sqlite.py"
    subprocess.run([sys.executable, str(backup_script), str(source), str(backup)], check=True)
    subprocess.run([sys.executable, str(restore_script), str(backup), str(restored)], check=True)

    with sqlite3.connect(restored) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT value FROM records").fetchone() == ("preserved",)

    refused = subprocess.run(
        [sys.executable, str(restore_script), str(backup), str(restored)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert refused.returncode != 0
    assert "already exists" in refused.stderr
