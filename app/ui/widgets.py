from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ..config import C

BADGE = {"Новая": "n", "В работе": "w", "Решена": "d", "Высокий": "h", "Средний": "w", "Низкий": "l"}


def label(text="", obj=None, wrap=False, sel=False):
    w = QLabel(str(text))
    if obj:
        w.setObjectName(obj)
    w.setWordWrap(wrap)
    if sel:
        w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


def button(text, kind=None, slot=None, tip=None):
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    return b


def link(text, slot=None):
    b = QPushButton(text)
    b.setObjectName("Link")
    b.setCursor(Qt.PointingHandCursor)
    b.setFlat(True)
    if slot:
        b.clicked.connect(slot)
    return b


def badge(value, kind=None):
    w = QLabel(value)
    w.setProperty("badge", kind or BADGE.get(value, "l"))
    w.setAlignment(Qt.AlignCenter)
    w.setFixedHeight(24)
    return w


def badge_cell(value, kind=None):
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(6, 0, 0, 0)
    lay.addWidget(badge(value, kind), 0, Qt.AlignVCenter)
    lay.addStretch()
    return box


class Card(QFrame):
    def __init__(self, title=None, pad=20, spacing=12, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(pad, pad, pad, pad)
        self.lay.setSpacing(spacing)
        if title:
            self.lay.addWidget(label(title, "H2"))

    def add(self, w, stretch=0, align=None):
        if isinstance(w, QWidget):
            if align is not None:
                self.lay.addWidget(w, stretch, align)
            else:
                self.lay.addWidget(w, stretch)
        else:
            self.lay.addLayout(w, stretch)
        return w


def field(caption, widget):
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lay.addWidget(label(caption, "Label"))
    lay.addWidget(widget)
    return box


def hbox(*widgets, spacing=16, stretch_last=False):
    lay = QHBoxLayout()
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for w in widgets:
        if w is None:
            lay.addStretch()
        elif isinstance(w, QWidget):
            lay.addWidget(w, 1 if not stretch_last else 0)
        else:
            lay.addLayout(w)
    return lay


class StatCard(Card):
    def __init__(self, caption, value="0", color=None):
        super().__init__(pad=20, spacing=6)
        self.caption = label(caption, "StatLabel")
        self.value = label(value, "StatValue")
        if color:
            self.value.setStyleSheet(f"color:{color};")
        self.add(self.caption)
        self.add(self.value)

    def set(self, value):
        self.value.setText(str(value))


class Page(QScrollArea):

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("ScrollBody")
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(32, 32, 32, 32)
        self.body.setSpacing(20)
        self.setWidget(body)

    def header(self, title, sub="", *right):
        lay = QHBoxLayout()
        lay.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.h1 = label(title, "H1")
        self.sub = label(sub, "Sub", wrap=True)
        col.addWidget(self.h1)
        col.addWidget(self.sub)
        lay.addLayout(col, 1)
        for w in right:
            lay.addWidget(w, 0, Qt.AlignVCenter)
        self.body.addLayout(lay)
        return lay

    def refresh(self, **kw):
        pass


def make_table(headers, widths=None, stretch_col=None):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(44)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setShowGrid(False)
    t.setFocusPolicy(Qt.NoFocus)
    t.setMouseTracking(True)
    h = t.horizontalHeader()
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    h.setHighlightSections(False)
    for i in range(len(headers)):
        h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
    if widths:
        for i, w in widths.items():
            h.setSectionResizeMode(i, QHeaderView.Fixed)
            t.setColumnWidth(i, w)
    if stretch_col is not None:
        h.setSectionResizeMode(stretch_col, QHeaderView.Stretch)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return t


def cell(text, bold=False, color=None, align=None, data=None):
    it = QTableWidgetItem(str(text))
    if bold:
        f = it.font()
        f.setWeight(QFont.DemiBold)
        it.setFont(f)
    if color:
        it.setForeground(QColor(color))
    if align:
        it.setTextAlignment(align)
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


def fit_table_height(t, extra=2):
    h = t.horizontalHeader().height() + sum(t.rowHeight(r) for r in range(t.rowCount())) + extra
    if t.horizontalScrollBar().isVisible():
        h += t.horizontalScrollBar().height()
    t.setFixedHeight(max(h, 90))


def initials(name):
    return "".join(p[0] for p in name.split()[:2]).upper()


def dmy(s):
    return f"{s[8:10]}.{s[5:7]}.{s[:4]}" if s else ""


def dmyhm(s):
    return f"{s[8:10]}.{s[5:7]}.{s[:4]} {s[11:16]}" if s else ""


class Toast(QFrame):
    def __init__(self, host, text, sub="", bad=False):
        super().__init__(host)
        self.setObjectName("Toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)
        dot = QLabel()
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(f"background:{'#EF4444' if bad else '#22C55E'};border-radius:5px;")
        lay.addWidget(dot, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = label(text, "ToastText")
        col.addWidget(t)
        if sub:
            col.addWidget(label(sub, "ToastSub"))
        lay.addLayout(col)
        self.setMinimumWidth(260)
        self.setMaximumWidth(380)
        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(1.0)
        self.setGraphicsEffect(self.effect)
        QTimer.singleShot(6000, self.fade)

    def fade(self):
        self.anim = QPropertyAnimation(self.effect, b"opacity", self)
        self.anim.setDuration(400)
        self.anim.setStartValue(1.0)
        self.anim.setEndValue(0.0)
        self.anim.setEasingCurve(QEasingCurve.InOutQuad)
        self.anim.finished.connect(self._done)
        self.anim.start()

    def _done(self):
        host = self.parent()
        self.deleteLater()
        if hasattr(host, "_toasts"):
            host._toasts = [t for t in host._toasts if t is not self]
            QTimer.singleShot(0, host.layout_toasts)


class ToastMixin:

    def toast(self, text, sub="", bad=False):
        if not hasattr(self, "_toasts"):
            self._toasts = []
        t = Toast(self, text, sub, bad)
        t.adjustSize()
        t.show()
        t.raise_()
        self._toasts.append(t)
        self._toasts = self._toasts[-4:]
        self.layout_toasts()

    def layout_toasts(self):
        y = self.height() - 32
        for t in reversed(getattr(self, "_toasts", [])):
            try:
                t.adjustSize()
                y -= t.height()
                t.move(self.width() - t.width() - 32, y)
                y -= 10
            except RuntimeError:
                pass


class BarChart(QWidget):

    def __init__(self, items=None, fmt=str, color=C["pri"], label_w=110):
        super().__init__()
        self.items, self.fmt, self.color, self.label_w = items or [], fmt, color, label_w
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._resize()

    def set_items(self, items):
        self.items = items
        self._resize()
        self.update()

    def _resize(self):
        self.setFixedHeight(max(len(self.items), 1) * 30)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = p.font()
        f.setPixelSize(13)
        p.setFont(f)
        if not self.items:
            p.setPen(QColor(C["mut"]))
            p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, "Нет данных за выбранный период")
            return
        mx = max(v for _, v in self.items) or 1
        val_w = 56
        track = self.width() - self.label_w - val_w - 24
        for i, (name, v) in enumerate(self.items):
            y = i * 30
            p.setPen(QColor(C["txt"]))
            p.drawText(QRectF(0, y, self.label_w, 30), Qt.AlignLeft | Qt.AlignVCenter, str(name))
            w = max(track * v / mx, 4)
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.label_w + 12, y + 7, w, 16), 4, 4)
            p.fillPath(path, QColor(self.color))
            bf = p.font()
            bf.setWeight(QFont.DemiBold)
            p.setFont(bf)
            p.drawText(QRectF(self.label_w + 12 + w + 10, y, val_w + 30, 30), Qt.AlignLeft | Qt.AlignVCenter,
                       self.fmt(v))
            p.setFont(f)


