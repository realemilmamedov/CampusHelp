"""Проверка окна входа и регистрации (LoginPage) через QTest.

База создаётся в памяти, поэтому рабочий файл campus.db не изменяется.
Запуск: python -m unittest tests.test_login_ui -v
"""
import os
import unittest

# Окна не появляются на экране, тесты идут в фоне
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.database import Database
from app.ui.login import LoginPage


class TestLoginPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.db = Database(":memory:")
        self.page = LoginPage(self.db)
        self.users = []  # пользователи, полученные по сигналу logged_in
        self.page.logged_in.connect(self.users.append)
        self.page.show()

    def tearDown(self):
        self.page.close()
        self.db.close()

    def press(self, button):
        QTest.mouseClick(button, Qt.LeftButton)

    def fill(self, login="", password="", full_name=""):
        QTest.keyClicks(self.page.login, login)
        QTest.keyClicks(self.page.pw, password)
        if full_name:
            self.page.full.setText(full_name)

    def count_users(self):
        return self.db.one("SELECT COUNT(*) FROM users")[0]

    def test_1_empty_login(self):
        """Пустые поля: видна ошибка, вход не выполнен."""
        self.press(self.page.submit)
        self.assertTrue(self.page.error.isVisible())
        self.assertEqual(self.page.error.text(), "Введите логин и пароль")
        self.assertEqual(self.users, [])

    def test_2_wrong_password(self):
        """Неверный пароль: отказ, поле пароля очищено."""
        self.fill("admin", "wrong")
        self.press(self.page.submit)
        self.assertTrue(self.page.error.isVisible())
        self.assertEqual(self.page.error.text(), "Неверный логин или пароль")
        self.assertEqual(self.page.pw.text(), "")
        self.assertEqual(self.users, [])

    def test_3_successful_login(self):
        """Верные данные: получен сигнал с ролью admin, пароль очищен."""
        self.fill("admin", "admin")
        self.press(self.page.submit)
        self.assertEqual(len(self.users), 1)
        self.assertEqual(self.users[0]["role"], "admin")
        self.assertEqual(self.page.pw.text(), "")

    def test_4_switch_to_register(self):
        """Переход к регистрации: появляется поле ФИО."""
        self.assertFalse(self.page.full_field.isVisible())
        self.press(self.page.switch)
        self.assertEqual(self.page.mode, "register")
        self.assertTrue(self.page.full_field.isVisible())

    def test_5_duplicate_login(self):
        """Занятый логин: ошибка, новая запись не создана."""
        before = self.count_users()
        self.press(self.page.switch)
        self.fill("admin", "1234", "Тестовый Пользователь")
        self.press(self.page.submit)
        self.assertTrue(self.page.error.isVisible())
        self.assertEqual(self.page.error.text(), "Такой логин уже занят")
        self.assertEqual(self.count_users(), before)
        self.assertEqual(self.users, [])

    def test_6_successful_register(self):
        """Новый логин: запись с ролью user создана, вход с ней возможен."""
        before = self.count_users()
        self.press(self.page.switch)
        self.fill("new.student", "1234", "Тестовый Пользователь")
        self.press(self.page.submit)
        self.assertEqual(self.count_users(), before + 1)
        self.assertEqual(len(self.users), 1)
        self.assertEqual(self.users[0]["role"], "user")
        self.assertIsNotNone(self.db.authenticate("new.student", "1234"))

    def test_7_reset(self):
        """Сброс: форма возвращается в режим входа, пароль пуст."""
        self.press(self.page.switch)
        self.fill(password="1234")
        self.page.reset()
        self.assertEqual(self.page.mode, "login")
        self.assertEqual(self.page.pw.text(), "")
        self.assertFalse(self.page.full_field.isVisible())


if __name__ == "__main__":
    unittest.main()
