import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("CAMPUS_DB", os.path.join(BASE_DIR, "campus.db"))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
DATA_DIR = os.path.join(BASE_DIR, "data")

CATEGORIES = ["Мебель", "IT", "Электрика", "Сантехника", "Здание", "Климат", "Уборка", "Другое"]
PRIORITIES = ["Низкий", "Средний", "Высокий"]
STATUSES = ["Новая", "В работе", "Решена"]
ROLES = {"user": "Пользователь", "executor": "Исполнитель", "admin": "Администратор", "rector": "Ректор"}
STAFF = ("admin", "rector")
PER_PAGE = 8
SLA_DAYS = 3
MAX_PHOTO_MB = 5
ALLOWED_EXT = {"png", "jpg", "jpeg", "gif", "webp"}

MONTHS = ["", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август",
          "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]

DEPT_CATEGORIES = {
    "IT": {"IT"},
    "Сантехника": {"Сантехника"},
    "Электрика": {"Электрика", "Климат"},
    "АХЧ": {"Мебель", "Здание", "Климат", "Уборка", "Другое", "Электрика"},
}

CATEGORY_IMPACT = {"IT": 5, "Электрика": 5, "Здание": 4, "Сантехника": 4, "Климат": 3,
                   "Мебель": 2, "Уборка": 2, "Другое": 1}
PRIORITY_SCORE = {"Низкий": 1, "Средний": 2, "Высокий": 3}

C = {
    "pri": "#2563EB", "pri_d": "#1D4ED8", "dark": "#0F172A", "dark2": "#1E293B", "bg": "#F1F5F9",
    "txt": "#0F172A", "mut": "#64748B", "line": "#E2E8F0", "ph": "#94A3B8", "red": "#DC2626",
    "soft": "#F8FAFC", "blue": "#3B82F6", "amber": "#F59E0B", "green": "#22C55E",
}
STATUS_COLORS = {"Новая": "#3B82F6", "В работе": "#F59E0B", "Решена": "#22C55E"}
