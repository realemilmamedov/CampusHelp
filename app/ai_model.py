import csv
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.model_selection import cross_val_score
from sklearn.pipeline import FeatureUnion

from .config import CATEGORIES, CATEGORY_IMPACT, DATA_DIR, PRIORITIES, PRIORITY_SCORE, SLA_DAYS

FMT = "%Y-%m-%d %H:%M:%S"
STOP = {"в", "на", "и", "не", "с", "у", "по", "из", "за", "к", "от", "до", "а", "но", "что", "это", "очень",
        "нет", "уже", "все", "всё", "при", "для", "так", "же", "его", "ее", "её", "мы", "я", "он", "она",
        "прямо", "после", "во", "со", "то", "или"}
ENDINGS = sorted(["ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "ая", "яя", "ое", "ее", "ые", "ие",
                  "ой", "ей", "ий", "ый", "ов", "ев", "ах", "ях", "ам", "ям", "ом", "ем", "ть", "ет", "ит",
                  "ут", "ют", "ат", "ят", "ся", "сь", "а", "я", "о", "е", "ы", "и", "у", "ю", "ь"],
                 key=len, reverse=True)
CONFIDENCE_THRESHOLD = 0.40


def normalize(text: str) -> str:
    return (text or "").lower().replace("ё", "е")


def stem(word: str) -> str:
    for e in ENDINGS:
        if word.endswith(e) and len(word) - len(e) >= 3:
            return word[: -len(e)]
    return word


def tokenize(text: str):
    words = re.findall(r"[a-zа-я0-9\-]+", normalize(text))
    return [stem(w) for w in words if w not in STOP and len(w) > 1]


def plural(n, one, few, many):
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def load_csv(path):
    with open(path, encoding="utf-8") as f:
        return [(r["text"], r["category"], r["priority"]) for r in csv.DictReader(f, delimiter=";")]


@dataclass
class Prediction:
    label: str
    confidence: float
    probabilities: list
    keywords: list

    @property
    def confident(self):
        return self.confidence >= CONFIDENCE_THRESHOLD


class TicketClassifier:
    def __init__(self):
        self.words = TfidfVectorizer(tokenizer=tokenize, token_pattern=None, lowercase=False, ngram_range=(1, 2),
                                     sublinear_tf=True)
        self.chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 4), preprocessor=normalize,
                                     sublinear_tf=True, min_df=1)
        self.features = FeatureUnion([("words", self.words), ("chars", self.chars)])
        self.cat_model = LogisticRegression(C=8, max_iter=3000, class_weight="balanced")
        self.prio_model = LogisticRegression(C=4, max_iter=3000, class_weight="balanced")
        self.n_samples = 0
        self.trained = False

    def fit(self, samples):
        texts = [s[0] for s in samples]
        x = self.features.fit_transform(texts)
        self.cat_model.fit(x, [s[1] for s in samples])
        self.prio_model.fit(x, [s[2] for s in samples])
        self.n_samples = len(samples)
        self.trained = True
        return self

    def _predict(self, model, text) -> Prediction:
        x = self.features.transform([text])
        proba = model.predict_proba(x)[0]
        order = np.argsort(-proba)
        classes = list(model.classes_)
        best = order[0]
        n_words = len(self.words.vocabulary_)
        row = x.tocsr()
        coef = model.coef_[best] if model.coef_.shape[0] > 1 else model.coef_[0]
        names = self.words.get_feature_names_out()
        contrib = []
        for idx, val in zip(row.indices, row.data):
            if idx < n_words:
                contrib.append((names[idx], float(val * coef[idx])))
        contrib = [c for c in sorted(contrib, key=lambda c: -c[1]) if c[1] > 0][:5]
        return Prediction(classes[best], float(proba[best]),
                          [(classes[i], float(proba[i])) for i in order], contrib)

    def predict_category(self, text) -> Prediction:
        return self._predict(self.cat_model, text)

    def predict_priority(self, text) -> Prediction:
        return self._predict(self.prio_model, text)


