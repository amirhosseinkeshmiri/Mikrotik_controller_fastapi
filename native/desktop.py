import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGridLayout,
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

from main import Window
from storage import Store, Vault
from transport import ConnectionFailure, Rest, Transport, endpoint
from users import Users


class Login(QThread):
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
            session = Rest()
            self.identity = session.open(*self.target, self.password)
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
        self.pages.addWidget(self.users)
        self.actions_nav = []
        self.lang = QComboBox()
        self.lang.addItems(["فارسی", "English"])
        self.lang.setCurrentIndex(store.language())
        self.lang.currentIndexChanged.connect(self.change_language)
        for i in range(7):
            a = self.menuBar().addAction(str(i))
            a.triggered.connect(lambda checked=False, n=i: self.navigate(n))
            self.actions_nav.append(a)
            if i in (0, 1):
                self.nav.addAction(a)
                a.setCheckable(True)
            elif i in (2, 3, 4):
                a.setEnabled(False)
        self.nav.addSeparator()
        self.nav.addWidget(self.lang)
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
        self.method.addItem("HTTPS REST")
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
        self.reload()
        self.translate()
        self.navigate(0)

    def reload(self):
        self.saved.clear()
        for profile in self.store.profiles():
            _, host, port, user = profile
            self.saved.addItem(f"\u2066{host} · {port} · {user} · HTTPS REST\u2069")
            self.saved.item(self.saved.count() - 1).setData(Qt.UserRole, profile)

    def navigate(self, i):
        if i < 2:
            self.pages.setCurrentIndex(i)
            self.set_state(self.state)
            for n in range(2):
                self.actions_nav[n].setChecked(i == n)
        elif i == 5:
            self.lang.showPopup()
        elif i == 6:
            QMessageBox.information(
                self,
                self.actions_nav[6].text(),
                "Double-click a neighbor or saved profile. HTTPS REST requires RouterOS 7 and a trusted certificate. User actions are unavailable in Phase 01."
                if self.en
                else "روی همسایه یا پروفایل دوبار کلیک کنید. اتصال به RouterOS ۷ و گواهی معتبر نیاز دارد. عملیات کاربران در فاز ۰۱ غیرفعال است.",
            )

    def change_language(self):
        self.translate()
        try:
            self.store.set_language(self.en)
        except Exception:
            self.set_state("database")

    def translate(self):
        self.en = bool(self.lang.currentIndex())
        self.setLayoutDirection(Qt.LeftToRight if self.en else Qt.RightToLeft)
        self.setWindowTitle(
            "HotSpot Manager · V2" if self.en else "مدیریت هات‌اسپات · نسخهٔ ۲"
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
        self.set_state(self.state)

    def set_state(self, state):
        self.state = state
        message = MESSAGES[state][self.en]
        if self.session:
            message += f" · {self.identity} · \u2066{self.host.text()}\u2069"
        if self.warning:
            message += " · " + MESSAGES["vault"][self.en]
        if self.pages.currentIndex() == 1:
            message += (
                " · User operations unavailable in Phase 01"
                if self.en
                else " · عملیات کاربران در فاز ۰۱ غیرفعال است"
            )
        self.statusBar().showMessage(message)
        idle = not self.job and not self.session
        self.form.setEnabled(idle)
        self.saved.setEnabled(idle)
        for i, b in enumerate(self.buttons):
            b.setEnabled(bool(self.session) if i == 1 else idle)

    def refresh_neighbors(self):
        if self.discovery.nic.count() and not self.discovery.worker:
            self.discovery.start()

    def neighbor(self, row, col):
        if self.job or self.session:
            return
        ip = self.discovery.table.item(row, 1).text().split(",")[0]
        self.fill(ip, 443, "")

    def fill(self, host, port, user):
        self.password.clear()
        self.remember.setChecked(False)
        self.host.setText(host)
        self.port.setValue(port)
        self.user.setText(user)
        self.set_state("idle")

    def load_profile(self, item):
        self.fill(*item.data(Qt.UserRole)[1:])

    def target(self):
        return endpoint(self.host.text(), self.port.value(), self.user.text())

    def save_profile(self):
        try:
            target = self.target()
            self.store.save(*target)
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
            profile = next((p for p in self.store.profiles() if p[1:] == target), None)
            if not profile and (operation == "forget" or not self.password.text()):
                self.set_state("missing")
                return
            if self.remember.isChecked() and not profile:
                profile = (self.store.save(*target), *target)
                self.reload()
        except ValueError:
            self.set_state("invalid")
            return
        except Exception:
            self.set_state("database")
            return
        self.job = Login(self)
        self.job.operation = operation
        self.job.target = target
        self.job.profile = profile
        self.job.password = self.password.text()
        self.password.clear()
        self.job.save = self.remember.isChecked()
        self.job.finished.connect(self.finished)
        self.set_state("busy")
        self.job.start()

    def finished(self):
        job = self.job
        self.job = None
        self.session = job.session
        self.identity = getattr(job, "identity", "")
        self.warning = job.warning
        self.set_state(job.error)
        job.deleteLater()

    def disconnect_router(self):
        if self.session:
            self.session.close()
        self.session = None
        self.warning = False
        self.remember.setChecked(False)
        self.set_state("idle")

    def closeEvent(self, event):
        self.discovery.cancel()
        if self.job or (self.discovery.worker and not self.discovery.worker.wait(1500)):
            event.ignore()
            self.statusBar().showMessage(
                "Please wait and retry"
                if self.en
                else "پس از پایان بررسی دوباره ببندید"
            )
            return
        self.disconnect_router()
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
    font(app)
    if "--smoke" in sys.argv:
        with tempfile.TemporaryDirectory() as d:
            window = Desktop(Store(Path(d)))
            if sys.platform == "win32":
                import uuid

                key = (uuid.uuid4().hex, "localhost", 443, "smoke")
                vault = Vault()
                try:
                    vault.access(key, "save", "smoke")
                    if vault.access(key, "read") != "smoke":
                        sys.exit(2)
                finally:
                    vault.access(key, "forget")
            window.show()
            app.processEvents()
            window.lang.setCurrentIndex(1)
            window.close()
            sys.exit(int(not getattr(sys, "frozen", False)))
    try:
        window = Desktop(Store())
    except Exception:
        QMessageBox.critical(
            None, "HotSpot Manager", "پایگاه داده باز نشد.\nCannot open database."
        )
        sys.exit(1)
    window.show()
    sys.exit(app.exec())
