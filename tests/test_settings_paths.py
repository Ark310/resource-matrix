"""Where the app looks for its data, from source AND from the frozen exe.

This has one job and it failed in the only place that mattered. `__file__`
inside a PyInstaller bundle points at the unpacked temp directory, not at the
folder the exe sits in, so the app looked for `Raw Data/` somewhere under
AppData\Temp, found nothing, and hung on a splash screen with an invisible
modal behind it.

Running from source is the easy case and it never caught this. The frozen case
is the one under test.
"""
from __future__ import annotations

import sys
from pathlib import Path

from rmx.store.settings import Settings, project_root


class TestProjectRoot:
    def test_from_source_it_is_the_repository_folder(self):
        assert (project_root() / "rmx").is_dir()

    def test_when_frozen_it_is_the_folder_holding_the_exe(self, monkeypatch, tmp_path):
        # PyInstaller sets sys.frozen and unpacks to sys._MEIPASS. The data
        # lives next to the EXE, never inside the bundle.
        exe = tmp_path / "ContosoResourceMatrix.exe"
        exe.write_bytes(b"")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_MEI12345"),
                            raising=False)
        monkeypatch.setattr(sys, "executable", str(exe))
        assert project_root() == tmp_path

    def test_when_frozen_it_is_never_the_unpack_directory(self, monkeypatch, tmp_path):
        unpacked = tmp_path / "_MEI12345"
        unpacked.mkdir()
        exe = tmp_path / "app.exe"
        exe.write_bytes(b"")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "_MEIPASS", str(unpacked), raising=False)
        monkeypatch.setattr(sys, "executable", str(exe))
        assert project_root() != unpacked


class TestDataFolder:
    def test_defaults_to_raw_data_beside_the_app(self):
        assert Settings().resolved_data_folder().name == "Raw Data"

    def test_an_explicit_folder_wins(self, tmp_path):
        chosen = Settings(data_folder=str(tmp_path))
        assert chosen.resolved_data_folder() == tmp_path
