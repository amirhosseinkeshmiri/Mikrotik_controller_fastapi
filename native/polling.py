from threading import Event
from dataclasses import replace
from PySide6.QtCore import QLockFile
import accounting
from PySide6.QtCore import QThread, QTimer, QObject
from PySide6.QtWidgets import QCheckBox, QSpinBox, QLabel
from hotspot import Snapshot, Access, Status
from transport import ConnectionFailure


class Fetch(QThread):
    def __init__(self, parent, session):
        super().__init__(parent)
        self.stop = Event()
        self.session = session
        self.path = parent.window.store.path
        self.account_error = None
        self.result = None
        self.error = None

    def run(self):
        try:
            result = self.session.snapshot(self.stop)
            if not isinstance(result, Snapshot) or result.router != self.session.router:
                raise ConnectionFailure("response")
            self.result = result
            if self.stop.is_set():
                return
            lock = QLockFile(str(self.path) + ".write.lock")
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                self.account_error = "locked"
                return
            try:
                self.result = replace(
                    result, history=accounting.ingest(self.path, result, self.stop)
                )
            except accounting.ClockError:
                self.account_error = "clock"
            except Exception:
                self.account_error = "storage"
            finally:
                lock.unlock()
        except ConnectionFailure as exc:
            self.error = str(exc)
        except Exception:
            self.error = "response"


class Monitor(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.views = (window.users, window.sessions)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        self.auto = QCheckBox()
        self.auto.setChecked(True)
        self.interval = QSpinBox()
        self.interval.setRange(5, 3600)
        self.interval.setValue(10)
        self.label = QLabel()
        for widget in (self.auto, self.interval, self.label):
            window.nav.addWidget(widget)
        self.auto.toggled.connect(self.schedule)
        self.interval.valueChanged.connect(self.schedule)
        self.task = None
        self.pending = set()
        self.last = None
        self.error = None
        self.account_error = None
        self.failures = 0
        for view in self.views:
            view.actions_list[-1].triggered.connect(self.refresh)

    def schedule(self):
        if self.window.manager.busy:
            return
        self.timer.stop()
        if (
            self.window.session
            and not self.task
            and self.auto.isChecked()
            and self.error not in ("auth", "permission", "tls", "stale")
        ):
            self.timer.start(
                1000 * min(3600, self.interval.value() * 2 ** min(5, self.failures))
            )

    def refresh(self):
        if self.window.manager.busy:
            return
        if self.task or not self.window.session:
            return
        self.timer.stop()
        self.task = Fetch(self, self.window.session)
        self.pending.add(self.task)
        self.task.finished.connect(self.done)
        self.task.start()
        self.report()

    def done(self):
        task = self.sender()
        self.pending.discard(task)
        task.deleteLater()
        if (
            task is not self.task
            or task.stop.is_set()
            or task.session is not self.window.session
        ):
            return
        self.task = None
        self.error = task.error
        if task.error:
            self.failures += 1
        else:
            self.failures = 0
            self.account_error = task.account_error
            self.last = task.result
            if not self.account_error:
                self.window.reports.committed()
            for view in self.views:
                view.render(self.last)
        self.report()
        self.schedule()

    def clear(self):
        self.timer.stop()
        if self.task:
            self.task.stop.set()
            self.task = None
        self.last = self.error = None
        self.account_error = None
        self.failures = 0
        for view in self.views:
            view.render(None)
        self.report()

    def report(self):
        from desktop_messages import ERRORS

        en = self.window.en
        self.auto.setText("Auto refresh" if en else "بازخوانی خودکار")
        self.interval.setSuffix(" s" if en else " ثانیه")
        self.interval.setToolTip("Refresh interval" if en else "فاصلهٔ بازخوانی")
        text = ""
        if self.task:
            text = "Refreshing…" if en else "در حال دریافت…"
        if self.error:
            text += " " + ERRORS.get(self.error, ERRORS["response"])[en]
        if self.last:
            text += (
                "  Last success " if en else "  آخرین دریافت "
            ) + self.last.observed.strftime("%H:%M:%S UTC")
        self.label.setText(text)
        self.window.set_state(self.window.state)
        summary = ""
        if self.last:
            titles = (
                ("Accounts", "Online", "Offline", "Disabled", "Sessions")
                if en
                else ("حساب‌ها", "آنلاین", "آفلاین", "غیرفعال", "نشست‌ها")
            )
            counts = list(self.last.counts)
            if any(u.access == Access.UNKNOWN for u in self.last.users):
                counts[3] = "≥" + str(counts[3])
            if any(u.status == Status.UNKNOWN for u in self.last.users):
                counts[1:3] = ["≥" + str(n) for n in counts[1:3]]
            summary = "   ·   ".join(f"{h} {n}" for h, n in zip(titles, counts))
            if self.error:
                summary = ("STALE · " if en else "دادهٔ قدیمی · ") + summary
        if self.account_error:
            reason = {
                "clock": ("ترتیب ساعت را بررسی کنید", "Check clock order"),
                "locked": ("پایگاه مشغول است", "Database busy"),
                "storage": (
                    "پایگاه یا هویت قابل تأیید نیست",
                    "Storage or identity unavailable",
                ),
            }[self.account_error][en]
            summary += (
                " · Usage not saved — " if en else " · مصرف ثبت نشد — "
            ) + reason
        for view in self.views:
            view.summary.setText(summary)
            view.update_detail()
            view.actions_list[-1].setEnabled(
                bool(self.window.session and not self.task)
            )

        self.window.manager.update()
