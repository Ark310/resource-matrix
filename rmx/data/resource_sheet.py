"""Read the portal's Resource Sheet export.

This file is the spine of the report: it carries capacity, allocation, burned
hours and the sprinted/non-sprinted split, all per person, all already scoped to
the period the portal was asked for. Letting the portal do the period scoping is
deliberate — allocation dates are sloppy in practice (214 of 330 rows in the
August export are single-day stubs), so any local date arithmetic over them would
be building on sand. See docs for the attribution setting that can override this.

Header names are normalised on read because the portal ships
"V: Burned Tickets Detail " with a trailing space, and a lookup that depends on
that space is a lookup that breaks the day someone fixes the typo.
"""
from __future__ import annotations

import csv
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

EMPLOYEE_ROW = "Employee"


@dataclass(frozen=True)
class EmployeeRow:
    """One person's period figures, exactly as the portal reports them."""

    username: str
    display_name: str
    department: str
    team: str

    period_start: date | None
    period_end: date | None
    as_of: date | None

    monthly_capacity: float
    expected_burn_till_today: float
    allocated_hours: float
    actual_burned: float
    sprinted: float
    non_sprinted: float

    total_weekdays: int
    public_holidays: float
    leave_days: float
    weekdays_till_today: int
    public_holidays_till_today: float
    leave_days_till_today: float

    burned_detail: str
    allocation_detail: str


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _number(value: str | None) -> float:
    """Blank means zero here.

    The portal leaves a cell empty rather than writing 0 when a person has no
    leave or no allocation. Treating blank as zero is correct for every numeric
    column in this export, and the alternative — None propagating into the
    arithmetic — turns a person with no leave into a person with no capacity.
    """
    text = _clean(value).replace(",", "")
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _day(value: str | None) -> date | None:
    text = _clean(value)
    if not text:
        return None
    for pattern in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def parse_rows(rows: Sequence[dict]) -> list[EmployeeRow]:
    """Turn normalised CSV dicts into EmployeeRows, skipping subtotal rows."""
    out: list[EmployeeRow] = []
    for row in rows:
        if _clean(row.get("Row Type")) != EMPLOYEE_ROW:
            continue
        username = _clean(row.get("Username"))
        if not username:
            continue
        out.append(EmployeeRow(
            username=username,
            display_name=_clean(row.get("Employee Name")),
            department=_clean(row.get("Department")),
            team=_clean(row.get("Team")),
            period_start=_day(row.get("Period Start")),
            period_end=_day(row.get("Period End")),
            as_of=_day(row.get("As Of Today")),
            monthly_capacity=_number(row.get("Monthly Capacity (Hours)")),
            expected_burn_till_today=_number(row.get("Expected Burn Till Today")),
            allocated_hours=_number(row.get("Allocated Hours")),
            actual_burned=_number(row.get("Actual Burned Hours")),
            sprinted=_number(row.get("Sprinted Hours")),
            non_sprinted=_number(row.get("Non-Sprinted Hours")),
            total_weekdays=int(_number(row.get("V: Total Working Days"))),
            public_holidays=_number(row.get("V: Public Holidays")),
            leave_days=_number(row.get("V: User Holidays")),
            weekdays_till_today=int(
                _number(row.get("V: Working Days Till Today"))),
            public_holidays_till_today=_number(
                row.get("V: Public Holidays Till Today")),
            leave_days_till_today=_number(
                row.get("V: User Holidays Till Today")),
            burned_detail=_clean(row.get("V: Burned Tickets Detail")),
            allocation_detail=_clean(row.get("V: Allocation Detail")),
        ))
    return out


def _normalised(path: Path) -> Iterator[dict]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            yield {(k or "").strip(): v for k, v in row.items()}


def read_resource_sheet(path: Path | str) -> list[EmployeeRow]:
    """Read a Resource Sheet CSV export into EmployeeRows."""
    return parse_rows(list(_normalised(Path(path))))
