import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import json, tempfile, unittest, ssl, socket
from pathlib import Path
from unittest.mock import patch
from threading import Event, Thread
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import trustme
from PySide6.QtCore import QEventLoop, QTimer, Qt
from test_phase02 import fixture, app
from desktop import Desktop, Store
from changes import Request, execute, quantity, rate, route, low_quota
from transport import Rest, ConnectionFailure
from management import Editor


class Lab(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        if self.path == "/rest/system/identity":
            self.reply(200, [{"name": self.server.identity}])
            return
        key = urlsplit(self.path).path.removeprefix("/rest/ip/hotspot").strip("/")
        self.reply(200, self.server.data[key])

    def change(self):
        lab = self.server
        if self.headers.get("Authorization") != "Basic dTpw":
            self.reply(401, {})
            return
        body = json.loads(
            self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"
        )
        lab.calls.append((self.command, self.path, body))
        if self.path == lab.fail:
            self.reply(403, {})
            return
        data = lab.data
        path = self.path.removeprefix("/rest/ip/hotspot/")
        if path == "user/reset-counters" and self.command == "POST":
            u = next(x for x in data["user"] if x[".id"] == body["numbers"])
            if not lab.skip:
                u.update({"bytes-in": "0", "bytes-out": "0", "uptime": "0s"})
            if lab.drop:
                self.connection.shutdown(socket.SHUT_RDWR)
                return
        elif path == "user/profile" and self.command == "PUT":
            profile = next(p for p in data[path] if p[".id"] == body["copy-from"])
            data[path].append({**profile, **body, ".id": "*F"})
        elif path == "user" and self.command == "PUT":
            data[path].append(
                {".id": "*4", **{k: v for k, v in body.items() if k != "password"}}
            )
        else:
            table, uid = path.split("/")
            row = next(x for x in data[table] if x[".id"] == uid)
            if self.command == "DELETE":
                data[table].remove(row)
            elif self.command == "PATCH" and not lab.skip:
                row.update({k: v for k, v in body.items() if k != "password"})
        if lab.swap:
            lab.identity = "another-router"
        self.reply(200, {})

    do_PATCH = do_PUT = do_DELETE = do_POST = change


class Writes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        ca = trustme.CA()
        cls.ca = str(Path(cls.tmp.name) / "test.pem")
        ca.cert_pem.write_to_path(cls.ca)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ca.issue_cert("127.0.0.1").configure_cert(ctx)
        cls.lab = ThreadingHTTPServer(("127.0.0.1", 0), Lab)
        cls.lab.socket = ctx.wrap_socket(cls.lab.socket, server_side=True)
        Thread(target=cls.lab.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.lab.shutdown()
        cls.lab.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.folder.name))
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(self.store.db.close)
        self.lab.swap = False
        self.lab.identity = "lab"
        self.lab.calls = []
        self.lab.fail = ""
        self.lab.drop = self.lab.skip = False
        data = self.lab.data = fixture()
        data["user/profile"][0].update(
            {".id": "*D", "session-timeout": "1h", "shared-users": "2"}
        )
        data["user"][1].update(
            {
                "profile": "staff",
                "bytes-in": "50",
                "uptime": "1h",
                "comment": "private-note",
            }
        )
        for i, s in enumerate(data["active"]):
            s.update(
                {
                    "radius": "false",
                    "address": "192.0.2." + str(i + 1),
                    "mac-address": f"02:00:00:00:00:0{i}",
                }
            )
        self.rest = Rest(self.ca)
        self.rest.open("127.0.0.1", self.lab.server_port, "u", "p")
        self.addCleanup(self.rest.close)
        self.snap = self.rest.snapshot(Event())
        self.a, self.b = self.snap.users
        self.new = {
            "name": "new",
            "server": "all",
            "profile": "staff",
            "password": "unique-secret",
            "disabled": "false",
        }

    def send(self, req, confirm=lambda *a: True):
        return execute(
            self.store.path, self.rest, self.rest.token, self.snap.router, req, confirm
        )

    def journal(self):
        return self.store.db.execute(
            "SELECT outcome,previous,requested,observed FROM operations"
        ).fetchall()

    def test_create_and_duplicate(self):
        req = Request("add", None, self.new)
        self.assertEqual(self.send(req).outcome, "successful")
        self.assertEqual(self.send(req).error, "duplicate")
        self.assertEqual(len(self.lab.calls), 1)
        self.assertNotIn("unique-secret", str(self.journal()))

    def test_edit_limits(self):
        v = {
            "limit-bytes-in": "0",
            "limit-bytes-out": "2000",
            "limit-bytes-total": "25",
            "limit-uptime": "3600s",
            "comment": "changed",
        }
        self.assertTrue(low_quota(self.b, v))
        result = self.send(Request("edit", self.b, v))
        self.assertEqual(result.outcome, "successful")
        self.assertEqual(result.snapshot.users[1].traffic.upload, 50)
        self.assertNotIn("password", self.lab.calls[0][2])
        self.assertNotIn("private-note", str(self.journal()))

    def test_prewrite_journal_and_router_isolation(self):
        mutate = self.rest.mutate
        evidence = []

        def check(*args):
            evidence.append(self.journal()[0][0])
            return mutate(*args)

        with patch.object(self.rest, "mutate", check):
            self.send(Request("reset", self.b))
        self.assertEqual(evidence, ["pending"])
        self.assertEqual(self.journal()[0][0], "successful")
        self.store.db.close()
        self.store = Store(Path(self.folder.name))
        self.addCleanup(self.store.db.close)
        self.assertEqual(self.journal()[0][0], "successful")
        self.lab.identity = "second"
        self.rest.open("127.0.0.1", self.lab.server_port, "u", "p")
        self.assertEqual(self.send(Request("delete", self.b)).error, "stale")
        self.assertEqual(len(self.lab.calls), 1)

    def test_assignment_and_unlimited(self):
        self.lab.data["user/profile"].append(
            {".id": "*C", "name": "other", "rate-limit": "1M/2M"}
        )
        r = self.send(Request("edit", self.b, {"profile": "other"}))
        self.assertEqual(r.snapshot.users[1].profile.name, "other")
        self.assertEqual(
            self.send(Request("edit", r.snapshot.users[1], {}, "")).outcome,
            "successful",
        )
        self.assertEqual(self.lab.data["user/profile"][-1]["rate-limit"], "")

    def test_password(self):
        self.assertEqual(
            self.send(Request("edit", self.b, {"password": "unique-secret"})).outcome,
            "successful",
        )
        self.assertNotIn(b"unique-secret", self.store.path.read_bytes())
        self.assertNotIn("password", str(self.journal()))

    def test_access(self):
        res = self.send(Request("enable", self.a))
        self.assertEqual(res.outcome, "successful")
        res = self.send(Request("disable", res.snapshot.users[0]))
        self.assertEqual(res.outcome, "successful")
        self.assertEqual(len(res.snapshot.sessions), 3)

    def test_block(self):
        self.lab.data["user"][0]["disabled"] = "false"
        a = self.rest.snapshot(Event()).users[0]
        res = self.send(Request("block", a))
        self.assertEqual(res.outcome, "successful")
        self.assertEqual([s.id for s in res.snapshot.sessions], ["*C"])
        self.assertEqual([x[0] for x in self.lab.calls], ["PATCH", "DELETE", "DELETE"])

    def test_block_partial(self):
        self.lab.fail = "/rest/ip/hotspot/active/*B"
        self.assertEqual(self.send(Request("block", self.a)).outcome, "partial")
        self.assertEqual(self.journal()[0][0], "partial")

    def test_external(self):
        self.lab.data["active"][0]["radius"] = "true"
        self.assertEqual(self.send(Request("block", self.a)).error, "ambiguous")
        self.assertFalse(self.lab.calls)

    def test_session(self):
        self.assertEqual(
            self.send(Request("disconnect", self.snap.sessions[1])).outcome,
            "successful",
        )
        self.assertEqual(
            self.send(Request("disconnect", self.snap.sessions[1])).error, "stale"
        )
        self.assertEqual(len(self.lab.calls), 1)

    def test_delete(self):
        self.assertEqual(self.send(Request("delete", self.a)).error, "active")
        self.assertEqual(self.send(Request("delete", self.b)).outcome, "successful")
        self.assertEqual(json.loads(self.journal()[0][1])["traffic"]["upload"], 50)

    def test_clone(self):
        res = self.send(Request("edit", self.b, {}, rate("512k", "4M")))
        self.assertEqual(res.outcome, "successful")
        self.assertEqual(res.snapshot.users[1].profile.speed, "512k/4M")
        self.assertEqual(res.snapshot.users[0].profile.speed, "2M/8M")
        self.assertEqual(self.lab.data["user/profile"][1]["shared-users"], "2")
        self.assertEqual(self.lab.calls[0][2]["copy-from"], "*D")

    def test_profile_failure(self):
        self.lab.fail = "/rest/ip/hotspot/user/*2"
        res = self.send(Request("edit", self.b, {}, ""))
        self.assertEqual(res.outcome, "partial")
        self.assertEqual(res.snapshot.users[1].profile.name, "staff")
        self.assertEqual(len(self.lab.data["user/profile"]), 2)

    def test_same_tick(self):
        from datetime import timedelta

        t = self.snap.observed
        with patch(
            "hotspot.utc_now",
            side_effect=[
                t,
                t,
                t + timedelta(milliseconds=15),
                t + timedelta(milliseconds=30),
            ],
        ):
            snap = self.rest.snapshot(Event())
        self.assertGreater(snap.observed, t)

    def test_ledger_reset_boundary(self):
        import accounting

        accounting.ingest(self.store.path, self.snap)
        self.lab.data["user"][1]["bytes-in"] = "99"
        result = self.send(Request("reset", self.b))
        self.assertEqual(result.snapshot.history["*2"].total, 49)
        self.assertEqual(result.snapshot.history["*2"].quality, "reset")
        self.assertEqual(
            self.store.db.execute("""SELECT x.up,y.up,b.handled FROM boundaries b
            JOIN observations x ON b.before_id=x.id JOIN observations y ON b.after_id=y.id""").fetchone(),
            ("99", "0", 1),
        )

    def test_ledger_failed_precommit(self):
        self.store.db.execute(
            "CREATE TRIGGER blocked BEFORE INSERT ON observations BEGIN SELECT RAISE(ABORT,'full'); END"
        )
        result = self.send(Request("reset", self.b))
        self.assertEqual(result.error, "database")
        self.assertFalse(self.lab.calls)
        self.assertFalse(self.journal())

    def test_rename_history_via_https(self):
        import accounting

        old = accounting.ingest(self.store.path, self.snap)["*2"]
        result = self.send(Request("edit", self.b, {"name": "new-name"}))
        self.assertEqual(result.snapshot.history["*2"].account, old.account)

    def test_reset(self):
        req = Request("reset", self.b)
        self.assertEqual(self.send(req).outcome, "successful")
        self.assertEqual(
            self.lab.calls,
            [("POST", "/rest/ip/hotspot/user/reset-counters", {"numbers": "*2"})],
        )
        self.assertEqual(json.loads(self.journal()[0][1])["uptime"], 3600)
        self.assertEqual(self.send(req).error, "empty")
        self.assertEqual(len(self.lab.calls), 1)

    def test_lost_reply(self):
        self.lab.drop = True
        req = Request("reset", self.b)
        self.assertEqual(self.send(req).outcome, "uncertain")
        self.assertEqual(self.send(req).error, "reconciled")
        self.assertEqual(len(self.lab.calls), 1)

    def test_timeout_unresolved(self):
        self.lab.drop = self.lab.skip = True
        req = Request("reset", self.b)
        self.assertEqual(self.send(req).outcome, "uncertain")
        self.assertEqual(self.send(req).error, "blocked")
        self.assertEqual(len(self.lab.calls), 1)

    def test_active_reset(self):
        self.assertEqual(self.send(Request("reset", self.a)).outcome, "partial")
        self.assertEqual(self.send(Request("reset", self.a)).error, "blocked")

    def test_cancel_and_duplicate(self):
        req = Request("reset", self.b)

        def confirm(*_):
            self.assertEqual(self.send(req).error, "busy")
            return False

        self.assertEqual(self.send(req, confirm).outcome, "cancelled")
        self.assertFalse(self.lab.calls)

    def test_permission_and_readback(self):
        self.lab.fail = "/rest/ip/hotspot/user/*2"
        self.assertEqual(self.send(Request("disable", self.b)).error, "permission")
        self.lab.fail = ""
        self.lab.skip = True
        self.assertEqual(self.send(Request("disable", self.b)).outcome, "partial")

    def test_changed_during_write(self):
        self.lab.swap = True
        result = self.send(Request("reset", self.b))
        self.assertEqual(result.outcome, "uncertain")
        self.assertIsNone(result.snapshot)
        self.assertEqual(len(self.lab.calls), 1)
        with self.assertRaisesRegex(ConnectionFailure, "stale"):
            self.rest.snapshot(Event())

    def test_wrong_router(self):
        self.lab.identity = "changed"
        self.assertEqual(self.send(Request("disable", self.b)).error, "stale")
        self.assertFalse(self.lab.calls)

    def test_invalidated_session(self):
        def confirm(*_):
            self.rest.close()
            return True

        self.assertEqual(self.send(Request("delete", self.b), confirm).error, "stale")
        self.assertFalse(self.lab.calls)

    def test_gui(self):
        w = Desktop(self.store)
        w.session = self.rest
        w.identity = "lab"
        w.monitor.last = self.snap
        w.users.render(self.snap)
        w.monitor.report()
        for lang in (0, 1):
            w.lang.setCurrentIndex(lang)
            editor = Editor(w, self.b, self.snap)
            editor.fields["comment"].setText("note")
            self.assertEqual(editor.collect().values, {"comment": "note"})
            self.assertEqual(
                editor.layoutDirection(), Qt.LeftToRight if lang else Qt.RightToLeft
            )
        w.users.table.setCurrentIndex(w.users.proxy.index(1, 0))
        w.manager.update()
        loop = QEventLoop()
        tick = []
        with patch("management.dialog", return_value=True):
            w.manager.start(w.users, 4)
            self.assertTrue(w.manager.busy)
            w.monitor.refresh()
            self.assertIsNone(w.monitor.task)
            QTimer.singleShot(0, lambda: tick.append(True))
            w.manager.task.finished.connect(loop.quit)
            QTimer.singleShot(6000, loop.quit)
            loop.exec()
        self.assertTrue(tick)
        self.assertFalse(w.manager.busy)
        self.assertEqual(self.journal()[0][0], "successful")
        w.close()


class Inputs(unittest.TestCase):
    def test_units(self):
        self.assertEqual(quantity("1.5", "GB"), 1500000000)
        self.assertEqual(quantity("1.5", "GiB"), 1610612736)
        for v in ("-1", "1.1", "1e5", "NaN"):
            with self.assertRaises(ConnectionFailure):
                quantity(v, "B")

    def test_reject_paths(self):
        for args in [
            ("edit", "*2", {"routes": "x"}),
            ("delete", "../", {}),
            ("reset", "*1,*2", {}),
            ("edit", "*1", {"password": ""}),
        ]:
            with self.assertRaises(ConnectionFailure):
                route(*args)
