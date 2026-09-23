"""Bounds on the reporting window.

The corrected report covers a rolling year, so a window wider than that cannot
be answered in full. The dangerous case is not an error — it is a window the
app happily fills in with partial data, where every column has a number and the
totals quietly describe fewer days than were asked for.

So the length is REFUSED when it cannot be answered, and a window that merely
runs past the edge of the data is ALLOWED but flagged. Refusing the second
would be unhelpful: showing what exists and saying where it stops is more use
than showing nothing.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# A year, plus the slack a "12 months back to today" window needs when the
# months are long ones.
MAX_WINDOW_DAYS = 366


@dataclass(frozen=True)
class PeriodCheck:
    ok: bool
    reason: str = ""
    warning: str = ""


def check_period(period, covered: tuple[date, date] | None = None,
                 today: date | None = None) -> PeriodCheck:
    """Whether a window can be reported, and whether it is fully covered.

    `covered` is what the ACTUALS hold - the TimeLedger's first and last entry.
    `today` separates the two ways a window can run past that edge, which look
    identical in the dates alone and mean opposite things:

      past  - hours that were worked and are not in the download. Missing data.
      future - hours nobody has worked yet. Nothing is missing, and the plan
               and capacity sitting beside them are exactly what was wanted.

    Told "there is no data for 01 Oct 2026 to 31 Oct 2026", anyone sensibly
    concludes the app is broken. Sprint planning happens before the month
    starts, so that is the normal way to look at October.
    """
    if period.end < period.start:
        return PeriodCheck(
            False,
            f"The end date ({period.end:%d %b %Y}) is before the start date "
            f"({period.start:%d %b %Y}).")

    length = (period.end - period.start).days + 1
    if length > MAX_WINDOW_DAYS:
        return PeriodCheck(
            False,
            f"That window is {length:,} days. The report holds a rolling year, "
            f"so at most {MAX_WINDOW_DAYS} days ({MAX_WINDOW_DAYS // 30} months) "
            f"can be answered at once. Narrow the dates and try again.")

    if covered is None:
        return PeriodCheck(True)

    first, last = covered
    now = today or date.today()

    # Everything past the edge is still in the future: nothing is missing.
    if period.end > last and period.start > now:
        return PeriodCheck(
            True,
            warning=f"{period.start:%B %Y} has not happened yet, so Hours "
            f"Burned reads zero - nothing has been worked "
            f"yet. Available Capacity and Planned in Sprints are real: they "
            f"are what this team can do and what has been committed.")

    if period.end > last and period.end > now:
        return PeriodCheck(
            True,
            warning=f"Hours Burned stops at {last:%d %b %Y} "
            f"because the rest of this window has not happened yet. Available "
            f"Capacity and Planned in Sprints cover the whole window, so "
            f"Utilisation will read low until the month is over.")

    if period.end < first or period.start > last:
        return PeriodCheck(
            True,
            warning=f"There is no data for {period.start:%d %b %Y} to "
            f"{period.end:%d %b %Y}. The loaded export covers "
            f"{first} to {last}.")

    if period.start < first or period.end > last:
        return PeriodCheck(
            True,
            warning=f"The loaded export covers {first} to {last}, so part of the "
            f"window you picked has no data behind it and the totals below "
            f"describe only the days that do.")

    return PeriodCheck(True)
