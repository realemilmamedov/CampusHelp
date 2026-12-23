import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime

from . import seed
from .config import (CATEGORIES, PRIORITIES, ROLES, SLA_DAYS, STAFF, STATUSES, DB_PATH)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  login TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
  full_name TEXT NOT NULL, short TEXT NOT NULL, role TEXT NOT NULL, dept TEXT);
CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL, location TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'Низкий',
  status TEXT NOT NULL DEFAULT 'Новая', contact TEXT,
  author_id INTEGER NOT NULL REFERENCES users(id),
  executor_id INTEGER REFERENCES users(id), photo TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, resolved_at TEXT);
CREATE TABLE IF NOT EXISTS comments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL, sub TEXT,
  is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_tickets_status ON tickets(status);
CREATE INDEX IF NOT EXISTS ix_tickets_created ON tickets(created_at);
"""

FMT = "%Y-%m-%d %H:%M:%S"


class ValidationError(Exception):
    pass


class PermissionDenied(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2${salt}${digest}"


def check_password(stored: str, password: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    test = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return hmac.compare_digest(test, digest)


def now() -> str:
    return datetime.now().strftime(FMT)


def parse_dt(s: str) -> datetime:
    return datetime.strptime(s, FMT)


def make_short(full_name: str) -> str:
    parts = full_name.split()
    return f"{parts[0]} {parts[1][0]}." if len(parts) > 1 else parts[0]


def executor_label(row) -> str:
    return f"{row['full_name']} ({row['dept']})" if row["dept"] else row["full_name"]


BASE_SQL = ("SELECT t.*, a.short AS author_short, a.full_name AS author_name, a.role AS author_role, "
            "e.full_name AS exec_name, e.dept AS exec_dept "
            "FROM tickets t JOIN users a ON a.id=t.author_id LEFT JOIN users e ON e.id=t.executor_id ")


class Database:
    def __init__(self, path: str = DB_PATH):
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.create_function("pylower", 1, lambda s: (s or "").lower())
        self.init()

    def close(self):
        self.conn.close()

    def q(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()

    def init(self):
        self.conn.executescript(SCHEMA)
        if self.one("SELECT COUNT(*) FROM users")[0] == 0:
            self._seed()
        self.conn.commit()

    def _seed(self):
        ids = {}
        for login, pw, full, short, role, dept in seed.SEED_USERS:
            cur = self.conn.execute(
                "INSERT INTO users(login,password_hash,full_name,short,role,dept) VALUES(?,?,?,?,?,?)",
                (login, hash_password(pw), full, short, role, dept))
            ids[login] = cur.lastrowid
        history = seed.generate_history()
        rows = sorted(history + seed.BASE_TICKETS, key=lambda t: t[8])
        base_ids = {}
        for t in rows:
            title, desc, cat, loc, prio, st, author, ex, created, resolved = t
            cur = self.conn.execute(
                "INSERT INTO tickets(title,description,category,location,priority,status,author_id,executor_id,"
                "created_at,updated_at,resolved_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (title, desc, cat, loc, prio, st, ids[author], ids.get(ex), created + ":00",
                 (resolved or created) + ":00", resolved + ":00" if resolved else None))
            if t in seed.BASE_TICKETS:
                base_ids[seed.BASE_TICKETS.index(t)] = cur.lastrowid
        for idx, login, text, ts in seed.SEED_COMMENTS:
            self.conn.execute("INSERT INTO comments(ticket_id,user_id,text,created_at) VALUES(?,?,?,?)",
                              (base_ids[idx], ids[login], text, ts + ":00"))

    def authenticate(self, login: str, password: str):
        row = self.one("SELECT * FROM users WHERE lower(login)=?", (login.strip().lower(),))
        if row and check_password(row["password_hash"], password):
            return row
        return None

    def get_user(self, uid):
        return self.one("SELECT * FROM users WHERE id=?", (uid,))

    def _validate_user(self, full_name, login, password, role, dept, uid=None, password_required=True):
        full_name, login = (full_name or "").strip(), (login or "").strip().lower()
        if len(full_name) < 3:
            raise ValidationError("ФИО должно быть не короче 3 символов")
        if len(full_name) > 80:
            raise ValidationError("ФИО слишком длинное (максимум 80 символов)")
        if len(login) < 3 or not all(ch.isalnum() or ch in "._-@" for ch in login):
            raise ValidationError("Логин — от 3 символов: буквы, цифры, точка, дефис, @")
        if password_required or password:
            if len(password or "") < 4:
                raise ValidationError("Пароль должен быть не короче 4 символов")
        if role not in ROLES:
            raise ValidationError("Выберите роль из списка")
        dup = self.one("SELECT id FROM users WHERE lower(login)=? AND id IS NOT ?", (login, uid))
        if dup:
            raise ValidationError("Такой логин уже занят")
        dept = (dept or "").strip()[:40] or None
        if role == "executor" and not dept:
            raise ValidationError("Для исполнителя укажите отдел (например, IT или АХЧ)")
        return full_name, login, (dept if role == "executor" else None)

    def register(self, full_name, login, password):
        full_name, login, _ = self._validate_user(full_name, login, password, "user", None)
        cur = self.conn.execute(
            "INSERT INTO users(login,password_hash,full_name,short,role) VALUES(?,?,?,?,?)",
            (login, hash_password(password), full_name, make_short(full_name), "user"))
        self.conn.commit()
        return self.get_user(cur.lastrowid)

    def list_users(self, query=""):
        sql = "SELECT u.*, (SELECT COUNT(*) FROM tickets t WHERE t.author_id=u.id) AS n FROM users u "
        args = []
        if query.strip():
            sql += "WHERE pylower(u.full_name) LIKE ? OR pylower(u.login) LIKE ? OR pylower(u.dept) LIKE ? "
            args = [f"%{query.strip().lower()}%"] * 3
        sql += ("ORDER BY CASE u.role WHEN 'rector' THEN 0 WHEN 'admin' THEN 1 WHEN 'executor' THEN 2 ELSE 3 END, "
                "u.full_name")
        return self.q(sql, args)

    def create_user(self, actor, full_name, login, password, role, dept=None):
        self._require_staff(actor)
        full_name, login, dept = self._validate_user(full_name, login, password, role, dept)
        cur = self.conn.execute(
            "INSERT INTO users(login,password_hash,full_name,short,role,dept) VALUES(?,?,?,?,?,?)",
            (login, hash_password(password), full_name, make_short(full_name), role, dept))
        self.notify(cur.lastrowid, "Добро пожаловать в Campus Help!", f"Ваша роль: {ROLES[role]}")
        self.conn.commit()
        return cur.lastrowid

    def update_user(self, actor, uid, full_name, login, password, role, dept=None):
        self._require_staff(actor)
        target = self.get_user(uid)
        if target is None:
            raise ValidationError("Пользователь не найден")
        if uid == actor["id"] and role != target["role"]:
            raise ValidationError("Свою роль изменить нельзя — попросите другого администратора или ректора")
        full_name, login, dept = self._validate_user(full_name, login, password, role, dept, uid=uid,
                                                     password_required=False)
        self.conn.execute("UPDATE users SET full_name=?, short=?, login=?, role=?, dept=? WHERE id=?",
                          (full_name, make_short(full_name), login, role, dept, uid))
        if password:
            self.conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), uid))
        if role != "executor":
            self.conn.execute("UPDATE tickets SET executor_id=NULL WHERE executor_id=? AND status!='Решена'", (uid,))
        if role != target["role"]:
            self.notify(uid, "Ваша роль изменена", f"{ROLES[target['role']]} → {ROLES[role]}")
        self.conn.commit()

    def delete_user(self, actor, uid):
        self._require_staff(actor)
        if uid == actor["id"]:
            raise ValidationError("Нельзя удалить свою учётную запись")
        if self.get_user(uid) is None:
            raise ValidationError("Пользователь не найден")
        photos = [r["photo"] for r in self.q("SELECT photo FROM tickets WHERE author_id=? AND photo IS NOT NULL",
                                              (uid,))]
        self.conn.execute("UPDATE tickets SET executor_id=NULL WHERE executor_id=?", (uid,))
        self.conn.execute("DELETE FROM comments WHERE user_id=?", (uid,))
        self.conn.execute("DELETE FROM notifications WHERE user_id=?", (uid,))
        self.conn.execute("DELETE FROM tickets WHERE author_id=?", (uid,))
        self.conn.execute("DELETE FROM users WHERE id=?", (uid,))
        self.conn.commit()
        return photos

    def executors(self):
        return self.q("SELECT * FROM users WHERE role='executor' ORDER BY full_name")

    @staticmethod
    def _require_staff(actor):
        if actor is None or actor["role"] not in STAFF:
            raise PermissionDenied("Управлять пользователями может только администратор или ректор")

    @staticmethod
    def validate_ticket(title, category, location, description, priority=None):
        title, location, description = title.strip(), location.strip(), description.strip()
        if not title:
            raise ValidationError("Укажите заголовок заявки")
        if len(title) > 120:
            raise ValidationError("Заголовок слишком длинный (максимум 120 символов)")
        if category not in CATEGORIES:
            raise ValidationError("Выберите категорию")
        if not location:
            raise ValidationError("Укажите кабинет или место")
        if len(location) > 80:
            raise ValidationError("Место слишком длинное (максимум 80 символов)")
        if len(description) > 2000:
            raise ValidationError("Описание слишком длинное (максимум 2000 символов)")
        if priority is not None and priority not in PRIORITIES:
            raise ValidationError("Выберите приоритет")
        return title, location, description

    def create_ticket(self, author, title, category, location, priority, description="", contact="", photo=None):
        title, location, description = self.validate_ticket(title, category, location, description, priority)
        contact = (contact or "").strip()
        if contact and not all(ch.isdigit() or ch in "+-() " for ch in contact):
            raise ValidationError("Телефон может содержать только цифры, пробелы и символы + - ( )")
        ts = now()
        cur = self.conn.execute(
            "INSERT INTO tickets(title,description,category,location,priority,status,contact,author_id,photo,"
            "created_at,updated_at) VALUES(?,?,?,?,?,'Новая',?,?,?,?,?)",
            (title, description, category, location, priority, contact[:40], author["id"], photo, ts, ts))
        tid = cur.lastrowid
        for a in self.q("SELECT id FROM users WHERE role IN ('admin','rector')"):
            if a["id"] != author["id"]:
                self.notify(a["id"], f"Новая заявка #{tid}", title)
        self.conn.commit()
        return tid

    def get_ticket(self, tid):
        return self.one(BASE_SQL + "WHERE t.id=?", (tid,))

    def counts(self):
        c = {s: 0 for s in STATUSES}
        for r in self.q("SELECT status, COUNT(*) n FROM tickets GROUP BY status"):
            c[r["status"]] = r["n"]
        c["total"] = sum(c[s] for s in STATUSES)
        return c

    def recent(self, limit=5):
        return self.q(BASE_SQL + "ORDER BY t.created_at DESC, t.id DESC LIMIT ?", (limit,))

    def search_tickets(self, query="", status="", category="", page=1, per_page=8):
        where, args = [], []
        q = query.strip()
        if q:
            like = f"%{q.lower()}%"
            where.append("(pylower(t.title) LIKE ? OR pylower(t.description) LIKE ? OR pylower(t.location) LIKE ? "
                         "OR pylower(a.full_name) LIKE ? OR pylower(a.short) LIKE ? OR CAST(t.id AS TEXT)=?)")
            args += [like] * 5 + [q.lstrip("#")]
        if status in STATUSES:
            where.append("t.status=?")
            args.append(status)
        if category in CATEGORIES:
            where.append("t.category=?")
            args.append(category)
        w = (" WHERE " + " AND ".join(where)) if where else ""
        total = self.one("SELECT COUNT(*) FROM tickets t JOIN users a ON a.id=t.author_id" + w, args)[0]
        pages = max((total + per_page - 1) // per_page, 1)
        page = min(max(page, 1), pages)
        rows = self.q(BASE_SQL + w + " ORDER BY t.created_at DESC, t.id DESC LIMIT ? OFFSET ?",
                      args + [per_page, (page - 1) * per_page])
        return rows, total, page, pages

    @staticmethod
    def perms(user, t):
        admin = user["role"] in STAFF
        own = t["author_id"] == user["id"]
        return {"edit": admin or own, "delete": admin or own, "manage": admin,
                "status": admin or (user["role"] == "executor" and t["executor_id"] == user["id"])}

    def update_ticket(self, user, tid, title=None, category=None, location=None, description=None, photo=None,
                      status=None, priority=None, executor_id="keep"):
        t = self.get_ticket(tid)
        if t is None:
            raise ValidationError("Заявка не найдена")
        p = self.perms(user, t)
        upd = {}
        if title is not None:
            if not p["edit"]:
                raise PermissionDenied("Редактировать заявку может только её автор, администратор или ректор")
            title, location, description = self.validate_ticket(title, category, location, description)
            upd.update(title=title, category=category, location=location, description=description)
            if photo:
                upd["photo"] = photo
        new_status = t["status"]
        if p["manage"]:
            if priority in PRIORITIES:
                upd["priority"] = priority
            if executor_id != "keep":
                if executor_id is not None and not self.one(
                        "SELECT 1 FROM users WHERE id=? AND role='executor'", (executor_id,)):
                    raise ValidationError("Исполнитель не найден")
                if executor_id != t["executor_id"]:
                    upd["executor_id"] = executor_id
                    if executor_id:
                        row = self.get_user(executor_id)
                        self.notify(executor_id, f"Вам назначена заявка #{tid}", t["title"])
                        if t["author_id"] != user["id"]:
                            self.notify(t["author_id"], f"По заявке #{tid} назначен исполнитель", executor_label(row))
                        if t["status"] == "Новая" and status in (None, "Новая"):
                            new_status = "В работе"
        if status in STATUSES and status != t["status"]:
            if not (p["manage"] or p["status"]):
                raise PermissionDenied("Менять статус может администратор, ректор или назначенный исполнитель")
            new_status = status
        if new_status != t["status"]:
            upd["status"] = new_status
            upd["resolved_at"] = now() if new_status == "Решена" else None
            if t["author_id"] != user["id"]:
                self.notify(t["author_id"], f"Статус заявки #{tid} изменён", f"{t['status']} → {new_status}")
        if upd:
            upd["updated_at"] = now()
            cols = ", ".join(f"{k}=?" for k in upd)
            self.conn.execute(f"UPDATE tickets SET {cols} WHERE id=?", list(upd.values()) + [tid])
            self.conn.commit()
        return t, bool(upd)

    def delete_ticket(self, user, tid):
        t = self.get_ticket(tid)
        if t is None:
            raise ValidationError("Заявка не найдена")
        if not self.perms(user, t)["delete"]:
            raise PermissionDenied("Удалить заявку может только её автор, администратор или ректор")
        self.conn.execute("DELETE FROM tickets WHERE id=?", (tid,))
        self.conn.commit()
        return t

    def comments(self, tid):
        return self.q("SELECT c.*, u.short FROM comments c JOIN users u ON u.id=c.user_id "
                      "WHERE ticket_id=? ORDER BY c.id", (tid,))

    def add_comment(self, user, tid, text):
        text = text.strip()
        if not text:
            raise ValidationError("Комментарий пустой")
        if len(text) > 500:
            raise ValidationError("Комментарий слишком длинный (максимум 500 символов)")
        t = self.get_ticket(tid)
        if t is None:
            raise ValidationError("Заявка не найдена")
        self.conn.execute("INSERT INTO comments(ticket_id,user_id,text,created_at) VALUES(?,?,?,?)",
                          (tid, user["id"], text, now()))
        if t["author_id"] != user["id"]:
            self.notify(t["author_id"], f"Новый комментарий к заявке #{tid}", user["short"])
        self.conn.commit()

    def notify(self, user_id, text, sub=""):
        self.conn.execute("INSERT INTO notifications(user_id,text,sub,created_at) VALUES(?,?,?,?)",
                          (user_id, text, sub, now()))

    def pop_notifications(self, user_id, limit=3):
        rows = self.q("SELECT * FROM notifications WHERE user_id=? AND is_read=0 ORDER BY id DESC LIMIT ?",
                      (user_id, limit))
        if rows:
            self.conn.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", (user_id,))
            self.conn.commit()
        return rows

    def months(self):
        return [r[0] for r in self.q("SELECT DISTINCT substr(created_at,1,7) m FROM tickets ORDER BY m DESC")]

    def tickets_for_period(self, period="all"):
        rows = self.q(BASE_SQL + "ORDER BY t.created_at")
        return [r for r in rows if period == "all" or r["created_at"][:7] == period]

    def stats(self, period="all"):
        rows = self.tickets_for_period(period)
        total = len(rows)
        by_cat = sorted(((c, sum(1 for r in rows if r["category"] == c)) for c in CATEGORIES), key=lambda x: -x[1])
        by_cat = [x for x in by_cat if x[1]]
        by_status = [(s, sum(1 for r in rows if r["status"] == s)) for s in STATUSES]
        solved = [r for r in rows if r["resolved_at"]]
        avg = None
        if solved:
            avg = sum((parse_dt(r["resolved_at"]) - parse_dt(r["created_at"])).total_seconds()
                      for r in solved) / len(solved) / 86400
        overdue = sum(1 for r in rows if r["status"] != "Решена"
                      and (datetime.now() - parse_dt(r["created_at"])).days >= SLA_DAYS)
        return {"total": total, "by_cat": by_cat, "by_status": by_status, "avg_days": avg,
                "solved_pct": round(100 * len(solved) / total) if total else 0, "overdue": overdue}

    def all_tickets(self):
        return self.q(BASE_SQL + "ORDER BY t.created_at")

    def open_tickets(self):
        return self.q(BASE_SQL + "WHERE t.status!='Решена' ORDER BY t.created_at")

    def executor_stats(self):
        out = []
        for e in self.executors():
            load = self.one("SELECT COUNT(*) FROM tickets WHERE executor_id=? AND status!='Решена'", (e["id"],))[0]
            solved = self.q("SELECT category, created_at, resolved_at FROM tickets WHERE executor_id=? "
                            "AND resolved_at IS NOT NULL", (e["id"],))
            hours = [(parse_dt(r["resolved_at"]) - parse_dt(r["created_at"])).total_seconds() / 3600 for r in solved]
            by_cat = {}
            for r in solved:
                by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
            out.append({"id": e["id"], "name": e["full_name"], "dept": e["dept"] or "", "load": load,
                        "avg_hours": sum(hours) / len(hours) if hours else None, "solved_by_cat": by_cat,
                        "solved": len(solved)})
        return out

    def location_repeats(self, location, days=30, exclude_id=None):
        rows = self.q("SELECT created_at FROM tickets WHERE location=? AND id IS NOT ?", (location, exclude_id))
        return sum(1 for r in rows if (datetime.now() - parse_dt(r["created_at"])).days <= days)


def remove_file(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
