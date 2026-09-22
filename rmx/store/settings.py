"""Settings, stored beside the user's other app data.

Deliberately small. Everything here is something the brief asked to be
changeable, or a path that differs between machines — nothing else.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from rmx.core.assemble import Basis
from rmx.core.attribution import Attribution

APP_DIR_NAME = "ContosoResourceMatrix"
SETTINGS_FILE = "settings.json"


def app_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_DIR_NAME


def project_root() -> Path:
    """The folder the app's data sits beside.

    From source that is the repository. From a frozen exe it is the folder
    holding the exe — NOT `sys._MEIPASS`, which is a temporary unpack
    directory that exists only while the app runs and contains no data of the
    user's at all.

    Using `__file__` here is what broke the built exe: it resolved into the
    unpack directory, `Raw Data/` was never found, and the app hung on its
    splash screen with an invisible modal behind it.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


@dataclass
class Settings:
    """What the operator can change."""

    data_folder: str = ""
    attribution: str = Attribution.PORTAL_AS_IS.value
    basis: str = Basis.TO_DATE.value
    hours_per_day: float = 7.0
    # The window last looked at, so the app reopens where it was left rather
    # than snapping back to today every launch.
    last_start: str = ""
    last_end: str = ""
    last_basis: str = ""
    auto_refresh: bool = True

    @property
    def attribution_mode(self) -> Attribution:
        try:
            return Attribution(self.attribution)
        except ValueError:
            return Attribution.PORTAL_AS_IS

    @property
    def basis_mode(self) -> Basis:
        try:
            return Basis(self.basis)
        except ValueError:
            return Basis.TO_DATE

    def resolved_data_folder(self) -> Path:
        """Where the portal exports live. Defaults to the project's Raw Data."""
        if self.data_folder:
            return Path(self.data_folder)
        return project_root() / "Raw Data"


def settings_path() -> Path:
    return app_dir() / SETTINGS_FILE


def load() -> Settings:
    """Read settings, falling back to defaults on anything unreadable.

    A corrupt settings file must not stop the app starting — the user would
    have no way to fix it from inside an app that will not open.
    """
    path = settings_path()
    if not path.exists():
        return Settings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    known = {f for f in Settings.__dataclass_fields__}
    return Settings(**{k: v for k, v in raw.items() if k in known})


def save(settings: Settings) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
