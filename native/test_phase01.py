import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import ssl
import sys
import tempfile
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

import trustme
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtGui import QStandardItem

from desktop import Desktop, QApplication, Store, Vault, font
from transport import ConnectionFailure, Rest, endpoint

app = QApplication.instance() or QApplication([])
font(app)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.calls.append(self.path)
        code = (
            self.server.code
            if self.headers.get("Authorization") == "Basic dTpw"
            else 401
        )
        self.send_response(code)
        self.send_header("Location", "/other")
        self.end_headers()
        self.wfile.write(b'[{"name":"lab"}]')


class TLS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ca = trustme.CA()
        cls.folder = tempfile.TemporaryDirectory()
        cls.path = str(Path(cls.folder.name) / "ca.pem")
        ca.cert_pem.write_to_path(cls.path)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ca.issue_cert("127.0.0.1").configure_cert(ctx)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        cls.server = server
        cls.port = server.server_port
        Thread(target=server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.folder.cleanup()

    def setUp(self):
        self.server.calls = []
        self.server.code = 200

    def test_https(self):
        r = Rest(self.path)
        self.assertEqual(r.open("127.0.0.1", self.port, "u", "p"), "lab")
        self.assertEqual(self.server.calls, ["/rest/system/identity"])
        r.close()
        self.assertIsNone(r._authorization)

    def test_reject_untrusted_and_wrong_name(self):
        for r, host in [(Rest(), "127.0.0.1"), (Rest(self.path), "localhost")]:
            with self.assertRaisesRegex(ConnectionFailure, "tls"):
                r.open(host, self.port, "u", "p")
        self.assertFalse(self.server.calls)

    def test_auth_and_redirect(self):
        r = Rest(self.path)
        with self.assertRaisesRegex(ConnectionFailure, "auth"):
            r.open("127.0.0.1", self.port, "u", "wrong")
        self.server.code = 302
        with self.assertRaisesRegex(ConnectionFailure, "response"):
            r.open("127.0.0.1", self.port, "u", "p")
        self.assertEqual(len(self.server.calls), 2)

    def test_validation(self):
        for host in ("http://test", "host/path", "user@host", "bad\nname", "host:443"):
            with self.assertRaises(ValueError):
                endpoint(host, 443, "u")


class Foundation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        self.w = Desktop(Store(self.path))

    def tearDown(self):
        self.w.close()
        self.tmp.cleanup()

    def test_ui(self):
        w = self.w
        w.show()
        app.processEvents()
        self.assertEqual(w.layoutDirection(), Qt.RightToLeft)
        self.assertEqual(w.host.layoutDirection(), Qt.LeftToRight)
        self.assertIn("Vazirmatn", app.font().family())
        self.assertEqual(len(w.actions_nav), 7)
        w.lang.setCurrentIndex(1)
        self.assertEqual(w.layoutDirection(), Qt.LeftToRight)
        self.assertEqual(w.discovery.buttons[0].text(), "Start")
        w.discovery.render({"x": {"ip": "192.0.2.1"}}, {})
        w.discovery.table.cellDoubleClicked.emit(0, 0)
        self.assertEqual(w.host.text(), "192.0.2.1")
        self.assertEqual(w.store.language(), 1)

    def test_table(self):
        u = self.w.users
        self.assertEqual((u.model.columnCount(), u.model.rowCount()), (15, 0))
        self.assertFalse(any(a.isEnabled() for a in u.actions_list))
        for name, online in [("b", True), ("a", False)]:
            row = [QStandardItem(name), QStandardItem(), QStandardItem()]
            row[0].setData(name, Qt.UserRole)
            row[2].setData(online, Qt.UserRole)
            u.model.appendRow(row)
        u.table.sortByColumn(0, Qt.AscendingOrder)
        self.assertEqual(u.proxy.index(0, 0).data(), "a")
        u.search.setText("B")
        self.assertEqual(u.proxy.rowCount(), 1)
        u.status.setCurrentIndex(2)
        self.assertEqual(u.proxy.rowCount(), 0)

    def test_store(self):
        s = self.w.store
        a = s.save("one", 443, "u")
        b = s.save("two", 443, "u")
        self.assertNotEqual(a, b)
        with s.db:
            for key in (a, b):
                s.db.execute(
                    "INSERT INTO user_metadata VALUES (?,?,?)", (key, "user", key)
                )
        other = Store(self.path)
        self.assertEqual(other.profiles(), s.profiles())
        other.db.execute("PRAGMA user_version=999")
        other.db.close()
        with self.assertRaises(ValueError):
            Store(self.path)

    def wait(self):
        loop = QEventLoop()
        self.w.job.finished.connect(loop.quit)
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
        self.assertIsNone(self.w.job)

    @patch("desktop.Rest")
    @patch("desktop.Vault")
    def test_states(self, vault, rest):
        w = self.w
        w.fill("host", 443, "user")
        w.password.setText("private-test-value")
        w.remember.setChecked(True)
        rest.return_value.open.return_value = "test"
        w.connect_router()
        self.assertFalse(w.buttons[0].isEnabled())
        self.wait()
        self.assertEqual(w.state, "connected")
        self.assertFalse(w.password.text())
        vault.return_value.access.assert_called_once()
        self.assertNotIn(
            b"private-test-value", (self.path / "hotspot.sqlite3").read_bytes()
        )
        w.disconnect_router()
        rest.return_value.close.assert_called_once()
        rest.return_value.open.side_effect = ConnectionFailure("auth")
        w.connect_router()
        self.wait()
        self.assertEqual(w.state, "auth")
        self.assertIsNone(w.session)

    def test_keys(self):
        backend = Mock()
        v = Vault(backend)
        for host in ("a", "b"):
            v.access(("id", host, 443, "u"), "read")
        a, b = backend.get_password.call_args_list
        self.assertNotEqual(a, b)

    @unittest.skipUnless(sys.platform == "win32", "Windows Credential Manager")
    def test_windows_vault(self):
        v = Vault()
        key = (uuid.uuid4().hex, "localhost", 443, "test")
        try:
            v.access(key, "save", "test-only")
            self.assertEqual(v.access(key, "read"), "test-only")
        finally:
            v.access(key, "forget")
        self.assertIsNone(v.access(key, "read"))
