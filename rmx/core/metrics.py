"""The columns of the matrix, for a person and for a department.

Every ratio here goes through `_ratio`, which returns None rather than zero when
the denominator is zero. That single rule is what stops the report from lying:
23 of 57 people in the August export have no recorded allocation, and rendering
them as "0% accurate" would accuse them of missing a plan that was never made.
The UI renders None as an explicit phrase, never as a blank or a dash.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

PERCENT = 100.0


def _ratio(numerator: float, denominator: float) -> float | None:
    """Percentage, or None when the question has no answer.

    Zero over zero is not zero, and twelve over zero is not infinity — both are
    "we cannot say", and the caller is forced to deal with that rather than
    being handed a number that looks authoritative.
    """
    if not denominator:
        return None
    return round(numerator / denominator * PERCENT, 2)


@dataclass(frozen=True)
class PersonMetrics:
    """One row of the matrix."""

    username: str
    display_name: str
    department: str
    team: str

    available_capacity: float
    logged_hours: float
    burned_hours: float
    planned_hours: float
    sprinted_hours: float
    unplanned_hours: float

    utilisation: float | None
    load: float | None
    sprint_accuracy: float | None
    unplanned_share: float | None

    has_sprint_plan: bool


def person_metrics(username: str, display_name: str, department: str, team: str,
                   available_capacity: float, logged_hours: float,
                   burned_hours: float, planned_hours: float,
                   sprinted_hours: float,
                   non_sprinted_hours: float) -> PersonMetrics:
    """Build one row, deriving every ratio from the hour columns."""
    return PersonMetrics(
        username=username,
        display_name=display_name,
        department=department,
        team=team,
        available_capacity=available_capacity,
        logged_hours=logged_hours,
        burned_hours=burned_hours,
        planned_hours=planned_hours,
        sprinted_hours=sprinted_hours,
        unplanned_hours=non_sprinted_hours,
        utilisation=_ratio(burned_hours, available_capacity),
        load=_ratio(planned_hours, available_capacity),
        # Every hours-worked ratio divides BURNED. Measured Jan-Aug 2026 over
        # 448 person-months it equals sprinted + non-sprinted every time and
        # matches its ticket list 440 times; the TimeLedger export ran up to
        # 126.9h short on the same tickets. Planned over burned; no plan is
        # None, never 0%, which would claim a plan existed and was missed.
        sprint_accuracy=(_ratio(planned_hours, burned_hours)
                         if planned_hours > 0 else None),
        unplanned_share=_ratio(non_sprinted_hours, burned_hours),
        has_sprint_plan=planned_hours > 0,
    )


@dataclass(frozen=True)
class RollUp:
    """A department (or the company), summed from its members."""

    name: str
    headcount: int
    without_sprint_plan: int
    members_with_plan: int
    planned_members_burned: float

    available_capacity: float
    logged_hours: float
    burned_hours: float
    planned_hours: float
    sprinted_hours: float
    unplanned_hours: float

    utilisation: float | None
    load: float | None
    sprint_accuracy: float | None
    unplanned_share: float | None

    members: tuple[PersonMetrics, ...] = ()


def roll_up(name: str, members: Sequence[PersonMetrics]) -> RollUp:
    """Aggregate members into a department row.

    Hours are summed and the ratios recomputed from those sums. Averaging the
    members' own percentages would weight a 7-hour part-timer equally with a
    126-hour engineer and quietly misstate every department.

    Sprint Accuracy is the exception: it is computed ONLY over members who had a
    plan. Measured on the real August export, CSQA otherwise reported 232,570%
    accuracy — one person held a 0.20h plan and the department's entire 465h of
    logged work was divided by it. Load deliberately keeps counting everyone,
    because a department that planned nothing SHOULD read as barely loaded.
    """
    planned_members = [m for m in members if m.has_sprint_plan]
    available = sum(m.available_capacity for m in members)
    logged = sum(m.logged_hours for m in members)
    burned = sum(m.burned_hours for m in members)
    planned = sum(m.planned_hours for m in members)
    sprinted = sum(m.sprinted_hours for m in members)
    unplanned = sum(m.unplanned_hours for m in members)

    return RollUp(
        name=name,
        headcount=len(members),
        without_sprint_plan=len(members) - len(planned_members),
        members_with_plan=len(planned_members),
        planned_members_burned=round(
            sum(m.burned_hours for m in planned_members), 2),
        available_capacity=round(available, 2),
        logged_hours=round(logged, 2),
        burned_hours=round(burned, 2),
        planned_hours=round(planned, 2),
        sprinted_hours=round(sprinted, 2),
        unplanned_hours=round(unplanned, 2),
        utilisation=_ratio(burned, available),
        load=_ratio(planned, available),
        sprint_accuracy=(_ratio(
            planned, sum(m.burned_hours for m in planned_members))
            if planned > 0 else None),
        unplanned_share=_ratio(unplanned, burned),
        members=tuple(members),
    )
