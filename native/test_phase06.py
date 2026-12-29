import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch, Mock
from threading import Event
from desktop import Desktop, Store, QApplication
from main import Window
from transport import Rest, ConnectionFailure
from helptext import GUIDE, VERSION
from discovery import discover

app = QApplication.instance() or QApplication([])


class Candidate(unittest.TestCase):
    def test_adapter_invalidation(self):
        with patch(
            "main.adapters", return_value=[(1, "a", "a", "b"), (2, "b", "b", "c")]
        ):
            w = Window()
            w.render({"a": {"ip": "192.0.2.1"}}, {"unscoped": 1})
            self.assertIn("کارت", w.statusBar().currentMessage())
            w.nic.setCurrentIndex(1)
            self.assertFalse(w.table.rowCount())
            self.assertFalse(w.stats)
            with patch("main.adapters", return_value=[]):
                w.start()
            self.assertIsNone(w.worker)
            w.close()

    def test_export_protects_files(self):
        with tempfile.TemporaryDirectory() as d, patch("main.QMessageBox.warning"):
            w = Window()
            for name in ("hotspot.sqlite3", "schedule.json", "old.json"):
                f = Path(d) / name
                f.write_bytes(b"preserve")
                with patch(
                    "main.QFileDialog.getSaveFileName", return_value=(str(f), "")
                ):
                    w.export()
                self.assertEqual(f.read_bytes(), b"preserve")
            w.close()

    def test_passive_bind(self):
        sock = Mock()
        sock.bind.return_value = False
        sock.error.return_value.name = "busy"
        cb = Mock()
        discover((1, "a", "", ""), Event(), cb, False, lambda: sock)
        sock.writeDatagram.assert_not_called()
        sock.close.assert_called_once()
        w = Window()
        w.render(*cb.call_args.args)
        self.assertIn("5678", w.statusBar().currentMessage())
        w.close()

    def test_identity_size(self):
        r = Rest()
        client = Mock()
        client.getresponse.return_value.status = 200
        client.getresponse.return_value.read.return_value = (
            b'{"name":"lab"}' + b" " * 65537
        )
        with self.assertRaisesRegex(ConnectionFailure, "response"):
            r._verify_identity(client, "token", {})

    def test_layout(self):
        with tempfile.TemporaryDirectory() as d:
            w = Desktop(Store(Path(d)))
            t = w.users.table
            self.assertEqual(sum(not t.isColumnHidden(i) for i in range(23)), 8)
            t.setColumnHidden(21, False)
            t.setColumnWidth(0, 185)
            w.lang.setCurrentIndex(1)
            self.assertEqual(t.columnWidth(0), 185)
            self.assertFalse(t.isColumnHidden(21))
            self.assertIn(VERSION, w.windowTitle())
            for guide in GUIDE:
                for s in ("5678", "www-ssl", "rest-api", "XLSX"):
                    self.assertIn(s, guide)
            w.close()

    def test_hostname_expiry_permission_reconnect(self):
        from datetime import datetime, timedelta, timezone
        from test_phase01 import Handler, ThreadingHTTPServer, Thread, ssl, trustme

        with tempfile.TemporaryDirectory() as d:
            ca = trustme.CA()
            p = Path(d) / "ca.pem"
            ca.cert_pem.write_to_path(p)
            for expired in [False, True]:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                now = datetime.now(timezone.utc)
                ca.issue_cert(
                    "localhost",
                    not_before=now - timedelta(days=5),
                    not_after=now + timedelta(days=-1 if expired else 2),
                ).configure_cert(context)
                with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
                    server.socket = context.wrap_socket(server.socket, server_side=True)
                    server.calls = []
                    Thread(target=server.serve_forever, daemon=True).start()
                    r = Rest(str(p))
                    try:
                        for status in [200, 403, 200]:
                            server.code = status
                            if expired or status == 403:
                                with self.assertRaisesRegex(
                                    ConnectionFailure,
                                    "tls" if expired else "permission",
                                ):
                                    r.open("localhost", server.server_port, "u", "p")
                            else:
                                self.assertEqual(
                                    r.open("localhost", server.server_port, "u", "p"),
                                    "lab",
                                )
                            r.close()
                        self.assertEqual(len(server.calls), 0 if expired else 3)
                    finally:
                        r.close()
                        server.shutdown()

    def test_connect_timeout(self):
        with patch("transport.VerifiedConnection.connect", side_effect=TimeoutError):
            with self.assertRaisesRegex(ConnectionFailure, "timeout"):
                Rest().open("localhost", 443, "u", "p")

    def test_interrupted_process(self):
        import subprocess, sys
        import archive

        with tempfile.TemporaryDirectory() as d:
            s = Store(Path(d))
            f = Path(d) / "old.hsm"
            archive.backup(s.path, f)
            s.save("example.invalid", 443, "preserve")
            s.db.close()
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    """import archive,os,sys
from pathlib import Path
p,f=map(Path,sys.argv[1:])
archive.restore(p,f,"",archive.inspect(f))
os._exit(37)""",
                    str(s.path),
                    str(f),
                ],
                timeout=30,
            )
            self.assertEqual(result.returncode, 37)
            archive.recover(s.path)
            s = Store(Path(d))
            try:
                self.assertEqual(s.profiles()[0][-1], "preserve")
            finally:
                s.db.close()

    def test_settings_and_ingest_share_write_gate(self):
        from concurrent.futures import ThreadPoolExecutor
        import accounting
        from test_phase02 import fixture, parse, Router

        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            store = Store(base)
            ready = Event()

            def setting():
                other = Store(base)
                try:
                    ready.set()
                    start.wait(2)
                    other.set_language(True)
                finally:
                    other.db.close()

            start = Event()
            with ThreadPoolExecutor(2) as pool:
                change = pool.submit(setting)
                self.assertTrue(ready.wait(5))
                snap = parse(Router("192.0.2.1", 443, "lab", "test"), fixture())
                with accounting.WRITE_GATE:
                    start.set()
                    ingest = pool.submit(accounting.ingest, store.path, snap)
                    from concurrent.futures import wait

                    self.assertFalse(wait([change, ingest], timeout=0.15).done)
                    self.assertFalse(ingest.done())
                change.result(timeout=5)
                ingest.result(timeout=5)
            self.assertTrue(store.language())
            store.db.close()
