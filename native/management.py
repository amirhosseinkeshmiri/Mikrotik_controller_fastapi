from threading import Event
from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QLineEdit,
    QComboBox,
    QMessageBox,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QInputDialog,
)
from changes import (
    Request,
    execute,
    config,
    require,
    quantity,
    rate,
    low_quota,
    ACTIONS,
    LIMITS,
    find,
    route,
)
from transport import ConnectionFailure
from hotspot import duration, Access
from display import elapsed

TEXT = {
    "accepted": (
        "روتر تغییر رمز را پذیرفت. صحت رمز با ورود جداگانه بررسی نشده است.",
        "Router accepted the password change. Sign-in was not tested.",
    ),
    "invalid": ("مقدار نامعتبر یا بدون تغییر است.", "Invalid input or no changes."),
    "duplicate": ("این نام کاربری وجود دارد.", "Username already exists."),
    "active": (
        "ابتدا نشست‌ها را جداگانه قطع کنید.",
        "Disconnect active sessions before deleting.",
    ),
    "stale": (
        "هویت یا اطلاعات تغییر کرده است. دوباره بررسی کنید.",
        "Identity or data changed. Review again.",
    ),
    "unknown": ("شمارنده یا وضعیت نامشخص است.", "Unknown counters or status."),
    "ambiguous": ("تطبیق نشست قطعی نیست.", "Ambiguous session association."),
    "profile": (
        "کپی امن پروفایل تأیید نشد. پروفایل مشترک تغییر نکرد.",
        "Safe profile copy unverified. Shared profile unchanged.",
    ),
    "permission": ("مجوز کافی نیست.", "Permission denied."),
    "rejected": ("روتر درخواست را رد کرد.", "Router rejected request."),
    "verify": (
        "نتیجه کامل تأیید نشد. وضعیت تازه را بررسی کنید.",
        "Incomplete verification. Review current state.",
    ),
    "uncertain": (
        "نتیجه نامعلوم است. درخواست را تکرار نکنید.",
        "Outcome uncertain. Do not retry.",
    ),
    "database": ("وضعیت دفتر عملیات را بررسی کنید.", "Check operation journal."),
    "blocked": (
        "بازنشانی قبلی نامعلوم است. تا تأیید صفر بودن شمارنده‌ها و نبود نشست، ارسال مجدد مسدود است.",
        "Previous reset unresolved. Blocked until counters are zero and no session remains.",
    ),
    "empty": ("مصرف قابل بازنشانی تأیید نشد.", "No usage to reset was confirmed."),
    "reconciled": (
        "وضعیت صفر تأیید شد. درخواست مجدد ارسال نشد.",
        "Zero state confirmed. No new reset sent.",
    ),
    "busy": ("عملیات دیگری در جریان است.", "Another operation is running."),
    "successful": ("عملیات تأیید شد.", "Operation verified."),
    "failed": ("عملیات ناموفق بود.", "Operation failed."),
    "partial": ("نتیجه ناقص است.", "Partial result."),
    "network": ("ارتباط برقرار نشد.", "Network unavailable."),
}


def dialog(parent, title, text, ask=False):
    box = QMessageBox(parent)
    box.setLayoutDirection(parent.layoutDirection())
    box.setTextFormat(Qt.PlainText)
    box.setWindowTitle(title)
    box.setText(text)
    en = parent.en
    if ask:
        yes = box.addButton("Confirm" if en else "تأیید", QMessageBox.AcceptRole)
        no = box.addButton("Cancel" if en else "انصراف", QMessageBox.RejectRole)
        box.setDefaultButton(no)
    else:
        box.addButton("Close" if en else "بستن", QMessageBox.AcceptRole)
    box.exec()
    return ask and box.clickedButton() == yes


