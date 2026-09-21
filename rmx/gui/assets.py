"""Find bundled files, whether running from source or from the frozen exe.

PyInstaller unpacks data files to a temporary directory and points sys._MEIPASS
at it. Resolving relative to __file__ works from source and fails only in the
built exe — the one place nobody is watching.
"""
from __future__ import annotations

import sys
from pathlib import Path

LOGO = "Contoso-logo.png"
ICON = "matrix_icon.ico"


def assets_dir() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled) / "assets"
    return Path(__file__).resolve().parents[2] / "assets"


def _maybe(name: str) -> Path | None:
    candidate = assets_dir() / name
    return candidate if candidate.exists() else None


def logo_path() -> Path | None:
    return _maybe(LOGO)


def icon_path() -> Path | None:
    return _maybe(ICON)
