from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..ai_model import CampusAI
from ..config import ROLES, STAFF
from .login import LoginPage
from .pages import (AIPage, DashboardPage, DecisionPage, NewTicketPage, StatsPage, TicketPage, TicketsPage,
                    UsersPage)
from .widgets import ToastMixin, initials, label

NAV = [
    ("index", "Главная", DashboardPage, False),
    ("new", "Создать заявку", NewTicketPage, False),
    ("tickets", "Все заявки", TicketsPage, False),
    ("stats", "Статистика", StatsPage, False),
    ("decision", "Анализ решений", DecisionPage, True),
    ("ai", "ИИ-аналитика", AIPage, True),
    ("users", "Пользователи", UsersPage, True),
]


class Context:

    def __init__(self, window, db):
        self.window, self.db = window, db
        self.ai = CampusAI(db)
        self.user = None

    @property
    def is_staff(self):
        return self.user is not None and self.user["role"] in STAFF

    def go(self, key, **kw):
        self.window.go(key, **kw)

    def toast(self, text, sub="", bad=False):
        self.window.toast(text, sub, bad)

    def error(self, text):
        QMessageBox.warning(self.window, "Campus Help", text)

    def confirm(self, text, title="Подтверждение", ok="Удалить"):
        box = QMessageBox(self.window)
        box.setWindowTitle(title)
        box.setText(text)
        box.setIcon(QMessageBox.Warning)
        yes = box.addButton(ok, QMessageBox.AcceptRole)
        yes.setProperty("kind", "bad")
        no = box.addButton("Отмена", QMessageBox.RejectRole)
        no.setProperty("kind", "sec")
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is yes

    def refresh_user(self):
        if self.user is not None:
            self.user = self.db.get_user(self.user["id"])


class MainWindow(ToastMixin, QMainWindow):
    def __init__(self, db):
        super().__init__()
        self.setWindowTitle("Campus Help — заявки кампуса")
        self.resize(1320, 840)
        self.setMinimumSize(QSize(1100, 700))
        self.ctx = Context(self, db)
        self.root = QStackedWidget()
        self.setCentralWidget(self.root)
        self.login = LoginPage(db)
        self.login.logged_in.connect(self.on_login)
        self.root.addWidget(self.login)
        self.shell = None
        self.poll = QTimer(self)
        self.poll.setInterval(5000)
        self.poll.timeout.connect(self.show_notifications)

    def on_login(self, user):
        self.ctx.user = user
        if self.shell is not None:
            self.root.removeWidget(self.shell)
            self.shell.deleteLater()
        self.shell = self.build_shell()
        self.root.addWidget(self.shell)
        self.root.setCurrentWidget(self.shell)
        self.go("index")
        self.poll.start()

    def logout(self):
        self.poll.stop()
        self.ctx.user = None
        self.login.reset()
        self.root.setCurrentWidget(self.login)

    def build_shell(self):
        u = self.ctx.user
        shell = QWidget()
        lay = QHBoxLayout(shell)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        sb = QFrame()
        sb.setObjectName("Sidebar")
        sb.setFixedWidth(240)
        sl = QVBoxLayout(sb)
        sl.setContentsMargins(20, 20, 20, 20)
        sl.setSpacing(6)
        logo = QHBoxLayout()
        logo.setSpacing(10)
        mk = QLabel("C")
        mk.setObjectName("LogoMark")
        mk.setFixedSize(32, 32)
        mk.setAlignment(Qt.AlignCenter)
        logo.addWidget(mk)
        logo.addWidget(label("Campus Help", "Logo"))
        logo.addStretch()
        sl.addLayout(logo)
        sl.addSpacing(18)

        self.pages, self.nav = {}, {}
        self.stack = QStackedWidget()
        self.stack.setObjectName("Content")
        group = QButtonGroup(shell)
        group.setExclusive(True)
        staff = u["role"] in STAFF
        for key, text, cls, staff_only in NAV:
            if staff_only and not staff:
                continue
            b = QPushButton("●   " + text)
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            group.addButton(b)
            sl.addWidget(b)
            self.nav[key] = b
            page = cls(self.ctx)
            self.pages[key] = page
            self.stack.addWidget(page)
        self.pages["ticket"] = TicketPage(self.ctx)
        self.stack.addWidget(self.pages["ticket"])
        sl.addStretch()

        usr = QHBoxLayout()
        usr.setSpacing(10)
        av = QLabel(initials(u["full_name"]))
        av.setObjectName("Avatar")
        av.setFixedSize(36, 36)
        av.setAlignment(Qt.AlignCenter)
        usr.addWidget(av)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(u["short"], "UserName"))
        col.addWidget(label(ROLES[u["role"]], "UserRole"))
        usr.addLayout(col)
        usr.addStretch()
        sl.addLayout(usr)
        out = QPushButton("Выйти")
        out.setObjectName("Logout")
        out.setCursor(Qt.PointingHandCursor)
        out.clicked.connect(self.logout)
        sl.addWidget(out)

        lay.addWidget(sb)
        lay.addWidget(self.stack, 1)
        for cb in shell.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        return shell

    def go(self, key, **kw):
        if key not in self.pages:
            return
        page = self.pages[key]
        nav_key = "tickets" if key == "ticket" else key
        if nav_key in self.nav:
            self.nav[nav_key].setChecked(True)
        try:
            page.refresh(**kw)
        except Exception as e:
            self.toast("Ошибка при открытии страницы", str(e)[:80], bad=True)
            raise
        page.verticalScrollBar().setValue(0)
        self.stack.setCurrentWidget(page)
        self.show_notifications()

    def show_notifications(self):
        if self.ctx.user is None:
            return
        for n in self.ctx.db.pop_notifications(self.ctx.user["id"]):
            self.toast(n["text"], n["sub"] or "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.layout_toasts()