class Editor(QDialog):
    def __init__(self, parent, user, snapshot):
        super().__init__(parent)
        self.en = en = parent.en
        self.setLayoutDirection(Qt.LeftToRight if en else Qt.RightToLeft)
        self.user = user
        self.result_request = None
        self.setWindowTitle(
            ("Edit user" if user else "Add user")
            if en
            else ("ویرایش کاربر" if user else "افزودن کاربر")
        )
        layout = QFormLayout(self)
        self.fields = {}
        self.units = {}
        self.old = config(user) if user else {}
        labels = (
            "Username|New password|Server|Profile|Comment|Access|Total quota|Upload quota|Download quota|Cumulative uptime"
            if en
            else "نام کاربری|رمز جدید|سرور|پروفایل|توضیح|دسترسی|سهمیه کل|سهمیه آپلود|سهمیه دانلود|سقف کارکرد تجمعی"
        ).split("|")
        for key, label in zip(
            (
                "name",
                "password",
                "server",
                "profile",
                "comment",
                "disabled",
                *LIMITS,
                "limit-uptime",
            ),
            labels,
        ):
            value = self.old.get(key)
            if key in ("profile", "server", "disabled"):
                w = QComboBox()
                options = {
                    "profile": [p.name for p in snapshot.profiles],
                    "server": ["all", *snapshot.servers],
                    "disabled": ["false", "true"],
                }[key]
                if user and value not in options:
                    w.addItem(value or "—", value)
                for opt in options:
                    title = opt
                    if key == "disabled":
                        title = (
                            ("Enabled", "Disabled") if en else ("فعال", "غیرفعال")
                        )[int(opt == "true")]
                    w.addItem(title, opt)
                preferred = (
                    value
                    if user
                    else {"profile": "default", "server": "all", "disabled": "false"}[
                        key
                    ]
                )
                w.setCurrentIndex(max(0, w.findData(preferred)))
            else:
                w = QLineEdit()
                if value is not None:
                    w.setText(str(value) + ("s" if key == "limit-uptime" else ""))
                if key == "password":
                    w.setEchoMode(QLineEdit.Password)
                    if user:
                        w.setPlaceholderText(
                            "Blank preserves password" if en else "خالی یعنی بدون تغییر"
                        )
                if key == "limit-uptime":
                    w.setPlaceholderText("1d2h30m · 0s = ∞")
            self.fields[key] = w
            if key != "comment":
                w.setLayoutDirection(Qt.LeftToRight)
            if key in LIMITS:
                row = QHBoxLayout()
                unit = QComboBox()
                unit.addItems(["B", "GB", "GiB"])
                self.units[key] = unit
                row.addWidget(w)
                row.addWidget(unit)
                w.setPlaceholderText("0 = ∞")
                layout.addRow(label, row)
            else:
                layout.addRow(label, w)
        self.mode = QComboBox()
        self.mode.addItems(
            ["Use profile speed", "Dedicated limit", "Dedicated unlimited"]
            if en
            else ["سرعت پروفایل", "محدودیت اختصاصی", "نامحدود اختصاصی"]
        )
        layout.addRow("Speed" if en else "سرعت", self.mode)
        self.up = QLineEdit()
        self.down = QLineEdit()
        for w, label in [
            (self.up, "Upload" if en else "آپلود"),
            (self.down, "Download" if en else "دانلود"),
        ]:
            w.setPlaceholderText("2M")
            w.setLayoutDirection(Qt.LeftToRight)
            w.setEnabled(False)
            layout.addRow(label, w)
        self.mode.currentIndexChanged.connect(
            lambda i: [w.setEnabled(i == 1) for w in (self.up, self.down)]
        )
        self.info = QLabel()
        self.fields["profile"].currentIndexChanged.connect(
            lambda: self.describe(snapshot)
        )
        self.describe(snapshot)
        layout.addRow(self.info)
        layout.addRow(QLabel("1 GB = 10⁹ B   ·   1 GiB = 2³⁰ B   ·   0 = ∞"))
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Review" if en else "بررسی")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancel" if en else "انصراف")
        buttons.accepted.connect(self.review)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        self.setMinimumWidth(420)

    def describe(self, snapshot):
        p = next(
            (
                x
                for x in snapshot.profiles
                if x.name == self.fields["profile"].currentData()
            ),
            None,
        )
        self.info.setTextFormat(Qt.PlainText)
        self.info.setText(
            ("Profile timeout / speed" if self.en else "مهلت نشست پروفایل / سرعت")
            + "    "
            + ((p.timeout or "—") + " / " + (p.speed or "—") if p else "—")
        )

    def collect(self):
        values = {}
        for k, w in self.fields.items():
            v = w.currentData() if isinstance(w, QComboBox) else w.text()
            if k == "password" and not v and self.user:
                continue
            if k in LIMITS or k == "limit-uptime":
                if not v:
                    require(self.old.get(k) is None)
                    continue
                n = (
                    quantity(v, self.units[k].currentText())
                    if k in LIMITS
                    else duration(v)
                )
                require(n is not None)
                if n == self.old.get(k):
                    continue
                v = str(n) + ("s" if k == "limit-uptime" else "")
            if v != self.old.get(k):
                values[k] = v
        speed = "" if self.mode.currentIndex() == 2 else None
        if self.mode.currentIndex() == 1:
            speed = rate(self.up.text(), self.down.text())
        action = "edit" if self.user else "add"
        route(
            action,
            self.user.id if self.user else "",
            values
            if speed is None
            else {**values, "profile": self.fields["profile"].currentData()},
        )
        return Request(action, self.user, values, speed)

    def review(self):
        try:
            self.result_request = self.collect()
        except ConnectionFailure:
            dialog(self, self.windowTitle(), TEXT["invalid"][self.en])
            return
        self.fields["password"].clear()
        self.accept()


