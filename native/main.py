import json
import sys
from threading import Event

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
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
        self.table = QTableWidget(0, 9)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setDefaultSectionSize(24)
        layout.addWidget(self.table)
        self.nic.currentIndexChanged.connect(self.invalidate)
        for i, width in enumerate((158, 122, 110, 125, 155, 100, 105, 182, 155)):
            self.table.setColumnWidth(i, width)
        self.resize(1100, 440)
        self.lang.currentIndexChanged.connect(self.translate)
        self.refresh()
        self.translate()

    def translate(self):
        self.en = bool(self.lang.currentIndex())
        self.setLayoutDirection(Qt.LeftToRight if self.en else Qt.RightToLeft)
        self.setWindowTitle("Router Discovery · V2" if self.en else "کشف روتر · نسخهٔ ۲")
        labels = (
            ["Start", "Stop", "Refresh", "Export diagnostics", "Passive only"]
            if self.en
            else ["شروع", "توقف", "بازخوانی", "ذخیرهٔ گزارش", "فقط شنود"]
        )
        for button, label in zip(self.buttons + [self.passive], labels):
            button.setText(label)
        self.table.setHorizontalHeaderLabels(
            (
                "MAC Address|IPv4|Identity|RouterOS Version|Board|Platform|Uptime|Last Seen (UTC)|IPv6"
                if self.en
                else "نشانی مک|IPv4|نام روتر|نسخهٔ RouterOS|برد|پلتفرم|کارکرد|آخرین مشاهده (UTC)|IPv6"
            ).split("|")
        )
        self.status()

    def invalidate(self):
        self.stats = {}
        self.table.setRowCount(0)
        if hasattr(self, "en"):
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
        if self.worker or not self.nic.currentData():
            return
        if self.nic.currentData() not in adapters():
            self.refresh()
            self.statusBar().showMessage(
                "Adapter changed. Select again."
                if self.en
                else "کارت تغییر کرد. دوباره انتخاب کنید."
            )
            return
        self.invalidate()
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
            row = row.copy()
            addresses = [x.strip() for x in row.get("ip", "").split(",") if x.strip()]
            row["ip"] = ", ".join(a for a in addresses if ":" not in a)
            row["v6"] = ", ".join(a for a in addresses if ":" in a)
            if row.get("uptime", "").isdigit():
                from datetime import timedelta

                row["uptime"] = (
                    str(timedelta(seconds=int(row["uptime"])))
                    .replace(" days, ", "d ")
                    .replace(" day, ", "d ")
                )
            for j, key in enumerate(
                (
                    "mac",
                    "ip",
                    "identity",
                    "version",
                    "board",
                    "platform",
                    "uptime",
                    "seen",
                    "v6",
                )
            ):
                value = row.get(key, "")
                cell = self.table.item(i, j)
                if not cell or cell.text() != value:
                    item = QTableWidgetItem(value)
                    item.setToolTip(value)
                    if j in (0, 1, 3, 6, 7, 8):
                        item.setData(
                            Qt.TextAlignmentRole,
                            Qt.AlignLeft | Qt.AlignVCenter | Qt.AlignAbsolute,
                        )
                    self.table.setItem(i, j, item)

        self.status()

    def status(self):
        state = 2 if self.worker else int(bool(self.nic.count()))
        title = (
            ["No adapter", "Idle", "Listening"]
            if self.en
            else ["کارت شبکه یافت نشد", "آماده", "در حال شنود"]
        )[state]
        unit = "routers" if self.en else "روتر"
        self.statusBar().showMessage(
            f"{title} · {self.table.rowCount()} {unit} · UDP {self.stats.get('received', 0)} · "
            + " ".join(self.stats.get("errors", []))
        )
        hint = ""
        if any(e.startswith("bind/") for e in self.stats.get("errors", [])):
            hint = (
                "Close other UDP 5678 listeners and retry."
                if self.en
                else "برنامهٔ دیگر روی UDP 5678 را ببندید و دوباره امتحان کنید."
            )
        elif self.stats.get("unscoped"):
            hint = (
                "Missing interface index. Refresh adapters."
                if self.en
                else "شناسهٔ کارت دریافت نشد. کارت‌ها را بازخوانی کنید."
            )
        elif not self.table.rowCount() and self.stats.get("seconds", 0) >= 10:
            hint = (
                "Check LAN adapter and MNDP permissions."
                if self.en
                else "کارت شبکهٔ محلی و مجوز MNDP را بررسی کنید."
            )
        if hint:
            self.statusBar().showMessage(
                self.statusBar().currentMessage() + " · " + hint
            )
        self.buttons[3].setEnabled(bool(self.stats))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, self.buttons[3].text(), "diagnostics.json", "JSON (*.json)"
        )
        if path:
            try:
                from pathlib import Path

                if (
                    Path(path).suffix.lower() != ".json"
                    or Path(path).name.lower() == "schedule.json"
                ):
                    raise OSError
                with open(path, "x", encoding="utf8") as file:
                    json.dump(
                        dict(self.stats, routers=self.table.rowCount()), file, indent=2
                    )
            except OSError:
                QMessageBox.warning(
                    self,
                    "JSON",
                    "Choose a new JSON filename"
                    if self.en
                    else "نام تازه با پسوند JSON انتخاب کنید",
                )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Window()
    if "--smoke" in sys.argv:
        sys.exit(
            int(not getattr(sys, "frozen", False) or window.table.columnCount() != 9)
        )
    window.show()
    sys.exit(app.exec())
