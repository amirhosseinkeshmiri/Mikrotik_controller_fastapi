import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest, json, tempfile, ssl
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import trustme
from PySide6.QtCore import QEventLoop, QTimer, Qt
from desktop import Desktop, Store, QApplication
from hotspot import Router, parse, number, duration, Status, Access, FIELDS
from display import quota
from transport import Rest, ConnectionFailure

app = QApplication.instance() or QApplication([])
router = Router("127.0.0.1", 443, "lab")


def fixture():
    return {
        "": [{"name": "north"}, {"name": "south"}],
        "user/profile": [{"name": "staff", "rate-limit": "2M/8M"}],
        "user": [
            {
                ".id": "*1",
                "name": "alex",
                "server": "all",
                "profile": "staff",
                "disabled": "true",
                "bytes-in": "20",
                "bytes-out": "80",
                "limit-bytes-total": "90",
                "limit-bytes-in": "0",
                "limit-bytes-out": "200",
            },
            {
                ".id": "*2",
                "name": "ben",
                "server": "south",
                "disabled": False,
                "bytes-out": "0",
            },
            {".id": "*3", "name": "trial", "dynamic": "true"},
        ],
        "active": [
            {
                ".id": "*A",
                "user": "alex",
                "server": "north",
                "uptime": "1w2d03:04:05",
                "idle-time": "3s",
                "bytes-in": "3",
                "bytes-out": "5",
                "address": "192.0.2.1",
            },
            {
                ".id": "*B",
                "user": "alex",
                "server": "south",
                "session-time-left": "1h2m",
                "bytes-in": "6",
                "bytes-out": "7",
            },
            {".id": "*C", "user": "external", "server": "north"},
        ],
    }


class Model(unittest.TestCase):
    def test_accounting(self):
        snap = parse(router, fixture())
        self.assertEqual(snap.counts, (2, 1, 1, 1, 3))
        u, b = snap.users
        self.assertEqual((u.status, u.access), (Status.ONLINE, Access.DISABLED))
        self.assertEqual(u.profile.speed, "2M/8M")
        self.assertEqual(
            (u.traffic.download, u.traffic.upload, u.traffic.total), (80, 20, 100)
        )
        self.assertEqual([s.server for s in u.sessions], ["north", "south"])
        self.assertEqual(u.sessions[0].traffic.download, 5)
        self.assertEqual(u.sessions[1].left, 3720)
        self.assertEqual(snap.sessions[-1].user, "external")
        self.assertIsNone(b.traffic.total)
        self.assertEqual(b.traffic.download, 0)
        self.assertEqual((u.limits.download, u.limits.upload), (200, 0))

    def test_limits(self):
        self.assertEqual(quota(0, 10), ("∞", "∞", "—"))
        self.assertEqual(quota(90, 100)[1], "0 B")
        self.assertEqual(quota(100, None)[1], "—")
        self.assertEqual(quota(None, 0)[0], "—")

    def test_formats(self):
        self.assertEqual(number(str(2**64 - 1)), 2**64 - 1)
        for v in (None, False, "3.5", "", -1, 2**64):
            self.assertIsNone(number(v))
        self.assertEqual(duration("1w2d03:04:05"), 788645)
        self.assertEqual(duration("1d2h3m4s"), 93784)
        self.assertIsNone(duration("xx"))

    def test_server_match(self):
        d = fixture()
        d["user"][0]["server"] = "north"
        self.assertEqual(len(parse(router, d).users[0].sessions), 1)
        d["active"][0].pop("server")
        self.assertEqual(parse(router, d).users[0].status, Status.UNKNOWN)

    def test_invalid(self):
        for bad in ([{}], {}, [None], [{"user": "a", ".id": "*1"}] * 2):
            with self.assertRaises(ValueError):
                parse(router, dict(fixture(), active=bad))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        code = 200
        if url.path == "/rest/system/identity":
            value = [{"name": "lab"}]
        else:
            path = url.path.removeprefix("/rest/ip/hotspot").strip("/")
            fields = parse_qs(url.query).get(".proplist")
            self.server.requests.append(
                (path, fields, self.headers.get("Authorization") == "Basic dTpw")
            )
            value = fixture()[path]
            if path == "active":
                code = self.server.code
                if code == 201:
                    value = {"error": "malformed"}
                    code = 200
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())


class ReadOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        ca = trustme.CA()
        cls.ca = str(Path(cls.tmp.name) / "test.pem")
        ca.cert_pem.write_to_path(cls.ca)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ca.issue_cert("127.0.0.1").configure_cert(ctx)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.socket = ctx.wrap_socket(cls.server.socket, server_side=True)
        Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.server.requests = []
        self.server.code = 200
        self.rest = Rest(self.ca)
        self.rest.open("127.0.0.1", self.server.server_port, "u", "p")
        self.addCleanup(self.rest.close)

    def test_get_only(self):
        for _ in range(2):
            self.assertEqual(self.rest.snapshot(Event()).counts, (2, 1, 1, 1, 3))
        self.assertEqual(
            self.server.requests, [(k, [v], True) for k, v in FIELDS.items()] * 2
        )
        self.assertNotIn("password", str(self.server.requests))
        self.assertNotIn("otp-secret", str(self.server.requests))

    def test_desktop_https_and_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            w = Desktop(Store(Path(folder)))
            w.session = self.rest
            w.identity = "lab"
            w.set_state("connected")
            w.monitor.auto.setChecked(False)
            for code in (200, 403, 200):
                self.server.code = code
                loop = QEventLoop()
                w.monitor.refresh()
                w.monitor.task.finished.connect(loop.quit)
                QTimer.singleShot(4000, loop.quit)
                loop.exec()
                self.assertEqual(w.users.model.rowCount(), 2)
                self.assertEqual(w.sessions.model.rowCount(), 3)
                self.assertEqual(w.monitor.error, "permission" if code == 403 else None)
                self.assertEqual(w.users.model.item(0, 8).text(), "100 B")
            self.assertEqual(w.users.model.item(0, 19).text(), "0 B")
            self.assertEqual(
                w.store.db.execute("SELECT count(*) FROM observations").fetchone()[0], 4
            )
            self.assertFalse(w.monitor.account_error)
            w.disconnect_router()
            self.assertEqual(w.sessions.model.rowCount(), 0)
            w.close()

    def test_partial(self):
        for code, error in [
            (401, "auth"),
            (403, "permission"),
            (408, "timeout"),
            (400, "response"),
            (201, "response"),
        ]:
            self.server.code = code
            with self.assertRaisesRegex(ConnectionFailure, error):
                self.rest.snapshot(Event())
        self.assertEqual(len(self.server.requests), 10)

    def test_cancel(self):
        stop = Event()
        stop.set()
        with self.assertRaisesRegex(ConnectionFailure, "cancel"):
            self.rest.snapshot(stop)
        self.assertFalse(self.server.requests)