class WriteTask(QThread):
    review = Signal(object)

    def __init__(self, parent, req):
        super().__init__(parent)
        self.session = parent.session
        self.token = self.session.token
        self.router = self.session.router
        self.path = parent.store.path
        self.req = req
        self.answer = Event()
        self.accepted = False

    def confirm(self, target, req):
        self.review.emit(target)
        return self.answer.wait() and self.accepted

    def run(self):
        self.result = execute(
            self.path, self.session, self.token, self.router, self.req, self.confirm
        )
        self.req.values.pop("password", None)


class Manager(QObject):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.task = None
        self.busy = False
        for view in (w.users, w.sessions):
            view.table.selectionModel().selectionChanged.connect(self.update)
            for i, a in enumerate(view.actions_list):
                if i != 8:
                    a.triggered.connect(
                        lambda checked=False, v=view, k=i: self.start(v, k)
                    )

    def selected(self, view):
        rows = view.table.selectionModel().selectedRows()
        if len(rows) == 1 and view.snapshot:
            return find(
                view.snapshot.sessions if view.sessions else view.snapshot.users,
                rows[0].data(Qt.UserRole + 1),
            )

    def update(self):
        w = self.w
        m = w.monitor
        ready = bool(
            not self.busy
            and w.session
            and getattr(w.session, "token", None)
            and m.last
            and m.last.router == w.session.router
            and not m.error
            and not m.task
        )
        for v in m.views:
            u = self.selected(v)
            for i, a in enumerate(v.actions_list):
                if i == 8:
                    a.setEnabled(bool(w.session and not m.task and not self.busy))
                    continue
                enabled = ready and (i == 0 or bool(u))
                if v.sessions:
                    enabled = enabled and i == 5
                elif enabled and u:
                    if i == 3:
                        enabled = u.access != Access.ENABLED
                    if i == 4:
                        enabled = u.access != Access.DISABLED
                    if i == 5:
                        enabled = bool(u.sessions)
                reason = a.text()
                if not enabled:
                    if self.busy or m.task:
                        reason = (
                            "Wait for refresh or operation"
                            if w.en
                            else "تا پایان دریافت یا عملیات صبر کنید"
                        )
                    elif not ready:
                        reason = (
                            "Connect and refresh successfully first"
                            if w.en
                            else "ابتدا اتصال و دریافت موفق لازم است"
                        )
                    elif not u:
                        reason = "Select one row" if w.en else "یک ردیف انتخاب کنید"
                    elif i == 5:
                        reason = "No matched session" if w.en else "نشست مرتبط یافت نشد"
                    else:
                        reason = (
                            "Already in this state"
                            if w.en
                            else "حساب در همین وضعیت است"
                        )
                a.setToolTip(reason)
                if i == 6 and getattr(w.session, "native_api", False) is True:
                    enabled = False
                    a.setToolTip(
                        "API reset unverified"
                        if w.en
                        else "بازنشانی در API تأیید نشده است"
                    )
                a.setEnabled(enabled)
        w.buttons[1].setEnabled(bool(w.session and not self.busy))

    def start(self, v, i):
        w = self.w
        if (
            self.busy
            or v.snapshot is not w.monitor.last
            or not v.actions_list[i].isEnabled()
        ):
            return
        self.busy = True
        w.set_state(w.state)
        w.monitor.timer.stop()
        self.update()
        w.lang.setEnabled(False)
        u = self.selected(v)
        self.title = v.actions_list[i].text()
        action = ACTIONS[i]
        if i in (0, 1):
            editor = Editor(w, u if i else None, w.monitor.last)
            if getattr(w.session, "native_api", False) is True:
                editor.mode.setEnabled(False)
                editor.mode.setToolTip(
                    "API profile copy unverified"
                    if w.en
                    else "کپی پروفایل در API تأیید نشده است"
                )
            if not editor.exec():
                editor.fields["password"].clear()
                editor.deleteLater()
                self.release()
                return
            req = editor.result_request
            editor.deleteLater()
        else:
            if i == 5 and not v.sessions:
                items = [f"{s.id}  {s.server}  {s.ip}  {s.mac}" for s in u.sessions]
                picker = QInputDialog(w)
                picker.setLayoutDirection(w.layoutDirection())
                picker.setWindowTitle(self.title)
                picker.setLabelText("Session" if w.en else "نشست")
                picker.setComboBoxItems(items)
                picker.setOkButtonText("Review" if w.en else "بررسی")
                picker.setCancelButtonText("Cancel" if w.en else "انصراف")
                ok = picker.exec()
                choice = picker.textValue()
                picker.deleteLater()
                if not ok:
                    self.release()
                    return
                u = u.sessions[items.index(choice)]
            req = Request(action, u)
        self.task = WriteTask(w, req)
        self.task.review.connect(self.review)
        self.task.finished.connect(self.done)
        self.task.start()

    def review(self, target):
        task = self.sender()
        if task != self.task:
            return
        w = self.w
        en = w.en
        req = task.req
        name = (
            req.values.get("name", "")
            if not target
            else (target.user if req.action == "disconnect" else target.name)
        )
        lines = [
            self.title,
            f"{task.router.identity} · {task.router.host}:{task.router.port}",
            f"{name} · {target.id if target else ''}",
        ]
        if target and req.action != "disconnect":
            lines.append(
                ("Download / upload" if en else "دانلود / آپلود")
                + f"    {target.traffic.download if target.traffic.download is not None else '—'} / {target.traffic.upload if target.traffic.upload is not None else '—'} B"
            )
            lines.append(
                ("Cumulative uptime" if en else "کارکرد تجمعی")
                + "  "
                + elapsed(target.uptime)
            )
            lines.append(("Sessions" if en else "نشست‌ها") + f"  {len(target.sessions)}")
            lines.extend(
                f"{s.id} · {s.server} · {s.ip} · {s.mac} · {s.traffic.total if s.traffic.total is not None else '—'} B"
                for s in target.sessions
            )
        keys = ("name", "server", "profile", "disabled", *LIMITS, "limit-uptime")
        titles = (
            "Username|Server|Profile|Disabled|Total B|Upload B|Download B|Cumulative uptime"
            if en
            else "نام کاربری|سرور|پروفایل|غیرفعال|کل B|آپلود B|دانلود B|کارکرد تجمعی"
        ).split("|")
        for key, label in zip(keys, titles):
            if key in req.values:
                val = req.values[key]
                if key == "disabled":
                    val = (("No", "Yes") if en else ("خیر", "بله"))[int(val == "true")]
                if key in LIMITS and val == "0":
                    val = "∞"
                lines.append(f"{label}    ⁦{val}⁩")
        if req.action == "disconnect":
            lines.append(f"{target.server} · {target.ip} · {target.mac}")
        if req.action == "reset":
            lines.append(
                "Reset account traffic and uptime. Active counters may remain."
                if en
                else "مصرف و کارکرد حساب بازنشانی می‌شوند. شمارندهٔ نشست فعال ممکن است باقی بماند."
            )
        if req.action == "disable" or req.values.get("disabled") == "true":
            lines.append(
                "Existing sessions may remain."
                if en
                else "نشست‌های جاری ممکن است برقرار بمانند."
            )
        if req.action == "block":
            lines.append(
                "Disable and terminate the listed sessions."
                if en
                else "حساب غیرفعال و نشست‌های فهرست‌شده قطع می‌شوند."
            )
        if req.action == "edit" and low_quota(target, req.values):
            lines.append(
                "Warning! New quota below usage."
                if en
                else "هشدار! سهمیهٔ جدید از مصرف فعلی کمتر است."
            )
        if req.speed is not None:
            lines.append(
                (
                    "Copy profile · upload/download "
                    if en
                    else "کپی پروفایل · آپلود/دانلود "
                )
                + (req.speed or "∞")
            )
        if "password" in req.values:
            lines.append(
                "New password cannot be read back."
                if en
                else "رمز جدید قابل بازخوانی برای تأیید نیست."
            )
        task.accepted = dialog(w, self.title, "\n".join(lines), True)
        task.answer.set()

    def release(self):
        self.busy = False
        self.w.lang.setEnabled(True)
        self.w.set_state(self.w.state)
        self.update()
        self.w.monitor.schedule()

    def done(self):
        task = self.task
        result = task.result
        w = self.w
        m = w.monitor
        self.task = None
        if task.session is w.session and task.token == task.session.token:
            if result.snapshot:
                m.account_error = None
                m.last = result.snapshot
                m.error = None
                w.reports.committed()
                for v in m.views:
                    v.render(m.last)
            elif result.outcome != "cancelled":
                m.error = "response"
            m.report()
            if result.outcome != "cancelled":
                from desktop_messages import ERRORS

                messages = {**ERRORS, **TEXT}
                text = messages[result.outcome][w.en]
                if result.error == "accepted":
                    text = messages["accepted"][w.en]
                elif result.error and result.error != result.outcome:
                    text += "\n" + messages.get(result.error, TEXT["verify"])[w.en]
                if task.req.speed is not None and result.outcome != "successful":
                    text += "\n" + (
                        "A separate profile may remain."
                        if w.en
                        else "ممکن است پروفایل اختصاصی باقی مانده باشد."
                    )
                dialog(w, self.title, text)
        task.deleteLater()
        self.release()
        if m.error:
            m.refresh()
