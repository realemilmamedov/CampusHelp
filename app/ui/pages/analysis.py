from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit,
                               QTabWidget, QVBoxLayout, QWidget)

from ...ai_model import Analyst, test_set_paths
from ...database import PermissionDenied, ValidationError
from ...decision import (CRITERIA, DEFAULT_AHP, DEFAULT_TOPSIS_WEIGHTS, SAATY_SCALE, TOPSIS_CRITERIA, ahp_weights,
                         choose_executor, explain_topsis, saaty_label, ticket_features, weighted_sum)
from ..widgets import (BarChart, Card, LineChart, Page, badge, badge_cell, button, cell, clear_layout,
                       fit_table_height, label, make_table)

BEST_BG = QColor("#EFF6FF")


def tab_body():
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 16, 0, 0)
    lay.setSpacing(20)
    return w, lay


class DecisionPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("Анализ решений", "Методы теории принятия решений: какую заявку решать первой и кому её поручить")
        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs)
        self.body.addStretch()
        self.build_priority_tab()
        self.build_topsis_tab()

    def build_priority_tab(self):
        w, lay = tab_body()
        self.tabs.addTab(w, "Приоритизация заявок (AHP + взвешенная сумма)")

        ahp = Card("Шаг 1. Веса критериев — метод анализа иерархий (AHP)", pad=24, spacing=14)
        ahp.add(label("Сравните критерии попарно по шкале Саати: 1 — одинаково важны, 3 — умеренно важнее, "
                      "5 — существенно, 7 — значительно, 9 — абсолютно важнее. Ячейка показывает, во сколько раз "
                      "критерий строки важнее критерия столбца; нижняя половина заполняется автоматически (1/x).",
                      "Muted", wrap=True))
        row = QHBoxLayout()
        row.setSpacing(28)
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        n = len(CRITERIA)
        short = ["Приоритет", "Ожидание", "Влияние", "Повторы", "Прогноз ИИ"]
        for j in range(n):
            h = label(short[j], "Label")
            h.setAlignment(Qt.AlignCenter)
            grid.addWidget(h, 0, j + 1)
        self.cells = {}
        for i in range(n):
            grid.addWidget(label(CRITERIA[i][1], "Label"), i + 1, 0)
            for j in range(n):
                if i == j:
                    lb = label("1")
                    lb.setAlignment(Qt.AlignCenter)
                    lb.setStyleSheet("color:#94A3B8;")
                    grid.addWidget(lb, i + 1, j + 1)
                elif i < j:
                    cb = QComboBox()
                    cb.setFixedWidth(84)
                    for v in SAATY_SCALE:
                        cb.addItem(saaty_label(v), v)
                    cb.currentIndexChanged.connect(self.recalc)
                    grid.addWidget(cb, i + 1, j + 1)
                    self.cells[(i, j)] = cb
                else:
                    lb = label("")
                    lb.setAlignment(Qt.AlignCenter)
                    lb.setStyleSheet("color:#64748B;")
                    grid.addWidget(lb, i + 1, j + 1)
                    self.cells[(i, j)] = lb
        gw = QWidget()
        gw.setLayout(grid)
        row.addWidget(gw, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(10)
        col.addWidget(label("Веса критериев", "H2"))
        self.wbars = BarChart(fmt=lambda v: f"{v:.1%}", label_w=150)
        col.addWidget(self.wbars)
        self.cr = label("", "Okay", wrap=True)
        col.addWidget(self.cr)
        col.addWidget(button("Сбросить по умолчанию", "smallsec", self.reset_ahp), 0, Qt.AlignLeft)
        col.addStretch()
        row.addLayout(col, 1)
        ahp.add(row)
        lay.addWidget(ahp)

        self.best = Card(pad=20, spacing=8)
        self.best.setObjectName("AIBox")
        self.best_title = label("", "H2", wrap=True)
        self.best_text = label("", wrap=True)
        self.best_text.setTextFormat(Qt.RichText)
        self.best.add(self.best_title)
        self.best.add(self.best_text)
        self.best_open = button("Открыть заявку", "small", lambda: self.ctx.go("ticket", tid=self.best_id))
        self.best.add(self.best_open, align=Qt.AlignLeft)
        lay.addWidget(self.best)

        rank = Card(pad=0, spacing=0)
        hd = QVBoxLayout()
        hd.setContentsMargins(20, 16, 20, 12)
        hd.addWidget(label("Шаг 2. Рейтинг открытых заявок — метод взвешенной суммы", "H2"))
        hd.addWidget(label("Значения критериев нормализуются min-max к [0; 1] (для «Прогноз ИИ» — обратная "
                           "нормализация: чем быстрее решается, тем выше). Итог = Σ вес × норм. значение.",
                           "Note", wrap=True))
        rank.add(hd)
        self.rank = make_table(["Место", "№", "Заявка", "Приоритет", "Ожидание, дн.", "Влияние (1–5)",
                                "Повторы за 30 дн.", "Прогноз ИИ, ч", "Итоговый балл"], stretch_col=2)
        self.rank.setCursor(Qt.PointingHandCursor)
        self.rank.cellClicked.connect(self.open_ranked)
        rank.add(self.rank)
        lay.addWidget(rank)
        lay.addStretch()
        self.reset_ahp(recalc=False)

    def reset_ahp(self, recalc=True):
        for (i, j), w in self.cells.items():
            if i < j:
                w.blockSignals(True)
                v = DEFAULT_AHP[i][j]
                idx = min(range(len(SAATY_SCALE)), key=lambda k: abs(SAATY_SCALE[k] - v))
                w.setCurrentIndex(idx)
                w.blockSignals(False)
        if recalc:
            self.recalc()

    def matrix(self):
        n = len(CRITERIA)
        m = [[1.0] * n for _ in range(n)]
        for (i, j), w in self.cells.items():
            if i < j:
                v = w.currentData()
                m[i][j], m[j][i] = v, 1 / v
                self.cells[(j, i)].setText(saaty_label(1 / v))
        return m

    def recalc(self):
        res = ahp_weights(self.matrix())
        self.weights = res.weights
        self.wbars.set_items([(c[1], float(w)) for c, w in zip(CRITERIA, res.weights)])
        txt = f"λmax = {res.lambda_max:.3f}, ИС (CI) = {res.ci:.3f}, ОС (CR) = {res.cr:.3f}. "
        if res.consistent:
            self.cr.setObjectName("Okay")
            txt += "Матрица согласована (CR < 0,10) — веса можно использовать."
        else:
            self.cr.setObjectName("Warn")
            txt += "Матрица НЕ согласована (CR ≥ 0,10) — пересмотрите сравнения, оценки противоречат друг другу."
        self.cr.setText(txt)
        self.cr.style().unpolish(self.cr)
        self.cr.style().polish(self.cr)
        self.rank_tickets()

    def rank_tickets(self):
        db, ai = self.ctx.db, self.ctx.ai
        items = []
        for t in db.open_tickets():
            hours = ai.predict_hours(t["category"], t["priority"]) or 24.0
            items.append((t, ticket_features(t, db.location_repeats(t["location"], 30, t["id"]), hours)))
        ranked = weighted_sum(items, self.weights)
        self.ranked = ranked
        tb = self.rank
        tb.setRowCount(len(ranked))
        for i, r in enumerate(ranked):
            t, v = r.ticket, r.values
            vals = [r.rank, f"#{t['id']}", t["title"], None, v["age"], v["impact"], v["repeats"], v["ai_hours"],
                    f"{r.score:.3f}"]
            for j, val in enumerate(vals):
                if j == 3:
                    tb.setCellWidget(i, j, badge_cell(t["priority"]))
                    continue
                it = cell(val, bold=j in (0, 2, 8), data=t["id"])
                if i == 0:
                    it.setBackground(BEST_BG)
                tb.setItem(i, j, it)
        fit_table_height(tb)
        if ranked:
            b = ranked[0]
            self.best_id = b.ticket["id"]
            top = sorted(b.contrib.items(), key=lambda kv: -kv[1])[:3]
            names = {c[0]: c[1] for c in CRITERIA}
            why = ", ".join(f"{names[k].lower()} — {v:.3f}" for k, v in top)
            self.best_title.setText(f"Решать первой: заявка #{b.ticket['id']} «{b.ticket['title']}» "
                                    f"({b.ticket['location']})")
            self.best_text.setText(
                f"Итоговый балл <b>{b.score:.3f}</b> из 1 — максимальный среди {len(ranked)} открытых заявок. "
                f"Больше всего баллов дали критерии: {why}. Исходные данные: приоритет «{b.ticket['priority']}», "
                f"ждёт {b.values['age']} дн., влияние категории «{b.ticket['category']}» — {b.values['impact']}/5, "
                f"повторов в этом месте — {b.values['repeats']}, прогноз ИИ — {b.values['ai_hours']} ч.")
            self.best.show()
        else:
            self.best.hide()

    def open_ranked(self, row, _col):
        it = self.rank.item(row, 0)
        if it:
            self.ctx.go("ticket", tid=int(it.data(Qt.UserRole)))

    def build_topsis_tab(self):
        w, lay = tab_body()
        self.tabs.addTab(w, "Выбор исполнителя (TOPSIS)")
        top = Card("Исходные данные", pad=24, spacing=14)
        top.add(label("TOPSIS выбирает альтернативу, ближайшую к идеальному решению и самую далёкую от "
                      "наихудшего. Альтернативы — исполнители, критерии — профиль отдела, загрузка, скорость и опыт.",
                      "Muted", wrap=True))
        self.t_ticket = QComboBox()
        self.t_ticket.currentIndexChanged.connect(self.run_topsis)
        c1 = QVBoxLayout()
        c1.setSpacing(6)
        c1.addWidget(label("Заявка (открытые)", "Label"))
        c1.addWidget(self.t_ticket)
        top.add(c1)
        top.add(label("Веса критериев", "Label"))
        row = QHBoxLayout()
        row.setSpacing(16)
        self.t_w = []
        for (key, name, kind), dw in zip(TOPSIS_CRITERIA, DEFAULT_TOPSIS_WEIGHTS):
            sp = QDoubleSpinBox()
            sp.setRange(0, 1)
            sp.setSingleStep(0.05)
            sp.setDecimals(2)
            sp.setValue(dw)
            sp.valueChanged.connect(self.run_topsis)
            c = QVBoxLayout()
            c.setSpacing(6)
            c.addWidget(label(f"{name} {'↑' if kind == 'benefit' else '↓'}", "Muted"))
            c.addWidget(sp)
            row.addLayout(c, 1)
            self.t_w.append(sp)
        top.add(row)
        top.add(label("Веса задаются вручную и автоматически нормируются к сумме 1. ↑ — чем больше, тем лучше; "
                      "↓ — чем меньше, тем лучше.", "Note"))
        lay.addWidget(top)
        self.t_best = Card(pad=20, spacing=8)
        self.t_best.setObjectName("AIBox")
        self.t_text = label("", wrap=True)
        self.t_best.add(self.t_text)
        self.t_assign = button("Назначить лучшего исполнителя", "small", self.assign)
        self.t_best.add(self.t_assign, align=Qt.AlignLeft)
        lay.addWidget(self.t_best)
        res = Card(pad=0, spacing=0)
        hd = QVBoxLayout()
        hd.setContentsMargins(20, 16, 20, 12)
        hd.addWidget(label("Результат расчёта", "H2"))
        hd.addWidget(label("D⁺ — расстояние до идеала, D⁻ — до антиидеала, C = D⁻ / (D⁺ + D⁻). Лучший — с "
                           "максимальным C.", "Note"))
        res.add(hd)
        self.t_table = make_table(["Место", "Исполнитель", "Профиль", "Загрузка", "Ср. время, ч", "Опыт в категории",
                                   "D⁺", "D⁻", "C (близость)"], stretch_col=1)
        res.add(self.t_table)
        lay.addWidget(res)
        lay.addStretch()

    def run_topsis(self):
        tid = self.t_ticket.currentData()
        if tid is None:
            self.t_table.setRowCount(0)
            self.t_text.setText("Нет открытых заявок.")
            self.t_assign.hide()
            return
        t = self.ctx.db.get_ticket(tid)
        try:
            res = choose_executor(self.ctx.db.executor_stats(), t["category"], [s.value() for s in self.t_w])
        except ValueError as e:
            self.t_text.setText(str(e))
            self.t_table.setRowCount(0)
            self.t_assign.hide()
            return
        self.t_res = res
        tb = self.t_table
        tb.setRowCount(len(res.order))
        for place, i in enumerate(res.order, 1):
            m = res.matrix[i]
            vals = [place, res.names[i], f"{m[0]:.1f}", int(m[1]), f"{m[2]:.0f}", int(m[3]),
                    f"{res.d_plus[i]:.4f}", f"{res.d_minus[i]:.4f}", f"{res.closeness[i]:.4f}"]
            for j, v in enumerate(vals):
                it = cell(v, bold=j in (0, 1, 8))
                if place == 1:
                    it.setBackground(BEST_BG)
                tb.setItem(place - 1, j, it)
        fit_table_height(tb)
        self.t_text.setText(explain_topsis(res, t["category"]))
        best = res.ids[res.order[0]]
        self.t_assign.setVisible(best != t["executor_id"])

    def assign(self):
        tid = self.t_ticket.currentData()
        best = self.t_res.ids[self.t_res.order[0]]
        try:
            self.ctx.db.update_ticket(self.ctx.user, tid, executor_id=best)
        except (ValidationError, PermissionDenied) as e:
            return self.ctx.error(str(e))
        self.ctx.toast("Исполнитель назначен", self.t_res.names[self.t_res.order[0]])
        self.refresh()

    def refresh(self, **kw):
        self.recalc()
        cur = self.t_ticket.currentData()
        self.t_ticket.blockSignals(True)
        self.t_ticket.clear()
        for t in self.ctx.db.open_tickets():
            ex = t["exec_name"] or "не назначен"
            self.t_ticket.addItem(f"#{t['id']} {t['title']} — {t['category']} (исп.: {ex})", t["id"])
        idx = self.t_ticket.findData(cur)
        self.t_ticket.setCurrentIndex(max(idx, 0))
        self.t_ticket.blockSignals(False)
        self.run_topsis()


class AIPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.header("ИИ-аналитика", "Модели машинного обучения анализируют базу заявок, прогнозируют и советуют",
                    button("Переобучить модель", "sec", self.retrain))
        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs)
        self.body.addStretch()
        self.build_recs()
        self.build_classifier()
        self.build_tests()
        self.build_about()

    def build_recs(self):
        w, lay = tab_body()
        self.tabs.addTab(w, "Прогноз и рекомендации")
        fc = Card("Прогноз нагрузки на следующую неделю (линейная регрессия по неделям)", pad=24, spacing=12)
        self.chart = LineChart()
        fc.add(self.chart)
        self.fc_text = label("", wrap=True)
        self.fc_text.setTextFormat(Qt.RichText)
        fc.add(self.fc_text)
        lay.addWidget(fc)
        lay.addWidget(label("Рекомендации", "H2"))
        self.recs = QVBoxLayout()
        self.recs.setSpacing(10)
        lay.addLayout(self.recs)
        lay.addStretch()

    def fill_recs(self):
        db = self.ctx.db
        an = Analyst()
        f = an.weekly_forecast(db.all_tickets())
        self.chart.set_data(f.weeks, f.counts, f.next_value)
        cats = ", ".join(f"{c} ≈ {v:.1f}" for c, v in list(f.by_category.items())[:4])
        trend = "растёт" if f.trend > 0.3 else "снижается" if f.trend < -0.3 else "примерно стабильна"
        self.fc_text.setText(
            f"Ожидается <b>≈ {f.next_value:.0f} заявок</b> на следующей неделе. Нагрузка {trend} "
            f"({f.trend:+.2f} заявки в неделю). По категориям: {cats}.<br>"
            f"<span style='color:#64748B;font-size:12px'>Основание: число заявок по неделям за последние "
            f"{len(f.weeks)} полных недель из базы. Ограничение: модель видит только тренд, сезонность "
            f"(сессия, каникулы, отопительный сезон) не учитывается.</span>")
        clear_layout(self.recs)
        for r in an.recommendations(db.all_tickets(), db.executor_stats()):
            box = QFrame()
            box.setObjectName({"high": "RecHigh", "mid": "RecMid", "info": "RecInfo"}[r.level])
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            hd = QHBoxLayout()
            hd.addWidget(label(r.title, "H2"))
            hd.addStretch()
            hd.addWidget(badge({"high": "Важно", "mid": "Внимание", "info": "Совет"}[r.level],
                               {"high": "h", "mid": "w", "info": "n"}[r.level]))
            bl.addLayout(hd)
            bl.addWidget(label(r.text, wrap=True))
            bl.addWidget(label("Основание: " + r.basis, "Note", wrap=True))
            self.recs.addWidget(box)

    def build_classifier(self):
        w, lay = tab_body()
        self.tabs.addTab(w, "Анализ текста заявки")
        c = Card("Введите текст заявки", pad=24, spacing=12)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Например: в 214 кабинете не включается проектор, пара сорвана")
        self.input.setFixedHeight(80)
        c.add(self.input)
        c.add(button("Проанализировать", slot=self.classify), align=Qt.AlignLeft)
        lay.addWidget(c)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.cat_card = Card("Категория — вероятности", pad=24, spacing=10)
        self.cat_bars = BarChart(fmt=lambda v: f"{v:.0%}", label_w=100)
        self.cat_card.add(self.cat_bars)
        self.cat_why = label("", "Note", wrap=True)
        self.cat_card.add(self.cat_why)
        self.cat_card.lay.addStretch()
        self.prio_card = Card("Приоритет и срок", pad=24, spacing=10)
        self.prio_bars = BarChart(fmt=lambda v: f"{v:.0%}", label_w=100, color="#F59E0B")
        self.prio_card.add(self.prio_bars)
        self.time_text = label("", wrap=True)
        self.time_text.setTextFormat(Qt.RichText)
        self.prio_card.add(self.time_text)
        self.imp_bars = BarChart(fmt=lambda v: f"{v:.0%}", label_w=140, color="#94A3B8")
        self.prio_card.add(label("Что влияет на прогноз срока (важность признаков)", "Label"))
        self.prio_card.add(self.imp_bars)
        self.prio_card.lay.addStretch()
        for c in (self.cat_card, self.prio_card):
            c.setSizePolicy(c.sizePolicy().horizontalPolicy(), c.sizePolicy().Policy.Preferred)
        row.addWidget(self.cat_card, 1)
        row.addWidget(self.prio_card, 1)
        self.result_box = QWidget()
        self.result_box.setLayout(row)
        self.result_box.hide()
        lay.addWidget(self.result_box)
        lay.addWidget(label("Ограничения: модель обучена на ~200 примерах (обучающий набор + заявки из базы), "
                            "поэтому на редких формулировках может ошибаться — при уверенности ниже 40% выводится "
                            "предупреждение. Приоритет по тексту определяется хуже категории: срочность часто "
                            "зависит от контекста, которого нет в тексте. Окончательное решение принимает человек.",
                            "Note", wrap=True))
        lay.addStretch()

    def classify(self):
        text = self.input.toPlainText().strip()
        if len(text) < 3:
            return self.ctx.error("Введите текст заявки (хотя бы несколько слов)")
        ai = self.ctx.ai
        cat, prio = ai.analyze_text(text)
        self.cat_bars.set_items(cat.probabilities[:5])
        words = ", ".join(f"«{w}» (+{v:.2f})" for w, v in cat.keywords) or "ключевых слов не найдено"
        warn = "" if cat.confident else " ⚠ ИИ не уверен — проверьте вручную."
        self.cat_why.setText(f"Итог: {cat.label} ({cat.confidence:.0%}). Основание — слова и их вклад: {words}.{warn}")
        self.prio_bars.set_items(prio.probabilities)
        hours = ai.predict_hours(cat.label, prio.label)
        n, med = ai.predictor.similar(cat.label, prio.label)
        if hours is not None:
            self.time_text.setText(
                f"Приоритет: <b>{prio.label}</b> ({prio.confidence:.0%}). Прогноз срока решения: <b>≈ {hours:.0f} ч</b> "
                f"(средняя ошибка модели ± {ai.predictor.mae:.0f} ч). Похожих решённых заявок: {n}"
                + (f", медиана {med:.0f} ч." if med else "."))
        self.imp_bars.set_items([(g, float(v)) for g, v in ai.predictor.importances()])
        self.result_box.show()

    def build_tests(self):
        w, lay = tab_body()
        self.tabs.addTab(w, "Проверка ИИ (3 набора)")
        c = Card("Тестирование модели на трёх независимых наборах данных", pad=24, spacing=12)
        c.add(label("Наборы не участвуют в обучении: типичные заявки, длинные перефразированные описания и короткие "
                    "сообщения с опечатками и сленгом. Для каждого считается доля верных ответов.", "Muted", wrap=True))
        c.add(button("Запустить проверку", slot=self.run_tests), align=Qt.AlignLeft)
        lay.addWidget(c)
        self.sum_card = Card(pad=0, spacing=0)
        self.sum_table = make_table(["Набор данных", "Примеров", "Точность: категория", "Точность: приоритет",
                                     "Приоритет ±1 уровень"], stretch_col=0)
        self.sum_card.add(self.sum_table)
        self.sum_card.hide()
        lay.addWidget(self.sum_card)
        self.det_card = Card(pad=0, spacing=0)
        hd = QHBoxLayout()
        hd.setContentsMargins(20, 16, 20, 12)
        hd.addWidget(label("Подробно по набору", "H2"))
        hd.addStretch()
        self.det_sel = QComboBox()
        self.det_sel.setFixedWidth(360)
        self.det_sel.currentIndexChanged.connect(self.show_detail)
        hd.addWidget(self.det_sel)
        self.det_card.add(hd)
        self.det_table = make_table(["Текст", "Категория (ожид.)", "Ответ ИИ", "Уверенность", "Приоритет (ожид.)",
                                     "Ответ ИИ"], stretch_col=0)
        self.det_card.add(self.det_table)
        self.det_card.hide()
        lay.addWidget(self.det_card)
        lay.addStretch()

    def run_tests(self):
        self.test_results = []
        for name, path in test_set_paths():
            self.test_results.append((name, self.ctx.ai.evaluate(path)))
        tb = self.sum_table
        tb.setRowCount(len(self.test_results))
        for i, (name, r) in enumerate(self.test_results):
            for j, v in enumerate([name, len(r["rows"]), f"{r['cat_acc']:.0%}", f"{r['prio_acc']:.0%}",
                                   f"{r['prio_near']:.0%}"]):
                good = j == 2 and r["cat_acc"] >= 0.8
                tb.setItem(i, j, cell(v, bold=j in (0, 2), color="#15803D" if good else None))
        fit_table_height(tb)
        self.sum_card.show()
        self.det_sel.blockSignals(True)
        self.det_sel.clear()
        for name, _ in self.test_results:
            self.det_sel.addItem(name)
        self.det_sel.blockSignals(False)
        self.show_detail()
        self.det_card.show()
        self.ctx.toast("Проверка завершена", f"Наборов: {len(self.test_results)}")

    def show_detail(self):
        i = self.det_sel.currentIndex()
        if i < 0:
            return
        rows = self.test_results[i][1]["rows"]
        tb = self.det_table
        tb.setRowCount(len(rows))
        for k, r in enumerate(rows):
            ok_c, ok_p = r["cat"] == r["cat_pred"], r["prio"] == r["prio_pred"]
            vals = [(r["text"], None), (r["cat"], None), (("✓ " if ok_c else "✗ ") + r["cat_pred"],
                                                          "#15803D" if ok_c else "#B91C1C"),
                    (f"{r['cat_conf']:.0%}", None), (r["prio"], None),
                    (("✓ " if ok_p else "✗ ") + r["prio_pred"], "#15803D" if ok_p else "#B91C1C")]
            for j, (v, col) in enumerate(vals):
                tb.setItem(k, j, cell(v, color=col, bold=col is not None))
        fit_table_height(tb)

    def build_about(self):
        w, lay = tab_body()
        self.tabs.addTab(w, "О модели")
        self.about = Card("Как устроен ИИ", pad=24, spacing=10)
        self.about_text = label("", wrap=True)
        self.about_text.setTextFormat(Qt.RichText)
        self.about.add(self.about_text)
        lay.addWidget(self.about)
        lay.addStretch()

    def fill_about(self):
        ai = self.ctx.ai
        ai.ensure()
        p = ai.predictor
        mae = f"средняя абсолютная ошибка на кросс-валидации <b>{p.mae:.1f} ч</b>" if p.mae is not None \
            else "мало данных для оценки ошибки"
        self.about_text.setText(
            "<b>1. Классификатор заявок</b> — TF-IDF (слова с простым стеммингом + символьные n-граммы 3–4) и "
            "логистическая регрессия (scikit-learn). Две модели: категория (8 классов) и приоритет (3 класса). "
            f"Обучено на <b>{ai.classifier.n_samples}</b> примерах: data/ai_training.csv + все заявки из базы.<br><br>"
            "<b>2. Прогноз срока решения</b> — случайный лес (RandomForestRegressor, 200 деревьев). Признаки: "
            "категория, приоритет, число открытых заявок этой категории, день недели, час. "
            f"Обучено на <b>{p.n_samples}</b> решённых заявках, {mae}.<br><br>"
            "<b>3. ИИ-аналитик</b> — линейная регрессия для прогноза числа заявок по неделям и анализ "
            "закономерностей: проблемные места, рост категорий, перегрузка исполнителей, просрочки.<br><br>"
            "<b>Связь с принятием решений:</b> прогноз ИИ — один из критериев AHP при ранжировании заявок; "
            "подсказки категории ускоряют маршрутизацию; рекомендации подсказывают, где нужна плановая проверка.<br><br>"
            f"<span style='color:#64748B'>Модель обучена: {ai.trained_at:%d.%m.%Y %H:%M}. Модель переобучается при "
            "каждом запуске программы и по кнопке «Переобучить модель», поэтому учитывает новые заявки.</span>")

    def retrain(self):
        self.ctx.ai.train()
        p = self.ctx.ai.predictor
        self.ctx.toast("Модель переобучена",
                       f"Примеров: {self.ctx.ai.classifier.n_samples}, ошибка срока ± {p.mae:.0f} ч" if p.mae
                       else f"Примеров: {self.ctx.ai.classifier.n_samples}")
        self.refresh()

    def refresh(self, **kw):
        self.ctx.ai.ensure()
        self.fill_recs()
        self.fill_about()