class Fake:
    def __init__(self, name):
        self.router = Router(name, 443, name)
        self.calls = 0
        self.release = Event()
        self.error = None

    def snapshot(self, stop):
        self.calls += 1
        self.release.wait(1)
        if self.error:
            raise ConnectionFailure(self.error)
        return parse(self.router, fixture())

    def close(self):
        pass


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Desktop(Store(Path(self.tmp.name)))
        self.w.session = self.s = Fake("a")
        self.w.identity = "a"
        self.w.set_state("connected")
        self.m = self.w.monitor
        self.w.navigate(1)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.tmp.cleanup()

    def spin(self, until):
        loop = QEventLoop()
        timer = QTimer()
        timer.timeout.connect(lambda: loop.quit() if until() else None)
        timer.start(10)
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
        timer.stop()
        self.assertTrue(until())

    def test_accounting_error_does_not_close_connection(self):
        from unittest.mock import patch

        self.s.release.set()
        with patch("accounting.ingest", side_effect=OSError("full")):
            self.m.refresh()
            self.spin(lambda: not self.m.task)
        self.assertIs(self.w.session, self.s)
        self.assertEqual(self.m.account_error, "storage")
        self.assertIn("ثبت نشد", self.w.users.summary.text())
        self.assertEqual(self.w.users.model.rowCount(), 2)

    def test_auto_and_backoff(self):
        self.m.refresh()
        self.m.refresh()
        QTimer.singleShot(60, self.s.release.set)
        self.spin(lambda: self.m.task is None)
        self.assertEqual(self.s.calls, 1)
        self.assertEqual(self.m.timer.interval(), 10000)
        self.assertIn("حساب", self.w.users.summary.text())
        old = self.m.last
        self.s.error = "timeout"
        self.m.timer.start(15)
        self.spin(lambda: self.m.error == "timeout")
        self.assertIs(self.m.last, old)
        self.assertIn("قدیمی", self.w.users.summary.text())
        self.assertEqual(self.m.timer.interval(), 20000)
        self.m.auto.setChecked(False)
        self.assertFalse(self.m.timer.isActive())
        self.w.lang.setCurrentIndex(1)
        self.assertIn("STALE", self.w.users.summary.text())
        self.assertEqual(self.w.sessions.model.rowCount(), 3)

    def test_switch(self):
        self.m.refresh()
        previous = self.m.task
        self.w.disconnect_router()
        self.assertTrue(previous.stop.is_set())
        self.assertIsNone(self.m.last)
        self.w.session = Fake("b")
        self.w.session.release.set()
        self.m.refresh()
        self.spin(lambda: self.m.last is not None)
        self.s.release.set()
        self.spin(lambda: not self.m.pending)
        self.assertEqual(self.m.last.router.host, "b")
        self.w.disconnect_router()
        self.assertEqual(self.w.users.model.rowCount(), 0)

    def test_details_and_scroll(self):
        v = self.w.users
        d = fixture()
        d["user"].extend({".id": f"*x{n}", "name": f"test{n}"} for n in range(60))
        snap = parse(router, d)
        v.render(snap)
        app.processEvents()
        bar = v.table.verticalScrollBar()
        bar.setValue(12)
        before = bar.value()
        v.render(snap)
        self.assertEqual(bar.value(), before)
        content = []

        def inspect():
            content.append(v.text.toPlainText())
            v.dialog.accept()

        QTimer.singleShot(10, inspect)
        v.details(v.proxy.mapFromSource(v.model.index(0, 0)))
        self.assertIn("*A", content[0])
        self.assertIn("*B", content[0])
        self.assertNotIn("external", content[0])

    def test_selection_filter(self):
        self.s.release.set()
        self.m.refresh()
        self.spin(lambda: not self.m.task)
        v = self.w.users
        v.table.sortByColumn(6, Qt.DescendingOrder)
        self.assertEqual(v.proxy.index(0, 0).data(), "alex")
        v.status.setCurrentIndex(1)
        v.search.setText("ale")
        from PySide6.QtCore import QItemSelectionModel

        v.table.selectionModel().select(
            v.proxy.index(0, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows
        )
        self.m.refresh()
        self.spin(lambda: not self.m.task)
        self.assertEqual(v.proxy.rowCount(), 1)
        self.assertEqual(v.table.selectionModel().selectedRows()[0].data(), "alex")
        self.assertFalse(any(a.isEnabled() for a in v.actions_list[:-1]))
