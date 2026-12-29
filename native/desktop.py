import sys
from helptext import GUIDE, VERSION
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QDialog,
    QFormLayout,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from threading import Event
from dataclasses import replace
from PySide6.QtWidgets import QInputDialog, QFileDialog, QPlainTextEdit
from PySide6.QtGui import QAction
from native_api import Api, METHODS, PORTS, probe, context
from hotspot import Router
from main import Window
from storage import Store, Vault, data_dir
from phase05 import Reports, Backups
import archive
from transport import ConnectionFailure, Rest, Transport, endpoint
from users import Users
from polling import Monitor
from management import Manager
from desktop_messages import ERRORS


class Diagnostics(QThread):
    def run(self):
        self.rows = []
        for port in dict.fromkeys((443, 8728, 8729, 8291, self.port)):
            if self.stop.is_set():
                break
            tls = port in (443, 8729) or (
                port == self.port and self.method != 2 and port not in (8291, 8728)
            )
            self.rows.append(
                (
                    port,
                    probe(
                        self.host, port, tls, min(3, self.timeout), self.ca, self.stop
                    ),
                )
            )


class Login(QThread):
    client = None

    def run(self):
        self.session: Transport | None = None
        self.error = "network"
        self.warning = False
        try:
            if self.operation == "forget":
                self.error = "vault"
                Vault().access(self.profile, "forget")
                self.error = "forgot"
                return
            if not self.password:
                self.error = "vault"
                self.password = Vault().access(self.profile, "read")
                if not self.password:
                    self.error = "missing"
                    return
            self.error = "network"
            if self.method == 0:
                session = Rest()
                session.detailed = True
                session.timeout = self.timeout
                if self.ca:
                    session.context = context(self.ca)
            else:
                session = Api(self.method == 1, self.timeout, self.ca, self.ack)
            self.client = session
            if self.stop.is_set():
                raise ConnectionFailure("cancel")
            self.identity = session.open(*self.target, self.password)
            if (
                isinstance(getattr(session, "router", None), Router)
                and self.method == 0
                and not self.stop.is_set()
            ):
                session.read_version()
            if self.stop.is_set():
                session.close()
                raise ConnectionFailure("cancel")
            self.session = session
            self.error = "connected"
            if self.save:
                try:
                    Vault().access(self.profile, "save", self.password)
                except Exception:
                    self.warning = True
        except ConnectionFailure as exc:
            self.error = str(exc)
        except Exception:
            pass
        finally:
            self.password = None


MESSAGES = {
    "idle": ("قطع", "Disconnected"),
    "busy": ("در حال بررسی…", "Checking…"),
    "connected": ("متصل", "Connected"),
    "tls": ("اعتبار گواهی یا ارتباط TLS تأیید نشد", "TLS verification failed"),
    "auth": (
        "نام کاربری، رمز یا مجوز دسترسی پذیرفته نشد",
        "Authentication or permission denied",
    ),
    "network": ("ارتباط برقرار نشد", "Network error"),
    "response": ("پاسخ REST معتبر نیست", "Invalid REST response"),
    "invalid": ("نشانی میزبان و نام کاربری را بررسی کنید", "Check host and username"),
    "vault": ("دسترسی به مخزن امن ممکن نیست", "Secure storage unavailable"),
    "forgot": ("رمز ذخیره‌شده حذف شد", "Saved password cleared"),
    "missing": ("رمز را وارد کنید", "Enter a password"),
    "saved": ("پروفایل ذخیره شد", "Profile saved"),
    "database": ("خطای پایگاه داده", "Database error"),
}


MESSAGES.update(ERRORS)


