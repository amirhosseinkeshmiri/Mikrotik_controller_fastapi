from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton, QLabel
from display import recorded, size, user_cells, session_cells, UNKNOWN, elapsed
from PySide6.QtWidgets import (
    QComboBox,
    QLineEdit,
    QMenu,
    QTableView,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QStyledItemDelegate,
)


class UserFilter(QSortFilterProxyModel):
    search = ""
    online = 0

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        status = model.index(row, 2, parent).data(Qt.UserRole)
        if self.online and status != (self.online == 1):
            return False
        return not self.search or any(
            self.search in str(model.index(row, i, parent).data() or "").casefold()
            for i in range(model.columnCount())
        )


class Technical(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.direction = Qt.LeftToRight


class Users(QWidget):
    def __init__(self, sessions=False):
        self.sessions = sessions
        self.persian = True
        self.snapshot = None
        self.dialog = None
        super().__init__()
        layout = QVBoxLayout(self)
        self.bar = QToolBar()
        layout.addWidget(self.bar)
        self.actions_list = [self.bar.addAction(str(i)) for i in range(9)]
        for a in self.actions_list:
            a.setEnabled(False)
        self.search = QLineEdit()
        self.status = QComboBox()
        self.bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.filters = QToolBar()
        layout.addWidget(self.filters)
        self.columns = QPushButton()
        self.columns.clicked.connect(self.choose_columns)
        self.filters.addWidget(self.columns)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        for i, a in enumerate(self.actions_list):
            a.setVisible(not sessions or i in (5, 8))
        self.filters.addWidget(self.search)
        self.status_action = self.filters.addWidget(self.status)
        self.status_action.setVisible(not sessions)
        self.table = QTableView()
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setEditTriggers(QTableView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.model = QStandardItemModel(0, 11 if sessions else 23, self)
        self.proxy = UserFilter(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.UserRole)
        self.table.setModel(self.proxy)
        self.technical = Technical(self.table)
        for column in range(self.model.columnCount()):
            if not sessions and column in (2, 3, 22):
                continue
            self.table.setItemDelegateForColumn(column, self.technical)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, Qt.AscendingOrder)
        if not sessions:
            for i in range(self.model.columnCount()):
                self.table.setColumnHidden(i,i not in (0,1,2,3,6,7,8,19))
            self.table.doubleClicked.connect(self.edit_selected)
        self.table.horizontalHeader().setSectionsMovable(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        layout.addWidget(self.table)
        self.search.textChanged.connect(self.apply)
        self.status.currentIndexChanged.connect(self.apply)

    def edit_selected(self, index):
        from PySide6.QtCore import QItemSelectionModel
        self.table.selectionModel().setCurrentIndex(index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        if self.actions_list[1].isEnabled():
            self.actions_list[1].trigger()
        else:
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(self.table.mapToGlobal(self.table.visualRect(index).center()), self.actions_list[1].toolTip())

    def apply(self):
        self.proxy.search = self.search.text().casefold()
        self.proxy.online = max(0, self.status.currentIndex())
        self.proxy.invalidate()

    def menu(self, pos):
        menu = QMenu(self)
        index = self.table.indexAt(pos)
        if index.isValid():
            self.table.setCurrentIndex(index)
        else:
            self.table.clearSelection()
        menu.addActions(self.actions_list)
        if index.isValid() and not self.sessions:
            menu.addAction("Details" if self.en else "جزئیات", lambda: self.details(index))
        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def choose_columns(self):
        menu = QMenu(self)
        for i in range(self.model.columnCount()):
            action = menu.addAction(self.model.headerData(i, Qt.Horizontal))
            action.setCheckable(True)
            action.setChecked(not self.table.isColumnHidden(i))
            action.setEnabled(i != 0)
            action.toggled.connect(
                lambda checked, col=i: self.table.setColumnHidden(col, not checked)
            )
        menu.exec(self.columns.mapToGlobal(self.columns.rect().bottomLeft()))
        menu.deleteLater()

    def details(self, index):
        if not self.snapshot:
            return
        self.detail_id = index.siblingAtColumn(0).data(Qt.UserRole + 1)
        self.dialog = QDialog(self)
        self.dialog.setWindowTitle("Account details" if self.en else "جزئیات حساب")
        self.dialog.resize(680, 520)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        QVBoxLayout(self.dialog).addWidget(self.text)
        self.update_detail()
        self.dialog.exec()
        self.dialog.deleteLater()
        self.dialog = None

    def update_detail(self):
        if not self.dialog:
            return
        u = (
            next((x for x in self.snapshot.users if x.id == self.detail_id), None)
            if self.snapshot
            else None
        )
        if not u:
            self.dialog.reject()
            return
        lines = [self.summary.text()]
        for i, v in enumerate(user_cells(u, self.stamp, self.en)[0]):
            lines.append(f"{self.model.headerData(i, Qt.Horizontal)}    ⁦{v or UNKNOWN}⁩")
        lines.append(
            ("Uptime limit" if self.en else "سقف زمان کارکرد")
            + "    "
            + ("∞" if u.limits.uptime == 0 else elapsed(u.limits.uptime))
        )
        history = (self.snapshot.history or {}).get(u.id)
        cells, _ = recorded(history, self.en, self.persian)
        for i, v in enumerate(cells, 16):
            lines.append(f"{self.model.headerData(i, Qt.Horizontal)}    {v}")
        if history:
            lines.append(
                (
                    "First counters (excluded)  "
                    if self.en
                    else "مبنای اولیه (خارج از مصرف ثبت‌شده)  "
                )
                + size(history.baseline)
            )
        lines.append(
            "Account and live session changes are reconciled. Cross-day bytes are not assigned to a day. Missing usage is unknown."
            if self.en
            else "تغییرات حساب و نشست تطبیق داده می‌شوند. مصرف بین چند روز به روز خاصی نسبت داده نمی‌شود. مصرف در بازه‌های نامعلوم قابل تعیین نیست."
        )
        lines.append("Active sessions" if self.en else "نشست‌های فعال")
        for session in u.sessions:
            lines.append(
                "  ·  ".join(
                    f"{h} ⁦{v or UNKNOWN}⁩"
                    for h, v in zip(session_headers(self.en), session_cells(session)[0])
                )
            )
        self.text.setPlainText("\n".join(lines))

    def render(self, snapshot):
        previous = self.snapshot
        self.snapshot = snapshot
        model = self.model
        view = self.table
        selected = {
            x.data(Qt.UserRole + 1) for x in view.selectionModel().selectedRows()
        }
        bars = [view.verticalScrollBar(), view.horizontalScrollBar()]
        positions = [b.value() for b in bars]
        view.setUpdatesEnabled(False)
        self.proxy.setDynamicSortFilter(False)
        try:
            records = (
                ()
                if not snapshot
                else (snapshot.sessions if self.sessions else snapshot.users)
            )
            self.stamp = (
                snapshot.observed.strftime("%Y-%m-%d %H:%M:%S UTC") if snapshot else ""
            )
            model.setRowCount(len(records))
            for i, record in enumerate(records):
                if previous and previous is not snapshot:
                    old = previous.sessions if self.sessions else previous.users
                    if (
                        i < len(old)
                        and old[i] == record
                        and previous.servers == snapshot.servers
                        and (
                            self.sessions
                            or (previous.history or {}).get(record.id)
                            == (snapshot.history or {}).get(record.id)
                        )
                    ):
                        if not self.sessions:
                            item = model.item(i, 14)
                            item.setText(self.stamp)
                            item.setData(self.stamp, Qt.UserRole)
                            item.setToolTip(self.stamp)
                        continue
                cells, numeric = (
                    session_cells(record)
                    if self.sessions
                    else user_cells(record, self.stamp, self.en)
                )
                if not self.sessions:
                    extra, sort_keys = recorded(
                        (snapshot.history or {}).get(record.id), self.en, self.persian
                    )
                    cells.extend(extra)
                    numeric.update(sort_keys)
                for j, v in enumerate(cells):
                    val = v or UNKNOWN
                    sort = numeric.get(j, val)
                    if type(sort) is int:
                        sort = f"{sort:021d}"
                    item = model.item(i, j)
                    if item is None:
                        item = QStandardItem()
                        model.setItem(i, j, item)
                    if item.text() != val:
                        item.setText(val)
                    item.setData(sort, Qt.UserRole)
                    if j == 0:
                        item.setData(record.id, Qt.UserRole + 1)
                    if (
                        j
                        in (
                            (7, 8, 9)
                            if self.sessions
                            else (6, 7, 8, 16, 17, 18, 19, 20)
                        )
                        and numeric.get(j) is not None
                    ):
                        item.setToolTip(f"{numeric[j]} B")
                    else:
                        item.setToolTip(
                            ", ".join(snapshot.servers)
                            if j == 15 and val == "all" and snapshot.servers
                            else val
                        )
            self.proxy.setDynamicSortFilter(True)
            self.proxy.invalidate()
            view.clearSelection()
            from PySide6.QtCore import QItemSelectionModel

            for i in range(self.proxy.rowCount()):
                index = self.proxy.index(i, 0)
                if index.data(Qt.UserRole + 1) in selected:
                    view.selectionModel().select(
                        index, QItemSelectionModel.Select | QItemSelectionModel.Rows
                    )
            for b, n in zip(bars, positions):
                b.setValue(n)
        finally:
            view.setUpdatesEnabled(True)
        self.update_detail()

    def translate(self, en):
        self.en = en
        self.columns.setText("Columns" if en else "ستون‌ها")
        headers = (
            "Username|Profile|Online status|Access status|IP address|MAC address|Router download|Router upload|Router total|Traffic limit|Remaining traffic|Usage %|Speed limit|Session duration|Observed (UTC)|Server|Recorded today|Gregorian month|Persian month|Recorded total|Unallocated to day|Accounting observation|Coverage"
            if en
            else "نام کاربری|پروفایل|وضعیت اتصال|وضعیت دسترسی|نشانی IP|نشانی MAC|دانلود روتر|آپلود روتر|مجموع روتر|سقف ترافیک|ترافیک باقی‌مانده|درصد مصرف|سقف سرعت|مدت نشست|زمان مشاهده (UTC)|سرور|ثبت‌شده امروز|ماه میلادی|ماه شمسی|کل ثبت‌شده|بدون انتساب روزانه|مشاهدهٔ حسابداری|پوشش"
        )
        self.model.setHorizontalHeaderLabels(
            session_headers(en) if self.sessions else headers.split("|")
        )
        if not getattr(self,"sized",False):
            self.initial_widths()
            self.sized=True
        self.translate_actions(en)

    def initial_widths(self):
        self.table.resizeColumnsToContents()
        for i in range(self.model.columnCount()):
            self.table.setColumnWidth(i, max(self.table.columnWidth(i), 125))
        if not self.sessions:
            for i in (9, 10, 11):
                self.table.setColumnWidth(i, 300)
            self.table.setColumnWidth(14, 195)
            self.table.setColumnWidth(21, 270)
            self.table.setColumnWidth(22, 210)

    def translate_actions(self,en):
        labels = (
            "Add user|Edit user|Delete|Enable|Disable|Disconnect session|Reset usage|Disable + disconnect|Refresh"
            if en
            else "افزودن کاربر|ویرایش کاربر|حذف|فعال‌سازی|غیرفعال‌سازی|قطع نشست|صفر کردن مصرف|غیرفعال‌سازی و قطع|بازخوانی"
        )
        for a, label in zip(self.actions_list, labels.split("|")):
            a.setText(label)
            a.setToolTip(label)

        self.search.setPlaceholderText("Search users" if en else "جست‌وجوی کاربران")
        index = max(0, self.status.currentIndex())
        self.status.clear()
        self.status.addItems(
            ["All", "Online", "Offline"] if en else ["همه", "آنلاین", "آفلاین"]
        )
        self.status.setCurrentIndex(index)

        if self.snapshot:
            self.render(self.snapshot)


def session_headers(en):
    return (
        "Username|Session ID|Server|IP address|MAC address|Uptime|Idle time|Download|Upload|Session total|Time left"
        if en
        else "نام کاربری|شناسه نشست|سرور|نشانی IP|نشانی MAC|مدت نشست|زمان بیکاری|دانلود|آپلود|مجموع نشست|زمان باقی‌مانده"
    ).split("|")
