import os
import sys
import traceback

from PySide6.QtGui import QFont, QFontDatabase, QIcon, QPixmap, QPainter, QColor
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import DB_PATH, UPLOAD_DIR
from app.database import Database
from app.ui.main_window import MainWindow
from app.ui.style import stylesheet


def app_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#2563EB"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(0, 0, 64, 64, 16, 16)
    f = QFont()
    f.setPixelSize(36)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(pm.rect(), Qt.AlignCenter, "C")
    p.end()
    return QIcon(pm)


def excepthook(etype, value, tb):
    traceback.print_exception(etype, value, tb)
    QMessageBox.critical(None, "Campus Help — ошибка", f"Произошла ошибка:\n{value}\n\nПрограмма продолжит работу.")


def main():
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    app = QApplication(sys.argv)
    app.setApplicationName("Campus Help")
    app.setWindowIcon(app_icon())
    families = QFontDatabase.families()
    for fam in ("Inter", "Segoe UI", "Roboto", "Helvetica Neue", "Arial"):
        if fam in families:
            app.setFont(QFont(fam, 10))
            break
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet())
    sys.excepthook = excepthook
    db = Database(DB_PATH)
    win = MainWindow(db)
    win.show()
    code = app.exec()
    db.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