class StackedBar(QWidget):
    def __init__(self, parts=None, colors=None):
        super().__init__()
        self.parts, self.colors = parts or [], colors or {}
        self.setFixedHeight(20)

    def set_parts(self, parts):
        self.parts = parts
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, 6, 6)
        p.setClipPath(clip)
        p.fillRect(r, QColor(C["line"]))
        total = sum(v for _, v in self.parts)
        x = 0.0
        for name, v in self.parts:
            if not v:
                continue
            w = r.width() * v / total
            p.fillRect(QRectF(x, 0, w + 0.5, r.height()), QColor(self.colors.get(name, C["pri"])))
            x += w


class LineChart(QWidget):

    def __init__(self):
        super().__init__()
        self.labels, self.values, self.forecast = [], [], None
        self.setMinimumHeight(220)

    def set_data(self, labels, values, forecast):
        self.labels, self.values, self.forecast = labels, values, forecast
        self.update()

    def paintEvent(self, _):
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = p.font()
        f.setPixelSize(11)
        p.setFont(f)
        left, right, top, bottom = 34, 40, 12, 28
        w, h = self.width() - left - right, self.height() - top - bottom
        vals = self.values + [self.forecast]
        mx = max(max(vals), 1) * 1.15
        n = len(vals)
        step = w / max(n - 1, 1)

        def pt(i, v):
            return left + i * step, top + h - h * v / mx

        p.setPen(QPen(QColor(C["line"]), 1))
        for k in range(5):
            y = top + h * k / 4
            p.drawLine(left, int(y), left + w, int(y))
            p.setPen(QColor(C["mut"]))
            p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{mx * (4 - k) / 4:.0f}")
            p.setPen(QPen(QColor(C["line"]), 1))
        path = QPainterPath()
        for i, v in enumerate(self.values):
            x, y = pt(i, v)
            path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
        p.setPen(QPen(QColor(C["pri"]), 2.5))
        p.drawPath(path)
        pen = QPen(QColor(C["amber"]), 2.5, Qt.DashLine)
        p.setPen(pen)
        x1, y1 = pt(len(self.values) - 1, self.values[-1])
        x2, y2 = pt(n - 1, self.forecast)
        p.drawLine(int(x1), int(y1), int(x2), int(y2))
        for i, v in enumerate(vals):
            x, y = pt(i, v)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["amber"] if i == n - 1 else C["pri"]))
            p.drawEllipse(QRectF(x - 4, y - 4, 8, 8))
        p.setPen(QColor(C["mut"]))
        labels = self.labels + ["прогноз"]
        for i, lb in enumerate(labels):
            x, _ = pt(i, 0)
            p.drawText(QRectF(x - 30, top + h + 6, 60, 18), Qt.AlignCenter, lb)


def legend_row(color, name, value):
    row = QHBoxLayout()
    row.setSpacing(10)
    dot = QLabel()
    dot.setFixedSize(10, 10)
    dot.setStyleSheet(f"background:{color};border-radius:5px;")
    row.addWidget(dot)
    row.addWidget(label(name))
    row.addStretch()
    v = label(value)
    v.setStyleSheet("font-weight:600;")
    row.addWidget(v)
    return row, v


def clear_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())
