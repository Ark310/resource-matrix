"""Selecting one month from an export that holds many.

The corrected portal report covers a rolling year, so each person appears once
per month. Summing the file as-is would stack fourteen months of capacity onto
one person — and it would look plausible, because every column would still line
up with its neighbours. Wrong by a factor of fourteen, with nothing on screen
to say so.

A month with no rows is a real answer rather than a fault. October legitimately
has estimates and no actuals yet, which is the forward-looking view the rolling
year exists to provide.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date


def month_of(day: date) -> date:
    return date(day.year, day.month, 1)


def rows_for_period(rows: Sequence, period) -> list:
    """The rows belonging to the month the period falls in.

    Matched on the month rather than on exact dates, so a part-month window
    such as 1-22 September still selects the September rows.

    A row with no period at all is KEPT. Older single-month exports have no
    period columns, and dropping them would empty the report with no
    explanation on an export that used to work perfectly.
    """
    wanted = month_of(period.start)
    kept = []
    for row in rows:
        start = getattr(row, "period_start", None)
        if start is None:
            kept.append(row)
            continue
        if month_of(start) == wanted:
            kept.append(row)
    return kept


def months_available(rows: Sequence) -> list[date]:
    """Every month the export actually holds, oldest first.

    Drives the month picker, so it only ever offers periods there is data for.
    """
    months = {month_of(row.period_start) for row in rows
              if getattr(row, "period_start", None) is not None}
    return sorted(months)


def covered_span(rows) -> tuple:
    """The earliest and latest day the whole export accounts for.

    The window used to take the FIRST row's period as "what the sheet covers".
    A rolling year is returned oldest month first, so that was September 2025,
    and opening on September 2026 produced a banner saying the sheet described
    a different year while every figure beneath it was correct.

    A warning that fires on good data is worse than no warning: it teaches the
    reader to scroll past the next one, which will be real.
    """
    starts = [r.period_start for r in rows if getattr(r, "period_start", None)]
    ends = [r.period_end for r in rows if getattr(r, "period_end", None)]
    if not starts or not ends:
        return (None, None)
    return (min(starts), max(ends))
