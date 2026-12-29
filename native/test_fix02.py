import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest, time
from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
import test_phase04 as lab
import accounting, reports
from hotspot import Counters
from desktop import Desktop, QApplication
from management import Editor

app = QApplication.instance() or QApplication([])


class Live(unittest.TestCase):
    def setUp(self):
        self.l = lab.Ledger()
        self.l.setUp()
        self.addCleanup(self.l.tearDown)

    def put(self, t, sessions, d=100, u=50, stream="one"):
        snap = self.l.snap(t, d, u)
        active = tuple(
            replace(self.l.user.sessions[i], traffic=Counters(*pair), uptime=t + 20)
            for i, pair in enumerate(sessions)
        )
        user = replace(snap.users[0], sessions=active)
        self.snap = replace(snap, users=(user,), sessions=active, stream=stream)
        return accounting.ingest(self.l.path, self.snap)["*1"]

    def row(self):
        return reports.report(
            self.l.path, None, None, date(2026, 1, 1), date(2026, 1, 2), False
        )[0]

    def test_screenshot(self):
        self.put(0, [(30, 10)])
        self.assertIsNone(self.row().total)
        self.put(5, [(50, 13)])
        self.assertEqual(self.row().total, 23)
        self.put(10, [], 150, 63)
        self.assertEqual(self.row().total, 23)

    def test_late_post(self):
        self.put(0, [(0, 0)])
        self.put(5, [(20, 3)])
        self.put(10, [])
        self.put(15, [], 120, 53, stream="restart")
        self.assertEqual(self.row().total, 23)
        self.assertEqual(self.put(20, [], 121, 54).total, 25)

    def test_multiple_partial_catchup(self):
        self.put(0, [(0, 0), (0, 0)])
        self.put(5, [(5, 7), (9, 2)], 105, 57)
        self.put(10, [(5, 7)], 114, 59)
        self.assertEqual(self.row().total, 23)

    def test_account_and_session_same(self):
        self.put(0, [(0, 0)])
        self.put(5, [(20, 3)], 120, 53)
        self.put(10, [], 120, 53)
        self.assertEqual(self.row().total, 23)

    def test_duplicate_and_reconnect(self):
        self.put(0, [(0, 0)])
        self.put(5, [(20, 3)])
        self.put(5, [(20, 3)])
        self.assertEqual(self.put(10, [(21, 5)], stream="two").total, 26)

    def test_regression(self):
        self.put(0, [(0, 0)])
        self.put(5, [(20, 3)])
        self.put(10, [(1, 0)])
        self.assertEqual(self.put(15, [(3, 1)]).total, 26)

    def test_missing_account(self):
        self.put(0, [(0, 0)])
        self.put(5, [(20, 3)], None, None)
        self.put(10, [], 120, 53)
        self.assertEqual(self.row().total, 23)

    def test_unknown_session(self):
        self.put(0, [(0, 0)])
        self.put(5, [(None, 3)])
        self.assertIsNone(self.row().total)

    def test_new_session(self):
        self.put(0, [])
        self.put(30, [(10, 10)])
        self.assertEqual(self.put(35, [(12, 13)]).total, 5)

    def test_reset(self):
        self.put(0, [(0, 0)])
        self.put(5, [(20, 3)])
        self.put(10, [], 0, 0)
        self.assertEqual(self.put(15, [], 1, 1).total, 25)

    def test_toolbar(self):
        self.put(0, [])
        w = Desktop(self.l.store)
        w.session = SimpleNamespace(
            router=self.snap.router, token="fixture", native_api=True
        )
        w.monitor.last = self.snap
        w.users.render(self.snap)
        w.monitor.report()
        v = w.users
        self.assertTrue(v.actions_list[0].isEnabled())
        self.assertFalse(v.actions_list[1].isEnabled())
        with patch.object(Editor, "exec", return_value=0) as opened:
            v.actions_list[0].trigger()
            v.table.doubleClicked.emit(v.proxy.index(0, 0))
            self.assertEqual(opened.call_count, 2)
        self.assertFalse(v.actions_list[6].isEnabled())
        w.session = None
        w.close()

    def test_auto(self):
        self.put(0, [(0, 0)])
        w = Desktop(self.l.store)
        p = w.reports

        def wait():
            end = time.monotonic() + 3
            while w.worker and time.monotonic() < end:
                app.processEvents()
                time.sleep(0.005)
            self.assertFalse(w.worker)

        w.navigate(3)
        wait()
        p.cal.setCurrentIndex(1)
        p.first.setText("2026-01-01")
        p.search.setText("alex")
        p.user.setCurrentIndex(1)
        self.put(5, [(7, 8)])
        p.committed()
        wait()
        self.assertEqual(p.model.rows[0].total, 15)
        self.assertEqual(p.user.currentData(), 1)
        w.close()

    def test_native_add_edit_readback(self):
        from native_api import Api
        from changes import execute, Request
        from test_phase02 import fixture
        from threading import Event

        data = fixture()

        def call(cmd, values, *args, **kw):
            if cmd.endswith("/print"):
                return data[
                    cmd.removeprefix("/ip/hotspot").removesuffix("/print").strip("/")
                ]
            self.assertTrue(kw["write"])
            if cmd.endswith("/user/add"):
                data["user"].append(
                    {
                        ".id": "*F",
                        "bytes-in": "0",
                        "bytes-out": "0",
                        "disabled": "false",
                    }
                )
            else:
                self.assertEqual(cmd, "/ip/hotspot/user/set")
                self.assertEqual(values[".id"], "*F")
            data["user"][-1].update(
                {k: v for k, v in values.items() if k != "password"}
            )

        api = Api(True)
        api.token = "test"
        api.stream = "fixture"
        api.router = self.l.router
        with patch.object(api, "check"), patch.object(api, "call", side_effect=call):

            def send(req):
                return execute(
                    self.l.path, api, api.token, api.router, req, lambda *_: True
                )

            result = send(
                Request(
                    "add",
                    None,
                    dict(
                        name="temp",
                        password="test-secret",
                        profile="staff",
                        server="north",
                    ),
                )
            )
            self.assertEqual(result.outcome, "successful")
            snap = api.snapshot(Event())
            user = snap.users[-1]
            w = Desktop(self.l.store)
            editor = Editor(w, user, snap)
            editor.fields["name"].setText("renamed")
            req = editor.collect()
            self.assertNotIn("password", req.values)
            self.assertEqual(send(req).outcome, "successful")
            self.assertEqual(
                self.l.db.execute(
                    "SELECT count(*) FROM accounts WHERE resource='*F'"
                ).fetchone()[0],
                1,
            )
            self.assertNotIn(
                "test-secret",
                str(self.l.db.execute("SELECT * FROM operations").fetchall()),
            )
            w.close()

    def test_new_with_proven_start(self):
        self.put(0, [])
        snap = self.l.snap(10)
        s = replace(self.l.user.sessions[0], uptime=3, traffic=Counters(20, 1))
        u = replace(snap.users[0], sessions=(s,))
        accounting.ingest(
            self.l.path, replace(snap, stream="one", users=(u,), sessions=(s,))
        )
        self.assertEqual(self.row().total, 21)
