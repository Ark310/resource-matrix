"""Join the sources into the matrix the window renders.

The report is built from two independent readings of the same month: the portal's
Resource Sheet (capacity, allocation, burned) and the TimeLedger (logged). This
module joins them by username, groups by department, and — importantly — keeps
whatever does NOT join rather than discarding it.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from rmx.core.absence import holiday_days, leave_days_in
from rmx.core.calendar import weekdays_between
from rmx.core.capacity import Capacity, hours_for
from rmx.core.metrics import PersonMetrics, RollUp, person_metrics, roll_up
from rmx.data.resource_sheet import EmployeeRow

NO_DEPARTMENT = "No department recorded"


class Basis(Enum):
    """Which capacity the report divides by.

    TO_DATE counts only working days that have already happened, so utilisation
    answers "are we behind *today*". FULL_MONTH counts the whole month, which is
    the right denominator once the month has closed.
    """

    TO_DATE = "to_date"
    FULL_MONTH = "full_month"


@dataclass(frozen=True)
class Period:
    """The window being reported, and how to name it on screen."""

    start: date
    end: date
    label: str

    @property
    def is_partial_month(self) -> bool:
        """True when the window stops before the last day of its month.

        The wording on screen depends on it: 85% utilised on the 24th is not the
        same claim as 85% on the 31st, and the report must not let a reader
        confuse the two.
        """
        return self.end.day != _days_in_month(self.end)


def _days_in_month(day: date) -> int:
    """Length of the month `day` falls in. Leap years and December included."""
    if day.month == 12:
        return 31
    return (date(day.year, day.month + 1, 1) - date(day.year, day.month, 1)).days


@dataclass(frozen=True)
class Matrix:
    """Everything one report needs, already grouped and totalled."""

    period: Period
    basis: Basis
    departments: tuple[RollUp, ...]
    company: RollUp
    unmatched_ledger_users: tuple[tuple[str, float], ...] = ()
    capacities: Mapping[str, Capacity] = field(default_factory=dict)

    @property
    def unmatched_hours(self) -> float:
        """Logged hours belonging to nobody on the roster.

        Leavers, joiners, and anyone the roster has not caught up with. Shown as
        a total so its scale is obvious: hours that count nowhere are the kind of
        gap that makes a whole report untrustworthy once someone notices.
        """
        return round(sum(hours for _, hours in self.unmatched_ledger_users), 2)

    @property
    def people_without_sprint_plan(self) -> int:
        return self.company.without_sprint_plan


def capacity_from_calendar(username: str, period: Period, holidays, leave
                           ) -> Capacity:
    """Capacity computed from the real calendar for one person.

    The period IS the window, so there is no separate basis to get wrong: a
    part-month report simply asks about fewer days.

    This is the accurate path. The portal's own export charges every person
    three public holidays for August 2026 when only two of that month's three
    holiday records are Offshore, understating each person by seven hours and
    inflating Utilisation and Load for everybody.
    """
    closed = holiday_days(holidays, period.start, period.end)
    return hours_for(
        weekdays=weekdays_between(period.start, period.end),
        public_holidays=len(closed),
        leave_days=leave_days_in(leave, username, period.start, period.end,
                                 holidays=closed))


def capacity_for(row: EmployeeRow, basis: Basis) -> Capacity:
    """Fallback: the capacity this row reports, under the chosen basis.

    Used when no calendar is available, so the app still works from CSV
    exports alone. Carries the portal's flat-holiday error with it.
    """
    if basis is Basis.FULL_MONTH:
        return hours_for(row.total_weekdays, row.public_holidays, row.leave_days)
    return hours_for(row.weekdays_till_today, row.public_holidays_till_today,
                     row.leave_days_till_today)


def build_matrix(employees: Sequence[EmployeeRow],
                 ledger_hours: Mapping[str, float],
                 period: Period,
                 basis: Basis = Basis.TO_DATE,
                 only: set[str] | None = None,
                 holidays=None,
                 leave=None) -> Matrix:
    """Assemble the matrix from the two sources.

    `only` is the roster selection: the usernames the report covers. None means
    everyone; an EMPTY set means nobody, because "untick all" must produce an
    empty report rather than silently reverting to a full one.

    The filter is applied here rather than in the view on purpose. Filtering in
    the view would leave department and company totals covering people the
    operator had deselected, so the rollups would contradict the rows beneath
    them — the one thing a summary must never do.

    Anyone in the ledger without a capacity row is collected into
    `unmatched_ledger_users` rather than dropped, ordered by hours so the
    largest gap is read first. A deselected person is NOT reported that way:
    they were excluded deliberately, and turning that into a warning would
    make a choice look like a fault.
    """
    # Everyone the portal knows, captured BEFORE the selection is applied.
    # "Unmatched" means the ledger has hours for someone with no capacity row
    # at all. A deselected person still has one, so they are not unmatched —
    # comparing against the selection instead of the full list reported every
    # deselected person as an unexplained gap.
    on_the_portal = {row.username for row in employees}

    if only is not None:
        employees = [row for row in employees if row.username in only]

    capacities: dict[str, Capacity] = {}
    by_department: dict[str, list[PersonMetrics]] = defaultdict(list)

    use_calendar = holidays is not None

    for row in employees:
        capacity = (capacity_from_calendar(row.username, period, holidays,
                                           leave or [])
                    if use_calendar else capacity_for(row, basis))
        capacities[row.username] = capacity
        metrics = person_metrics(
            username=row.username,
            display_name=row.display_name or row.username,
            department=row.department or NO_DEPARTMENT,
            team=row.team,
            available_capacity=capacity.hours,
            logged_hours=round(ledger_hours.get(row.username, 0.0), 2),
            burned_hours=row.actual_burned,
            planned_hours=row.allocated_hours,
            sprinted_hours=row.sprinted,
            non_sprinted_hours=row.non_sprinted,
        )
        by_department[metrics.department].append(metrics)

    departments = tuple(
        roll_up(name, sorted(members, key=lambda m: m.username.lower()))
        for name, members in sorted(by_department.items()))

    everyone = [m for d in departments for m in d.members]
    unmatched = tuple(sorted(
        ((user, round(hours, 2))
         for user, hours in ledger_hours.items()
         if user not in on_the_portal),
        key=lambda pair: (-pair[1], pair[0])))

    return Matrix(
        period=period,
        basis=basis,
        departments=departments,
        company=roll_up("Company", everyone),
        unmatched_ledger_users=unmatched,
        capacities=capacities,
    )
