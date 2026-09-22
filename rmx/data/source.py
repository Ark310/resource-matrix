"""Where the data comes from.

One interface, two implementations. `CsvSource` reads the portal's report
exports from a folder — that is what the app runs on. The portal refresh drops
fresh exports into the same folder and the next load picks them up.

Files are matched by PATTERN, never by exact filename, and when several match
the NEWEST wins.

That is not fussiness. Matching exact names put wrong numbers on screen: a
refresh saved the ledger as `time_ledger_review__ytd.csv` while the app looked
for `time_ledger_review__ytd_.csv`, so it silently kept reading a stale August
ledger against a freshly downloaded September report, and every Hours Logged
cell read zero. Nothing errored — the figures were simply wrong, which is the
worst way for a report to fail.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

from rmx.data.ledger import LedgerEntry, read_ledger
from rmx.data.resource_sheet import EmployeeRow, read_resource_sheet

# Every word must appear somewhere in the filename, ignoring case and any
# punctuation. Loose enough to survive the portal's own naming, tight enough
# not to match a neighbouring report.
RESOURCE_SHEET_WORDS = ("team", "wise")
LEDGER_WORDS = ("time", "ledger")

# Kept for callers that report what is expected.
RESOURCE_SHEET_NAMES = ("current_month_team_wise_report.csv",)
LEDGER_NAMES = ("time_ledger_review__ytd_.csv",)


class MissingExport(Exception):
    """A required export is not in the data folder."""


def _normalise(name: str) -> str:
    """Lowercase, with every non-alphanumeric run collapsed to a space.

    So "Time Ledger Review (YTD).csv", "time_ledger_review__ytd_.csv" and
    "time_ledger_review__ytd.csv" all read the same.
    """
    out = []
    for char in name.lower():
        out.append(char if char.isalnum() else " ")
    return " ".join("".join(out).split())


def find_export(folder: Path | str, words: tuple[str, ...]) -> Path | None:
    """The newest CSV in `folder` whose name contains every word.

    Newest wins so a fresh download always beats whatever was sitting there.
    The old behaviour — first match by a fixed name — is exactly how a stale
    file kept being read after a successful refresh.
    """
    directory = Path(folder)
    if not directory.is_dir():
        return None

    matches = [
        path for path in directory.glob("*.csv")
        if all(word in _normalise(path.name) for word in words)
    ]
    if not matches:
        return None
    return max(matches, key=lambda p: p.stat().st_mtime)


@dataclass(frozen=True)
class Loaded:
    """Everything one report needs, plus where it came from."""

    employees: tuple[EmployeeRow, ...]
    ledger: tuple[LedgerEntry, ...]
    resource_sheet_path: Path
    ledger_path: Path

    @property
    def as_of(self) -> date | None:
        """The snapshot moment the resource sheet was taken at."""
        for row in self.employees:
            if row.as_of is not None:
                return row.as_of
        return None


class DataSource(Protocol):
    def load(self) -> Loaded: ...


@dataclass(frozen=True)
class CsvSource:
    """Read the portal's CSV exports out of a folder."""

    folder: Path

    def load(self) -> Loaded:
        sheet = find_export(self.folder, RESOURCE_SHEET_WORDS)
        if sheet is None:
            raise MissingExport(
                f"No resource sheet export found in {self.folder}. Looking "
                f"for a .csv whose name contains "
                f"{' and '.join(RESOURCE_SHEET_WORDS)}, such as "
                f"{RESOURCE_SHEET_NAMES[0]}.")

        ledger = find_export(self.folder, LEDGER_WORDS)
        if ledger is None:
            raise MissingExport(
                f"No TimeLedger export found in {self.folder}. Looking for a "
                f".csv whose name contains {' and '.join(LEDGER_WORDS)}, such "
                f"as {LEDGER_NAMES[0]}.")

        return Loaded(
            employees=tuple(read_resource_sheet(sheet)),
            ledger=tuple(read_ledger(ledger)),
            resource_sheet_path=sheet,
            ledger_path=ledger,
        )
