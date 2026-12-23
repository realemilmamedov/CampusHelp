import csv
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QSizePolicy, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget)

from ...config import UPLOAD_DIR, MONTHS, ROLES, SLA_DAYS, STATUS_COLORS
from ...database import PermissionDenied, ValidationError, remove_file
from ..widgets import (BarChart, Card, Page, StackedBar, StatCard, badge_cell, button, cell, dmyhm, field,
                       fit_table_height, hbox, label, legend_row, make_table)


def plural_days(x):
    if abs(x - round(x)) > 0.05:
        return "дня"
    n = int(round(x))
    if 11 <= n % 100 <= 14:
        return "дней"
    return {1: "день", 2: "дня", 3: "дня", 4: "дня"}.get(n % 10, "дней")


class StatsPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.period = QComboBox()
        self.period.setFixedWidth(180)
        self.period.currentIndexChanged.connect(lambda: self.load())
        self.header("Статистика", "Сводка по заявкам", self.period, button("Экспорт CSV", "sec", self.export))
        self.cards = [StatCard("Всего заявок"), StatCard("Среднее время решения", color="#2563EB"),
                      StatCard("Решено", color="#15803D"), StatCard(f"Просрочено (более {SLA_DAYS} дн.)", color="#B91C1C")]
        for c in self.cards[1:]:
            c.value.setStyleSheet(c.value.styleSheet() + "font-size:30px;")
        self.body.addLayout(hbox(*self.cards))
        left = Card("Заявки по категориям", pad=24, spacing=14)
        self.bars = BarChart(label_w=96)
        left.add(self.bars)
        left.lay.addStretch()
        right = Card("Распределение по статусам", pad=24, spacing=14)
        self.stack = StackedBar(colors=STATUS_COLORS)
        right.add(self.stack)
        self.legend = {}
        for s, color in STATUS_COLORS.items():
            row, v = legend_row(color, s, "0")
            right.add(row)
            self.legend[s] = v
        self.top = label("", "Note", wrap=True)
        right.add(self.top)
        right.lay.addStretch()
        for c in (left, right):
            c.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        self.body.addLayout(row)
        self.body.addStretch()

    def refresh(self, **kw):
        months = self.ctx.db.months()
        self.period.blockSignals(True)
        cur = self.period.currentData()
        self.period.clear()
        for m in months:
            self.period.addItem(f"{MONTHS[int(m[5:7])]} {m[:4]}", m)
        self.period.addItem("Всё время", "all")
        idx = self.period.findData(cur) if cur else 0
        self.period.setCurrentIndex(max(idx, 0))
        self.period.blockSignals(False)
        self.load()

    def load(self):
        period = self.period.currentData() or "all"
        s = self.ctx.db.stats(period)
        self.sub.setText(f"Сводка по заявкам · {self.period.currentText().lower()}")
        avg = s["avg_days"]
        self.cards[0].set(s["total"])
        self.cards[1].set(f"{avg:.1f}".replace(".", ",") + " " + plural_days(avg) if avg is not None else "—")
        self.cards[2].set(f"{s['solved_pct']}%")
        self.cards[3].set(s["overdue"])
        self.bars.set_items(s["by_cat"])
        self.stack.set_parts(s["by_status"])
        for st, v in s["by_status"]:
            self.legend[st].setText(str(v))
        top = ", ".join(f"{c} ({n})" for c, n in s["by_cat"][:3])
        self.top.setText(f"Больше всего заявок: {top}" if top else "Нет данных за выбранный период")

    def export(self):
        period = self.period.currentData() or "all"
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", f"campus_help_{period}.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["ID", "Заголовок", "Категория", "Место", "Статус", "Приоритет", "Автор", "Исполнитель",
                            "Создана", "Решена"])
                for r in self.ctx.db.tickets_for_period(period):
                    w.writerow([r["id"], r["title"], r["category"], r["location"], r["status"], r["priority"],
                                r["author_name"], r["exec_name"] or "", dmyhm(r["created_at"]),
                                dmyhm(r["resolved_at"])])
        except OSError as e:
            return self.ctx.error(f"Не удалось сохранить файл: {e}")
        self.ctx.toast("Отчёт сохранён", path)


ROLE_BADGE = {"rector": "h", "admin": "n", "executor": "w", "user": "l"}


class UserDialog(QDialog):
    def __init__(self, parent, ctx, user=None):
        super().__init__(parent)
        self.ctx, self.user = ctx, user
        self.setWindowTitle("Изменить пользователя" if user else "Новый пользователь")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)
        lay.addWidget(label(self.windowTitle(), "AuthTitle"))
        self.error = label("", "Error", wrap=True)
        self.error.hide()
        lay.addWidget(self.error)
        self.full = QLineEdit(user["full_name"] if user else "")
        self.full.setPlaceholderText("Фамилия Имя")
        self.login = QLineEdit(user["login"] if user else "")
        self.login.setPlaceholderText("login")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("оставьте пустым, чтобы не менять" if user else "от 4 символов")
        self.role = QComboBox()
        for k, v in ROLES.items():
            self.role.addItem(v, k)
        self.role.setCurrentIndex(self.role.findData(user["role"] if user else "user"))
        self.dept = QLineEdit(user["dept"] or "" if user else "")
        self.dept.setPlaceholderText("IT, АХЧ, Сантехника, Электрика…")
        self.dept.setMaxLength(40)
        self.self_edit = bool(user) and user["id"] == ctx.user["id"]
        if self.self_edit:
            self.role.setEnabled(False)
            self.role.setToolTip("Свою роль изменить нельзя")
        lay.addWidget(field("ФИО *", self.full))
        lay.addWidget(field("Логин *", self.login))
        lay.addWidget(field("Пароль" + ("" if user else " *"), self.pw))
        lay.addLayout(hbox(field("Роль", self.role), field("Отдел (для исполнителя)", self.dept)))
        self.role.currentIndexChanged.connect(self.sync)
        self.sync()
        acts = QHBoxLayout()
        acts.addStretch()
        acts.addWidget(button("Отмена", "sec", self.reject))
        acts.addWidget(button("Сохранить", slot=self.save))
        lay.addLayout(acts)

    def sync(self):
        self.dept.setEnabled(self.role.currentData() == "executor")

    def save(self):
        db, actor = self.ctx.db, self.ctx.user
        args = (self.full.text(), self.login.text(), self.pw.text(), self.role.currentData(), self.dept.text())
        try:
            if self.user:
                db.update_user(actor, self.user["id"], *args)
            else:
                db.create_user(actor, *args)
        except (ValidationError, PermissionDenied) as e:
            self.error.setText(str(e))
            self.error.show()
            return
        self.accept()


class UsersPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("Пользователи", "Добавление, изменение и удаление учётных записей, выдача ролей",
                    button("+ Добавить пользователя", slot=self.add))
        f = Card(pad=16)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Поиск по ФИО, логину или отделу…")
        self.q.setClearButtonEnabled(True)
        self.q.textChanged.connect(self.load)
        self.role_f = QComboBox()
        self.role_f.addItem("Все роли", "")
        for k, v in ROLES.items():
            self.role_f.addItem(v, k)
        self.role_f.setFixedWidth(180)
        self.role_f.currentIndexChanged.connect(self.load)
        row.addWidget(self.q, 1)
        row.addWidget(self.role_f)
        row.addWidget(button("Сбросить", "sec", lambda: (self.q.clear(), self.role_f.setCurrentIndex(0))))
        f.add(row)
        self.body.addWidget(f)
        card = Card(pad=0, spacing=0)
        self.table = make_table(["ФИО", "Логин", "Роль", "Отдел", "Заявок", "Действия"],
                                widths={2: 150, 4: 80, 5: 220}, stretch_col=0)
        card.add(self.table)
        self.body.addWidget(card)
        self.count = label("", "Note", wrap=True)
        self.body.addWidget(self.count)
        self.body.addWidget(label("Администратор и ректор имеют полный доступ: могут добавлять, изменять и удалять "
                                  "пользователей и управлять всеми заявками. Роль «Исполнитель» позволяет "
                                  "назначать человека на заявки; при снятии роли незакрытые заявки теряют "
                                  "исполнителя. При удалении пользователя удаляются и его заявки. Свою роль "
                                  "изменить и свою учётную запись удалить нельзя.", "Note", wrap=True))
        self.body.addStretch()

    def refresh(self, **kw):
        self.load()

    def load(self):
        rows = self.ctx.db.list_users(self.q.text())
        role = self.role_f.currentData()
        if role:
            rows = [r for r in rows if r["role"] == role]
        t = self.table
        t.clearSpans()
        t.setRowCount(len(rows))
        me = self.ctx.user["id"]
        for i, u in enumerate(rows):
            name = u["full_name"] + ("  (вы)" if u["id"] == me else "")
            t.setItem(i, 0, cell(name, bold=True))
            t.setItem(i, 1, cell(u["login"]))
            t.setCellWidget(i, 2, badge_cell(ROLES[u["role"]], ROLE_BADGE[u["role"]]))
            t.setItem(i, 3, cell(u["dept"] or "—", color="#64748B" if not u["dept"] else None))
            t.setItem(i, 4, cell(u["n"]))
            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(6, 0, 6, 0)
            bl.setSpacing(8)
            bl.addWidget(button("Изменить", "smallsec", lambda _=False, uid=u["id"]: self.edit(uid)))
            d = button("Удалить", "smallbad", lambda _=False, uid=u["id"]: self.delete(uid))
            d.setEnabled(u["id"] != me)
            if u["id"] == me:
                d.setToolTip("Нельзя удалить свою учётную запись")
            bl.addWidget(d)
            bl.addStretch()
            t.setCellWidget(i, 5, box)
        if not rows:
            t.setRowCount(1)
            t.setSpan(0, 0, 1, t.columnCount())
            t.setItem(0, 0, cell("Никого не найдено", color="#64748B", align=Qt.AlignCenter))
            t.setRowHeight(0, 80)
        fit_table_height(t)
        self.count.setText(f"Найдено: {len(rows)}")

    def add(self):
        if UserDialog(self, self.ctx).exec():
            self.ctx.toast("Пользователь добавлен", "Он может войти со своим логином и паролем")
            self.load()

    def edit(self, uid):
        u = self.ctx.db.get_user(uid)
        if u is None:
            return self.load()
        if UserDialog(self, self.ctx, u).exec():
            self.ctx.refresh_user()
            self.ctx.toast("Данные сохранены", u["full_name"])
            self.load()

    def delete(self, uid):
        u = self.ctx.db.get_user(uid)
        if u is None:
            return self.load()
        n = self.ctx.db.one("SELECT COUNT(*) FROM tickets WHERE author_id=?", (uid,))[0]
        extra = f"\n\nВместе с ним будут удалены его заявки ({n} шт.) и комментарии." if n else ""
        if not self.ctx.confirm(f"Удалить пользователя «{u['full_name']}» ({ROLES[u['role']].lower()})?{extra}"):
            return
        try:
            photos = self.ctx.db.delete_user(self.ctx.user, uid)
            for ph in photos:
                remove_file(os.path.join(UPLOAD_DIR, ph))
        except (ValidationError, PermissionDenied) as e:
            return self.ctx.error(str(e))
        self.ctx.toast("Пользователь удалён", u["full_name"])
        self.load()
