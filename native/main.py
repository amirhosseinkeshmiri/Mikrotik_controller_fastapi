import json
import sys
from threading import Event

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
    QHBoxLayout, QMainWindow, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget)
from discovery import adapters, discover


class Scan(QThread):
    result = Signal(object, object)

    def run(self):
        discover(self.nic, self.stop, self.result.emit, self.active)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.stats = {}
        self.worker = None
        panel = QWidget()
        self.setCentralWidget(panel)
        layout = QVBoxLayout(panel)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.nic = QComboBox()
        self.passive = QCheckBox()
        self.lang = QComboBox()
        self.lang.addItems(["فارسی", "English"])
        bar.addWidget(self.nic, 1)
        self.buttons = []
        for action in (self.start, self.cancel, self.refresh, self.export):
            b = QPushButton()
            b.clicked.connect(action)
            bar.addWidget(b)
            self.buttons.append(b)
        bar.addWidget(self.passive)
        bar.addWidget(self.lang)
        self.table = QTableWidget(0, 8)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setDefaultSectionSize(24)
        layout.addWidget(self.table)
        self.resize(1100, 440)
        self.lang.currentIndexChanged.connect(self.translate)
        self.refresh()
        self.translate()

    def translate(self):
        self.en = bool(self.lang.currentIndex())
        self.setLayoutDirection(Qt.LeftToRight if self.en else Qt.RightToLeft)
        self.setWindowTitle("Router Discovery · V2" if self.en else "کشف روتر · نسخهٔ ۲")
        labels = ["Start", "Stop", "Refresh", "Export diagnostics", "Passive only"] if self.en else [
            "شروع", "توقف", "بازخوانی", "ذخیرهٔ گزارش", "فقط شنود"]
        for button, label in zip(self.buttons + [self.passive], labels):
            button.setText(label)
        self.table.setHorizontalHeaderLabels(("MAC Address|IP Address|Identity|RouterOS Version|Board|Platform|Uptime (s)|Last Seen (UTC)"
            if self.en else "نشانی مک|نشانی IP|نام روتر|نسخهٔ RouterOS|برد|پلتفرم|کارکرد (ثانیه)|آخرین مشاهده (UTC)").split("|"))
        self.status()

    def refresh(self):
        old = self.nic.currentData()
        self.nic.clear()
        for item in adapters():
            self.nic.addItem(f"{item[1]} · {item[2]}", item)
            if item == old:
                self.nic.setCurrentIndex(self.nic.count() - 1)
        self.busy(False)

    def busy(self, running):
        self.buttons[0].setEnabled(bool(self.nic.count()) and not running)
        self.buttons[1].setEnabled(running)
        for w in (self.nic, self.passive, self.buttons[2]):
            w.setEnabled(not running)
        if hasattr(self, "en"):
            self.status()

    def start(self):
        self.table.setRowCount(0)
        self.stats = {}
        self.worker = Scan(self)
        self.worker.nic = self.nic.currentData()
        self.worker.active = not self.passive.isChecked()
        self.worker.stop = Event()
        self.worker.result.connect(self.render)
        self.worker.finished.connect(self.done)
        self.busy(True)
        self.worker.start()

    def done(self):
        self.worker.deleteLater()
        self.worker = None
        self.busy(False)

    def cancel(self):
        if self.worker:
            self.worker.stop.set()

    def closeEvent(self, event):
        self.cancel()
        if self.worker and not self.worker.wait(1500):
            event.ignore()

    def render(self, rows, stats):
        self.stats = stats
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows.values()):
            for j, key in enumerate(("mac", "ip", "identity", "version", "board", "platform", "uptime", "seen")):
                value = row.get(key, "")
                cell = self.table.item(i, j)
                if not cell or cell.text() != value:
                    item = QTableWidgetItem(value)
                    if j in (0,1,3,6,7):
                        item.setData(Qt.TextAlignmentRole, Qt.AlignLeft | Qt.AlignVCenter | Qt.AlignAbsolute)
                    self.table.setItem(i, j, item)
        self.table.resizeColumnsToContents()
        self.status()

    def status(self):
        state = 2 if self.worker else int(bool(self.nic.count()))
        title = (["No adapter", "Idle", "Listening"] if self.en else
                 ["کارت شبکه یافت نشد", "آماده", "در حال شنود"])[state]
        unit = "routers" if self.en else "روتر"
        self.statusBar().showMessage(f"{title} · {self.table.rowCount()} {unit} · UDP {self.stats.get('received', 0)} · "
                                     + " ".join(self.stats.get("errors", [])))
        self.buttons[3].setEnabled(bool(self.stats))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, self.buttons[3].text(), "diagnostics.json", "JSON (*.json)")
        if path:
            try:
                with open(path, "w", encoding="utf8") as file:
                    json.dump(dict(self.stats, routers=self.table.rowCount()), file, indent=2)
            except OSError:
                QMessageBox.warning(self, "JSON", "Write failed" if self.en else "ذخیره نشد")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Window()
    if "--smoke" in sys.argv:
        sys.exit(int(not getattr(sys, "frozen", False) or window.table.columnCount() != 8))
    window.show()
    sys.exit(app.exec())
