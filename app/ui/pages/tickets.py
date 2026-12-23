import os
import shutil
import uuid

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QVBoxLayout, QWidget)

from ...config import (ALLOWED_EXT, CATEGORIES, MAX_PHOTO_MB, PRIORITIES, ROLES, STATUSES, UPLOAD_DIR, PER_PAGE)
from ...database import PermissionDenied, ValidationError, executor_label, remove_file
from ...decision import choose_executor, explain_topsis
from ..widgets import (Card, Page, StatCard, badge, badge_cell, button, cell, clear_layout, dmy, dmyhm, field,
                       fit_table_height, hbox, label, link, make_table)

TICKET_HEADERS = ["ID", "Заголовок", "Категория", "Место", "Статус", "Приоритет", "Дата"]


def fill_tickets(table, rows, ctx):
    table.setRowCount(0)
    if not rows:
        table.setRowCount(1)
        table.setSpan(0, 0, 1, table.columnCount())
        table.setItem(0, 0, cell("Заявок не найдено", color="#64748B", align=Qt.AlignCenter))
        table.setRowHeight(0, 80)
        fit_table_height(table)
        return
    table.clearSpans()
    table.setRowCount(len(rows))
    for i, r in enumerate(rows):
        table.setItem(i, 0, cell(r["id"], data=r["id"]))
        table.setItem(i, 1, cell(r["title"], bold=True, data=r["id"]))
        table.setItem(i, 2, cell(r["category"]))
        table.setItem(i, 3, cell(r["location"]))
        table.setCellWidget(i, 4, badge_cell(r["status"]))
        table.setCellWidget(i, 5, badge_cell(r["priority"]))
        table.setItem(i, 6, cell(dmy(r["created_at"])))
    fit_table_height(table)


def tickets_table(ctx):
    t = make_table(TICKET_HEADERS, widths={0: 60, 4: 120, 5: 120, 6: 110}, stretch_col=1)
    t.setCursor(Qt.PointingHandCursor)

    def open_row(row, _col):
        it = t.item(row, 0)
        if it and it.data(Qt.UserRole):
            ctx.go("ticket", tid=int(it.data(Qt.UserRole)))
    t.cellClicked.connect(open_row)
    t.setToolTip("Нажмите на строку, чтобы открыть заявку")
    return t


def save_photo(path):
    if not path:
        return None
    ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if ext not in ALLOWED_EXT:
        raise ValidationError("Фото должно быть в формате JPG, PNG, GIF или WEBP")
    if os.path.getsize(path) > MAX_PHOTO_MB * 1024 * 1024:
        raise ValidationError(f"Файл слишком большой (максимум {MAX_PHOTO_MB} МБ)")
    if QPixmap(path).isNull():
        raise ValidationError("Не удалось открыть изображение — файл повреждён?")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    shutil.copyfile(path, os.path.join(UPLOAD_DIR, name))
    return name


def pick_photo(parent):
    path, _ = QFileDialog.getOpenFileName(parent, "Выберите фото", "", "Изображения (*.png *.jpg *.jpeg *.gif *.webp)")
    return path


class DashboardPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("Главная", "", button("+ Новая заявка", slot=lambda: ctx.go("new")))
        self.cards = [StatCard("Всего заявок"), StatCard("Новые", color="#1D4ED8"),
                      StatCard("В работе", color="#B45309"), StatCard("Решены", color="#15803D")]
        self.body.addLayout(hbox(*self.cards))
        self.recs_card = Card("Рекомендации ИИ", spacing=10)
        self.recs_box = QVBoxLayout()
        self.recs_box.setSpacing(8)
        self.recs_card.add(self.recs_box)
        self.recs_card.add(link("Подробнее в разделе «ИИ-аналитика» →", lambda: ctx.go("ai")))
        self.body.addWidget(self.recs_card)
        card = Card(pad=0, spacing=0)
        head = QHBoxLayout()
        head.setContentsMargins(20, 16, 20, 16)
        head.addWidget(label("Последние заявки", "H2"))
        head.addStretch()
        head.addWidget(link("Все заявки →", lambda: ctx.go("tickets")))
        card.add(head)
        self.table = tickets_table(ctx)
        card.add(self.table)
        self.body.addWidget(card)
        self.body.addStretch()

    def refresh(self, **kw):
        u = self.ctx.user
        self.sub.setText(f"Добро пожаловать, {u['full_name'].split()[0]}! Вот что происходит в кампусе")
        c = self.ctx.db.counts()
        for card, v in zip(self.cards, (c["total"], c["Новая"], c["В работе"], c["Решена"])):
            card.set(v)
        fill_tickets(self.table, self.ctx.db.recent(5), self.ctx)
        self.recs_card.setVisible(self.ctx.is_staff)
        if self.ctx.is_staff:
            from ...ai_model import Analyst
            clear_layout(self.recs_box)
            recs = Analyst().recommendations(self.ctx.db.all_tickets(), self.ctx.db.executor_stats())[:3]
            for r in recs:
                row = QHBoxLayout()
                row.setSpacing(10)
                row.addWidget(badge({"high": "Важно", "mid": "Внимание", "info": "Совет"}[r.level],
                                    {"high": "h", "mid": "w", "info": "n"}[r.level]), 0, Qt.AlignTop)
                row.addWidget(label(f"<b>{r.title}.</b> {r.text}", wrap=True), 1)
                self.recs_box.addLayout(row)
            if not recs:
                self.recs_box.addWidget(label("Пока всё в порядке — замечаний нет.", "Muted"))


