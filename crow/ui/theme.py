"""Colours and the look of all controls, light and dark. One accent colour: red."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette

ICONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons").replace("\\", "/")
LIGHT = dict(name="light", bg="#F5F4F2", side="#ECEAE7", card="#FFFFFF", text="#1C1B1A", muted="#65605B", line="#DEDAD5", field="#FFFFFF", hover="#F0EDEA", accent="#C62828", accent_hover="#AE2020",
             accent_text="#B3201F", good="#2E7D32", warn="#8A5A00", warn_bg="#FFF4DC", soft="#FBE9E8", off="#A9A39D")
DARK = dict(name="dark", bg="#161515", side="#100F0F", card="#211F1F", text="#F1EFED", muted="#ABA5A0", line="#393635", field="#2A2827", hover="#2D2A2A", accent="#C62828", accent_hover="#D83A3A",
            accent_text="#FF8A80", good="#7CC47F", warn="#F0C36A", warn_bg="#352B16", soft="#3A2221", off="#6B6663")
now = dict(LIGHT)


def apply(app, choice):
    dark = choice == "dark" or choice == "system" and QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    now.clear()
    now.update(DARK if dark else LIGHT)
    app.setStyle("Fusion")
    font = QFont("Segoe UI")
    font.setPointSizeF(10)
    app.setFont(font)
    p = QPalette()
    for role, c in ((QPalette.Window, "bg"), (QPalette.Base, "field"), (QPalette.AlternateBase, "hover"), (QPalette.Button, "card"), (QPalette.WindowText, "text"), (QPalette.Text, "text"),
                    (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "card"), (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"), (QPalette.Highlight, "accent"),
                    (QPalette.Link, "accent_text")):
        p.setColor(role, QColor(now[c]))
    p.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, QColor(now["off"]))
    app.setPalette(p)
    app.setStyleSheet(sheet(now))


def sheet(c):
    d = c["name"]
    return f"""
QWidget {{ color: {c['text']}; }}
QMainWindow, QDialog, #page, QScrollArea, #scroll {{ background: {c['bg']}; border: 0; }}
#home QScrollArea, #home #scroll, #home QStackedWidget, #top {{ background: transparent; border: 0; }}
#home #card {{ background: {'rgba(28, 26, 27, 0.84)' if d == 'dark' else c['card']}; }}
#top QLabel {{ color: #F1EFED; }}
#top #muted {{ color: #D6D0CB; }}
#top QPushButton#tab {{ color: #D6D0CB; }}
#top QPushButton#tab:checked, #top QPushButton#tab:hover, #top QPushButton#tab:focus {{ color: white; }}
#side {{ background: {c['side']}; border-right: 1px solid {c['line']}; }}
#brand {{ font-size: 20pt; font-weight: 700; }}
#h1 {{ font-size: 18pt; font-weight: 600; }}
#h2 {{ font-size: 12pt; font-weight: 600; }}
#strong {{ font-weight: 600; }}
#muted {{ color: {c['muted']}; }}
#small {{ color: {c['muted']}; font-size: 9pt; }}
#good {{ color: {c['good']}; font-size: 9pt; }}
#bad {{ color: {c['accent_text']}; }}
#card {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 8px; }}
#row {{ background: transparent; border: 0; border-bottom: 1px solid {c['line']}; }}
#row:hover {{ background: {c['hover']}; }}
#row:focus {{ background: {c['hover']}; }}
#rowlast {{ background: transparent; border: 0; }}
#warning {{ background: {c['warn_bg']}; border-radius: 6px; padding: 8px; color: {c['warn']}; }}
#badge {{ background: {c['soft']}; color: {c['accent_text']}; border-radius: 4px; padding: 2px 6px; font-size: 9pt; }}
#bar {{ background: {c['card']}; border-top: 1px solid {c['line']}; }}
QPushButton {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 6px; padding: 6px 14px; min-height: 20px; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:focus {{ border: 1px solid {c['accent']}; }}
QPushButton:disabled {{ color: {c['off']}; }}
QPushButton#primary {{ background: {c['accent']}; border: 1px solid {c['accent']}; color: white; font-weight: 600; padding: 8px 20px; }}
QPushButton#primary:hover {{ background: {c['accent_hover']}; }}
QPushButton#primary:focus {{ border: 2px solid {c['text']}; }}
QPushButton#primary:disabled {{ background: {c['line']}; border-color: {c['line']}; color: {c['muted']}; }}
QPushButton#link {{ background: transparent; border: 0; color: {c['accent_text']}; padding: 4px 6px; }}
QPushButton#link:hover, QPushButton#link:focus {{ text-decoration: underline; }}
QPushButton#nav {{ background: transparent; border: 0; border-radius: 6px; padding: 9px 12px; text-align: left; font-size: 10.5pt; }}
QPushButton#nav:hover {{ background: {c['hover']}; }}
QPushButton#nav:focus {{ border: 1px solid {c['accent']}; }}
QPushButton#nav:checked {{ background: {c['card']}; font-weight: 600; }}
QPushButton#tab {{ background: transparent; border: 0; border-bottom: 2px solid transparent; border-radius: 0; padding: 8px 4px; margin-right: 16px; color: {c['muted']}; }}
QPushButton#tab:hover, QPushButton#tab:focus {{ color: {c['text']}; text-decoration: underline; }}
QPushButton#tab:checked {{ color: {c['text']}; font-weight: 600; border-bottom: 2px solid {c['accent']}; }}
QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 18px; height: 18px; border: 1px solid {c['off']}; background: {c['field']}; border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QCheckBox::indicator:focus, QRadioButton::indicator:focus {{ border: 2px solid {c['accent']}; width: 16px; height: 16px; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url({ICONS}/check.svg); }}
QRadioButton::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url({ICONS}/dot.svg); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {c['line']}; }}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{ background: {c['off']}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QTimeEdit, QComboBox, QPlainTextEdit {{ background: {c['field']}; border: 1px solid {c['line']}; border-radius: 6px; padding: 5px 8px; min-height: 20px; selection-background-color: {c['accent']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTimeEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {c['accent']}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QTimeEdit:disabled, QComboBox:disabled {{ color: {c['off']}; background: {c['bg']}; }}
QListWidget {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 8px; padding: 6px; outline: 0; }}
QListWidget::item {{ padding: 7px 8px; border-radius: 4px; color: {c['text']}; }}
QListWidget::item:disabled {{ color: {c['muted']}; font-size: 8pt; font-weight: 600; background: transparent; }}
QListWidget::item:hover {{ background: {c['hover']}; }}
QListWidget::item:selected {{ background: {c['soft']}; color: {c['accent_text']}; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::up-button, QTimeEdit::down-button {{ width: 20px; border: 0; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow {{ image: url({ICONS}/up-{d}.svg); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow, QComboBox::down-arrow {{ image: url({ICONS}/down-{d}.svg); width: 10px; height: 10px; }}
QComboBox::drop-down {{ width: 24px; border: 0; }}
QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['line']}; selection-background-color: {c['accent']}; selection-color: white; outline: 0; }}
QProgressBar {{ background: {c['line']}; border: 0; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; }}
QScrollBar::handle:vertical {{ background: {c['off']}; border-radius: 4px; min-height: 32px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; }}
QScrollBar::handle:horizontal {{ background: {c['off']}; border-radius: 4px; min-width: 32px; margin: 2px; }}
QToolTip {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['line']}; padding: 6px; }}
#log {{ font-family: Consolas; font-size: 9pt; }}
"""