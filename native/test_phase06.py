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
