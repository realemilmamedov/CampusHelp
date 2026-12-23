import os

from ..config import C

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def _asset(name):
    return os.path.join(ASSETS, name).replace("\\", "/")


def stylesheet() -> str:
    return f"""
* {{ font-family: "Inter", "Segoe UI", "Roboto", "Helvetica Neue", Arial, sans-serif; font-size: 14px; color: {C['txt']}; }}
QMainWindow, #Content, #Page, QScrollArea, #ScrollBody {{ background: {C['bg']}; }}
QScrollArea {{ border: none; }}
QToolTip {{ background: {C['dark']}; color: #fff; border: none; padding: 6px 8px; border-radius: 6px; }}

#Sidebar {{ background: {C['dark']}; }}
#Logo {{ color: #fff; font-size: 18px; font-weight: 700; }}
#LogoMark {{ background: {C['pri']}; color: #fff; border-radius: 8px; font-size: 16px; font-weight: 700; }}
QPushButton#Nav {{ background: transparent; color: #CBD5E1; text-align: left; padding: 11px 12px;
    border: none; border-radius: 8px; font-weight: 400; }}
QPushButton#Nav:hover {{ background: {C['dark2']}; }}
QPushButton#Nav:checked {{ background: {C['pri']}; color: #fff; font-weight: 600; }}
#UserName {{ color: #fff; font-weight: 600; font-size: 13px; }}
#UserRole {{ color: {C['ph']}; font-size: 12px; }}
#Avatar {{ background: #334155; color: #fff; border-radius: 18px; font-size: 13px; font-weight: 600; }}
QPushButton#Logout {{ background: transparent; color: {C['ph']}; text-align: left; padding: 10px 12px; border: none;
    border-radius: 8px; }}
QPushButton#Logout:hover {{ background: {C['dark2']}; color: #fff; }}

#H1 {{ font-size: 26px; font-weight: 700; }}
#Sub {{ color: {C['mut']}; }}
#H2 {{ font-size: 16px; font-weight: 600; }}
#Note {{ color: {C['mut']}; font-size: 12px; }}
#Muted {{ color: {C['mut']}; font-size: 13px; }}
#Label {{ font-size: 13px; font-weight: 600; }}
#StatLabel {{ color: {C['mut']}; font-weight: 500; font-size: 13px; }}
#StatValue {{ font-size: 32px; font-weight: 700; }}
#Error {{ background: #FEF2F2; border: 1px solid #FECACA; color: #B91C1C; border-radius: 8px; padding: 10px 12px;
    font-size: 13px; font-weight: 500; }}
#Okay {{ background: #F0FDF4; border: 1px solid #BBF7D0; color: #15803D; border-radius: 8px; padding: 10px 12px;
    font-size: 13px; font-weight: 500; }}
#Warn {{ background: #FFFBEB; border: 1px solid #FDE68A; color: #B45309; border-radius: 8px; padding: 10px 12px;
    font-size: 13px; font-weight: 500; }}
QLabel#Link, QPushButton#Link {{ color: {C['pri']}; font-weight: 500; background: transparent; border: none;
    text-align: left; padding: 0; }}
QPushButton#Link:hover {{ text-decoration: underline; }}

#Card {{ background: #fff; border: 1px solid {C['line']}; border-radius: 12px; }}
#Comment {{ background: {C['soft']}; border-radius: 8px; }}
#AIBox {{ background: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 10px; }}
#RecHigh {{ background: #fff; border: 1px solid {C['line']}; border-left: 4px solid #DC2626; border-radius: 10px; }}
#RecMid {{ background: #fff; border: 1px solid {C['line']}; border-left: 4px solid #F59E0B; border-radius: 10px; }}
#RecInfo {{ background: #fff; border: 1px solid {C['line']}; border-left: 4px solid {C['pri']}; border-radius: 10px; }}

QPushButton {{ background: {C['pri']}; color: #fff; border: 1px solid {C['pri']}; border-radius: 8px;
    padding: 10px 18px; font-weight: 500; }}
QPushButton:hover {{ background: {C['pri_d']}; }}
QPushButton:disabled {{ background: #93C5FD; border-color: #93C5FD; }}
QPushButton[kind="sec"] {{ background: #fff; color: {C['txt']}; border-color: {C['line']}; }}
QPushButton[kind="sec"]:hover {{ background: {C['soft']}; }}
QPushButton[kind="bad"] {{ background: {C['red']}; border-color: {C['red']}; }}
QPushButton[kind="bad"]:hover {{ background: #B91C1C; }}
QPushButton[kind="page"] {{ background: #fff; color: {C['txt']}; border-color: {C['line']}; padding: 0;
    min-width: 32px; max-width: 32px; min-height: 30px; max-height: 30px; border-radius: 6px; font-size: 13px; }}
QPushButton[kind="page"]:checked {{ background: {C['pri']}; color: #fff; border-color: {C['pri']}; }}
QPushButton[kind="page"]:disabled {{ color: #CBD5E1; background: #fff; border-color: {C['line']}; }}
QPushButton[kind="small"] {{ padding: 6px 12px; font-size: 13px; }}
QPushButton[kind="smallsec"] {{ padding: 6px 12px; font-size: 13px; background: #fff; color: {C['txt']};
    border-color: {C['line']}; }}
QPushButton[kind="smallsec"]:hover {{ background: {C['soft']}; }}
QPushButton[kind="smallbad"] {{ padding: 6px 12px; font-size: 13px; background: #fff; color: {C['red']};
    border-color: #FECACA; }}
QPushButton[kind="smallbad"]:hover {{ background: #FEF2F2; }}
QPushButton[kind="smallbad"]:disabled {{ color: #CBD5E1; border-color: {C['line']}; background: #fff; }}
QPushButton[kind="drop"] {{ background: {C['soft']}; color: {C['txt']}; border: 1px dashed {C['ph']};
    border-radius: 10px; padding: 18px; font-weight: 500; }}
QPushButton[kind="drop"]:hover {{ background: {C['bg']}; border-color: {C['pri']}; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: #fff; border: 1px solid {C['line']}; border-radius: 8px;
    padding: 0 12px; min-height: 38px; selection-background-color: {C['pri']}; }}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {C['pri']}; }}
QLineEdit:disabled, QComboBox:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {{ background: {C['soft']};
    color: {C['mut']}; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox::down-arrow {{ image: url({_asset('arrow.svg')}); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: #fff; border: 1px solid {C['line']}; border-radius: 8px; padding: 4px;
    selection-background-color: #DBEAFE; selection-color: {C['txt']}; outline: none; }}
QAbstractSpinBox {{ padding-left: 10px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 18px; border: none; }}
QTextEdit, QPlainTextEdit {{ background: #fff; border: 1px solid {C['line']}; border-radius: 8px; padding: 6px 8px; }}
QCheckBox {{ spacing: 8px; }}

QTableWidget {{ background: #fff; border: none; gridline-color: transparent; font-size: 13px;
    selection-background-color: #EFF6FF; selection-color: {C['txt']}; outline: none; }}
QTableWidget::item {{ border-bottom: 1px solid {C['line']}; padding: 0 6px; }}
QTableWidget::item:hover {{ background: {C['soft']}; }}
QHeaderView::section {{ background: {C['soft']}; color: {C['mut']}; font-size: 13px; font-weight: 600; border: none;
    border-bottom: 1px solid {C['line']}; padding: 0 6px; height: 40px; }}
QTableCornerButton::section {{ background: {C['soft']}; border: none; }}

QTabWidget::pane {{ border: none; background: transparent; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {C['mut']}; padding: 10px 16px; border: none;
    border-bottom: 2px solid transparent; font-weight: 500; }}
QTabBar::tab:selected {{ color: {C['pri']}; border-bottom: 2px solid {C['pri']}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {C['txt']}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #CBD5E1; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #CBD5E1; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QLabel[badge] {{ border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 600; }}
QLabel[badge="n"] {{ background: #DBEAFE; color: #1D4ED8; }}
QLabel[badge="w"] {{ background: #FEF3C7; color: #B45309; }}
QLabel[badge="d"] {{ background: #DCFCE7; color: #15803D; }}
QLabel[badge="h"] {{ background: #FEE2E2; color: #B91C1C; }}
QLabel[badge="l"] {{ background: #F1F5F9; color: #475569; }}

#Toast {{ background: {C['dark']}; border-radius: 10px; }}
#ToastText {{ color: #fff; font-weight: 700; font-size: 13px; }}
#ToastSub {{ color: #CBD5E1; font-size: 12px; }}

#Brand {{ background: {C['pri']}; }}
#BrandLogo {{ color: #fff; font-size: 28px; font-weight: 700; }}
#BrandMark {{ background: #fff; color: {C['pri']}; border-radius: 12px; font-size: 24px; font-weight: 700; }}
#BrandTitle {{ color: #fff; font-size: 38px; font-weight: 700; }}
#BrandText {{ color: #DBEAFE; font-size: 16px; }}
#BrandItem {{ color: #fff; font-size: 15px; font-weight: 500; }}
#AuthTitle {{ font-size: 24px; font-weight: 700; }}
QDialog {{ background: #fff; }}
QMessageBox {{ background: #fff; }}
QMessageBox QPushButton {{ min-width: 90px; }}
"""
