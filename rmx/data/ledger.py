"""Read the TimeLedger export — the "Hours Logged" column.

The ledger is the independent witness. The resource sheet reports the same hours
via the portal's own aggregation, and on closed days the two agree to the penny:
kai's 99.80h through 23 Aug is identical in both. They part company only on the
partial current day, where the resource sheet is a snapshot frozen at the moment
it was pulled and the ledger has kept accruing. That difference is reported, not
smoothed away — it is the single most useful signal that a figure is still moving.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

DATE_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%m/%d/%Y")


@dataclass(frozen=True)
class LedgerEntry:
    """One logged time entry."""

    username: str
    task_date: date
    hours: float
    client: str
    task: str
    description: str
    ticket: str


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _day(value: str | None) -> date | None:
    text = _clean(value)
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def _hours(value: str | None) -> float:
    text = _clean(value).replace(",", "")
    try:
        return float(text)
    except ValueError:
        return 0.0


def parse_rows(rows: Iterable[dict]) -> list[LedgerEntry]:
    """Build entries, dropping rows with no usable date.

    A row with no date cannot be attributed to any period, so counting it would
    put hours in a month chosen at random. The August 2026 export has none, and
    the reader is written so that a future one having some does not silently
    shift a total.
    """
    out: list[LedgerEntry] = []
    for row in rows:
        day = _day(row.get("TASK_DATE"))
        username = _clean(row.get("UserName"))
        if day is None or not username:
            continue
        out.append(LedgerEntry(
            username=username,
            task_date=day,
            hours=_hours(row.get("DURATION")),
            client=_clean(row.get("Client")),
            task=_clean(row.get("TimeTask")),
            description=_clean(row.get("TimeDesc")),
            ticket=_clean(row.get("SupportId")),
        ))
    return out


def _normalised(path: Path) -> Iterator[dict]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            yield {(k or "").strip(): v for k, v in row.items()}


def read_ledger(path: Path | str) -> list[LedgerEntry]:
    """Read a TimeLedger CSV export."""
    return parse_rows(_normalised(Path(path)))


def in_window(entries: Iterable[LedgerEntry], start: date,
              end: date) -> list[LedgerEntry]:
    """Entries falling in [start, end]. Both bounds inclusive.

    Inclusive at BOTH ends because "1 Aug to 24 Aug" means through the end of
    the 24th to everyone who asks for it. An exclusive end silently loses a day
    from every report.
    """
    return [e for e in entries if start <= e.task_date <= end]


def hours_by_user(entries: Iterable[LedgerEntry], start: date,
                  end: date) -> dict[str, float]:
    """Total hours per username in the window.

    A person with no entries is ABSENT from the result rather than present with
    0.0 — "logged nothing" and "is not in this data" are different facts, and
    the caller decides how to show each.
    """
    totals: dict[str, float] = defaultdict(float)
    for entry in in_window(entries, start, end):
        totals[entry.username] += entry.hours
    return {user: round(total, 2) for user, total in totals.items()}
