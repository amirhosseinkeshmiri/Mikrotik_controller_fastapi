import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import socket, ssl, tempfile, time, unittest, trustme
from pathlib import Path
from unittest.mock import patch
from threading import Thread, Event
from struct import pack
from dataclasses import replace
from desktop import Desktop, Store, QApplication, QMessageBox
from native_api import Api, Failure, encode, length, probe
from hotspot import Router, parse
from discovery import parse as mndp
from test_phase02 import fixture
import archive, accounting

app = QApplication.instance() or QApplication([])


class Demo(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.db.close)

    def test_lengths(self):
        for n, b in (
            (127, "7f"),
            (128, "8080"),
            (16384, "c04000"),
            (2097152, "e0200000"),
        ):
            self.assertEqual(length(n).hex(), b)
        self.assertEqual(encode(["/login", "=name=u"]), b"\x06/login\x07=name=u\0")
        with self.assertRaises(Failure):
            length(9000000)

    def server(self, secure=False, fail=False):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(4)
        port = listener.getsockname()[1]
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ca = trustme.CA()
        ca.cert_pem.write_to_path(self.root / "ca.pem")
        ca.issue_cert("127.0.0.1").configure_cert(ctx)
        self.calls = []
        configured = fixture()

        def run():
            try:
                with listener:
                    raw, _ = listener.accept()
                    with (
                        raw,
                        ctx.wrap_socket(raw, server_side=True)
                        if secure
                        else raw as conn,
                    ):
                        conn.settimeout(4)
                        with conn.makefile("rb") as f:
                            while True:
                                words = []
                                while True:
                                    b = f.read(1)
                                    if not b:
                                        return
                                    n = b[0]
                                    if not n:
                                        break
                                    if n >= 128:
                                        n = ((n & 63) << 8) + f.read(1)[0]
                                    words.append(f.read(n).decode())
                                cmd = words[0]
                                self.calls.append(cmd)
                                if cmd == "/login" and (
                                    fail or words[1:] != ["=name=u", "=password=p"]
                                ):
                                    conn.sendall(
                                        encode(["!trap", "=message=incorrect password"])
                                        + encode(["!done"])
                                    )
                                    return
                                rows = {
                                    "/system/identity/print": [{"name": "lab"}],
                                    "/system/resource/print": [{"version": "7.23.8"}],
                                }
                                if (
                                    cmd == "/ip/hotspot/user/set"
                                    and "=disabled=false" in words
                                ):
                                    configured["user"][0]["disabled"] = "false"
                                for key, vals in configured.items():
                                    rows[
                                        "/ip/hotspot"
                                        + ("/" + key if key else "")
                                        + "/print"
                                    ] = vals
                                out = b"".join(
                                    encode(
                                        [
                                            "!re",
                                            *[
                                                "=" + k + "=" + str(v)
                                                for k, v in row.items()
                                            ],
                                        ]
                                    )
                                    for row in rows.get(cmd, [])
                                )
                                conn.sendall(out + encode(["!done"]))
            except OSError:
                pass

        t = Thread(target=run, daemon=True)
        t.start()
        self.addCleanup(t.join, 1)
        return port

    def test_native(self):
        for secure in (True, False):
            port = self.server(secure)
            a = Api(secure, ca=str(self.root / "ca.pem"), ack=not secure)
            try:
                self.assertEqual(a.open("127.0.0.1", port, "u", "p"), "lab")
                self.assertEqual(a.version, "7.23.8")
                self.assertEqual(len(a.snapshot(Event()).users), 2)
                for action, uid, props, cmd in (
                    (
                        "edit",
                        "*1",
                        {"limit-uptime": "30s", "limit-bytes-in": "30"},
                        "user/set",
                    ),
                    ("disable", "*1", {"disabled": "true"}, "user/set"),
                    ("enable", "*1", {"disabled": "false"}, "user/set"),
                    ("disconnect", "*2", {}, "active/remove"),
                    ("delete", "*1", {}, "user/remove"),
                    (
                        "add",
                        "",
                        dict(
                            name="temporary",
                            password="test",
                            server="all",
                            profile="default",
                        ),
                        "user/add",
                    ),
                ):
                    a.mutate(a.token, action, uid, props)
                    self.assertEqual(self.calls[-1], "/ip/hotspot/" + cmd)
                with self.assertRaisesRegex(Failure, "unsupported"):
                    a.mutate(a.token, "reset", "*1", {})
                self.assertFalse(any("reset" in x for x in self.calls))
            finally:
                a.close()

    def test_bad_password(self):
        with self.assertRaisesRegex(Failure, "auth"):
            Api(False, ack=True).open("127.0.0.1", self.server(fail=True), "u", "wrong")

    def test_trust(self):
        with self.assertRaisesRegex(Failure, "trust"):
            Api().open("127.0.0.1", self.server(True), "u", "p")
        self.assertFalse(self.calls)

    def test_permission_and_protocol(self):
        for packet, code in [
            (
                encode(["!trap", "=message=not enough permissions"])
                + encode(["!done"]),
                "permission",
            ),
            (b"\xff", "protocol"),
            (b"\0", "protocol"),
        ]:
            a = Api()
            a.sock, peer = socket.socketpair()
            with peer:
                peer.sendall(packet)
                with self.assertRaisesRegex(Failure, code):
                    a.call("/test")
            a.close()

    def test_cancel(self):
        a = Api()
        a.sock, peer = socket.socketpair()
        with peer:
            stop = Event()
            stop.set()
            with self.assertRaisesRegex(Failure, "cancel"):
                a.call("/test", stop=stop)
            a.close()

    def test_probe(self):
        for ex, code in (
            (ConnectionRefusedError(), "refused"),
            (TimeoutError(), "timeout"),
        ):
            with patch("native_api.socket.create_connection", side_effect=ex):
                self.assertEqual(probe("localhost", 443, True, 1, "", Event()), code)

    def test_no_downgrade(self):
        with patch("native_api.socket.create_connection") as connect:
            with self.assertRaisesRegex(Failure, "consent"):
                Api(False).open("localhost", 8728, "u", "p")
            connect.assert_not_called()

    def test_profiles(self):
        ids = [
            self.store.save("example.invalid", 443, "u", k)
            for k in ("https", "api", "api-ssl")
        ]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(len(self.store.profiles()), 1)
        self.assertEqual(len(self.store.entries()), 3)
        archive.backup(self.store.path, self.root / "portable.hsm")

    def test_continuity(self):
        r = Router("host", 443, "hAP", "cert")
        api = replace(r, port=8729)
        self.assertEqual(accounting.identity(r), accounting.identity(api))
        reconciled = replace(api, fingerprint="", ledger=accounting.identity(r))
        a = parse(r, fixture())
        accounting.ingest(self.store.path, a)
        from datetime import timedelta

        accounting.ingest(
            self.store.path,
            replace(a, router=reconciled, observed=a.observed + timedelta(seconds=5)),
        )
        self.assertEqual(
            self.store.db.execute("SELECT COUNT(*) FROM devices").fetchone()[0], 1
        )
        self.assertEqual(
            self.store.db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 2
        )

    def test_hap(self):
        def f(i, b):
            return pack(">HH", i, len(b)) + b

        data = (
            bytes(4)
            + f(1, bytes.fromhex("020304050607"))
            + f(5, b"hAP")
            + f(7, b"7.23.8")
            + f(12, b"RBD52G-5HacD2HnD")
            + f(15, bytes(15) + b"\1")
        )
        row = mndp(data, "192.168.88.1")
        w = Desktop(self.store)
        w.discovery.table.setColumnWidth(0, 200)
        w.discovery.render({"x": row}, {})
        w.neighbor(0, 0)
        self.assertEqual(w.host.text(), "192.168.88.1")
        self.assertEqual(w.discovery.table.item(0, 8).text(), "::1")
        self.assertEqual(w.discovery.table.columnWidth(0), 200)
        w.method.setCurrentIndex(1)
        self.assertEqual(w.port.value(), 8729)
        w.method.setCurrentIndex(2)
        w.user.setText("u")
        w.password.setText("never-show")
        with patch("desktop.QMessageBox.warning", return_value=QMessageBox.Cancel):
            w.connect_router()
        self.assertIsNone(w.job)
        w.close()

    def test_error(self):
        w = Desktop(self.store)
        w.fill("localhost", 443, "u")
        w.password.setText("not-in-report")
        with patch(
            "transport.VerifiedConnection.connect", side_effect=ConnectionRefusedError
        ):
            w.connect_router()
            deadline = time.monotonic() + 3
            while w.job and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
        w.monitor.report()
        self.assertEqual(w.state, "refused")
        w.lang.setCurrentIndex(1)
        self.assertIn("refused", w.outcome.text())
        self.assertNotIn("not-in-report", w.details.toPlainText())
        w.close()

    def test_native_journal_and_blocked_reset(self):
        from changes import execute, Request

        a = Api(False, ack=True)
        a.open("127.0.0.1", self.server(), "u", "p")
        try:
            a.router = replace(a.router, ledger="fixture")
            user = a.snapshot(Event()).users[0]
            result = execute(
                self.store.path,
                a,
                a.token,
                a.router,
                Request("enable", user),
                lambda *_: True,
            )
            self.assertEqual(result.outcome, "successful")
            self.assertEqual(
                self.store.db.execute("SELECT outcome FROM operations").fetchall(),
                [("successful",)],
            )
            n = len(self.calls)
            result = execute(
                self.store.path,
                a,
                a.token,
                a.router,
                Request("reset", user),
                lambda *_: True,
            )
            self.assertEqual(result.error, "unsupported")
            self.assertEqual(len(self.calls), n)
        finally:
            a.close()

    def test_diagnostics_thread(self):
        w = Desktop(self.store)
        w.fill("example.invalid", 9137, "u")
        w.password.setText("not-in-diagnostics")
        with patch("desktop.probe", return_value="tcp") as probe_call:
            w.diagnostics()
            self.assertTrue(w.job)
            deadline = time.monotonic() + 3
            while w.job and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.002)
            self.assertEqual(
                [x.args[1] for x in probe_call.call_args_list],
                [443, 8728, 8729, 8291, 9137],
            )
            self.assertTrue(
                all(x.args[0] == "example.invalid" for x in probe_call.call_args_list)
            )
            self.assertNotIn("not-in-diagnostics", w.details.toPlainText())
        w.close()
