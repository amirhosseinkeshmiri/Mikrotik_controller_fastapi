"""Offline storage comparison. Run under the baseline and candidate module sets."""

import hashlib
import json
import tempfile
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from accounting import ingest
from hotspot import Counters, Router, parse
from storage import Store


def run(kind):
    with tempfile.TemporaryDirectory() as d:
        store = Store(Path(d))
        db = store.db
        schema = db.execute("PRAGMA user_version").fetchone()[0]

        def pages():
            return (
                db.execute("PRAGMA page_size").fetchone()[0]
                * db.execute("PRAGMA page_count").fetchone()[0]
            )

        snap = parse(
            Router("example.invalid", 443, "lab", "test-cert"),
            {
                "user": [
                    {
                        ".id": f"*{i:X}",
                        "name": f"u{i}",
                        "server": "all",
                        "disabled": "false",
                    }
                    for i in range(100)
                ],
                "active": [],
                "user/profile": [],
                "": [],
            },
        )

        def batch(i):
            n = 0 if kind == "idle" else i % 25 if kind == "drops" else i
            start = datetime(
                2026, 1, 31 if kind == "boundary" else 1, 20, 22, tzinfo=timezone.utc
            )
            return replace(
                snap,
                observed=start
                + timedelta(
                    seconds=i * 10, days=3 if kind == "offline" and i >= 50 else 0
                ),
                users=tuple(
                    replace(u, traffic=Counters(n + j, n * 2))
                    for j, u in enumerate(snap.users)
                ),
            )

        ingest(store.path, batch(0))
        initial = pages()
        since = time.perf_counter()
        for i in range(1, 101):
            ingest(store.path, batch(i))
        duration = time.perf_counter() - since
        growth = pages() - initial
        size = pages()
        wal = Path(str(store.path) + "-wal").stat().st_size
        stats = dict(db.execute("SELECT name,sum(pgsize) FROM dbstat GROUP BY name"))
        indexes = sum(
            stats.get(name, 0)
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        )
        digest = hashlib.sha256()
        for table in (
            "accounts",
            "observations",
            "epochs",
            "checkpoints",
            "aggregates",
            "account_history",
            "intervals",
            "coverage_events",
        ):
            sql = "SELECT * FROM " + table + " ORDER BY 1,2"
            if schema >= 4 and table == "intervals":
                sql = "SELECT * FROM interval_periods ORDER BY 1,2"
            for row in db.execute(sql):
                digest.update(repr(row).encode())
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        db.close()
        return dict(
            schema=schema,
            workload=kind,
            initial=initial,
            size=size,
            growth=growth,
            wal=wal,
            seconds=round(duration, 3),
            indexes=indexes,
            objects=stats,
            digest=digest.hexdigest(),
        )


if __name__ == "__main__":
    print(
        json.dumps(
            [run(kind) for kind in ("idle", "rising", "drops", "offline", "boundary")],
            indent=2,
        )
    )
