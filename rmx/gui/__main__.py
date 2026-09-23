"""Start the desktop app.

Everything here exists because a frozen exe that closes tells you nothing. A
Python error vanishes with the console that was never shown, and a crash inside
Qt's C++ raises no Python exception at all, so `sys.excepthook` never fires and
there is no traceback to find.

So three nets are laid before anything else happens:

  * a log file beside the exe, written step by step and flushed every line, so
    a run that dies part-way still says how far it got;
  * `faulthandler`, which writes a real stack even for a hard crash inside Qt;
  * an excepthook that shows the error in a dialog rather than closing.

The log is the important one. It survives the process.
"""
from __future__ import annotations

import datetime as _dt
import faulthandler
import os
import sys
import traceback

LOG_NAME = "resource-matrix.log"
_log_handle = None


def log_path() -> str:
    """Beside the exe when frozen, beside the project when run from source."""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
    return os.path.join(base, LOG_NAME)


def note(message: str) -> None:
    """Append one line, flushed immediately.

    Flushed because the whole point is surviving a process that dies without
    unwinding; a buffered line is a line that never gets written.
    """
    stamp = _dt.datetime.now().strftime("%H:%M:%S")
    line = f"{stamp}  {message}\n"
    try:
        sys.stderr.write(line)
    except Exception:
        pass
    if _log_handle is not None:
        try:
            _log_handle.write(line)
            _log_handle.flush()
        except Exception:
            pass


def _start_logging() -> None:
    global _log_handle
    try:
        _log_handle = open(log_path(), "a", encoding="utf-8", buffering=1)
        # The version is in the header so a pasted result can always be tied
        # to the build that produced it.
        from rmx import __version__
        _log_handle.write(
            f"\n===== {_dt.datetime.now():%Y-%m-%d %H:%M:%S} "
            f"v{__version__} frozen={getattr(sys, 'frozen', False)} =====\n")
        _log_handle.flush()
        # Catches what Python cannot: a hard crash inside Qt's C++ still
        # writes a stack here.
        faulthandler.enable(file=_log_handle, all_threads=True)
    except Exception:
        _log_handle = None


def _show_crash(kind, value, tb) -> None:
    detail = "".join(traceback.format_exception(kind, value, tb))
    note(f"UNCAUGHT {kind.__name__}: {value}\n{detail}")
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        if QApplication.instance() is not None:
            box = QMessageBox()
            box.setIcon(QMessageBox.Icon.Critical)
            box.setWindowTitle("Resource Matrix stopped")
            box.setText("Something went wrong and the app had to stop.")
            box.setInformativeText(f"{kind.__name__}: {value}")
            box.setDetailedText(f"{detail}\n\nWritten to {log_path()}")
            box.exec()
    except Exception:
        pass


def main() -> int:
    _start_logging()
    sys.excepthook = _show_crash
    note("starting")

    try:
        from PySide6.QtWidgets import QApplication

        note("PySide6 imported")

        from rmx import PRODUCT_NAME
        from rmx.gui.splash import show_status, startup_splash

        app = QApplication(sys.argv)
        app.setApplicationName(PRODUCT_NAME)
        note("QApplication created")

        from rmx.gui import theme

        theme.apply(app)
        note("theme applied")

        with startup_splash() as splash:
            show_status(splash, "Loading settings…")
            from rmx.gui.main_window import MainWindow

            note("MainWindow imported")

            show_status(splash, "Opening the window…")
            window = MainWindow(splash)
            note("MainWindow built")

            window.show()
            note("window shown")

        note("entering event loop")
        code = app.exec()
        note(f"event loop ended cleanly, code {code}")
        return code
    except Exception as problem:
        note(f"STARTUP FAILED: {type(problem).__name__}: {problem}\n"
             f"{traceback.format_exc()}")
        _show_crash(type(problem), problem, problem.__traceback__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
