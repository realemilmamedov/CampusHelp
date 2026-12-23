import os
import tempfile
import unittest

from app.ai_model import CampusAI, tokenize, test_set_paths
from app.database import Database, PermissionDenied, ValidationError, check_password, hash_password
from app.decision import (CRITERIA, DEFAULT_AHP, ahp_weights, choose_executor, ticket_features, topsis,
                          weighted_sum)


class DBTestCase(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.remove(self.path)
        self.db = Database(self.path)
        self.admin = self.db.authenticate("admin", "admin")
        self.rector = self.db.authenticate("rector", "rector")
        self.user = self.db.authenticate("asem", "1234")

    def tearDown(self):
        self.db.close()
        os.remove(self.path)


class TestAuth(DBTestCase):
    def test_password_hash(self):
        h = hash_password("secret")
        self.assertTrue(check_password(h, "secret"))
        self.assertFalse(check_password(h, "wrong"))
        self.assertNotIn("secret", h)

    def test_login(self):
        self.assertIsNotNone(self.admin)
        self.assertIsNone(self.db.authenticate("admin", "bad"))
        self.assertIsNone(self.db.authenticate("nobody", "1234"))
        self.assertIsNotNone(self.db.authenticate("  ADMIN ", "admin"))

    def test_register_validation(self):
        with self.assertRaises(ValidationError):
            self.db.register("Ая", "new1", "1234")
        with self.assertRaises(ValidationError):
            self.db.register("Новый Человек", "ab", "1234")
        with self.assertRaises(ValidationError):
            self.db.register("Новый Человек", "admin", "1234")
        u = self.db.register("Новый Человек", "newbie", "1234")
        self.assertEqual(u["role"], "user")


class TestUsersCRUD(DBTestCase):
    def test_admin_and_rector_manage_users(self):
        for actor in (self.admin, self.rector):
            uid = self.db.create_user(actor, "Тест Тестов", f"t_{actor['login']}", "1234", "executor", "IT")
            self.db.update_user(actor, uid, "Тест Изменён", f"t_{actor['login']}", "", "admin", "")
            self.assertEqual(self.db.get_user(uid)["role"], "admin")
            self.db.delete_user(actor, uid)
            self.assertIsNone(self.db.get_user(uid))

    def test_user_cannot_manage_users(self):
        with self.assertRaises(PermissionDenied):
            self.db.create_user(self.user, "Хакер Хакеров", "hacker", "1234", "rector")

    def test_cannot_delete_or_demote_self(self):
        with self.assertRaises(ValidationError):
            self.db.delete_user(self.admin, self.admin["id"])
        with self.assertRaises(ValidationError):
            self.db.update_user(self.admin, self.admin["id"], self.admin["full_name"], "admin", "", "user")

    def test_executor_needs_dept(self):
        with self.assertRaises(ValidationError):
            self.db.create_user(self.admin, "Без Отдела", "nodept", "1234", "executor", "")

    def test_delete_user_removes_tickets(self):
        tid = self.db.create_ticket(self.user, "Тест", "IT", "Каб. 1", "Низкий")
        self.db.delete_user(self.admin, self.user["id"])
        self.assertIsNone(self.db.get_ticket(tid))


class TestTickets(DBTestCase):
    def test_crud_and_search(self):
        tid = self.db.create_ticket(self.user, "Уникальная поломка", "Мебель", "Каб. 999", "Средний", "описание")
        rows, total, *_ = self.db.search_tickets("уникальная")
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["id"], tid)
        self.db.update_ticket(self.user, tid, title="Уникальная поломка 2", category="Мебель",
                              location="Каб. 999", description="")
        self.assertEqual(self.db.get_ticket(tid)["title"], "Уникальная поломка 2")
        self.db.delete_ticket(self.user, tid)
        self.assertIsNone(self.db.get_ticket(tid))

    def test_validation(self):
        bad = [("", "IT", "Каб", ""), ("x" * 121, "IT", "Каб", ""), ("Ок", "Нет такой", "Каб", ""),
               ("Ок", "IT", "", ""), ("Ок", "IT", "Каб", "x" * 2001)]
        for title, cat, loc, desc in bad:
            with self.assertRaises(ValidationError):
                self.db.create_ticket(self.user, title, cat, loc, "Низкий", desc)
        with self.assertRaises(ValidationError):
            self.db.create_ticket(self.user, "Ок", "IT", "Каб", "Низкий", contact="abc")

    def test_permissions(self):
        other = self.db.authenticate("omarov", "1234")
        tid = self.db.create_ticket(self.user, "Моя заявка", "IT", "Каб. 1", "Низкий")
        with self.assertRaises(PermissionDenied):
            self.db.delete_ticket(other, tid)
        with self.assertRaises(PermissionDenied):
            self.db.update_ticket(other, tid, status="Решена")
        self.db.update_ticket(self.admin, tid, status="Решена")
        self.assertIsNotNone(self.db.get_ticket(tid)["resolved_at"])

    def test_assign_executor_moves_to_work(self):
        tid = self.db.create_ticket(self.user, "Нет сети", "IT", "Каб. 1", "Высокий")
        ex = self.db.authenticate("nurlan", "1234")
        self.db.update_ticket(self.admin, tid, executor_id=ex["id"])
        t = self.db.get_ticket(tid)
        self.assertEqual(t["status"], "В работе")
        self.assertTrue(self.db.pop_notifications(ex["id"]))

    def test_comments(self):
        tid = self.db.create_ticket(self.user, "Т", "IT", "К", "Низкий")
        with self.assertRaises(ValidationError):
            self.db.add_comment(self.admin, tid, "   ")
        self.db.add_comment(self.admin, tid, "Принято")
        self.assertEqual(len(self.db.comments(tid)), 1)

    def test_stats(self):
        s = self.db.stats("all")
        self.assertEqual(s["total"], self.db.counts()["total"])
        self.assertEqual(sum(v for _, v in s["by_status"]), s["total"])