class AISuggestBox(QFrame):

    def __init__(self, ctx, on_apply):
        super().__init__()
        self.ctx, self.on_apply = ctx, on_apply
        self.setObjectName("AIBox")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(label("🤖  Подсказка ИИ", "H2"))
        top.addStretch()
        self.apply_btn = button("Применить подсказку", "small", self.apply)
        top.addWidget(self.apply_btn)
        lay.addLayout(top)
        self.text = label("Начните вводить заголовок или описание — ИИ предложит категорию и приоритет.",
                          "Muted", wrap=True)
        self.text.setTextFormat(Qt.RichText)
        lay.addWidget(self.text)
        self.why = label("", "Note", wrap=True)
        lay.addWidget(self.why)
        self.apply_btn.setEnabled(False)
        self.result = None

    def analyze(self, text):
        text = text.strip()
        if len(text) < 4:
            self.result = None
            self.apply_btn.setEnabled(False)
            self.text.setText("Начните вводить заголовок или описание — ИИ предложит категорию и приоритет.")
            self.why.setText("")
            return
        cat, prio = self.ctx.ai.analyze_text(text)
        hours = self.ctx.ai.predict_hours(cat.label, prio.label)
        self.result = (cat, prio)
        alt = ", ".join(f"{c} {p:.0%}" for c, p in cat.probabilities[1:3])
        msg = (f"Категория: <b>{cat.label}</b> ({cat.confidence:.0%}; далее {alt}) · "
               f"Приоритет: <b>{prio.label}</b> ({prio.confidence:.0%})")
        if hours is not None:
            msg += f" · Ожидаемый срок решения: <b>≈ {hours:.0f} ч</b>"
        self.text.setText(msg)
        words = ", ".join(w for w, _ in cat.keywords) or "—"
        why = f"Основание: слова в тексте, повлиявшие на выбор категории — {words}. "
        if not cat.confident:
            why += "⚠ ИИ не уверен (вероятность ниже 40%) — проверьте категорию вручную."
        else:
            why += "Срок — по истории похожих решённых заявок из базы."
        self.why.setText(why)
        self.apply_btn.setEnabled(True)

    def apply(self):
        if self.result:
            self.on_apply(self.result[0].label, self.result[1].label)


class NewTicketPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("Новая заявка", "Опишите проблему — мы передадим её нужной службе")
        card = Card(pad=24, spacing=16)
        self.error = label("", "Error", wrap=True)
        self.error.hide()
        card.add(self.error)
        self.title = QLineEdit()
        self.title.setMaxLength(120)
        self.title.setPlaceholderText("Например: Сломан стул в аудитории")
        card.add(field("Заголовок *", self.title))
        self.cat = QComboBox()
        self.cat.addItems(CATEGORIES)
        self.loc = QLineEdit()
        self.loc.setMaxLength(80)
        self.loc.setPlaceholderText("Каб. 305")
        card.add(hbox(field("Категория *", self.cat), field("Кабинет / место *", self.loc)))
        self.prio = QComboBox()
        self.prio.addItems(PRIORITIES)
        self.contact = QLineEdit()
        self.contact.setMaxLength(40)
        self.contact.setPlaceholderText("+7 700 000 00 00")
        card.add(hbox(field("Приоритет", self.prio), field("Контактный телефон (необязательно)", self.contact)))
        self.desc = QPlainTextEdit()
        self.desc.setPlaceholderText("Опишите, что случилось и когда это заметили…")
        self.desc.setFixedHeight(100)
        card.add(field("Описание", self.desc))
        self.ai = AISuggestBox(ctx, self.apply_ai)
        card.add(self.ai)
        self.photo_path = None
        self.drop = button("Нажмите, чтобы выбрать фото\nJPG, PNG до 5 МБ", "drop", self.choose_photo)
        card.add(self.drop)
        acts = QHBoxLayout()
        acts.addStretch()
        acts.addWidget(button("Отмена", "sec", lambda: ctx.go("index")))
        acts.addWidget(button("Отправить заявку", slot=self.submit))
        card.add(acts)
        self.body.addWidget(card)
        self.body.addStretch()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(450)
        self.timer.timeout.connect(lambda: self.ai.analyze(f"{self.title.text()}. {self.desc.toPlainText()}"))
        self.title.textChanged.connect(self.timer.start)
        self.desc.textChanged.connect(self.timer.start)

    def refresh(self, **kw):
        for w in (self.title, self.loc, self.contact):
            w.clear()
        self.desc.clear()
        self.cat.setCurrentIndex(0)
        self.prio.setCurrentIndex(0)
        self.photo_path = None
        self.drop.setText("Нажмите, чтобы выбрать фото\nJPG, PNG до 5 МБ")
        self.error.hide()
        self.ai.analyze("")
        self.title.setFocus()

    def apply_ai(self, cat, prio):
        self.cat.setCurrentText(cat)
        self.prio.setCurrentText(prio)
        self.ctx.toast("Подсказка ИИ применена", f"{cat} · {prio}")

    def choose_photo(self):
        path = pick_photo(self)
        if path:
            self.photo_path = path
            self.drop.setText(f"Выбрано: {os.path.basename(path)}\nНажмите, чтобы выбрать другое")

    def submit(self):
        photo = None
        try:
            self.ctx.db.validate_ticket(self.title.text(), self.cat.currentText(), self.loc.text(),
                                        self.desc.toPlainText(), self.prio.currentText())
            photo = save_photo(self.photo_path)
            tid = self.ctx.db.create_ticket(self.ctx.user, self.title.text(), self.cat.currentText(),
                                            self.loc.text(), self.prio.currentText(), self.desc.toPlainText(),
                                            self.contact.text(), photo)
        except ValidationError as e:
            if photo:
                remove_file(os.path.join(UPLOAD_DIR, photo))
            self.error.setText(str(e))
            self.error.show()
            self.verticalScrollBar().setValue(0)
            return
        self.ctx.toast(f"Заявка #{tid} создана", "Следите за статусом в разделе «Все заявки»")
        self.ctx.go("ticket", tid=tid)


class TicketsPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.page = 1
        self.header("Все заявки", "Поиск и фильтрация заявок", button("+ Новая заявка", slot=lambda: ctx.go("new")))
        f = Card(pad=16)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Поиск по названию, кабинету, автору, номеру…")
        self.q.setClearButtonEnabled(True)
        self.q.returnPressed.connect(self.search)
        self.status = QComboBox()
        self.status.addItems(["Все статусы"] + STATUSES)
        self.status.setFixedWidth(160)
        self.cat = QComboBox()
        self.cat.addItems(["Все категории"] + CATEGORIES)
        self.cat.setFixedWidth(170)
        self.status.currentIndexChanged.connect(self.search)
        self.cat.currentIndexChanged.connect(self.search)
        row.addWidget(self.q, 1)
        row.addWidget(self.status)
        row.addWidget(self.cat)
        row.addWidget(button("Найти", slot=self.search))
        row.addWidget(button("Сбросить", "sec", self.reset))
        f.add(row)
        self.body.addWidget(f)
        card = Card(pad=0, spacing=0)
        self.table = tickets_table(ctx)
        card.add(self.table)
        pg = QWidget()
        pg.setStyleSheet("border-top:1px solid #E2E8F0;")
        self.pg = QHBoxLayout(pg)
        self.pg.setContentsMargins(20, 12, 20, 12)
        self.pg.setSpacing(8)
        card.add(pg)
        self.body.addWidget(card)
        self.body.addStretch()

    def reset(self):
        for w in (self.status, self.cat):
            w.blockSignals(True)
            w.setCurrentIndex(0)
            w.blockSignals(False)
        self.q.clear()
        self.search()

    def search(self):
        self.page = 1
        self.load()

    def refresh(self, **kw):
        self.load()

    def load(self):
        st = self.status.currentText() if self.status.currentIndex() else ""
        cat = self.cat.currentText() if self.cat.currentIndex() else ""
        rows, total, page, pages = self.ctx.db.search_tickets(self.q.text(), st, cat, self.page, PER_PAGE)
        self.page = page
        fill_tickets(self.table, rows, self.ctx)
        clear_layout(self.pg)
        if total:
            first = (page - 1) * PER_PAGE + 1
            info = f"Показано {first}–{first + len(rows) - 1} из {total}"
        else:
            info = "Ничего не найдено"
        lab = label(info, "Muted")
        lab.setStyleSheet("border:none;")
        self.pg.addWidget(lab)
        self.pg.addStretch()
        if pages > 1:
            def pbtn(text, target, enabled=True, checked=False):
                b = button(text, "page", lambda: self.goto(target))
                b.setCheckable(True)
                b.setChecked(checked)
                b.setEnabled(enabled)
                self.pg.addWidget(b)
            pbtn("‹", page - 1, page > 1)
            for n in range(1, pages + 1):
                pbtn(str(n), n, True, n == page)
            pbtn("›", page + 1, page < pages)

    def goto(self, n):
        self.page = n
        self.load()
        self.verticalScrollBar().setValue(0)