class Desktop(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.session = self.job = None
        self.state = "idle"
        self.identity = ""
        self.warning = False
        self.resize(1180, 620)
        self.nav = QToolBar()
        self.nav.setMovable(False)
        self.addToolBar(self.nav)
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.router = QWidget()
        self.pages.addWidget(self.router)
        self.users = Users()
        cal = self.store.db.execute(
            "SELECT value FROM settings WHERE key='calendar'"
        ).fetchone()
        self.users.persian = not cal or cal[0] == "persian"
        self.pages.addWidget(self.users)
        self.sessions = Users(True)
        self.pages.addWidget(self.sessions)
        self.actions_nav = []
        self.lang = QComboBox()
        self.lang.addItems(["فارسی", "English"])
        self.lang.setCurrentIndex(store.language())
        self.lang.currentIndexChanged.connect(self.change_language)
        for i in range(7):
            a = QAction(str(i), self)
            self.nav.addAction(a)
            a.triggered.connect(lambda checked=False, n=i: self.navigate(n))
            self.actions_nav.append(a)
            if i < 5:
                a.setCheckable(True)

        self.nav.addSeparator()
        self.nav.addWidget(self.lang)
        self.monitor = Monitor(self)
        root = QVBoxLayout(self.router)
        self.form = QWidget()
        grid = QGridLayout(self.form)
        grid.setContentsMargins(0, 0, 0, 0)
        self.host = QLineEdit()
        self.host.textChanged.connect(lambda: self.password.clear())
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(443)
        self.user = QLineEdit()
        self.password = QLineEdit()
        self.port.valueChanged.connect(lambda: self.password.clear())
        self.user.textChanged.connect(lambda: self.password.clear())
        self.password.setEchoMode(QLineEdit.Password)
        self.method = QComboBox()
        self.method.addItems(["HTTPS REST", "API-SSL", "API"])
        self.method.currentIndexChanged.connect(self.method_changed)
        self.method.setLayoutDirection(Qt.LeftToRight)
        self.ca = ""
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 30)
        self.timeout.setValue(8)
        self.timeout.setSuffix(" s")
        self.cert = QPushButton()
        self.cert.clicked.connect(self.certificate)
        self.diagnose = QPushButton()
        self.diagnose.clicked.connect(self.diagnostics)
        self.abort = QPushButton()
        self.abort.clicked.connect(self.cancel_job)
        self.more = QPushButton()
        self.more.setCheckable(True)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setLayoutDirection(Qt.LeftToRight)
        self.details.setMaximumHeight(110)
        self.details.hide()
        self.more.toggled.connect(self.details.setVisible)
        self.outcome = QLabel()
        self.outcome.setTextFormat(Qt.PlainText)
        self.outcome.setWordWrap(True)
        self.outcome.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.labels = []
        for i, w in enumerate(
            (self.host, self.port, self.method, self.user, self.password)
        ):
            label = QLabel()
            self.labels.append(label)
            w.setLayoutDirection(Qt.LeftToRight)
            grid.addWidget(label, i // 3, 2 * (i % 3))
            grid.addWidget(w, i // 3, 2 * (i % 3) + 1)
        self.remember = QCheckBox()
        grid.addWidget(self.remember, 1, 5)
        root.addWidget(self.form)
        line = QHBoxLayout()
        root.addLayout(line)
        self.buttons = []
        for fn in (
            self.connect_router,
            self.disconnect_router,
            self.save_profile,
            self.forget,
        ):
            b = QPushButton()
            b.clicked.connect(fn)
            self.buttons.append(b)
            line.addWidget(b)
        line.addStretch()
        for b in (self.timeout, self.cert, self.diagnose, self.abort, self.more):
            line.addWidget(b)
        root.addWidget(self.outcome)
        root.addWidget(self.details)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        self.discovery = Window()
        self.discovery.lang.hide()
        self.discovery.buttons[2].clicked.connect(self.refresh_neighbors)
        self.discovery.nic.setLayoutDirection(Qt.LeftToRight)
        self.discovery.table.cellDoubleClicked.connect(self.neighbor)
        self.saved = QListWidget()
        self.saved.itemDoubleClicked.connect(self.load_profile)
        self.tabs.addTab(self.discovery, "")
        self.tabs.addTab(self.saved, "")
        self.manager = Manager(self)
        self.en = bool(self.lang.currentIndex())
        self.worker = None
        self.paused = False
        self.reports = Reports(self)
        self.backups = Backups(self)
        self.pages.addWidget(self.reports)
        self.pages.addWidget(self.backups)
        self.reload()
        self.translate()
        self.navigate(0)

    def reload(self):
        self.saved.clear()
        for profile in self.store.entries():
            _, host, port, user, method = profile
            self.saved.addItem(f"\u2066{host} · {port} · {user} · {method}\u2069")
            self.saved.item(self.saved.count() - 1).setData(Qt.UserRole, profile)

    def navigate(self, i):
        if i < 5:
            if i == 3:
                self.reports.refresh()
            if i == 4:
                self.backups.refresh()
            self.pages.setCurrentIndex(i)
            self.set_state(self.state)
            for n in range(5):
                self.actions_nav[n].setChecked(i == n)
        elif i == 5:
            self.account_settings()
        elif i == 6:
            from PySide6.QtWidgets import QTextBrowser

            dialog = QDialog(self)
            dialog.setWindowTitle(self.actions_nav[6].text() + " · " + VERSION)
            layout = QVBoxLayout(dialog)
            text = QTextBrowser()
            text.setPlainText(GUIDE[self.en])
            layout.addWidget(text)
            dialog.resize(700, 500)
            dialog.exec()
            dialog.deleteLater()

    def account_settings(self):
        from zoneinfo import available_timezones
        from accounting import zone_name, WRITE_GATE

        if self.manager.busy:
            return
        en = self.en
        dialog = QDialog(self)
        dialog.setLayoutDirection(self.layoutDirection())
        dialog.setWindowTitle("Accounting settings" if en else "تنظیمات حسابداری")
        layout = QFormLayout(dialog)
        zone = QComboBox()
        zone.setLayoutDirection(Qt.LeftToRight)
        zone.addItems(sorted(available_timezones()))
        old = zone_name(self.store.db)
        zone.setCurrentText(old)
        calendar = QComboBox()
        calendar.addItems(["Persian", "Gregorian"] if en else ["شمسی", "میلادی"])
        calendar.setCurrentIndex(int(not self.users.persian))
        layout.addRow("Accounting timezone" if en else "منطقه زمانی حسابداری", zone)
        layout.addRow("Display date" if en else "نمایش تاریخ", calendar)
        layout.addRow(
            QLabel(
                "New zone applies to future intervals only."
                if en
                else "منطقهٔ جدید فقط برای بازه‌های آینده اعمال می‌شود."
            )
        )
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Save" if en else "ذخیره")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancel" if en else "انصراف")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec():
            persian = calendar.currentIndex() == 0
            try:
                with WRITE_GATE, self.store.db:
                    self.store.db.executemany(
                        "INSERT OR REPLACE INTO settings VALUES(?,?)",
                        [
                            ("calendar", "persian" if persian else "gregorian"),
                            ("accounting_zone", zone.currentText()),
                        ],
                    )
                self.users.persian = persian
                if self.users.snapshot:
                    self.users.render(self.users.snapshot)
                if old != zone.currentText():
                    self.monitor.refresh()
            except Exception:
                self.set_state("database")
        dialog.deleteLater()

    def change_language(self):
        self.translate()
        try:
            self.store.set_language(self.en)
        except Exception:
            self.set_state("database")

    def translate(self):
        self.en = bool(self.lang.currentIndex())
        self.setLayoutDirection(Qt.LeftToRight if self.en else Qt.RightToLeft)
        self.method.setItemText(
            2, "API (unencrypted)" if self.en else "API (بدون رمزنگاری)"
        )
        self.cert.setText(
            ("Trusted CA" if self.en else "گواهی اعتماد") + (" ✓" if self.ca else "")
        )
        self.timeout.setPrefix("Timeout " if self.en else "مهلت ")
        self.diagnose.setText("Diagnostics" if self.en else "بررسی اتصال")
        self.abort.setText("Cancel" if self.en else "لغو")
        self.more.setText("Details" if self.en else "جزئیات")
        self.setWindowTitle(
            ("MikroTik HotSpot Manager" if self.en else "مدیریت هات‌اسپات میکروتیک")
            + " · ⁦"
            + VERSION
            + "⁩"
        )
        nav = (
            "Router Connection|Users|Online Sessions|Usage Reports|Backup and Restore|Settings|Help"
            if self.en
            else "اتصال به روتر|کاربران|نشست‌های آنلاین|گزارش مصرف|پشتیبان‌گیری و بازیابی|تنظیمات|راهنما"
        )
        for a, label in zip(self.actions_nav, nav.split("|")):
            a.setText(label)
        fields = (
            "IP or hostname|Port|Method|Username|Password|Save credentials|Connect|Disconnect|Save profile|Forget password"
            if self.en
            else "IP یا نام میزبان|پورت|روش اتصال|نام کاربری|رمز عبور|ذخیرهٔ امن رمز|اتصال|قطع اتصال|ذخیرهٔ پروفایل|حذف رمز ذخیره‌شده"
        )
        for w, label in zip(
            self.labels + [self.remember] + self.buttons, fields.split("|")
        ):
            w.setText(label)
        self.password.setPlaceholderText(
            "Blank uses saved password"
            if self.en
            else "خالی برای استفاده از رمز ذخیره‌شده"
        )
        self.tabs.setTabText(0, "Neighbors" if self.en else "همسایه‌ها")
        self.tabs.setTabText(1, "Saved Routers" if self.en else "روترهای ذخیره‌شده")
        self.discovery.lang.setCurrentIndex(int(self.en))
        self.users.translate(self.en)
        self.sessions.translate(self.en)
        self.reports.translate()
        self.backups.translate()
        self.monitor.report()
        self.set_state(self.state)

    def set_state(self, state):
        self.state = state
        message = MESSAGES.get(state, ERRORS["response"])[self.en]
        if state in ERRORS and state not in (
            "busy",
            "diagnosed",
            "cancel",
            "reconnecting",
            "tcp",
            "tls_ok",
        ):
            message = (
                "Connection failed · " if self.en else "اتصال ناموفق · "
            ) + message
        if self.session and self.monitor.error:
            message = ERRORS.get(self.monitor.error, ERRORS["response"])[self.en]
        if self.session:
            message += f" · {self.identity} · \u2066{self.host.text()}\u2069"
        if self.warning:
            message += " · " + MESSAGES["vault"][self.en]
        if self.manager.busy:
            message += " · Processing…" if self.en else " · در حال بررسی…"
        target = f"⁦{self.host.text()}:{self.port.value()}⁩ · {self.method.currentText()}"
        if self.session and isinstance(getattr(self.session, "version", None), str):
            message += " · RouterOS " + self.session.version
        self.outcome.setText(target + " · " + message)
        self.statusBar().showMessage(message)
        idle = not self.job and not self.session
        self.diagnose.setEnabled(idle)
        self.abort.setEnabled(bool(self.job))
        self.cert.setEnabled(idle and self.method.currentIndex() != 2)
        self.timeout.setEnabled(idle)
        self.form.setEnabled(idle)
        self.saved.setEnabled(idle)
        for i, b in enumerate(self.buttons):
            b.setEnabled(
                bool(self.session and not self.manager.busy) if i == 1 else idle
            )

    def refresh_neighbors(self):
        if self.discovery.nic.count() and not self.discovery.worker:
            self.discovery.start()

    def neighbor(self, row, col):
        if self.job or self.session:
            return
        ip = (
            (
                self.discovery.table.item(row, 1).text()
                or self.discovery.table.item(row, 8).text()
            )
            .split(",")[0]
            .strip()
        )
        self.fill(ip, PORTS[self.method.currentIndex()], "")

    def fill(self, host, port, user):
        self.password.clear()
        self.remember.setChecked(False)
        self.host.setText(host)
        self.port.setValue(port)
        self.user.setText(user)
        self.set_state("idle")

    def load_profile(self, item):
        _, host, port, user, method = item.data(Qt.UserRole)
        self.method.setCurrentIndex(METHODS.index(method))
        self.fill(host, port, user)

    def method_changed(self, i):
        self.port.setValue(PORTS[i])
        self.password.clear()
        self.remember.setChecked(False)
        self.details.clear()
        self.set_state("idle")

    def certificate(self):
        if self.ca:
            self.ca = ""
        else:
            self.ca = QFileDialog.getOpenFileName(
                self, self.cert.text(), "", "PEM (*.pem *.crt *.cer)"
            )[0]
        self.cert.setToolTip(self.ca)
        self.translate()

    def cancel_job(self):
        if self.job:
            self.job.stop.set()
            if isinstance(self.job, Login) and self.job.client:
                self.job.client.close()

    def diagnostics(self):
        if self.job or self.session:
            return
        try:
            host, port, _ = endpoint(self.host.text(), self.port.value(), "probe")
        except ValueError:
            return self.set_state("invalid")
        j = self.job = Diagnostics(self)
        j.host, j.port, j.method, j.ca, j.timeout, j.stop = (
            host,
            port,
            self.method.currentIndex(),
            self.ca,
            self.timeout.value(),
            Event(),
        )
        j.finished.connect(self.probed)
        self.set_state("busy")
        j.start()

    def probed(self):
        j = self.job
        self.job = None
        self.details.setPlainText(
            "\n".join(
                f"{j.host}:{port} · {key} · {ERRORS[key][self.en]}"
                for port, key in j.rows
            )
        )
        self.more.setChecked(True)
        self.set_state("cancel" if j.stop.is_set() else "diagnosed")
        j.deleteLater()

    def reconcile(self, session):
        import accounting, uuid

        router = session.router
        if not isinstance(router, Router):
            return True
        key = accounting.identity(router) if router.fingerprint else None
        rows = self.store.db.execute(
            "SELECT id,identity,endpoint,evidence FROM devices WHERE identity=? OR endpoint=? OR evidence=?",
            (
                router.identity,
                __import__("json").dumps([router.host, router.port]),
                key,
            ),
        ).fetchall()
        if key and (not rows or any(row[3] == key for row in rows)):
            return True
        items = [("New independent history" if self.en else "تاریخچهٔ مستقل جدید")] + [
            f"#{i} · {name} · {address}" for i, name, address, _ in rows
        ]
        label = (
            "Verify physical identity independently. Link only the same router. Plain API cannot authenticate the device."
            if self.en
            else "هویت فیزیکی را مستقل بررسی کنید. فقط همان دستگاه را پیوند دهید. API ساده هویت را اثبات نمی‌کند."
        )
        dlg = QInputDialog(self)
        dlg.setWindowTitle(f"RouterOS · {router.identity} · {router.host}:{router.port}")
        dlg.setLabelText(label)
        dlg.setComboBoxItems(items)
        dlg.setComboBoxEditable(False)
        if not dlg.exec():
            return False
        index = items.index(dlg.textValue())
        evidence = rows[index - 1][3] if index else key or uuid.uuid4().hex
        session.router = replace(router, ledger=evidence)
        return True

    def target(self):
        return endpoint(self.host.text(), self.port.value(), self.user.text())

    def save_profile(self):
        try:
            target = self.target()
            self.store.save(*target, METHODS[self.method.currentIndex()])
            self.reload()
            self.set_state("saved")
        except ValueError:
            self.set_state("invalid")
        except Exception:
            self.set_state("database")

    def forget(self):
        self.begin("forget")

    def connect_router(self):
        self.begin("connect")

    def begin(self, operation):
        if self.job or self.session:
            return
        try:
            target = self.target()
            method = self.method.currentIndex()
            if method == 2 and operation == "connect":
                warning = "ارتباط API بدون رمزنگاری است. ناظران شبکه می‌توانند رمز و ترافیک مدیریت را ببینند. فقط روی شبکهٔ مورد اعتماد ادامه دهید."
                if self.en:
                    warning += "\nUnencrypted API exposes credentials and management traffic to network observers. Continue?"
                if (
                    QMessageBox.warning(
                        self,
                        "API",
                        warning,
                        QMessageBox.Yes | QMessageBox.Cancel,
                        QMessageBox.Cancel,
                    )
                    != QMessageBox.Yes
                ):
                    return
            profile = next(
                (
                    p[:4]
                    for p in self.store.entries()
                    if p[1:] == (*target, METHODS[method])
                ),
                None,
            )
            if not profile and (operation == "forget" or not self.password.text()):
                self.set_state("missing")
                return
            if self.remember.isChecked() and not profile:
                profile = (
                    self.store.save(*target, METHODS[self.method.currentIndex()]),
                    *target,
                )
                self.reload()
        except ValueError:
            self.set_state("invalid")
            return
        except Exception:
            self.set_state("database")
            return
        self.job = Login(self)
        self.job.stop = Event()
        self.job.method, self.job.timeout, self.job.ca, self.job.ack = (
            method,
            self.timeout.value(),
            self.ca,
            method == 2,
        )
        self.job.operation = operation
        self.job.target = target
        self.job.profile = profile
        self.job.password = self.password.text()
        self.password.clear()
        self.job.save = self.remember.isChecked()
        self.job.finished.connect(self.finished)
        self.set_state("reconnecting" if self.state in ERRORS else "busy")
        self.job.start()

    def finished(self):
        job = self.job
        if job.stop.is_set():
            if job.session:
                job.session.close()
            job.session = None
            job.error = "cancel"
        if job.session:
            try:
                approved = self.reconcile(job.session)
            except Exception:
                approved = False
            if not approved:
                job.session.close()
                job.session = None
                job.error = "cancel"
        self.job = None
        self.session = job.session
        self.details.setPlainText(
            f"{METHODS[job.method]} {job.target[0]}:{job.target[1]} · {job.error} · {MESSAGES.get(job.error, ERRORS['response'])[self.en]}"
        )
        self.identity = getattr(job, "identity", "")
        self.warning = job.warning
        self.set_state(job.error)
        job.deleteLater()
        if self.session:
            self.monitor.refresh()

    def disconnect_router(self):
        if self.manager.busy:
            return
        if self.monitor.task:
            self.monitor.task.stop.set()
        if self.session:
            self.session.close()
        self.session = None
        self.monitor.clear()
        self.warning = False
        self.remember.setChecked(False)
        self.set_state("idle")

    def closeEvent(self, event):
        if self.manager.busy or self.worker or self.paused:
            event.ignore()
            return
        self.discovery.cancel()
        self.disconnect_router()
        if any(not t.wait(150) for t in self.monitor.pending):
            event.ignore()
            from PySide6.QtCore import QTimer

            QTimer.singleShot(200, self.close)
            return
        if self.job or (self.discovery.worker and not self.discovery.worker.wait(1500)):
            event.ignore()
            self.statusBar().showMessage(
                "Please wait and retry"
                if self.en
                else "پس از پایان بررسی دوباره ببندید"
            )
            return
        self.store.db.close()


def font(app):
    fid = QFontDatabase.addApplicationFont(
        str(Path(__file__).parent / "fonts/Vazirmatn-Regular.ttf")
    )
    if fid < 0:
        raise RuntimeError("Missing Vazirmatn")
    app.setFont(QFont(QFontDatabase.applicationFontFamilies(fid)[0], 10))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationVersion(VERSION)
    from PySide6.QtGui import QIcon

    app.setWindowIcon(QIcon(str(Path(__file__).with_name("hotspot.ico"))))
    font(app)
    if "--smoke" in sys.argv:
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            import sqlite3

            if sqlite3.sqlite_version_info < (3, 51, 3):
                sys.exit(4)
        from accounting import periods
        from datetime import datetime, timezone

        if (
            periods(datetime(2026, 3, 21, tzinfo=timezone.utc), "Asia/Tehran")[2]
            != "J1405-01"
        ):
            sys.exit(3)
        with tempfile.TemporaryDirectory() as d:
            window = Desktop(Store(Path(d)))
            if sys.platform == "win32":
                import uuid

                key = (uuid.uuid4().hex, "localhost", 443, "smoke")
                vault = Vault()
                try:
                    secret = uuid.uuid4().hex
                    vault.access(key, "save", secret)
                    if vault.access(key, "read") != secret:
                        sys.exit(2)
                finally:
                    vault.access(key, "forget")
            window.show()
            app.processEvents()
            window.navigate(1)
            window.navigate(2)
            window.navigate(4)
            import reports

            reports.export(Path(d) / "smoke.xlsx", [])
            archive.backup(
                window.store.path,
                Path(d) / "smoke.hsm",
                __import__("secrets").token_hex(16),
            )
            window.lang.setCurrentIndex(1)
            window.close()
            sys.exit(int(not getattr(sys, "frozen", False)))
    try:
        from PySide6.QtCore import QLockFile, QTimer

        data_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
        instance = QLockFile(str(data_dir() / "desktop.lock"))
        instance.setStaleLockTime(0)
        if not instance.tryLock(0):
            raise RuntimeError
        archive.cleanup(data_dir())
        archive.recover(data_dir() / "hotspot.sqlite3")
        window = Desktop(Store())
        window.backups.timer.start(60000)
        QTimer.singleShot(2000, window.backups.tick)
    except Exception:
        QMessageBox.critical(
            None, "HotSpot Manager", "پایگاه داده باز نشد.\nCannot open database."
        )
        sys.exit(1)
    window.show()
    sys.exit(app.exec())
