from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from .config import CATEGORY_IMPACT, DEPT_CATEGORIES, PRIORITY_SCORE

RANDOM_INDEX = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49}
SAATY_SCALE = [9, 8, 7, 6, 5, 4, 3, 2, 1, 1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 6, 1 / 7, 1 / 8, 1 / 9]


def saaty_label(v: float) -> str:
    return str(int(round(v))) if v >= 1 else f"1/{int(round(1 / v))}"


@dataclass
class AHPResult:
    weights: np.ndarray
    lambda_max: float
    ci: float
    cr: float

    @property
    def consistent(self) -> bool:
        return self.cr < 0.10


def ahp_weights(matrix) -> AHPResult:
    a = np.asarray(matrix, dtype=float)
    n = a.shape[0]
    if a.shape != (n, n):
        raise ValueError("Матрица парных сравнений должна быть квадратной")
    if np.any(a <= 0):
        raise ValueError("Элементы матрицы должны быть положительными")
    if not np.allclose(a * a.T, 1.0, atol=1e-6):
        raise ValueError("Матрица должна быть обратно-симметричной: a[j][i] = 1 / a[i][j]")
    vals, vecs = np.linalg.eig(a)
    k = int(np.argmax(vals.real))
    w = np.abs(vecs[:, k].real)
    w = w / w.sum()
    lam = float(vals[k].real)
    ci = (lam - n) / (n - 1) if n > 2 else 0.0
    ri = RANDOM_INDEX.get(n, 1.49)
    cr = ci / ri if ri else 0.0
    return AHPResult(w, lam, ci, max(cr, 0.0))


CRITERIA = [
    ("priority", "Приоритет", "benefit"),
    ("age", "Время ожидания, дн.", "benefit"),
    ("impact", "Влияние на учёбу", "benefit"),
    ("repeats", "Повторы в этом месте", "benefit"),
    ("ai_hours", "Прогноз ИИ, ч", "cost"),
]

DEFAULT_AHP = [
    [1, 2, 3, 5, 5],
    [1 / 2, 1, 2, 3, 4],
    [1 / 3, 1 / 2, 1, 2, 3],
    [1 / 5, 1 / 3, 1 / 2, 1, 2],
    [1 / 5, 1 / 4, 1 / 3, 1 / 2, 1],
]


@dataclass
class RankedTicket:
    ticket: dict
    values: dict
    norm: dict
    contrib: dict
    score: float
    rank: int = 0


def ticket_features(t, repeats: int, ai_hours: float, today=None) -> dict:
    today = today or datetime.now()
    created = datetime.strptime(t["created_at"], "%Y-%m-%d %H:%M:%S")
    return {"priority": PRIORITY_SCORE.get(t["priority"], 1),
            "age": round(max((today - created).total_seconds() / 86400, 0), 1),
            "impact": CATEGORY_IMPACT.get(t["category"], 1),
            "repeats": repeats,
            "ai_hours": round(ai_hours, 1)}


def minmax(values, kind):
    lo, hi = min(values), max(values)
    if hi == lo:
        return [1.0] * len(values)
    if kind == "benefit":
        return [(v - lo) / (hi - lo) for v in values]
    return [(hi - v) / (hi - lo) for v in values]


def weighted_sum(items, weights, criteria=CRITERIA):
    if not items:
        return []
    keys = [c[0] for c in criteria]
    norm_cols = {k: minmax([f[k] for _, f in items], kind) for k, _, kind in criteria}
    out = []
    for i, (t, f) in enumerate(items):
        norm = {k: norm_cols[k][i] for k in keys}
        contrib = {k: float(weights[j]) * norm[k] for j, k in enumerate(keys)}
        out.append(RankedTicket(dict(t), f, norm, contrib, sum(contrib.values())))
    out.sort(key=lambda r: -r.score)
    for i, r in enumerate(out, 1):
        r.rank = i
    return out


TOPSIS_CRITERIA = [
    ("match", "Профиль отдела", "benefit"),
    ("load", "Текущая загрузка", "cost"),
    ("speed", "Ср. время решения, ч", "cost"),
    ("exp", "Опыт в категории", "benefit"),
]
DEFAULT_TOPSIS_WEIGHTS = [0.40, 0.25, 0.20, 0.15]


def dept_match(dept: str, category: str) -> float:
    cats = DEPT_CATEGORIES.get(dept, set())
    if category not in cats:
        return 0.0
    return 1.0 if len(cats) <= 2 else 0.6


@dataclass
class TopsisResult:
    names: list
    ids: list
    matrix: np.ndarray
    weighted: np.ndarray
    d_plus: np.ndarray
    d_minus: np.ndarray
    closeness: np.ndarray
    order: list = field(default_factory=list)


def executor_matrix(executors, category):
    rows, names, ids = [], [], []
    for e in executors:
        speed = e["avg_hours"] if e["avg_hours"] is not None else 72.0
        rows.append([dept_match(e["dept"], category), e["load"], round(speed, 1),
                     e["solved_by_cat"].get(category, 0)])
        names.append(f"{e['name']} ({e['dept']})" if e["dept"] else e["name"])
        ids.append(e["id"])
    return np.array(rows, dtype=float), names, ids


def topsis(matrix, weights, kinds) -> tuple:
    x = np.asarray(matrix, dtype=float)
    w = np.asarray(weights, dtype=float)
    if w.sum() <= 0:
        raise ValueError("Сумма весов должна быть больше нуля")
    w = w / w.sum()
    denom = np.sqrt((x ** 2).sum(axis=0))
    denom[denom == 0] = 1.0
    v = x / denom * w
    best = np.array([v[:, j].max() if k == "benefit" else v[:, j].min() for j, k in enumerate(kinds)])
    worst = np.array([v[:, j].min() if k == "benefit" else v[:, j].max() for j, k in enumerate(kinds)])
    d_plus = np.sqrt(((v - best) ** 2).sum(axis=1))
    d_minus = np.sqrt(((v - worst) ** 2).sum(axis=1))
    total = d_plus + d_minus
    closeness = np.divide(d_minus, total, out=np.zeros_like(d_minus), where=total > 0)
    return v, d_plus, d_minus, closeness


def choose_executor(executors, category, weights=None) -> TopsisResult:
    if not executors:
        raise ValueError("Нет исполнителей — назначьте роль «Исполнитель» хотя бы одному человеку")
    weights = weights or DEFAULT_TOPSIS_WEIGHTS
    m, names, ids = executor_matrix(executors, category)
    kinds = [c[2] for c in TOPSIS_CRITERIA]
    v, dp, dm, cl = topsis(m, weights, kinds)
    order = list(np.argsort(-cl))
    return TopsisResult(names, ids, m, v, dp, dm, cl, order)


def explain_topsis(res: TopsisResult, category: str) -> str:
    b = res.order[0]
    row = res.matrix[b]
    parts = []
    parts.append("отдел отвечает за эту категорию" if row[0] > 0 else "отдел не профильный")
    parts.append(f"сейчас в работе: {int(row[1])}")
    parts.append(f"среднее время решения {row[2]:.0f} ч")
    parts.append(f"решено заявок категории «{category}»: {int(row[3])}")
    txt = (f"Лучший исполнитель — {res.names[b]} (коэффициент близости {res.closeness[b]:.3f}): "
           + ", ".join(parts) + ".")
    if len(res.order) > 1:
        s = res.order[1]
        txt += f" Второй — {res.names[s]} ({res.closeness[s]:.3f})."
    return txt
