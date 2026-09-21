"""One light theme for the whole app, applied before any window is built.

This exists because of a specific failure. The grid was styled explicitly and
everything around it was not, so on a machine running Windows in dark mode the
app came up half-and-half: a white grid framed by a black tab strip, a black
status bar, and filter controls with grey text on a grey ground. Nothing was
individually wrong and the result was unreadable.

A report that people read, screenshot and print wants one predictable surface,
so the palette is pinned rather than inherited. Pinning it means setting BOTH
the Fusion style and a full QPalette: the style alone still consults the system
for colour, and the palette alone is overridden by the native Windows style.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from rmx.gui import palette as tokens


def _light_palette() -> QPalette:
    scheme = QPalette()
    paper = QColor(tokens.PAPER)
    panel = QColor(tokens.PANEL)
    ink = QColor(tokens.INK)
    muted = QColor(tokens.MUTED)
    brand = QColor(tokens.BRAND)

    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        scheme.setColor(group, QPalette.ColorRole.Window, panel)
        scheme.setColor(group, QPalette.ColorRole.WindowText, ink)
        scheme.setColor(group, QPalette.ColorRole.Base, paper)
        scheme.setColor(group, QPalette.ColorRole.AlternateBase,
                        QColor(tokens.ROW_ALT))
        scheme.setColor(group, QPalette.ColorRole.Text, ink)
        scheme.setColor(group, QPalette.ColorRole.Button, paper)
        scheme.setColor(group, QPalette.ColorRole.ButtonText, ink)
        scheme.setColor(group, QPalette.ColorRole.ToolTipBase, paper)
        scheme.setColor(group, QPalette.ColorRole.ToolTipText, ink)
        scheme.setColor(group, QPalette.ColorRole.Highlight, brand)
        scheme.setColor(group, QPalette.ColorRole.HighlightedText, paper)
        scheme.setColor(group, QPalette.ColorRole.PlaceholderText, muted)

    disabled = QPalette.ColorGroup.Disabled
    scheme.setColor(disabled, QPalette.ColorRole.Text, muted)
    scheme.setColor(disabled, QPalette.ColorRole.ButtonText, muted)
    scheme.setColor(disabled, QPalette.ColorRole.WindowText, muted)
    return scheme


STYLESHEET = f"""
QWidget {{
    color: {tokens.INK};
    font-family: "Segoe UI";
    font-size: 9pt;
}}

/* Containers are targeted by object name. An unqualified "background" on a
   container repaints every combo box and button inside it, which is how the
   filter row ended up as flat grey text on flat grey. */
QWidget#headerBar   {{ background: {tokens.PAPER}; }}
QWidget#filterBar   {{ background: {tokens.PANEL}; }}
QWidget#legendBar   {{ background: {tokens.PAPER}; }}

QLabel#statusLine {{
    background: {tokens.PANEL};
    color: {tokens.MUTED};
    border-top: 1px solid {tokens.LINE};
    padding: 7px 14px;
}}

QTabWidget::pane {{
    border: none;
    border-top: 1px solid {tokens.LINE};
    background: {tokens.PAPER};
}}
QTabBar {{ background: {tokens.PANEL}; }}
QTabBar::tab {{
    background: {tokens.PANEL};
    color: {tokens.MUTED};
    padding: 7px 16px;
    border: none;
    border-right: 1px solid {tokens.LINE};
    margin: 0;
}}
QTabBar::tab:selected {{
    background: {tokens.PAPER};
    color: {tokens.BRAND_DEEP};
    font-weight: 600;
    border-bottom: 2px solid {tokens.BRAND};
}}
QTabBar::tab:hover:!selected {{ color: {tokens.INK}; }}

QComboBox, QDateEdit {{
    background: {tokens.PAPER};
    border: 1px solid {tokens.LINE};
    border-radius: 3px;
    padding: 4px 8px;
    min-height: 20px;
}}
QComboBox:disabled, QDateEdit:disabled {{
    background: {tokens.PANEL};
    color: {tokens.MUTED};
}}
QComboBox QAbstractItemView {{
    background: {tokens.PAPER};
    selection-background-color: {tokens.BRAND};
    selection-color: {tokens.PAPER};
}}

QPushButton {{
    background: {tokens.BRAND};
    color: {tokens.PAPER};
    border: none;
    border-radius: 3px;
    padding: 6px 16px;
    font-weight: 600;
}}
QPushButton:hover  {{ background: {tokens.BRAND_DEEP}; }}
QPushButton:pressed {{ background: {tokens.BRAND_DEEP}; }}

QRadioButton, QCheckBox {{ spacing: 6px; }}
QRadioButton:disabled, QCheckBox:disabled {{ color: {tokens.MUTED}; }}

QScrollBar:vertical   {{ background: {tokens.PAPER}; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: {tokens.PAPER}; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: #c8cdd6; border-radius: 6px; min-height: 28px; }}
QScrollBar::handle:hover {{ background: #adb4c0; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QToolTip {{
    background: {tokens.PAPER};
    color: {tokens.INK};
    border: 1px solid {tokens.LINE};
    padding: 6px 8px;
}}
"""


def apply(app: QApplication) -> None:
    """Pin the app to one light theme, whatever the system is set to."""
    app.setStyle("Fusion")
    app.setPalette(_light_palette())
    app.setStyleSheet(STYLESHEET)
