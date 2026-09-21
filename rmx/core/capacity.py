"""Available Capacity — the first column, and the denominator of three others.

    (working days - public holidays - leave days) x hours per day

Verified against the portal's own figures for August 2026: `kai` reports 21
weekdays, 3 public holidays and 1 leave day, and the portal publishes 119h; the
same person to 24 Aug reports 16/2/1 and the portal publishes 91h as "Expected
Burn Till Today". `tests/test_portal_parity.py` holds that to all 57 employees.
"""
from __future__ import annotations

from dataclasses import dataclass

HOURS_PER_DAY = 7.0


@dataclass(frozen=True)
class Capacity:
    """Hours available, and the day counts they were built from.

    The components are carried rather than discarded because the drill-down has
    to answer "why is this person's capacity only 7 hours?" — a number alone
    cannot, and that question is the whole reason anyone opens the detail tab.
    """

    weekdays: int
    public_holidays: float
    leave_days: float
    net_days: float
    hours: float


def hours_for(weekdays: int, public_holidays: float, leave_days: float,
              hours_per_day: float = HOURS_PER_DAY) -> Capacity:
    """Capacity from day counts.

    Counts rather than dates, so this reproduces the portal exactly by consuming
    the portal's own published day columns — no local holiday calendar has to
    agree with theirs for the headline number to tie out.

    Leave is a float because a half day is half a day. Negative leave is
    rejected: it would ADD capacity, turning a sync bug into a person who
    appears to have more time than exists.
    """
    if leave_days < 0:
        raise ValueError(f"leave_days cannot be negative, got {leave_days}")
    if public_holidays < 0:
        raise ValueError(
            f"public_holidays cannot be negative, got {public_holidays}")

    net = max(0.0, weekdays - public_holidays - leave_days)
    return Capacity(
        weekdays=weekdays,
        public_holidays=public_holidays,
        leave_days=leave_days,
        net_days=net,
        hours=round(net * hours_per_day, 2),
    )
