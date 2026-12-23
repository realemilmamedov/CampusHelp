from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from ..database import ValidationError
from .widgets import Card, button, field, label, link


class LoginPage(QWidget):
    logged_in = Signal(object)

    def __init__(self, db):
        super().__init__()
        self.db = db
        self.mode = "login"
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        brand = QWidget()
        brand.setObjectName("Brand")
        brand.setAttribute(Qt.WA_StyledBackground, True)
        bl = QVBoxLayout(brand)
        bl.setContentsMargins(72, 72, 72, 72)
        bl.setSpacing(20)
        bl.addStretch()
        logo = QHBoxLayout()
        logo.setSpacing(12)
        mk = QLabel("C")
        mk.setObjectName("BrandMark")
        mk.setFixedSize(48, 48)
        mk.setAlignment(Qt.AlignCenter)
        logo.addWidget(mk)
        logo.addWidget(label("Campus Help", "BrandLogo"))
        logo.addStretch()
        bl.addLayout(logo)
        bl.addWidget(label("Сообщайте о проблемах кампуса быстро и без деканата", "BrandTitle", wrap=True))
        bl.addWidget(label("Сломанный стул, не работает компьютер или проектор — создайте заявку и следите "
                           "за её статусом. ИИ сам подскажет категорию и срок решения.", "BrandText", wrap=True))
        for item in ("Заявка за 1 минуту", "Статус и уведомления", "Прозрачный контроль исполнения",
                     "ИИ-рекомендации и анализ решений"):
            bl.addWidget(label("●  " + item, "BrandItem"))
        bl.addStretch()
        root.addWidget(brand, 1)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(24, 24, 24, 24)
        rl.addStretch()
        self.card = Card(pad=36, spacing=18)
        self.card.setFixedWidth(420)
        self.title = label("", "AuthTitle")
        self.subtitle = label("", "Sub", wrap=True)
        self.error = label("", "Error", wrap=True)
        self.error.hide()
        self.full = QLineEdit()
        self.full.setPlaceholderText("Асем Кенжебаева")
        self.full_field = field("ФИО", self.full)
        self.login = QLineEdit()
        self.login.setPlaceholderText("Логин, например admin")
        self.login_field = field("Логин", self.login)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("••••••••")
        self.submit = button("Войти", slot=self.do_submit)
        self.switch = link("", self.toggle)
        for w in (self.title, self.subtitle, self.error, self.full_field, self.login_field,
                  field("Пароль", self.pw), self.submit, self.switch):
            self.card.add(w)
        for e in (self.full, self.login, self.pw):
            e.returnPressed.connect(self.do_submit)
        rl.addWidget(self.card, 0, Qt.AlignHCenter)
        rl.addStretch()
        root.addWidget(right, 1)
        self.set_mode("login")

    def set_mode(self, mode):
        self.mode = mode
        reg = mode == "register"
        self.title.setText("Регистрация" if reg else "Вход в систему")
        self.subtitle.setText("Создайте учётную запись, чтобы сообщать о проблемах" if reg
                              else "Войдите с учётной записью учебного заведения")
        self.full_field.setVisible(reg)
        self.submit.setText("Зарегистрироваться" if reg else "Войти")
        self.switch.setText("Уже есть аккаунт? Войти" if reg else "Нет аккаунта? Зарегистрироваться")
        self.error.hide()
        (self.full if reg else self.login).setFocus()

    def toggle(self):
        self.set_mode("login" if self.mode == "register" else "register")

    def show_error(self, msg):
        self.error.setText(msg)
        self.error.show()

    def reset(self):
        self.pw.clear()
        self.set_mode("login")

    def do_submit(self):
        login, pw = self.login.text(), self.pw.text()
        if self.mode == "login":
            if not login.strip() or not pw:
                return self.show_error("Введите логин и пароль")
            user = self.db.authenticate(login, pw)
            if not user:
                self.pw.clear()
                return self.show_error("Неверный логин или пароль")
            self.pw.clear()
            self.logged_in.emit(user)
        else:
            try:
                user = self.db.register(self.full.text(), login, pw)
            except ValidationError as e:
                return self.show_error(str(e))
            self.pw.clear()
            self.full.clear()
            self.logged_in.emit(user)
