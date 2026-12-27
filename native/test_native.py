import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import socket
import unittest
from unittest.mock import patch, Mock
from threading import Event
from struct import pack
from PySide6.QtCore import QTimer, QEventLoop
from main import QApplication, Window
from discovery import discover, parse, PORT, QUdpSocket, QHostAddress, QNetworkDatagram

app = QApplication.instance() or QApplication([])


def field(n, b):
    return pack(">HH", n, len(b)) + b


sample = bytes(4) + field(1, bytes.fromhex("020304050607"))


class Tests(unittest.TestCase):
    def test_fields(self):
        p = sample + field(999, b"?") + field(5, b"test") + field(10, b"\x01\0\0\0")
        p += field(15, bytes(15) + b"\1") + field(17, bytes([10, 0, 0, 1]))
        r = parse(p, "0.0.0.0")
        self.assertEqual((r["ip"], r["uptime"], r["identity"]), ("::1, 10.0.0.1", "1", "test"))

    def test_invalid(self):
        for p in [sample[:n] for n in range(len(sample))] + [sample+b"x", sample+field(2,b"x")[:-1],
                sample+field(1, bytes(6)), bytes(8193)]:
            self.assertIsNone(parse(p, ""))

    def test_interfaces_duplicates(self):
        sock = Mock()
        stop = Event()
        packets = []
        for i, data in [(3, sample), (2, sample), (2, sample), (2, sample[:-1]+b"\x08")]:
            p = QNetworkDatagram(data, QHostAddress.LocalHost, PORT)
            p.setInterfaceIndex(i)
            packets.append(p)
        def receive():
            if len(packets) == 1:
                stop.set()
            return packets.pop(0)
        sock.receiveDatagram.side_effect = receive
        sock.writeDatagram.return_value = 4
        cb = Mock()
        discover((2,"","10.0.0.2","10.0.0.255"),stop,cb, factory=lambda:sock)
        rows, stats = cb.call_args.args
        self.assertEqual((len(rows), stats["other_interface"]), (2,1))
        self.assertEqual([x.args[0].destinationAddress().toString() for x in sock.writeDatagram.call_args_list],
                         ["10.0.0.255","255.255.255.255"])

    def test_error(self):
        sock = Mock()
        sock.bind.side_effect = OSError(13, "private")
        cb = Mock()
        discover((1,"","",""),Event(),cb,factory=lambda:sock)
        self.assertEqual(cb.call_args.args[1]["errors"],["os/13"])

    def test_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as busy:
            busy.bind(("",PORT))
            cb = Mock()
            stop = Event()
            stop.set()
            discover((1,"","",""),stop,cb)
            self.assertTrue(cb.call_args.args[1]["errors"][0].startswith("bind/"))

    @patch("main.adapters", return_value=[(1,"lo","127.0.0.1","127.255.255.255"), (2,"other","","")])
    def test_ui_cancel(self, _):
        w = Window()
        self.assertEqual(w.nic.count(),2)
        w.lang.setCurrentIndex(1)
        w.passive.setChecked(True)
        loop = QEventLoop()
        w.start()
        w.worker.finished.connect(loop.quit)
        QTimer.singleShot(230,w.cancel)
        QTimer.singleShot(2500,loop.quit)
        loop.exec()
        self.assertIsNone(w.worker)
        self.assertFalse(w.stats["errors"])
        self.assertGreaterEqual(w.stats["seconds"],.2)
        w.close()
