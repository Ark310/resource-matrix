"""How allocations that straddle the period boundary are counted.

A quarter of August's planned hours sit on allocations that begin or end outside
the month, so this is not a corner case — it moves Planned, Load and Sprint
Accuracy materially. There is no single correct answer, so it is a setting.

The default reproduces the portal exactly. That is deliberate: this report is
read next to a portal screen people already trust, and a Planned figure that
disagrees with that screen by 50 hours discredits the whole report before anyone
examines the reasoning. The alternatives are offered, they are honest, and they
announce that they differ.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from rmx.core.calendar import weekdays_between
from rmx.data.details import AllocationEntry, parse_allocation_detail


class Attribution(Enum):
    """Which hours of a straddling allocation belong to this period."""

    PORTAL_AS_IS = "portal_as_is"
    PRO_RATE = "pro_rate"
    STARTS_IN_PERIOD = "starts_in_period"

    @property
    def title(self) -> str:
        return {
            Attribution.PORTAL_AS_IS: "Count the whole allocation (matches portal)",
            Attribution.PRO_RATE: "Split across the days it covers",
            Attribution.STARTS_IN_PERIOD: "Only allocations starting this period",
        }[self]

    @property
    def description(self) -> str:
        return {
            Attribution.PORTAL_AS_IS: (
                "Any allocation touching this period contributes all of its "
                "hours, exactly as the portal reports it. The same hours are "
                "also counted in the neighbouring month. This is the only "
                "setting whose numbers match the portal screen."),
            Attribution.PRO_RATE: (
                "An allocation is split across the working days it covers, and "
                "only the share falling inside this period is counted. Nothing "
                "is double counted across months, but the totals will not match "
                "the portal screen."),
            Attribution.STARTS_IN_PERIOD: (
                "An allocation belongs to the period it started in. Long "
                "running work disappears from later periods entirely, so "
                "someone halfway through a large task can look unplanned. Does "
                "not match the portal screen."),
        }[self]


@dataclass(frozen=True)
class Planned:
    """Planned hours under one attribution mode, and whether it ties out."""

    hours: float
    matches_portal: bool
    note: str


PORTAL_NOTE = ("Taken from the portal's Allocated Hours exactly as reported.")

DIVERGENT_NOTE = (
    "Recalculated from the allocation dates, so this figure will not match the "
    "portal screen. The portal counts every allocation that touches the period "
    "in full. It also leaves duplicate rows out of the detail this is built "
    "from, so some hours it counts cannot be seen here at all.")


def _share_in_period(entry: AllocationEntry, start: date, end: date) -> float:
    """The part of one allocation that falls inside the window.

    A single-day stub has no duration to divide, so it counts whole. Two thirds
    of the real rows are stubs; splitting them on a made-up duration would be
    inventing precision that the data does not contain.
    """
    if entry.start is None or entry.end is None:
        return 0.0
    if not entry.spans(start, end):
        return 0.0
    if entry.is_single_day:
        return entry.hours

    total_days = weekdays_between(entry.start, entry.end)
    if total_days == 0:
        return entry.hours

    inside = weekdays_between(max(entry.start, start), min(entry.end, end))
    return entry.hours * inside / total_days


def planned_hours(row, start: date, end: date,
                  mode: Attribution = Attribution.PORTAL_AS_IS) -> Planned:
    """Planned hours for one person under the chosen attribution mode."""
    if mode is Attribution.PORTAL_AS_IS:
        return Planned(hours=round(row.allocated_hours, 2),
                       matches_portal=True, note=PORTAL_NOTE)

    entries = parse_allocation_detail(row.allocation_detail)

    if mode is Attribution.STARTS_IN_PERIOD:
        total = sum(e.hours for e in entries
                    if e.start is not None and start <= e.start <= end)
    else:
        total = sum(_share_in_period(e, start, end) for e in entries)

    return Planned(hours=round(total, 2), matches_portal=False,
                   note=DIVERGENT_NOTE)


NARROWED_NOTE = (
    "Rebuilt from the dated allocation rows because the window is shorter than "
    "the period the export covers, so it will not match the portal's monthly "
    "figure. The portal counts every allocation touching the month in full.")


def planned_for_window(row, start: date, end: date) -> Planned:
    """Planned hours for the window actually being shown.

    When the window is the export's whole period, the portal's own total is
    used unchanged, so the headline ties out against the portal screen.

    When the window is SHORTER, the figure is rebuilt from the dated rows and
    anything outside the window is dropped. Reported from real use: with the
    filter set to 22 September, work allocated on the 29th was still being
    counted, because Planned always took the monthly total while Hours Logged
    followed the dates. A filter that applies to one column and not the one
    beside it is worse than no filter at all — the two are read together as a
    single story.
    """
    covers_whole_period = (
        row.period_start is not None and row.period_end is not None
        and start <= row.period_start and end >= row.period_end)

    if covers_whole_period:
        return Planned(hours=round(row.allocated_hours, 2),
                       matches_portal=True, note=PORTAL_NOTE)

    total = sum(e.hours for e in parse_allocation_detail(row.allocation_detail)
                if e.spans(start, end))
    return Planned(hours=round(total, 2), matches_portal=False,
                   note=NARROWED_NOTE)
