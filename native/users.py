from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtGui import QStandardItemModel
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
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.bar = QToolBar()
        layout.addWidget(self.bar)
        self.actions_list = [self.bar.addAction(str(i)) for i in range(8)]
        for a in self.actions_list:
            a.setEnabled(False)
        self.search = QLineEdit()
        self.status = QComboBox()
        self.bar.addSeparator()
        self.bar.addWidget(self.search)
        self.bar.addWidget(self.status)
        self.table = QTableView()
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setEditTriggers(QTableView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.model = QStandardItemModel(0, 15, self)
        self.proxy = UserFilter(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.UserRole)
        self.table.setModel(self.proxy)
        self.technical = Technical(self.table)
        for column in range(4, 15):
            self.table.setItemDelegateForColumn(column, self.technical)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionsMovable(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        layout.addWidget(self.table)
        self.search.textChanged.connect(self.apply)
        self.status.currentIndexChanged.connect(self.apply)

    def apply(self):
        self.proxy.search = self.search.text().casefold()
        self.proxy.online = max(0, self.status.currentIndex())
        self.proxy.invalidate()

    def menu(self, pos):
        menu = QMenu(self)
        menu.addActions(self.actions_list)
        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def translate(self, en):
        headers = (
            "Username|Profile|Online status|Access status|IP address|MAC address|Download|Upload|Total|Traffic limit|Remaining traffic|Usage %|Speed limit|Session duration|Last seen"
            if en
            else "نام کاربری|پروفایل|وضعیت اتصال|وضعیت دسترسی|نشانی IP|نشانی MAC|دانلود|آپلود|مجموع|سقف ترافیک|ترافیک باقی‌مانده|درصد مصرف|سقف سرعت|مدت نشست|آخرین مشاهده"
        )
        self.model.setHorizontalHeaderLabels(headers.split("|"))
        self.table.resizeColumnsToContents()
        labels = (
            "Add|Edit|Delete|Enable|Disable|Disconnect session|Reset usage|Refresh"
            if en
            else "افزودن|ویرایش|حذف|فعال‌سازی|غیرفعال‌سازی|قطع نشست|صفر کردن مصرف|بازخوانی"
        )
        for a, label in zip(self.actions_list, labels.split("|")):
            a.setText(label)
            a.setToolTip("Unavailable in Phase 01" if en else "در فاز ۰۱ در دسترس نیست")
        self.search.setPlaceholderText("Search users" if en else "جست‌وجوی کاربران")
        index = max(0, self.status.currentIndex())
        self.status.clear()
        self.status.addItems(
            ["All", "Online", "Offline"] if en else ["همه", "آنلاین", "آفلاین"]
        )
        self.status.setCurrentIndex(index)
