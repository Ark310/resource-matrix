"""Holidays and leave, resolved per person.

These are the real inputs to Available Capacity, and the portal's own report
gets them wrong. `current_month_team_wise_report.csv` charges all 57 people
3 public holidays for August 2026. The holidays page shows the month holds only
three records in total, split by location: 14 and 26 August are Offshore, and
3 August (Simcoe Day) is Onshore. Offshore staff lose two days, not three, so
the report understates their capacity by seven hours each — and understating
capacity inflates Utilisation and Load for everybody.

Only Offshore is counted. Every team member is Offshore, so an Onshore entry in
the calendar belongs to somebody else and must not cost anyone a day.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from rmx.core.calendar import is_working_weekday

OFFSHORE = "Offshore"
HOLIDAY = "Holiday"
WORKING_DAY = "Working Day"

# One table, read by the engine and the docs alike. This used to be an inline
# conditional in the Weekly Time Reports app, which is how a leave type nobody
# had told the engine about ended up costing a full day.
#
# LateIn/EarlyOut is zero ON PURPOSE and that is the whole point of the type:
# being late does not excuse the day, it means less of it was delivered.
# Weighted above zero it would SHRINK expected work days, which makes a late
# person read better than a punctual one.
LEAVE_WEIGHTS: dict[str, float] = {
    "leave": 1.0,
    "sick": 1.0,
    "absent": 1.0,
    "half day": 0.5,
    "latein/earlyout": 0.0,
}

# An unrecognised type costs a full day. Over-counting absence is recoverable;
# handing back capacity nobody had is not, and a new portal type must never be
# silently free.
UNKNOWN_WEIGHT = 1.0


@dataclass(frozen=True)
class CalendarEntry:
    """One row of /timeledger/holidays."""

    day: date
    name: str
    entry_type: str
    location: str


@dataclass(frozen=True)
class LeaveRecord:
    """One row of /timeledger/user-holidays. Keyed by username, not name."""

    user: str
    leave_type: str
    from_date: date
    to_date: date


def _is_offshore(entry: CalendarEntry) -> bool:
    """Case-insensitive on purpose.

    Weekly Time Reports matched location exactly and a mis-cased "OFFSHORE"
    silently matched nothing, shifting every average by about 20%. A holiday
    that fails to match is not a holiday that did not happen.
    """
    return (entry.location or "").strip().casefold() == OFFSHORE.casefold()


def holiday_days(entries: Iterable[CalendarEntry], start: date,
                 end: date) -> set[date]:
    """The dates of Offshore holidays that cost a working day in the window."""
    return {
        entry.day
        for entry in entries
        if _is_offshore(entry)
        and (entry.entry_type or "").strip().casefold() == HOLIDAY.casefold()
        and start <= entry.day <= end
        and is_working_weekday(entry.day)
    }


def holidays_in(entries: Iterable[CalendarEntry], start: date,
                end: date) -> int:
    """Offshore holidays that actually cost a working day in the window.

    A holiday on a weekend costs nothing — it was never capacity — and the same
    day listed twice costs one day, not two.
    """
    return len(holiday_days(entries, start, end))


def weight_for(leave_type: str) -> float:
    """How much of a working day this leave type removes."""
    return LEAVE_WEIGHTS.get((leave_type or "").strip().casefold(),
                             UNKNOWN_WEIGHT)


def _working_days_between(start: date, end: date) -> list[date]:
    if end < start:
        return []
    days, day = [], start
    while day <= end:
        if is_working_weekday(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def leave_days_in(records: Sequence[LeaveRecord], username: str, start: date,
                  end: date, holidays: Iterable[date] = ()) -> float:
    """Weighted leave days for one person inside the window.

    Resolved per DAY, not per record, because a person cannot be absent twice
    on the same date. The portal's leave table genuinely contains both exact
    duplicates and overlapping ranges — measured live, 15 of 100 records were
    exact repeats, and one person held three Leave records covering two days:

        1090  Leave  21 Sep -> 21 Sep
        1109  Leave  21 Sep -> 22 Sep
        1107  Leave  22 Sep -> 22 Sep

    Summing records counted both days twice. Against real data that DOUBLED
    leave for affected people — lane.whitaker 3.0 where the truth was 1.5 — and
    every one of those phantom days was taken straight out of their capacity.

    Each date therefore carries the HEAVIEST weight claimed for it and is
    counted once. A half day recorded alongside a full day on the same date
    resolves to a full day: the person was away, so the day is gone. Ranges are
    clipped to the window, weekends inside a range cost nothing, and a reversed
    range is ignored rather than counted backwards.

    Dates in `holidays` are skipped: the holiday already removed that day from
    capacity. A leave record of 10 Aug -> 11 Sep spans 14 August, and counting
    it as leave as well took the same day out twice.
    """
    heaviest: dict[date, float] = {}
    skip = set(holidays)

    for record in records:
        if record.user != username:
            continue
        if record.to_date < record.from_date:
            continue
        window_start = max(record.from_date, start)
        window_end = min(record.to_date, end)
        weight = weight_for(record.leave_type)
        for day in _working_days_between(window_start, window_end):
            if day in skip:
                continue
            if weight > heaviest.get(day, -1.0):
                heaviest[day] = weight

    return round(sum(heaviest.values()), 2)