class TestDecision(unittest.TestCase):
    def test_ahp_default_consistent(self):
        r = ahp_weights(DEFAULT_AHP)
        self.assertAlmostEqual(r.weights.sum(), 1.0, places=6)
        self.assertTrue(r.consistent)
        self.assertEqual(int(r.weights.argmax()), 0)

    def test_ahp_inconsistent(self):
        m = [[1, 9, 1 / 9], [1 / 9, 1, 9], [9, 1 / 9, 1]]
        self.assertFalse(ahp_weights(m).consistent)

    def test_ahp_rejects_bad_matrix(self):
        with self.assertRaises(ValueError):
            ahp_weights([[1, 2], [2, 1]])

    def test_topsis_simple(self):
        _, _, _, c = topsis([[10, 1], [5, 5]], [0.5, 0.5], ["benefit", "cost"])
        self.assertGreater(c[0], c[1])
        self.assertAlmostEqual(c[0], 1.0)

    def test_choose_executor_prefers_profile(self):
        ex = [{"id": 1, "name": "А", "dept": "IT", "load": 1, "avg_hours": 20, "solved_by_cat": {"IT": 5}},
              {"id": 2, "name": "Б", "dept": "Сантехника", "load": 0, "avg_hours": 15, "solved_by_cat": {}}]
        self.assertEqual(choose_executor(ex, "IT").ids[choose_executor(ex, "IT").order[0]], 1)
        self.assertEqual(choose_executor(ex, "Сантехника").ids[choose_executor(ex, "Сантехника").order[0]], 2)

    def test_weighted_sum(self):
        t1 = {"id": 1, "priority": "Высокий", "category": "IT", "created_at": "2026-11-01 10:00:00"}
        t2 = {"id": 2, "priority": "Низкий", "category": "Уборка", "created_at": "2026-11-15 10:00:00"}
        items = [(t1, ticket_features(t1, 3, 10)), (t2, ticket_features(t2, 0, 50))]
        w = ahp_weights(DEFAULT_AHP).weights
        ranked = weighted_sum(items, w, CRITERIA)
        self.assertEqual(ranked[0].ticket["id"], 1)
        self.assertAlmostEqual(ranked[0].score, 1.0, places=6)


class TestAI(DBTestCase):
    def setUp(self):
        super().setUp()
        self.ai = CampusAI(self.db).train()

    def test_tokenize(self):
        self.assertEqual(tokenize("Компьютера"), tokenize("компьютер"))

    def test_three_test_sets(self):
        paths = test_set_paths()
        self.assertGreaterEqual(len(paths), 3)
        for name, path in paths:
            r = self.ai.evaluate(path)
            print(f"\n{name}: категория {r['cat_acc']:.0%}, приоритет {r['prio_acc']:.0%}, "
                  f"приоритет ±1 {r['prio_near']:.0%}")
            self.assertGreaterEqual(r["cat_acc"], 0.75, name)
            self.assertGreaterEqual(r["prio_near"], 0.7, name)

    def test_explanation_and_forecast(self):
        cat, prio = self.ai.analyze_text("Не работает проектор в аудитории")
        self.assertEqual(cat.label, "IT")
        self.assertTrue(cat.keywords)
        self.assertAlmostEqual(sum(p for _, p in cat.probabilities), 1.0, places=5)
        hours = self.ai.predict_hours("IT", "Высокий")
        self.assertIsNotNone(hours)
        self.assertGreater(hours, 0)


if __name__ == "__main__":
    unittest.main()
