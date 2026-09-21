"""Working days. Pure stdlib, no data files.

The working week here is Monday to Friday — five days, as the business defines
it. This is deliberately NOT the Weekly Time Reports calendar, whose report week
runs Monday to Saturday for a different purpose. The two apps measure different
things and must not be made to share this constant.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

WORKING_WEEK_DAYS = 5
SATURDAY = 5


def is_working_weekday(day: date) -> bool:
    """Monday-Friday. Weekends are not capacity."""
    return day.weekday() < SATURDAY


def weekdays_between(start: date, end: date) -> int:
    """Count Mon-Fri days in the inclusive window [start, end].

    An end before the start is an empty window rather than an error: a
    month-to-date report run on the 1st of a month whose 1st is a Sunday asks
    exactly that question, and it has a sensible answer (zero) rather than a
    crash on the first day of every such month.
    """
    if end < start:
        return 0
    day, total = start, 0
    while day <= end:
        if is_working_weekday(day):
            total += 1
        day += timedelta(days=1)
    return total


def holidays_between(holidays: Iterable[date], start: date, end: date) -> int:
    """Count public holidays that actually cost a working day.

    A holiday falling on a weekend costs nothing — it was never capacity — so it
    is not counted. Counting it would subtract a day that `weekdays_between`
    never added, quietly understating capacity for everyone.
    """
    if end < start:
        return 0
    seen = {d for d in holidays if start <= d <= end and is_working_weekday(d)}
    return len(seen)
