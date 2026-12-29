"""Only on disposable Windows CI runners."""

import sys, sqlite3, os
from storage import MIGRATIONS, data_dir
from contextlib import closing

assert os.environ.get("GITHUB_ACTIONS") == "true"
p = data_dir() / "hotspot.sqlite3"
if sys.argv[1] == "seed":
    assert not p.exists()
    p.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(p)) as db, db:
        for step in MIGRATIONS[:3]:
            for sql in step:
                db.execute(sql)
        db.execute("PRAGMA user_version=3")
        db.execute(
            "INSERT INTO routers VALUES('preserve','example.invalid',443,'fixture','https')"
        )
        db.execute("INSERT INTO settings VALUES('language','en')")
else:
    assert p.exists()
    with closing(sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (4,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        if sys.argv[1] == "preserved":
            assert db.execute("SELECT id FROM routers").fetchone() == ("preserve",)
            assert db.execute(
                "SELECT value FROM settings WHERE key='language'"
            ).fetchone() == ("en",)