class ResolutionPredictor:
    GROUPS = ["Категория", "Приоритет", "Загрузка службы", "День недели", "Время суток"]

    def __init__(self):
        self.model = RandomForestRegressor(n_estimators=200, max_depth=6, min_samples_leaf=2, random_state=0)
        self.trained = False
        self.mae = None
        self.n_samples = 0
        self.history = []

    @staticmethod
    def features(category, priority, load, created: datetime):
        onehot = [1.0 if category == c else 0.0 for c in CATEGORIES]
        return onehot + [PRIORITY_SCORE.get(priority, 1), load, created.weekday(), created.hour]

    def fit(self, tickets):
        rows = sorted((t for t in tickets), key=lambda t: t["created_at"])
        xs, ys, self.history = [], [], []
        for t in rows:
            if not t["resolved_at"]:
                continue
            created = datetime.strptime(t["created_at"], FMT)
            hours = (datetime.strptime(t["resolved_at"], FMT) - created).total_seconds() / 3600
            load = self._load_at(rows, t)
            xs.append(self.features(t["category"], t["priority"], load, created))
            ys.append(hours)
            self.history.append((t["category"], t["priority"], hours))
        self.n_samples = len(xs)
        if len(xs) < 8:
            self.trained = False
            return self
        x, y = np.array(xs), np.array(ys)
        folds = min(5, len(xs) // 4)
        self.mae = float(-cross_val_score(self.model, x, y, cv=folds, scoring="neg_mean_absolute_error").mean())
        self.model.fit(x, y)
        self.trained = True
        return self

    @staticmethod
    def _load_at(rows, t):
        c = t["created_at"]
        return sum(1 for r in rows if r["category"] == t["category"] and r["created_at"] < c
                   and (r["resolved_at"] is None or r["resolved_at"] > c))

    def predict(self, category, priority, load=0, created=None):
        created = created or datetime.now()
        if not self.trained:
            return None
        x = np.array([self.features(category, priority, load, created)])
        return float(self.model.predict(x)[0])

    def importances(self):
        if not self.trained:
            return []
        imp = self.model.feature_importances_
        n = len(CATEGORIES)
        vals = [imp[:n].sum(), imp[n], imp[n + 1], imp[n + 2], imp[n + 3]]
        return sorted(zip(self.GROUPS, vals), key=lambda g: -g[1])

    def similar(self, category, priority):
        hrs = [h for c, p, h in self.history if c == category and p == priority]
        if not hrs:
            hrs = [h for c, _, h in self.history if c == category]
        return (len(hrs), float(np.median(hrs))) if hrs else (0, None)


@dataclass
class Recommendation:
    level: str
    title: str
    text: str
    basis: str


@dataclass
class Forecast:
    weeks: list
    counts: list
    next_value: float
    trend: float
    by_category: dict = field(default_factory=dict)


class Analyst:
    def __init__(self, today=None):
        self.today = today or datetime.now()

    def weekly_forecast(self, tickets, n_weeks=10) -> Forecast:
        start = (self.today - timedelta(days=self.today.weekday())).replace(hour=0, minute=0, second=0,
                                                                              microsecond=0)
        week_starts = [start - timedelta(weeks=i) for i in range(n_weeks, 0, -1)]
        counts = [0] * n_weeks
        cat_counts = defaultdict(lambda: [0] * n_weeks)
        for t in tickets:
            d = datetime.strptime(t["created_at"], FMT)
            for i, ws in enumerate(week_starts):
                if ws <= d < ws + timedelta(weeks=1):
                    counts[i] += 1
                    cat_counts[t["category"]][i] += 1
        x = np.arange(n_weeks).reshape(-1, 1)
        lr = LinearRegression().fit(x, counts)
        nxt = max(float(lr.predict([[n_weeks]])[0]), 0.0)
        by_cat = {}
        for c, arr in cat_counts.items():
            m = LinearRegression().fit(x, arr)
            by_cat[c] = max(float(m.predict([[n_weeks]])[0]), 0.0)
        labels = [ws.strftime("%d.%m") for ws in week_starts]
        return Forecast(labels, counts, nxt, float(lr.coef_[0]), dict(sorted(by_cat.items(), key=lambda kv: -kv[1])))

    def recommendations(self, tickets, executor_stats) -> list:
        recs = []
        recent = [t for t in tickets if (self.today - datetime.strptime(t["created_at"], FMT)).days <= 45]

        spots = Counter((t["location"], t["category"]) for t in recent)
        for (loc, cat), n in spots.most_common():
            if n < 3:
                break
            recs.append(Recommendation(
                "high" if n >= 5 else "mid", f"Проблемное место: {loc}",
                f"За 45 дней {n} {plural(n, 'заявка', 'заявки', 'заявок')} категории «{cat}». Вместо разовых ремонтов рекомендуется плановая "
                f"проверка/замена оборудования в этом месте.",
                f"Заявки с полем «Место» = {loc} и категорией {cat}, созданные за последние 45 дней"))
            if len(recs) >= 4:
                break

        def window(a, b):
            return Counter(t["category"] for t in tickets
                           if a <= (self.today - datetime.strptime(t["created_at"], FMT)).days < b)
        cur, prev = window(0, 21), window(21, 42)
        for cat in CATEGORIES:
            if cur[cat] >= 3 and cur[cat] >= 1.5 * max(prev[cat], 1):
                recs.append(Recommendation(
                    "mid", f"Рост заявок: {cat}",
                    f"{cur[cat]} {plural(cur[cat], 'заявка', 'заявки', 'заявок')} за последние 3 недели против {prev[cat]} за 3 недели до этого. "
                    f"Стоит выделить дополнительное время исполнителям этой категории.",
                    "Число заявок по категориям в двух соседних окнах по 21 дню"))

        loads = [e["load"] for e in executor_stats]
        if loads and sum(loads):
            avg = sum(loads) / len(loads)
            for e in executor_stats:
                if e["load"] >= 3 and e["load"] > 1.5 * avg:
                    recs.append(Recommendation(
                        "mid", f"Перегрузка: {e['name']}",
                        f"В работе {e['load']} {plural(e['load'], 'заявка', 'заявки', 'заявок')} при среднем {avg:.1f} на исполнителя. "
                        f"Часть новых заявок лучше передавать коллегам (см. «Анализ решений» → TOPSIS).",
                        "Количество незакрытых заявок, назначенных на каждого исполнителя"))

        overdue = [t for t in tickets if t["status"] != "Решена"
                   and (self.today - datetime.strptime(t["created_at"], FMT)).days >= SLA_DAYS]
        if overdue:
            high = [t for t in overdue if t["priority"] == "Высокий"]
            ids = ", ".join(f"#{t['id']}" for t in sorted(overdue, key=lambda t: t["created_at"])[:6])
            recs.append(Recommendation(
                "high" if high else "mid", f"Просрочено заявок: {len(overdue)}",
                f"Не решены дольше {SLA_DAYS} дней (из них с высоким приоритетом: {len(high)}). "
                f"В первую очередь: {ids}.",
                f"Заявки со статусом не «Решена», созданные более {SLA_DAYS} дней назад"))

        unassigned = [t for t in tickets if t["status"] == "Новая" and not t["executor_id"]]
        if unassigned:
            recs.append(Recommendation(
                "info", f"Без исполнителя: {len(unassigned)}",
                "Назначьте исполнителей — в карточке заявки ИИ и TOPSIS подскажут лучшего.",
                "Заявки со статусом «Новая» и пустым полем «Исполнитель»"))

        dur = defaultdict(list)
        for t in tickets:
            if t["resolved_at"]:
                dur[t["category"]].append((datetime.strptime(t["resolved_at"], FMT)
                                           - datetime.strptime(t["created_at"], FMT)).total_seconds() / 86400)
        if dur:
            slow = max(dur, key=lambda c: np.mean(dur[c]))
            recs.append(Recommendation(
                "info", f"Дольше всего решаются: {slow}",
                f"В среднем {np.mean(dur[slow]):.1f} дн. (по {len(dur[slow])} {plural(len(dur[slow]), 'заявке', 'заявкам', 'заявкам')}). Возможно, нужен запас "
                f"материалов или подрядчик для этой категории.",
                "Время от создания до решения по всем решённым заявкам"))
        order = {"high": 0, "mid": 1, "info": 2}
        return sorted(recs, key=lambda r: order[r.level])


class CampusAI:

    def __init__(self, db=None):
        self.db = db
        self.classifier = TicketClassifier()
        self.predictor = ResolutionPredictor()
        self.trained_at = None

    def training_samples(self):
        samples = load_csv(os.path.join(DATA_DIR, "ai_training.csv"))
        if self.db is not None:
            for t in self.db.all_tickets():
                samples.append((f"{t['title']}. {t['description']}", t["category"], t["priority"]))
        return samples

    def train(self):
        samples = self.training_samples()
        self.classifier.fit(samples)
        if self.db is not None:
            self.predictor.fit(self.db.all_tickets())
        self.trained_at = datetime.now()
        return self

    def ensure(self):
        if self.trained_at is None:
            self.train()

    def analyze_text(self, text):
        self.ensure()
        return self.classifier.predict_category(text), self.classifier.predict_priority(text)

    def predict_hours(self, category, priority, created=None):
        self.ensure()
        load = 0
        if self.db is not None:
            load = sum(1 for t in self.db.open_tickets() if t["category"] == category)
        return self.predictor.predict(category, priority, load, created)

    def evaluate(self, path):
        self.ensure()
        rows = load_csv(path)
        results = []
        for text, cat, prio in rows:
            pc, pp = self.analyze_text(text)
            results.append({"text": text, "cat": cat, "cat_pred": pc.label, "cat_conf": pc.confidence,
                            "prio": prio, "prio_pred": pp.label, "prio_conf": pp.confidence})
        n = len(results) or 1
        return {"rows": results,
                "cat_acc": sum(r["cat"] == r["cat_pred"] for r in results) / n,
                "prio_acc": sum(r["prio"] == r["prio_pred"] for r in results) / n,
                "prio_near": sum(abs(PRIORITIES.index(r["prio"]) - PRIORITIES.index(r["prio_pred"])) <= 1
                                 for r in results) / n}


def test_set_paths():
    d = os.path.join(DATA_DIR, "test_sets")
    names = {"set1_typical.csv": "Набор 1 — типичные заявки",
             "set2_paraphrased.csv": "Набор 2 — длинные перефразированные описания",
             "set3_short_noisy.csv": "Набор 3 — короткие, с опечатками и сленгом"}
    return [(names[f], os.path.join(d, f)) for f in sorted(names) if os.path.exists(os.path.join(d, f))]


def impact_of(category):
    return CATEGORY_IMPACT.get(category, 1)
