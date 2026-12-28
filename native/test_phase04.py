from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from pathlib import Path
import tempfile, unittest, sqlite3, json
from threading import Event
from unittest.mock import patch
import accounting as ac
from hotspot import Router, parse, Counters
from storage import Store, MIGRATIONS
from test_phase02 import fixture
from display import recorded

START = datetime(2026, 1, 1, 1, tzinfo=timezone.utc)


class Ledger(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.store = Store(self.base)
        self.db = self.store.db
        self.path = self.store.path
        self.router = Router("192.0.2.1", 443, "lab", "cert-a")
        self.base_snap = parse(self.router, fixture())
        self.user = self.base_snap.users[0]

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def snap(self, t=0, d=100, u=50, **kw):
        account = replace(self.user, traffic=Counters(d, u), **kw)
        return replace(
            self.base_snap, users=(account,), observed=START + timedelta(seconds=t)
        )

    def put(self, *args, **kw):
        return next(iter(ac.ingest(self.path, self.snap(*args, **kw)).values()))

    def rows(self, table):
        return self.db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]

    def zone(self, name):
        with self.db:
            self.db.execute(
                "UPDATE settings SET value=? WHERE key='accounting_zone'", (name,)
            )

    def test_baseline_and_sessions(self):
        h = self.put()
        self.assertEqual(h.baseline, 150)
        self.assertIsNone(h.today)
        self.assertIsNone(h.total)
        self.assertEqual(len(self.user.sessions), 2)
        h = self.put(10, 110, 55)
        self.assertEqual((h.total, h.today, h.month, h.persian_month), (15, 15, 15, 15))
        self.assertEqual(
            self.db.execute("SELECT down,up FROM intervals").fetchone(), ("10", "5")
        )
        self.assertEqual(self.put(20, 110, 55).total, 15)

    def test_unknown(self):
        self.put()
        for i, v in enumerate((None, -1, False, "invalid", 2**64), 1):
            h = self.put(i, v)
            self.assertIsNone(h.total)
            self.assertEqual(h.quality, "missing")
        h = self.put(20, 120)
        self.assertEqual((h.total, h.quality), (20, "gap"))

    def test_missing_does_not_hide_drop(self):
        self.put()
        self.put(5, None, 1)
        h = self.put(10, 150, 55)
        self.assertIsNone(h.total)
        self.assertEqual(self.rows("epochs"), 2)

    def test_large(self):
        n = 2**64 - 1
        self.put(0, 0, 0)
        self.assertEqual(self.put(1, n, n).total, 2 * n)
        self.assertEqual(
            self.db.execute("SELECT typeof(down),down FROM intervals").fetchone(),
            ("text", str(n)),
        )

    def test_concurrent_idempotent(self):
        self.put()
        with ThreadPoolExecutor(max_workers=5) as pool:
            result = list(pool.map(lambda _: self.put(10, 200), range(12)))
        self.assertTrue(all(x.total == 100 for x in result))
        self.assertEqual(self.rows("intervals"), 1)
        self.assertEqual(self.rows("observations"), 2)

    def test_clock(self):
        self.put()
        with self.assertRaises(ac.ClockError):
            self.put(-1, 500)
        self.assertEqual(self.rows("coverage_events"), 1)
        self.assertEqual(self.put(3, 125).total, 25)

    def test_decrease(self):
        self.put()
        self.put(10, 200)
        h = self.put(20, 1, 100)
        self.assertEqual((h.total, h.quality), (100, "decrease"))
        self.assertEqual(self.put(30, 3, 101).total, 103)

    def test_restart_counter(self):
        self.put(0, 100, uptime=100)
        h = self.put(10, 999, uptime=1)
        self.assertEqual(h.quality, "decrease")
        self.assertIsNone(h.total)

    def test_router_change(self):
        first = self.put()

        def next_end(**kw):
            return ac.ingest(
                self.path, replace(self.snap(1, 180), router=replace(self.router, **kw))
            )["*1"]

        self.assertEqual(next_end(host="192.0.2.3", port=8443).total, 80)
        replacement = next_end(fingerprint="cert-b")
        self.assertNotEqual(first.account, replacement.account)
        self.assertIsNone(replacement.total)
        self.assertEqual(replacement.quality, "identity")
        self.assertNotEqual(next_end(identity="other").account, first.account)

    def test_no_evidence(self):
        with self.assertRaises(ValueError):
            ac.ingest(
                self.path,
                replace(self.snap(), router=replace(self.router, fingerprint="")),
            )
        self.assertEqual(self.rows("devices"), 0)

    def test_metadata(self):
        a = self.put()
        b = self.put(
            1,
            200,
            profile=replace(self.user.profile, speed="20M/30M"),
            limits=replace(self.user.limits, total=999),
            comment="private-secret",
        )
        self.assertEqual(a.account, b.account)
        self.assertEqual(self.rows("account_history"), 2)
        self.assertNotIn("private-secret", " ".join(self.db.iterdump()))

    def test_delete_recreate(self):
        old = self.put()
        self.put(1, 200)
        ac.ingest(self.path, replace(self.snap(2), users=()))
        new = self.put(3, 250)
        self.assertNotEqual(old.account, new.account)
        self.assertIsNone(new.total)
        self.assertEqual(
            self.db.execute(
                "SELECT down FROM accounts WHERE id=?", (old.account,)
            ).fetchone()[0],
            "100",
        )

    def test_server_and_resource_reuse(self):
        self.put()
        self.put(1, server="south")
        self.put(2, id="*A", server="south")
        h = self.put(3, id="*A", name="other", server="south")
        self.assertEqual(self.rows("accounts"), 4)
        self.assertEqual(h.quality, "identity")

    def test_offline(self):
        self.put()
        self.db.close()
        self.store = Store(self.base)
        self.db = self.store.db
        h = self.put(86400 * 3, 500)
        self.assertEqual((h.today, h.month, h.total, h.unplaced), (None, 400, 400, 400))
        self.assertEqual(h.quality, "gap")
        self.assertEqual(self.put(86400 * 3 + 10, 505).today, 5)

    def span(self, start):
        self.zone("UTC")
        self.put((start - START).total_seconds())
        return self.put((start - START).total_seconds() + 10, 125)

    def test_gregorian(self):
        h = self.span(datetime(2026, 1, 31, 23, 59, 55, tzinfo=timezone.utc))
        self.assertEqual((h.today, h.month, h.persian_month), (None, None, 25))

    def test_persian(self):
        h = self.span(datetime(2026, 3, 20, 23, 59, 55, tzinfo=timezone.utc))
        self.assertEqual((h.today, h.month, h.persian_month), (None, 25, None))

    def test_dst(self):
        self.zone("America/New_York")
        t = (
            datetime(2026, 11, 1, 5, 59, 55, tzinfo=timezone.utc) - START
        ).total_seconds()
        self.put(t)
        h = self.put(t + 10, 151)
        self.assertEqual(h.today, 51)

    def test_timezone_and_display(self):
        self.put()
        self.zone("Europe/Berlin")
        h = self.put(10, 155)
        self.assertEqual(
            (h.quality, h.total, h.today, h.month), ("zone", 55, None, None)
        )
        self.assertNotEqual(
            recorded(h, True, True)[0][5], recorded(h, True, False)[0][5]
        )
        self.assertEqual(self.rows("observations"), 2)

    def test_cancel(self):
        stop = Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            ac.ingest(self.path, self.snap(), stop)
        self.assertEqual(self.rows("observations"), 0)

    def test_failed_transaction(self):
        self.put()
        self.db.execute(
            "CREATE TRIGGER full BEFORE INSERT ON intervals BEGIN SELECT RAISE(ABORT,'full'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.put(1, 550)
        self.assertEqual(self.rows("observations"), 1)
        self.assertEqual(self.rows("aggregates"), 0)

    def boundary(self, kind, state, requested=None):
        with self.db:
            self.db.execute(
                "INSERT INTO operations(id,router,target,kind,started,previous,requested,outcome) VALUES('op','device','*1',?,?,'{}',?,?)",
                (kind, ac.stamp(START), json.dumps(requested or {}), state),
            )
            ac.remember(self.db, self.snap(), "op", "*1")

    def test_confirmed_rename(self):
        h = self.put()
        self.boundary("edit", "successful", {"name": "renamed"})
        j = self.put(1, 160, name="renamed")
        self.assertEqual((h.account, j.total), (j.account, 60))

    def test_nonzero_post_reset(self):
        self.put()
        self.put(1, 120)
        self.boundary("reset", "successful")
        h = self.put(2, 7, 5)
        self.assertEqual((h.total, h.quality), (20, "reset"))
        self.assertEqual(self.put(3, 8, 7).total, 23)
        self.assertEqual(self.rows("epochs"), 2)

    def test_failed_reset(self):
        self.put()
        self.boundary("reset", "failed")
        self.assertEqual(self.put(1, 120).total, 20)

    def test_crash_pending(self):
        self.put()
        self.boundary("reset", "pending")
        h = self.put(1, 150)
        self.assertEqual(h.quality, "uncertain_reset")
        self.assertIsNone(h.total)
        self.assertEqual(self.put(2, 160).total, 10)

    def test_interrupted_migration(self):
        with self.db:
            self.db.execute("INSERT INTO settings VALUES ('marker','preserved')")
        with patch(
            "storage.MIGRATIONS",
            MIGRATIONS + [("CREATE TABLE temp_data(id INTEGER)", "INVALID SQL")],
        ):
            with self.assertRaises(sqlite3.Error):
                Store(self.base)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], 4)
        self.assertFalse(
            self.db.execute(
                "SELECT name FROM sqlite_master WHERE name='temp_data'"
            ).fetchall()
        )
        backup = sqlite3.connect(next(self.base.glob("*.before-v5-*.sqlite3")))
        try:
            self.assertEqual(
                backup.execute(
                    "SELECT value FROM settings WHERE key='marker'"
                ).fetchone()[0],
                "preserved",
            )
        finally:
            backup.close()

    def test_unseen_recreation(self):
        old = self.put()
        self.put(5, 400)
        h = ac.ingest(self.path, replace(self.snap(10, 1, 1), stream="fresh"))["*1"]
        self.assertNotEqual(old.account, h.account)
        self.assertIsNone(h.total)
        self.assertEqual(h.quality, "identity")

    def test_short_reconnect(self):
        self.put()
        h = ac.ingest(self.path, replace(self.snap(5, 150), stream="fresh"))["*1"]
        self.assertEqual((h.total, h.quality), (50, "gap"))

    def test_two_devices_interleaved(self):
        self.put()
        other = replace(self.router, identity="second", fingerprint="cert-b")
        ac.ingest(self.path, replace(self.snap(1, 900), router=other))
        self.assertEqual(self.put(2, 120).total, 20)
        self.assertEqual(
            ac.ingest(self.path, replace(self.snap(3, 905), router=other))["*1"].total,
            5,
        )

    def test_upgrade_v2(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch("storage.MIGRATIONS", MIGRATIONS[:2]):
                original = Store(root)
                original.save("router", 443, "admin")
                original.db.close()
            upgraded = Store(root)
            try:
                self.assertEqual(len(upgraded.profiles()), 1)
                self.assertEqual(
                    upgraded.db.execute("PRAGMA user_version").fetchone()[0], 4
                )
                self.assertEqual(len(list(root.glob("*.before-v3-*.sqlite3"))), 1)
            finally:
                upgraded.db.close()

    def test_connection_setup_closes_on_failure(self):
        from unittest.mock import Mock

        db = Mock()
        db.execute.side_effect = sqlite3.DatabaseError("bad header")
        with patch("accounting.sqlite3.connect", return_value=db):
            with self.assertRaises(sqlite3.DatabaseError):
                ac.connect(self.path)
        db.close.assert_called_once()

    def test_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "hotspot.sqlite3"
            p.write_bytes(b"not-a-database")
            with self.assertRaises(sqlite3.DatabaseError):
                Store(Path(folder))
            self.assertEqual(p.read_bytes(), b"not-a-database")

    def test_large_history(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for n in range(1500):
                result = ac.apply(self.db, self.snap(n, 100 + n))
        self.assertEqual(result["*1"].total, 1499)
        self.assertEqual(self.rows("observations"), 1500)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
