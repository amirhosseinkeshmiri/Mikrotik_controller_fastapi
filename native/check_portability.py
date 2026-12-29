"""Read the synthetic Linux artifact with the packaged Windows SQLite library."""

import sqlite3, tempfile
from pathlib import Path
import archive
from storage import Store

assert sqlite3.sqlite_version == "3.55.0"
with tempfile.TemporaryDirectory() as d:
    base = Path(d)
    f = Path("portability.hsm")
    m = archive.inspect(f, "ci-fixture")
    store = Store(base)
    store.db.close()
    archive.restore(store.path, f, "ci-fixture", m)
    store = Store(base)
    try:
        assert store.profiles()[0][1:] == ("example.invalid", 443, "portability")
        archive.finish(store.path)
    finally:
        store.db.close()
