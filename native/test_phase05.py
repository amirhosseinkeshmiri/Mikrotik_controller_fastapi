import csv
import os
import tempfile
import time
import unittest
import zipfile
from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest.mock import patch

import accounting as ac
import archive as ar
import reports as rp
from desktop import Desktop
from test_phase02 import app


class System(unittest.TestCase):
    def setUp(self):
        import test_phase04

        self.l = test_phase04.Ledger()
        self.l.setUp()
        self.addCleanup(self.l.tearDown)
        self.l.zone("UTC")
        self.p = self.l.path
        self.db = self.l.db
        self.f = self.p.parent / "copy.hsm"
        self.put = self.l.put

    def rows(self, mode=0, device=None, user=None):
        return rp.report(
            self.p,
            device,
            user,
            *rp.dates(mode, "2026-01-01", "2026-01-03", False),
            False,
        )

    def test_calendar(self):
        for mode, length in enumerate((1, 7, 31, 365, 3)):
            a, b = rp.dates(mode, "2026-01-01", "2026-01-03", False)
            self.assertEqual((b - a).days, length)
        self.assertEqual(rp.dates(2, "1403-12-01", "", True)[1], date(2025, 3, 21))
        self.assertEqual(rp.dates(1, "1405-01-02", "", True)[0].weekday(), 5)
        self.assertEqual(rp.dates(3, "1403-01-02", "", True)[1], date(2025, 3, 21))
        with self.assertRaises(ValueError):
            rp.dates(4, "2026-02-01", "2026-01-01", False)

    def test_offline(self):
        self.put()
        self.assertIsNone(self.rows()[0].total)
        self.put(10, 120, 51)
        self.put(20, 120, 51)
        for i in range(5):
            self.assertEqual(rp.totals(self.rows(i)), (20, 1, 21, 0))
        self.assertEqual(self.l.rows("period_keys"), 1)
        self.assertEqual(self.l.rows("observations"), 3)

    def test_span(self):
        self.put()
        self.put(86400, 110, 60)
        self.assertEqual(rp.totals(self.rows()), (None, None, None, 20))
        self.assertEqual(self.rows()[0].quality, "uncertain")
        self.assertEqual(self.rows(2)[0].total, 20)
        self.assertEqual(self.rows(2)[0].quality, "partial")

    def test_closed_and_routers(self):
        self.put()
        self.put(10, 105)
        ac.ingest(self.p, replace(self.l.snap(20), users=()))
        ac.ingest(
            self.p,
            replace(self.l.snap(30), router=replace(self.l.router, identity="other")),
        )
        self.assertEqual(len(self.rows()), 2)
        self.assertTrue(self.rows(device=1)[0].closed)
        self.assertEqual(self.rows(user=1)[0].total, 5)

    def test_export(self):
        self.put()
        self.put(5, 105)
        rows = [replace(self.rows()[0], user=" =1+1سلام", router="@xyz")]
        for s in ("+foo", "-1", "\t=1", "  @a"):
            self.assertTrue(rp.safe(s).startswith("'"))
        f = self.f.with_suffix(".csv")
        rp.export(f, rows)
        self.assertTrue(f.read_bytes().startswith(b"\xef\xbb\xbf"))
        with f.open(encoding="utf-8-sig") as src:
            _, row, last = list(csv.reader(src))
            self.assertEqual(row[2], "' =1+1سلام")
            self.assertEqual(row[10], last[10])
        f = f.with_suffix(".xlsx")
        rp.export(f, rows)
        with zipfile.ZipFile(f) as z:
            xml = z.read("xl/worksheets/sheet1.xml").decode()
            self.assertNotIn("<f>", xml)
            self.assertIn("سلام", xml)
            self.assertIn("<v>5</v>", xml)

    def test_wal_portability(self):
        old = self.l.store.save("example.invalid", 443, "admin")
        self.put()
        with self.db:
            self.db.execute("INSERT INTO settings VALUES ('secret','forbidden')")
        with self.db:
            self.db.execute("UPDATE accounts SET name='uncommitted'")
            m = ar.backup(self.p, self.f)
        data = self.f.read_bytes()
        for text in (old, "forbidden", "uncommitted"):
            self.assertNotIn(text.encode(), data)
        with tempfile.TemporaryDirectory() as d:
            p = ar_path = Path(d) / "hotspot.sqlite3"
            from storage import Store

            Store(p.parent).db.close()
            ar.restore(p, self.f, "", m)
            ar.finish(p)
            s = Store(ar_path.parent)
            try:
                self.assertNotEqual(s.profiles()[0][0], old)
                self.assertEqual(s.profiles()[0][1:], ("example.invalid", 443, "admin"))
                self.assertEqual(
                    s.db.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 1
                )
            finally:
                s.db.close()

    def test_encrypted(self):
        m = ar.backup(self.p, self.f, "رمز")
        self.assertEqual(ar.inspect(self.f, "رمز"), m)
        with self.assertRaises(ValueError):
            ar.inspect(self.f, "bad")
        b = bytearray(self.f.read_bytes())
        b[-17] ^= 1
        self.f.write_bytes(b)
        with self.assertRaises(ValueError):
            ar.inspect(self.f, "رمز")

    def test_corrupt(self):
        ar.backup(self.p, self.f)
        b = self.f.read_bytes()
        for bad in (
            b[:-1],
            b.replace(b'"schema":4', b'"schema":5'),
            b[:8] + b"\xff" * 4 + b[12:],
            b.replace(b"manual", b"../../"),
        ):
            self.f.write_bytes(bad)
            with self.assertRaises(ValueError):
                ar.inspect(self.f)
        self.assertEqual(ar.check(self.p), 4)

    def test_schedule(self):
        self.assertFalse(ar.scheduled(self.p))
        c = ar.config(self.p)
        self.assertEqual(c["keep"], 30)
        c.update(days=7, keep=1)
        ar.save(self.p, c)
        self.assertTrue(ar.scheduled(self.p, 100))
        self.assertFalse(ar.scheduled(self.p, 101))
        folder = Path(c["folder"])
        old = next(folder.iterdir())
        other = folder / ("auto-" + "0" * 32 + ".hsm")
        ar.backup(self.p, other)
        with patch("archive.inspect", side_effect=OSError):
            with self.assertRaises(OSError):
                ar.scheduled(self.p, 800000)
        self.assertTrue(old.exists())
        self.assertTrue(ar.scheduled(self.p, 800000))
        self.assertFalse(old.exists())
        self.assertTrue(other.exists())

    def test_disk(self):
        with patch("archive.ensure_space", side_effect=OSError):
            with self.assertRaises(OSError):
                ar.backup(self.p, self.f)
        self.assertFalse(self.f.exists())

    def test_interruption(self):
        m = ar.backup(self.p, self.f)
        self.put()
        self.db.close()
        ar.restore(self.p, self.f, "", m)
        ar.recover(self.p)
        self.assertEqual(len(self.rows()), 1)
        real = os.replace

        def fail(src, dst):
            if src.name == "stage.db":
                raise PermissionError
            real(src, dst)

        with patch("archive.os.replace", side_effect=fail):
            with self.assertRaises(PermissionError):
                ar.restore(self.p, self.f, "", m)
        self.assertEqual(len(self.rows()), 1)

    def test_pending(self):
        with self.db:
            self.db.execute(
                "INSERT INTO operations VALUES('id','r','u','reset','s',NULL,'{}','{}','pending',NULL,NULL,NULL)"
            )
        m = ar.backup(self.p, self.f)
        self.db.close()
        with self.assertRaises(ValueError):
            ar.restore(self.p, self.f, "", m)
        from storage import Store

        s = Store(self.p.parent)
        with s.db:
            s.db.execute("DELETE FROM operations")
        s.db.close()
        ar.restore(self.p, self.f, "", m)
        ar.finish(self.p)
        s = Store(self.p.parent)
        try:
            self.assertEqual(
                s.db.execute("SELECT outcome FROM operations").fetchone(),
                ("uncertain",),
            )
        finally:
            s.db.close()

    def test_older(self):
        self.put()
        self.put(10, 115)
        m = ar.backup(self.p, self.f)
        self.put(20, 500)
        self.db.close()
        ar.restore(self.p, self.f, "", m)
        ar.finish(self.p)
        self.put(30, 600)
        self.put(40, 610)
        self.assertEqual(self.rows()[0].total, 25)
        self.assertEqual(self.rows()[0].quality, "uncertain")

    def test_maintenance(self):
        self.put()
        self.db.close()
        ar.maintenance(self.p, True)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(
            ar.inspect(next((self.p.parent / "safety").iterdir()))["kind"], "safety"
        )

    def test_ui(self):
        w = Desktop(self.l.store)
        w.show()

        def wait():
            until = time.monotonic() + 10
            while w.worker and time.monotonic() < until:
                app.processEvents()
                time.sleep(0.002)
            self.assertIsNone(w.worker)

        w.navigate(3)
        wait()
        self.assertEqual(w.reports.mode.currentText(), "روز")
        w.lang.setCurrentIndex(1)
        w.navigate(4)
        self.assertEqual(w.backups.freq.currentText(), "Disabled")
        w.backups.pause(lambda: ar.maintenance(self.p, True))
        wait()
        self.assertTrue(w.isEnabled())
        self.assertTrue(w.backups.status)
        w.close()

    def test_locked_writer(self):
        import sqlite3

        self.db.execute("BEGIN IMMEDIATE")
        try:
            with patch("archive.sqlite3.connect", wraps=sqlite3.connect):
                other = sqlite3.connect(self.p, timeout=0.01)
                try:
                    with self.assertRaises(sqlite3.OperationalError):
                        other.execute("BEGIN IMMEDIATE")
                finally:
                    other.close()
        finally:
            self.db.rollback()

    def test_large_history(self):
        from datetime import timedelta

        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            base = self.l.snap()
            for i in range(1001):
                ac.apply(
                    self.db,
                    replace(
                        self.l.snap(i * 10, 100 + i),
                        observed=base.observed + timedelta(seconds=10 * i),
                    ),
                )
        self.assertEqual(self.rows()[0].total, 1000)
        self.assertEqual(self.l.rows("intervals"), 1000)

    def test_changed_selection(self):
        m = ar.backup(self.p, self.f)
        self.db.close()
        with self.assertRaises(ValueError):
            ar.restore(self.p, self.f, "", dict(m, id="changed"))
        self.assertFalse(ar.rollback_file(self.p).exists())

    def test_restored_regression(self):
        self.put()
        m = ar.backup(self.p, self.f)
        self.db.close()
        ar.restore(self.p, self.f, "", m)
        ar.finish(self.p)
        self.put(5, 1, 1)
        self.put(10, 3, 2)
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(rp.totals(self.rows())[2], 3)

    def test_responsive(self):
        from threading import Event

        from PySide6.QtCore import QTimer

        w = Desktop(self.l.store)
        event = Event()
        w.reports.start(lambda: event.wait(3))
        QTimer.singleShot(0, event.set)
        while w.worker:
            app.processEvents()
            time.sleep(0.002)
        self.assertTrue(event.is_set())
        w.close()

    def test_cleanup(self):
        d = self.p.parent / ".hsm-private-abcd1234"
        d.mkdir()
        (d / "inspect.db").touch()
        (d / "manual.hsm").touch()
        ar.cleanup(self.p.parent)
        self.assertEqual(list(d.iterdir()), [d / "manual.hsm"])

    def test_selector(self):
        self.put()
        w = Desktop(self.l.store)
        r = w.reports
        r.accounts = rp.choices(self.p)[2]
        r.users()
        r.user.setCurrentIndex(1)
        self.assertEqual(r.user.currentData(), 1)
        w.close()

    def test_exact_day(self):
        from datetime import datetime, timezone, timedelta

        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for n in range(961):
                ac.apply(
                    self.db,
                    replace(
                        self.l.snap(n, 100 + n),
                        observed=start + timedelta(seconds=n * 90),
                    ),
                )
        row = self.rows()[0]
        self.assertEqual((row.quality, row.total), ("exact", 960))
        self.assertIsNone(
            rp.report(self.p, None, None, date(2026, 1, 2), date(2026, 1, 3), False)[
                0
            ].total
        )

    def test_post_restore_ui(self):
        self.l.store.set_language(1)
        m = ar.backup(self.p, self.f)
        self.l.store.set_language(0)
        w = Desktop(self.l.store)
        w.backups.pause(lambda: ar.restore(self.p, self.f, "", m))
        until = time.monotonic() + 10
        while w.worker and time.monotonic() < until:
            app.processEvents()
            time.sleep(0.002)
        self.assertTrue(w.en)
        self.assertFalse(ar.rollback_file(self.p).exists())
        self.assertIsNone(w.session)
        w.close()