class PhotoDialog(QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.setWindowTitle("Фото к заявке")
        lay = QVBoxLayout(self)
        lab = QLabel()
        pm = QPixmap(path)
        lab.setPixmap(pm.scaled(900, 650, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(lab)


class TicketPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.tid = None
        self.new_photo = None
        self.header("Заявка", "", button("← Назад к списку", "sec", lambda: ctx.go("tickets")))
        two = QHBoxLayout()
        two.setSpacing(20)
        two.setAlignment(Qt.AlignTop)

        self.main = Card(pad=24, spacing=16)
        self.main_title = label("", "H2")
        self.main.add(self.main_title)
        self.error = label("", "Error", wrap=True)
        self.error.hide()
        self.main.add(self.error)
        self.title = QLineEdit()
        self.title.setMaxLength(120)
        self.main.add(field("Заголовок", self.title))
        self.cat = QComboBox()
        self.cat.addItems(CATEGORIES)
        self.loc = QLineEdit()
        self.loc.setMaxLength(80)
        self.main.add(hbox(field("Категория", self.cat), field("Кабинет / место", self.loc)))
        self.desc = QPlainTextEdit()
        self.desc.setFixedHeight(90)
        self.main.add(field("Описание", self.desc))
        ph = QHBoxLayout()
        ph.setSpacing(12)
        self.thumb = QLabel("Нет фото")
        self.thumb.setFixedSize(96, 64)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet("background:#CBD5E1;border-radius:8px;color:#64748B;font-size:11px;")
        self.thumb.setCursor(Qt.PointingHandCursor)
        self.thumb.mousePressEvent = lambda _e: self.open_photo()
        ph.addWidget(self.thumb)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.photo_lbl = label("", "Label")
        self.photo_btn = link("Добавить фото", self.choose_photo)
        col.addWidget(self.photo_lbl)
        col.addWidget(self.photo_btn)
        col.addStretch()
        ph.addLayout(col)
        ph.addStretch()
        self.main.add(ph)
        acts = QHBoxLayout()
        acts.setSpacing(12)
        self.del_btn = button("Удалить заявку", "bad", self.delete)
        acts.addWidget(self.del_btn)
        acts.addStretch()
        self.cancel_btn = button("Отмена", "sec", lambda: self.refresh(tid=self.tid))
        self.save_btn = button("Сохранить", slot=self.save)
        acts.addWidget(self.cancel_btn)
        acts.addWidget(self.save_btn)
        self.acts = QWidget()
        self.acts.setLayout(acts)
        self.main.add(self.acts)
        left = QVBoxLayout()
        left.addWidget(self.main)
        left.addStretch()
        two.addLayout(left, 1)

        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(16)
        m = Card("Управление", spacing=14)
        self.status = QComboBox()
        self.status.addItems(STATUSES)
        self.prio = QComboBox()
        self.prio.addItems(PRIORITIES)
        self.exec = QComboBox()
        m.add(field("Статус", self.status))
        m.add(field("Приоритет", self.prio))
        m.add(field("Исполнитель", self.exec))
        self.meta = label("", "Note", wrap=True)
        m.add(self.meta)
        self.hint = label("Менять статус и исполнителя может администратор или ректор.", "Note", wrap=True)
        m.add(self.hint)
        side.addWidget(m)

        self.ai_card = Card("🤖  Рекомендация ИИ", spacing=8)
        self.ai_card.setObjectName("AIBox")
        self.ai_text = label("", wrap=True)
        self.ai_text.setTextFormat(Qt.RichText)
        self.ai_card.add(self.ai_text)
        self.ai_why = label("", "Note", wrap=True)
        self.ai_card.add(self.ai_why)
        self.assign_btn = button("Назначить рекомендованного", "small", self.assign_best)
        self.ai_card.add(self.assign_btn)
        side.addWidget(self.ai_card)

        cm = Card("Комментарии", spacing=10)
        self.comments = QVBoxLayout()
        self.comments.setSpacing(10)
        cm.add(self.comments)
        cf = QHBoxLayout()
        cf.setSpacing(8)
        self.ctext = QLineEdit()
        self.ctext.setMaxLength(500)
        self.ctext.setPlaceholderText("Написать комментарий…")
        self.ctext.returnPressed.connect(self.comment)
        cf.addWidget(self.ctext, 1)
        cf.addWidget(button("Отправить", slot=self.comment))
        cm.add(cf)
        side.addWidget(cm)
        side.addStretch()
        sw = QWidget()
        sw.setLayout(side)
        sw.setFixedWidth(340)
        two.addWidget(sw)
        self.body.addLayout(two)
        self.body.addStretch()
        self.best_exec = None

    def refresh(self, tid=None, **kw):
        if tid is not None:
            self.tid = tid
        db, u = self.ctx.db, self.ctx.user
        t = db.get_ticket(self.tid)
        if t is None:
            self.ctx.toast("Заявка не найдена", "Возможно, её уже удалили", bad=True)
            QTimer.singleShot(0, lambda: self.ctx.go("tickets"))
            return
        self.t = t
        self.p = p = db.perms(u, t)
        self.new_photo = None
        self.error.hide()
        self.h1.setText(f"Заявка #{t['id']}")
        self.sub.setText(f"{t['title']} · создана {dmy(t['created_at'])}")
        self.main_title.setText("Редактирование заявки" if p["edit"] else "Описание заявки")
        self.title.setText(t["title"])
        self.cat.setCurrentText(t["category"])
        self.loc.setText(t["location"])
        self.desc.setPlainText(t["description"])
        for w in (self.title, self.cat, self.loc, self.desc):
            w.setEnabled(p["edit"])
        self.show_thumb(t["photo"])
        self.photo_btn.setVisible(p["edit"])
        self.acts.setVisible(p["edit"] or p["status"])
        self.del_btn.setVisible(p["delete"])

        self.status.setCurrentText(t["status"])
        self.status.setEnabled(p["status"])
        self.prio.setCurrentText(t["priority"])
        self.prio.setEnabled(p["manage"])
        self.exec.clear()
        self.exec.addItem("Не назначен", None)
        for e in db.executors():
            self.exec.addItem(executor_label(e), e["id"])
        idx = self.exec.findData(t["executor_id"])
        self.exec.setCurrentIndex(max(idx, 0))
        self.exec.setEnabled(p["manage"])
        meta = f"Автор: {t['author_name']} ({ROLES.get(t['author_role'], '').lower()})"
        if t["contact"]:
            meta += f"<br>Телефон: {t['contact']}"
        if t["resolved_at"]:
            meta += f"<br>Решена: {dmyhm(t['resolved_at'])}"
        self.meta.setText(meta)
        self.hint.setVisible(not p["manage"] and not p["status"])
        self.fill_ai(t)
        self.fill_comments()

    def fill_ai(self, t):
        hours = self.ctx.ai.predict_hours(t["category"], t["priority"])
        n, med = self.ctx.ai.predictor.similar(t["category"], t["priority"])
        parts = []
        if t["status"] != "Решена" and hours is not None:
            parts.append(f"Прогноз срока решения: <b>≈ {hours:.0f} ч</b> ({hours / 24:.1f} дн.)")
        self.best_exec = None
        try:
            res = choose_executor(self.ctx.db.executor_stats(), t["category"])
            b = res.order[0]
            self.best_exec = res.ids[b]
            parts.append(f"Лучший исполнитель (TOPSIS): <b>{res.names[b]}</b>, C = {res.closeness[b]:.2f}")
            why = explain_topsis(res, t["category"])
        except ValueError as e:
            why = str(e)
        if n:
            why += f" Похожих решённых заявок в базе: {n}, медиана срока {med:.0f} ч."
        self.ai_text.setText("<br>".join(parts) or "Заявка решена.")
        self.ai_why.setText("Основание: " + why)
        can = self.p["manage"] and t["status"] != "Решена" and self.best_exec is not None \
            and self.best_exec != t["executor_id"]
        self.assign_btn.setVisible(can)

    def fill_comments(self):
        clear_layout(self.comments)
        rows = self.ctx.db.comments(self.tid)
        if not rows:
            self.comments.addWidget(label("Пока нет комментариев", "Note"))
        for c in rows:
            box = QFrame()
            box.setObjectName("Comment")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 10, 10, 10)
            bl.setSpacing(2)
            bl.addWidget(label(f"<b style='font-size:12px'>{c['short']}</b>"
                               f"<span style='color:#94A3B8;font-size:11px'>  {dmyhm(c['created_at'])}</span>"))
            bl.addWidget(label(c["text"], wrap=True, sel=True))
            self.comments.addWidget(box)

    def show_thumb(self, name):
        path = os.path.join(UPLOAD_DIR, name) if name else None
        if path and os.path.exists(path):
            self.thumb.setPixmap(QPixmap(path).scaled(96, 64, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            self.photo_lbl.setText("Прикреплённое фото")
            self.photo_btn.setText("Заменить")
        else:
            self.thumb.setPixmap(QPixmap())
            self.thumb.setText("Нет фото")
            self.photo_lbl.setText("Фото не прикреплено")
            self.photo_btn.setText("Добавить фото")

    def open_photo(self):
        if self.t["photo"] and os.path.exists(os.path.join(UPLOAD_DIR, self.t["photo"])):
            PhotoDialog(self, os.path.join(UPLOAD_DIR, self.t["photo"])).exec()

    def choose_photo(self):
        path = pick_photo(self)
        if path:
            self.new_photo = path
            self.photo_btn.setText(f"Выбрано: {os.path.basename(path)}")

    def save(self):
        db, u, t, p = self.ctx.db, self.ctx.user, self.t, self.p
        photo = None
        try:
            kw = {}
            if p["edit"]:
                db.validate_ticket(self.title.text(), self.cat.currentText(), self.loc.text(),
                                   self.desc.toPlainText())
                photo = save_photo(self.new_photo)
                kw.update(title=self.title.text(), category=self.cat.currentText(), location=self.loc.text(),
                          description=self.desc.toPlainText(), photo=photo)
            if p["status"] or p["manage"]:
                kw["status"] = self.status.currentText()
            if p["manage"]:
                kw["priority"] = self.prio.currentText()
                kw["executor_id"] = self.exec.currentData()
            old, changed = db.update_ticket(u, self.tid, **kw)
        except (ValidationError, PermissionDenied) as e:
            if photo:
                remove_file(os.path.join(UPLOAD_DIR, photo))
            self.error.setText(str(e))
            self.error.show()
            return
        if photo and old["photo"]:
            remove_file(os.path.join(UPLOAD_DIR, old["photo"]))
        if changed:
            self.ctx.toast("Изменения сохранены", f"Заявка #{self.tid} обновлена")
        self.refresh(tid=self.tid)

    def assign_best(self):
        try:
            self.ctx.db.update_ticket(self.ctx.user, self.tid, executor_id=self.best_exec)
        except (ValidationError, PermissionDenied) as e:
            return self.ctx.error(str(e))
        self.ctx.toast("Исполнитель назначен", "По рекомендации TOPSIS")
        self.refresh(tid=self.tid)

    def delete(self):
        if not self.ctx.confirm(f"Удалить заявку #{self.tid}? Это действие нельзя отменить."):
            return
        try:
            t = self.ctx.db.delete_ticket(self.ctx.user, self.tid)
        except (ValidationError, PermissionDenied) as e:
            return self.ctx.error(str(e))
        if t["photo"]:
            remove_file(os.path.join(UPLOAD_DIR, t["photo"]))
        self.ctx.toast(f"Заявка #{self.tid} удалена", f"«{t['title']}»")
        self.ctx.go("tickets")

    def comment(self):
        try:
            self.ctx.db.add_comment(self.ctx.user, self.tid, self.ctext.text())
        except ValidationError as e:
            if self.ctext.text().strip():
                self.ctx.error(str(e))
            return
        self.ctext.clear()
        self.fill_comments()
