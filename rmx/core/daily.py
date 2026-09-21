"""Per-day figures, and the padded window used to fetch them.

The portal's Resource Sheet has a date offset: a range entered exactly loses
work at its edges. The operator's own workaround is to type a wider range and
read the middle of it.

This module does that automatically, so the person using the report never has
to. The window sent to the portal is padded on both sides; the days that come
back are then filtered to the range actually asked for.

That is only safe because the calendar reports PER DAY. A padded aggregate
could never be reduced back to its month — a 37-day capacity figure has no
honest 31-day answer. A list of dated days can be, exactly and with no
judgement call. This is why the day cells are worth the extra scraping over
the summary badge.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

ALLOCATED = "Allocated"
BURNED = "Burned"
HOLIDAY = "Holiday"
LEAVE = "Leave"

# Three days each side. The reported offset is one day, but the cost of
# over-fetching is a few rows that get filtered out, while the cost of
# under-fetching is work that silently vanishes from someone's month.
DEFAULT_PADDING_DAYS = 3


@dataclass(frozen=True)
class DayEntry:
    """One day on one person's calendar."""

    day: date
    allocated: float = 0.0
    burned: float = 0.0
    marker: str | None = None
    # A half day of leave removes half a day of capacity, so leave is weighted
    # rather than counted.
    weight: float = 1.0


@dataclass(frozen=True)
class DayTotals:
    """What a set of days adds up to inside the requested range."""

    allocated: float
    burned: float
    holidays: float
    leave_days: float
    days_inside: int
    days_dropped: int


def padded_window(start: date, end: date,
                  days: int = DEFAULT_PADDING_DAYS) -> tuple[date, date]:
    """Widen a range before asking the portal for it.

    Negative padding is refused: narrowing the window would lose precisely the
    edge days this exists to catch, and would do it silently.
    """
    if days < 0:
        raise ValueError(f"padding cannot be negative, got {days}")
    return start - timedelta(days=days), end + timedelta(days=days)


def days_in_window(entries: Iterable[DayEntry], start: date,
                   end: date) -> list[DayEntry]:
    """The days that fall inside [start, end]. Both bounds inclusive."""
    return [entry for entry in entries if start <= entry.day <= end]


def totals_for(entries: Sequence[DayEntry], start: date,
               end: date) -> DayTotals:
    """Total the days inside the range, and say how many were discarded.

    `days_dropped` is reported rather than hidden: it is the visible proof that
    the padding was applied and then correctly undone. A run where nothing was
    ever dropped is a run where the padding may not have reached the portal at
    all, and that is worth being able to see.
    """
    inside = days_in_window(entries, start, end)
    return DayTotals(
        allocated=round(sum(e.allocated for e in inside), 2),
        burned=round(sum(e.burned for e in inside), 2),
        holidays=round(sum(e.weight for e in inside if e.marker == HOLIDAY), 2),
        leave_days=round(sum(e.weight for e in inside if e.marker == LEAVE), 2),
        days_inside=len(inside),
        days_dropped=len(list(entries)) - len(inside),
    )
