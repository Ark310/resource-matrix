"""Finding the export files, whatever they happen to be called.

Matching on an exact filename put the wrong numbers on screen. A portal refresh
saved the ledger as `time_ledger_review__ytd.csv` while the app was looking for
`time_ledger_review__ytd_.csv`, so it silently kept reading a stale August
ledger against a freshly downloaded September report — and every Hours Logged
cell read zero. Nothing errored; the figures were simply wrong.

So files are matched by PATTERN, and when several match the NEWEST wins. A
refresh that lands a new file must always beat whatever was there before.
"""
from __future__ import annotations

import time

import pytest

from rmx.data.source import CsvSource, MissingExport, find_export


def make(folder, name, when=None):
    path = folder / name
    path.write_text("x", encoding="utf-8")
    if when is not None:
        import os
        os.utime(path, (when, when))
    return path


class TestFindExport:
    def test_finds_the_manually_exported_name(self, tmp_path):
        made = make(tmp_path, "time_ledger_review__ytd_.csv")
        assert find_export(tmp_path, ("time", "ledger")) == made

    def test_finds_the_name_the_refresh_writes(self, tmp_path):
        # The bug: this one was never found.
        made = make(tmp_path, "time_ledger_review__ytd.csv")
        assert find_export(tmp_path, ("time", "ledger")) == made

    def test_ignores_case_and_punctuation(self, tmp_path):
        made = make(tmp_path, "Time Ledger Review (YTD).csv")
        assert find_export(tmp_path, ("time", "ledger")) == made

    def test_the_newest_match_wins(self, tmp_path):
        # A refresh must beat whatever was already sitting there.
        old = make(tmp_path, "time_ledger_review__ytd_.csv", when=1_000_000)
        new = make(tmp_path, "time_ledger_review__ytd.csv", when=2_000_000)
        assert find_export(tmp_path, ("time", "ledger")) == new

    def test_every_word_must_appear(self, tmp_path):
        make(tmp_path, "time_only.csv")
        assert find_export(tmp_path, ("time", "ledger")) is None

    def test_only_csv_files_count(self, tmp_path):
        make(tmp_path, "time_ledger_review.xlsx")
        assert find_export(tmp_path, ("time", "ledger")) is None

    def test_a_missing_folder_is_no_match_not_a_crash(self, tmp_path):
        assert find_export(tmp_path / "nope", ("time", "ledger")) is None

    def test_the_team_wise_report_is_found_by_its_own_words(self, tmp_path):
        made = make(tmp_path, "current_month_team_wise_report.csv")
        assert find_export(tmp_path, ("team", "wise")) == made


class TestCsvSource:
    def test_loads_when_both_files_are_present_under_either_name(self, tmp_path):
        import shutil
        from pathlib import Path

        real = Path(__file__).resolve().parents[1] / "Raw Data"
        if not real.exists():
            pytest.skip("no Raw Data to copy from")
        shutil.copy(real / "current_month_team_wise_report.csv",
                    tmp_path / "current_month_team_wise_report.csv")
        # Deliberately the refresh spelling, which used to be invisible.
        shutil.copy(real / "time_ledger_review__ytd_.csv",
                    tmp_path / "time_ledger_review__ytd.csv")
        loaded = CsvSource(tmp_path).load()
        assert len(loaded.employees) == 57
        assert len(loaded.ledger) > 40000

    def test_says_which_file_is_missing(self, tmp_path):
        (tmp_path / "current_month_team_wise_report.csv").write_text(
            "Row Type,Username\n", encoding="utf-8")
        with pytest.raises(MissingExport) as raised:
            CsvSource(tmp_path).load()
        assert "ledger" in str(raised.value).lower()
