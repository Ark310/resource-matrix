"""Branded startup splash.

The rule that matters: the splash must never outlive a failed startup. If the
main window raises while the splash is up, closing it has to happen anyway, or
the user is left with a branded rectangle, no window and no error. Hence the
context manager.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from rmx import PRODUCT_NAME, __version__

if TYPE_CHECKING:                       # pragma: no cover - typing only
    from PySide6.QtWidgets import QSplashScreen

WIDTH = 480
HEIGHT = 200
LOGO_HEIGHT = 52


def build_splash() -> "QSplashScreen":
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
    from PySide6.QtWidgets import QSplashScreen

    from rmx.gui import assets, palette

    canvas = QPixmap(WIDTH, HEIGHT)
    canvas.fill(QColor(palette.PAPER))

    painter = QPainter(canvas)
    try:
        painter.fillRect(0, 0, 6, HEIGHT, QColor(palette.BRAND))

        y = 34
        logo_file = assets.logo_path()
        if logo_file is not None:
            logo = QPixmap(str(logo_file))
            if not logo.isNull():
                scaled = logo.scaledToHeight(
                    LOGO_HEIGHT, Qt.TransformationMode.SmoothTransformation)
                painter.drawPixmap(34, y, scaled)
                y += scaled.height() + 20

        painter.setPen(QColor(palette.BRAND_DEEP))
        painter.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        painter.drawText(34, y + 20, PRODUCT_NAME)

        painter.setPen(QColor(palette.MUTED))
        painter.setFont(QFont("Segoe UI", 9))
        painter.drawText(34, y + 42, f"Version {__version__}")
    finally:
        painter.end()

    splash = QSplashScreen(canvas)
    splash.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    return splash


def show_status(splash, message: str) -> None:
    """Update the splash's status line. Tolerates no splash at all."""
    if splash is None:
        return
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication

    from rmx.gui import palette

    splash.showMessage(
        f"  {message}",
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
        QColor(palette.MUTED))
    QApplication.processEvents()


@contextmanager
def startup_splash(enabled: bool = True):
    """Show a splash for the duration of the block, always closing it."""
    from PySide6.QtWidgets import QApplication

    splash = None
    if enabled:
        splash = build_splash()
        splash.show()
        QApplication.processEvents()
    try:
        yield splash
    finally:
        if splash is not None:
            splash.close()
