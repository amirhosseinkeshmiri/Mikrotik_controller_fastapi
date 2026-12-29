from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PySide6.QtCore import (
    QAbstractListModel,
    QAbstractTableModel,
    QModelIndex,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Slot,
)
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import archive as ar
import reports as rp
from display import size
from storage import Store


class Worker(QThread):
    ok = False
    result = None

    def run(self):
        try:
            self.result = self.work()
            self.ok = True
        except Exception:
            pass
        finally:
            self.work = None


class Page(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.path = w.store.path
        self.layout_box = QVBoxLayout(self)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.PlainText)

    def t(self, fa, en):
        return en if self.w.en else fa

    def line(self, *items):
        row = QHBoxLayout()
        for item in items:
            row.addWidget(item)
        self.layout_box.addLayout(row)

    def button(self, fn):
        b = QPushButton()
        b.clicked.connect(lambda: fn())
        return b

    def ask(self, msg):
        return (
            QMessageBox.question(
                self,
                "HotSpot",
                msg,
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        )

    def fail(self):
        self.note.setText(
            self.t(
                "عملیات ناموفق بود. ورودی، رمز، سلامت فایل، فضای آزاد و قفل پایگاه را بررسی کنید.",
                "Failed. Check input, password, file integrity, free space and database locks.",
            )
        )

    def start(self, work, done=None, exclusive=False):
        if self.w.worker:
            return
        job = Worker(self)
        job.work = work
        self.done = done
        self.exclusive = exclusive
        self.w.worker = job
        self.note.setText(self.t("در حال پردازش…", "Working…"))
        self.w.reports.setEnabled(False)
        self.w.backups.setEnabled(False)
        job.finished.connect(self.completed)
        job.start()

    @Slot()
    def completed(self):
        job = self.w.worker
        self.w.worker = None
        self.w.reports.setEnabled(True)
        self.w.backups.setEnabled(True)
        self.note.setText(self.t("انجام شد", "Done"))
        callback, self.done = self.done, None
        try:
            if self.exclusive:
                self.reopen(job.ok)
            if not job.ok:
                self.fail()
            elif callback:
                callback(job.result)
        except Exception:
            self.fail()
        finally:
            job.deleteLater()
            if self.w.reports.pending_refresh and not self.w.worker:
                self.w.reports.pending_refresh = False
                QTimer.singleShot(0, self.w.reports.committed)


def options(combo, names):
    i = combo.currentIndex()
    combo.blockSignals(True)
    combo.clear()
    combo.addItems(names.split("|"))
    combo.setCurrentIndex(max(i, 0))
    combo.blockSignals(False)


class Model(QAbstractTableModel):
    keys = "router user account down up total overlap quality last".split()

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.rows = []
        self.order = (0, Qt.AscendingOrder)

    def rowCount(self, parent=QModelIndex()):
        return len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.keys)

    def headerData(self, i, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.page.t(
                "روتر|کاربر|شناسه|دانلود|آپلود|جمع|نامنتسب|پوشش|آخرین مشاهدهٔ محلی",
                "Router|User|ID|Download|Upload|Total|Excluded|Coverage|Last local observation",
            ).split("|")[i]

    def data(self, index, role):
        if role == Qt.ToolTipRole and index.isValid():
            value = getattr(self.rows[index.row()], self.keys[index.column()])
            return str(value) if value is not None else "—"
        if role != Qt.DisplayRole or not index.isValid():
            return
        r = self.rows[index.row()]
        k = self.keys[index.column()]
        v = getattr(r, k)
        if k in ("down", "up", "total", "overlap"):
            return size(v)
        if k == "last":
            if not v:
                return "—"
            dt = datetime.fromisoformat(v).astimezone(ZoneInfo(r.zone))
            return rp.label(dt.date(), r.calendar == "Jalali") + dt.strftime(
                " %H:%M:%S"
            )
        if k == "user" and r.closed:
            return v + self.page.t(" (بسته)", " (closed)")
        if k == "quality":
            return self.page.t(
                {"partial": "ناقص", "exact": "دقیق", "uncertain": "نامطمئن"}[v], v
            )
        return str(v) if v is not None else "—"

    def sort(self, i, order):
        self.order = i, order
        self.beginResetModel()
        self.rows.sort(
            key=lambda r: (getattr(r, self.keys[i]) is None, getattr(r, self.keys[i])),
            reverse=order == Qt.DescendingOrder,
        )
        self.endResetModel()


class AccountList(QAbstractListModel):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.items = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 1 + len(self.items)

    def data(self, index, role):
        if not index.isValid():
            return
        if index.row() == 0:
            if role == Qt.DisplayRole:
                return self.page.t("همه کاربران", "All users")
            return
        _, uid, name, closed = self.items[index.row() - 1]
        if role == Qt.UserRole:
            return uid
        if role == Qt.DisplayRole:
            return f"{name} #{uid}" + (
                self.page.t(" (بسته)", " (closed)") if closed else ""
            )


class Reports(Page):
    def __init__(self, w):
        super().__init__(w)
        self.router, self.user, self.mode, self.cal = [QComboBox() for _ in range(4)]
        self.names = AccountList(self)
        self.user.setModel(self.names)
        self.user.setMinimumContentsLength(18)
        self.user.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.first, self.last, self.search = [QLineEdit() for _ in range(3)]
        self.run_button = self.button(self.run)
        self.save_button = self.button(self.export)
        self.line(self.router, self.user, self.search, self.save_button)
        self.line(self.mode, self.cal, self.first, self.last, self.run_button)
        self.summary = QLabel()
        self.chart = QProgressBar()
        self.chart.setStyleSheet(
            "QProgressBar{background:#e8bc78;text-align:center} QProgressBar::chunk{background:#67bbce}"
        )
        self.line(self.summary, self.chart)
        self.table = QTableView()
        self.model = Model(self)
        self.table.setModel(self.model)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnWidth(8, 210)
        for column in (3, 4, 5, 6):
            self.table.setColumnWidth(column, 112)
        self.layout_box.addWidget(self.table)
        self.line(self.note)
        self.accounts = []
        self.rows = []
        self.zone = "UTC"
        self.pending_refresh = False
        self.cal.setCurrentIndex(-1)
        self.cal.currentIndexChanged.connect(self.today)
        self.router.currentIndexChanged.connect(self.users)
        self.user.currentIndexChanged.connect(self.clear)
        self.mode.currentIndexChanged.connect(self.clear)
        self.first.textChanged.connect(self.clear)
        self.last.textChanged.connect(self.clear)
        self.search.textChanged.connect(self.filter)

    def translate(self):
        options(
            self.mode, self.t("روز|هفته|ماه|سال|دلخواه", "Day|Week|Month|Year|Custom")
        )
        options(self.cal, self.t("شمسی|میلادی", "Jalali|Gregorian"))
        self.search.setPlaceholderText(
            self.t("جستجوی کاربر یا روتر", "Find user or router")
        )
        self.run_button.setText(self.t("گزارش", "Run"))
        self.save_button.setText(self.t("خروجی", "Export"))
        if self.router.count():
            self.router.setItemText(0, self.t("همه روترها", "All routers"))
        self.names.dataChanged.emit(
            self.names.index(0), self.names.index(self.names.rowCount() - 1)
        )
        self.model.headerDataChanged.emit(Qt.Horizontal, 0, 8)
        self.filter()

    def clear(self):
        self.last.setEnabled(self.mode.currentIndex() == 4)
        self.rows = []
        self.filter()

    def today(self):
        day = rp.label(
            datetime.now(ZoneInfo(self.zone)).date(), not self.cal.currentIndex()
        )
        self.first.setText(day)
        self.last.setText(day)
        self.clear()

    def refresh(self):
        if self.w.worker:
            self.pending_refresh = True
            return
        self.start(lambda: rp.choices(self.path), self.loaded)

    def committed(self):
        if self.w.monitor.auto.isChecked() and self.w.pages.currentWidget() is self:
            if self.w.worker:
                self.pending_refresh = True
            elif self.router.count():
                self.run()
            else:
                self.refresh()

    def loaded(self, result):
        initialized = bool(self.router.count())
        previous = self.router.currentData(), self.user.currentData()
        self.zone, devices, self.accounts = result
        self.router.clear()
        self.router.addItem(self.t("همه روترها", "All routers"))
        for i, name in devices:
            self.router.addItem(f"{name} #{i}", i)
        self.router.setCurrentIndex(max(0, self.router.findData(previous[0])))
        self.users()
        self.user.setCurrentIndex(max(0, self.user.findData(previous[1])))
        if not initialized:
            self.cal.setCurrentIndex(int(not self.w.users.persian))
            self.today()
        self.run()

    def users(self):
        dev = self.router.currentData()
        self.names.beginResetModel()
        self.names.items = [a for a in self.accounts if dev is None or a[0] == dev]
        self.names.endResetModel()
        self.user.setCurrentIndex(0)
        self.clear()

    def run(self):
        try:
            persian = not self.cal.currentIndex()
            args = (
                self.path,
                self.router.currentData(),
                self.user.currentData(),
                *rp.dates(
                    self.mode.currentIndex(),
                    self.first.text(),
                    self.last.text(),
                    persian,
                ),
                persian,
            )
            self.start(lambda: rp.report(*args), self.show_rows)
        except Exception:
            self.fail()

    def show_rows(self, rows):
        self.rows = rows
        self.filter()
        self.note.setText(
            self.zone
            + self.t(
                " · بازه‌های عبوری از مرز انتخاب به جمع اضافه نشده‌اند. مقدار نامنتسب کل بازه است. — یعنی داده کافی نیست.",
                " · Crossing intervals are excluded. Excluded bytes cover the entire interval. — means insufficient data.",
            )
        )

    def filter(self):
        q = self.search.text().casefold()
        bars = self.table.verticalScrollBar(), self.table.horizontalScrollBar()
        positions = [bar.value() for bar in bars]
        selected = self.table.currentIndex()
        uid = self.model.rows[selected.row()].account if selected.isValid() else None
        self.model.rows = [
            r for r in self.rows if q in (r.router + " " + r.user).casefold()
        ]
        self.model.sort(*self.model.order)
        if uid is not None:
            for i, row in enumerate(self.model.rows):
                if row.account == uid:
                    self.table.setCurrentIndex(self.model.index(i, selected.column()))
                    break
        for bar, pos in zip(bars, positions):
            bar.setValue(pos)
        d, u, total, x = rp.totals(self.model.rows)
        self.summary.setText(
            self.t(
                f"دانلود {size(d)}   آپلود {size(u)}   جمع {size(total)}   نامنتسب {size(x)}",
                f"Download {size(d)}   Upload {size(u)}   Total {size(total)}   Excluded {size(x)}",
            )
        )
        self.chart.setVisible(bool(total))
        if total:
            self.chart.setValue(100 * d // total)
            self.chart.setFormat("↓ %p%   ↑ " + str(100 - 100 * d // total) + "%")
        self.save_button.setEnabled(bool(self.model.rows))

    def export(self):
        name, fmt = QFileDialog.getSaveFileName(
            self, self.save_button.text(), "", "CSV (*.csv);;Excel (*.xlsx)"
        )
        if name:
            file = Path(name)
            if not file.suffix:
                file = file.with_suffix(".csv" if fmt.startswith("CSV") else ".xlsx")
                if file.exists() and not self.ask(
                    self.t("جایگزینی فایل موجود؟", "Replace existing file?")
                ):
                    return
            rows = self.model.rows.copy()
            self.start(lambda: rp.export(file, rows))


class Backups(Page):
    def __init__(self, w):
        super().__init__(w)
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.line(self.info)
        self.freq = QComboBox()
        self.keep = QSpinBox()
        self.keep.setRange(1, 365)
        self.keep.setValue(30)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.line(self.warning)
        self.buttons = [
            self.button(fn)
            for fn in (
                self.folder,
                self.apply,
                self.manual,
                self.restore,
                self.check,
                self.optimize,
                lambda: QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(self.path.parent))
                ),
                self.refresh,
            )
        ]
        self.line(self.freq, self.keep, *self.buttons[:2])
        self.line(*self.buttons[2:])
        self.line(self.note)
        self.layout_box.addStretch()
        self.status = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

    def translate(self):
        options(
            self.freq,
            self.t(
                "خاموش|روزانه|هفتگی|هر ۳۰ روز", "Disabled|Daily|Weekly|Every 30 days"
            ),
        )
        self.keep.setPrefix(self.t("نگهداری ", "Keep "))
        self.warning.setText(
            self.t(
                "نسخه‌های خودکار و ایمنی بدون رمز هستند. زمان‌بندی فقط هنگام اجرای برنامه فعال است.",
                "Automatic and safety backups are unencrypted. Scheduling runs only while this app is open.",
            )
        )
        for b, label in zip(
            self.buttons,
            self.t(
                "مقصد|اعمال|پشتیبان دستی|بازیابی|بررسی سلامت|بهینه‌سازی|پوشهٔ پایگاه|تازه‌سازی",
                "Destination|Apply|Manual backup|Restore|Check integrity|Optimize|Database folder|Refresh",
            ).split("|"),
        ):
            b.setText(label)
        self.refresh()

    def refresh(self):
        try:
            self.cfg = ar.config(self.path)
            self.freq.setCurrentIndex((0, 1, 7, 30).index(self.cfg["days"]))
            self.keep.setValue(self.cfg["keep"])
            self.render()
        except Exception:
            self.fail()

    def render(self):
        def length(ext):
            try:
                return Path(str(self.path) + ext).stat().st_size
            except FileNotFoundError:
                return 0

        main, wal, shm = map(length, ("", "-wal", "-shm"))
        schema = self.w.store.db.execute("PRAGMA user_version").fetchone()[0]
        labels = self.t(
            "پایگاه|فایل اصلی|کل|نسخه طرح|سلامت|آخرین دستی یا خودکار|مقصد|تعداد خودکار",
            "Database|Main|Total|Schema|Integrity|Last manual or automatic|Destination|Automatic copies",
        ).split("|")
        state = (
            self.t("بررسی نشده", "Unchecked")
            if self.status is None
            else self.t("سالم", "OK")
            if self.status
            else self.t("ناموفق", "Failed")
        )
        values = [
            self.path,
            f"{main:,} B   WAL {wal:,} B   SHM {shm:,} B",
            f"{main + wal + shm:,} B",
            schema,
            state,
            self.cfg["last"] or "—",
            self.cfg["folder"],
            sum(1 for _ in ar.recognized(self.cfg)),
        ]
        self.info.setText("\n".join(f"{a}    {b}" for a, b in zip(labels, values)))

    def folder(self):
        f = QFileDialog.getExistingDirectory(
            self, self.buttons[0].text(), self.cfg["folder"]
        )
        if f and f != self.cfg["folder"]:
            self.cfg.update(folder=f, auto=0, files=[])
            self.render()

    def apply(self):
        try:
            self.cfg.update(
                days=(0, 1, 7, 30)[self.freq.currentIndex()], keep=self.keep.value()
            )
            ar.save(self.path, self.cfg)
            self.refresh()
            self.tick()
        except Exception:
            self.fail()

    def tick(self):
        from PySide6.QtWidgets import QApplication

        if (
            self.w.paused
            or self.w.worker
            or self.w.manager.busy
            or self.w.job
            or QApplication.activeModalWidget()
            or not self.w.isVisible()
        ):
            return
        try:
            import time

            c = ar.config(self.path)
            if c["days"] and time.time() >= c["auto"] + 86400 * c["days"]:
                self.start(lambda: ar.scheduled(self.path), lambda _: self.refresh())
        except Exception:
            self.fail()

    def password(self):
        return QInputDialog.getText(
            self,
            "HSM",
            self.t(
                "رمز پشتیبان (خالی برای بدون رمز)\nرمز فراموش‌شده قابل بازیابی نیست.",
                "Backup password (blank for plaintext)\nForgotten passwords cannot be recovered.",
            ),
            QLineEdit.Password,
        )

    def manual(self):
        name, _ = QFileDialog.getSaveFileName(
            self, self.buttons[2].text(), self.cfg["folder"], "HotSpot (*.hsm)"
        )
        if not name:
            return
        f = Path(name)
        if not f.suffix:
            f = f.with_suffix(".hsm")
        if f.exists() or f.suffix.lower() != ".hsm":
            return self.fail()
        password, ok = self.password()
        if not ok:
            return
        if password:
            second, ok = QInputDialog.getText(
                self, "HSM", self.t("تکرار رمز", "Repeat password"), QLineEdit.Password
            )
            if not ok:
                return
            if second != password:
                return self.fail()
        self.start(lambda: ar.manual(self.path, f, password), lambda _: self.refresh())

    def restore(self):
        name, _ = QFileDialog.getOpenFileName(
            self, self.buttons[3].text(), self.cfg["folder"], "HotSpot (*.hsm)"
        )
        if not name:
            return
        password, ok = self.password()
        if not ok:
            return
        file = Path(name)

        def confirm(meta):
            msg = self.t(
                "اتصال قطع و پایگاه فعلی جایگزین می‌شود. دوباره رمز روتر را وارد کنید. ادامه؟",
                "Disconnect and replace current database? Router credentials must be re-entered.",
            )
            if self.ask(
                msg
                + "\n"
                + " · ".join(
                    str(meta[k])
                    for k in ("created", "version", "schema", "kind", "cipher", "bytes")
                )
            ):
                self.pause(lambda: ar.restore(self.path, file, password, meta))

        self.start(lambda: ar.inspect(file, password, self.path.parent), confirm)

    def check(self):
        self.status = False
        self.render()

        def checked(schema):
            self.status = True
            self.refresh()

        self.start(lambda: ar.check(self.path), checked)

    def optimize(self):
        if self.ask(
            self.t(
                "اتصال قطع و نسخهٔ ایمنی ساخته شود؟ کاهش حجم با VACUUM تضمین نمی‌شود.",
                "Disconnect, create safety backup, checkpoint and VACUUM? Size reduction is not guaranteed.",
            )
        ):
            self.pause(lambda: ar.maintenance(self.path, True))

    def pause(self, work):
        w = self.w
        if (
            w.job
            or w.manager.busy
            or w.worker
            or w.store.db.execute(
                "SELECT 1 FROM operations WHERE outcome='pending'"
            ).fetchone()
        ):
            self.note.setText(
                self.t(
                    "ابتدا پایان عملیات جاری را بررسی کنید.",
                    "Resolve pending operations first.",
                )
            )
            return
        w.setEnabled(False)
        w.paused = True
        w.disconnect_router()

        def wait():
            if w.monitor.pending:
                QTimer.singleShot(100, wait)
                return
            from PySide6.QtCore import QLockFile

            self.lock = QLockFile(str(self.path) + ".write.lock")
            self.lock.setStaleLockTime(0)
            if not self.lock.tryLock(0):
                w.paused = False
                w.setEnabled(True)
                self.fail()
                return
            w.store.db.close()
            self.start(work, None, True)

        wait()

    def reopen(self, ok):
        w = self.w
        try:
            if not ok:
                ar.recover(self.path)
            try:
                w.store = Store(self.path.parent)
                w.reload()
                w.password.clear()
                w.host.clear()
                w.user.clear()
                w.lang.setCurrentIndex(w.store.language())
                w.users.persian = w.store.db.execute(
                    "SELECT value FROM settings WHERE key='calendar'"
                ).fetchone() in (None, ("persian",))
                w.reports.accounts = []
                w.reports.router.clear()
                w.reports.users()
                w.reports.clear()
                self.status = True if ok else None
                w.translate()
                ar.finish(self.path)
            except Exception:
                w.store.db.close()
                ar.recover(self.path)
                w.store = Store(self.path.parent)
                w.reload()
                w.translate()
                self.fail()
            w.paused = False
            w.setEnabled(True)
        except Exception:
            QMessageBox.critical(
                w,
                "HotSpot",
                self.t(
                    "پایگاه باز نشد. برنامه را دوباره اجرا کنید.",
                    "Cannot reopen database. Restart the application.",
                ),
            )
            from PySide6.QtWidgets import QApplication

            QApplication.exit(1)
        finally:
            self.lock.unlock()
