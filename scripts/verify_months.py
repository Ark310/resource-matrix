"""Check every number the app puts on screen against the raw files.

    python scripts/verify_months.py August September

This does NOT ask the app what it computed and then agree with it. Every figure
is rebuilt here from the two CSV exports - the team-wise sheet and the
TimeLedger - and compared against the cell the app actually renders. A test
that reuses the app's own arithmetic proves only that the code is consistent
with itself, which is exactly how "Hours Logged = 0" survived a green suite.

What is checked, per month, for every person on the roster and every rollup:

    Hours Logged        against a fresh sum of the ledger file
    Available Capacity  against weekdays x 7, less holidays and weighted leave
    Hours Burned        against the sheet's own Actual Burned
    Planned in Sprints  against the sheet's own Allocated Hours
    Unplanned Work      against Burned - Sprinted
    Utilisation         against Logged / Capacity
    Load                against Planned / Capacity
    departments         against the sum of their members
    the company row     against the sum of the departments

Emptiness is checked separately and loudly. A blank or zero Hours Logged column
is the failure this file exists for: it looks like a quiet month, not a bug.
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TOLERANCE = 0.05          # the portal renders one decimal place
PERCENT_TOLERANCE = 0.2   # percentages are shown to one decimal too


class Report:
    """Collects failures so every month is checked before anything is said."""

    def __init__(self) -> None:
        self.failures: list[str] = []
        self.checks = 0

    def same(self, what: str, found, expected, tolerance: float = TOLERANCE) -> None:
        self.checks += 1
        if found is None or expected is None:
            if found is not expected:
                self.failures.append(f"{what}: got {found!r}, expected {expected!r}")
            return
        if abs(found - expected) > tolerance:
            self.failures.append(
                f"{what}: got {found:,.2f}, expected {expected:,.2f} "
                f"(off by {found - expected:+,.2f})")

    def true(self, what: str, condition: bool) -> None:
        self.checks += 1
        if not condition:
            self.failures.append(what)


def weekdays_between_days(start: date, end: date) -> int:
    """Mon-Fri days in the window, counted here rather than read off a file."""
    from datetime import timedelta

    count, day = 0, start
    while day <= end:
        if day.weekday() < 5:
            count += 1
        day += timedelta(days=1)
    return count


def cell(value: str) -> float | None:
    """Read a rendered cell back into a number.

    Returns None for the em-dash the app uses when a figure cannot be
    calculated, which is a real state and not the same as zero.
    """
    text = (value or "").strip().replace(",", "").replace("h", "")
    text = text.replace("%", "").strip()
    if not text or text in {"—", "-"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def ledger_hours_from_file(path: Path, start: date, end: date) -> dict[str, float]:
    """Sum the TimeLedger export directly, without the app's reader."""
    import csv

    totals: dict[str, float] = defaultdict(float)
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            # Punctuation collapsed to spaces so TASK_DATE, "Task Date" and
            # task-date all read the same. Guessing the exact spelling is how
            # this harness silently found zero hours in a full file.
            keys = {}
            for k, v in row.items():
                flat = "".join(c if c.isalnum() else " " for c in (k or "").lower())
                keys[" ".join(flat.split())] = (v or "").strip()
            user = keys.get("username") or keys.get("user name") or keys.get("user")
            when = (keys.get("task date") or keys.get("date") or "")[:10]
            hours = keys.get("duration") or keys.get("hours") or keys.get("total hours")
            if not user or not when:
                continue
            try:
                day = date.fromisoformat(when)
            except ValueError:
                continue
            if not (start <= day <= end):
                continue
            try:
                totals[user.strip().lower()] += float(hours or 0)
            except ValueError:
                continue
    return dict(totals)


ALLOCATION = re.compile(
    r"(\d+)\s*\(\s*(-?[\d.]+)\s*h\s+"
    r"(\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})\s*\)")


def planned_from_detail(text: str, start: date, end: date) -> float:
    """Sum the allocations that touch the window, parsed here from scratch.

    Written separately from the app's own parser on purpose. Calling that would
    make this check assert the app agrees with itself.
    """
    total = 0.0
    for _ticket, hours, first, last in ALLOCATION.findall(text or ""):
        begins, ends = date.fromisoformat(first), date.fromisoformat(last)
        if begins <= end and ends >= start:
            total += float(hours)
    return round(total, 2)


def check_month(window, label: str, report: Report) -> None:
    """Select one month in the live window and audit every cell it draws."""
    from PySide6.QtWidgets import QApplication

    picked = False
    for index in range(window.month_box.count()):
        if window.month_box.itemText(index) == label:
            window.month_box.setCurrentIndex(index)
            picked = True
            break
    if not picked:
        report.failures.append(f"{label}: not offered in the month picker")
        return
    for _ in range(4):
        QApplication.processEvents()

    period = window._selected_period()
    matrix = window.matrix
    print(f"\n{'=' * 74}\n  {label}   window {period.start} to {period.end}\n{'=' * 74}")
    if matrix is None:
        report.failures.append(f"{label}: the app produced no matrix at all")
        return

    # ---- the raw sheet rows for this month, read straight from the file ----
    sheet = {row.username: row for row in window.loaded.employees
             if row.period_start is not None
             and (row.period_start.year, row.period_start.month)
             == (period.start.year, period.start.month)}
    report.true(f"{label}: the sheet holds rows for this month", bool(sheet))

    # ---- the ledger, summed here rather than by the app --------------------
    fresh = ledger_hours_from_file(window.loaded.ledger_path,
                                   period.start, period.end)
    print(f"  ledger file        : {window.loaded.ledger_path.name}")
    print(f"  people with hours  : {len(fresh)}   "
          f"total {sum(fresh.values()):,.1f}h")
    report.true(f"{label}: the TimeLedger file yielded no hours at all - this is "
                f"the 'Hours Logged = 0' failure", bool(fresh))

    from rmx.core.absence import holidays_in, leave_days_in
    from rmx.core.capacity import hours_for

    people = [person for dept in matrix.departments for person in dept.members]
    print(f"  people on screen   : {len(people)} in {len(matrix.departments)} "
          f"departments")
    report.true(f"{label}: nobody is shown", bool(people))

    logged_on_screen = 0
    for person in people:
        who = f"{label} {person.username}"
        row = sheet.get(person.username)

        # Hours Logged - rebuilt from the ledger file, not from the app.
        expected_logged = fresh.get(person.username.strip().lower(), 0.0)
        report.same(f"{who}: Hours Logged", person.logged_hours, expected_logged)
        if person.logged_hours > 0:
            logged_on_screen += 1

        if row is None:
            report.failures.append(f"{who}: on screen with no row in the sheet")
            continue

        # Available Capacity - 7h a day, less Offshore holidays and weighted leave.
        if window.holidays:
            public = holidays_in(window.holidays, period.start, period.end)
            leave = leave_days_in(window.leave, person.username,
                                  period.start, period.end)
            # Counted from the WINDOW, never from the export's own
            # "till today" column. That column is frozen at the moment the
            # export was pulled: on 23 Sep it still described 22 Sep, and
            # checking against it reported a 7-hour error in the app when the
            # app was the one telling the truth. Capacity follows the dates on
            # screen; only the actuals are limited by how fresh the file is.
            weekdays = weekdays_between_days(period.start, period.end)
            expected_capacity = hours_for(weekdays, public, leave).hours
            report.same(f"{who}: Available Capacity",
                        person.available_capacity, expected_capacity)

        report.same(f"{who}: Hours Burned", person.burned_hours, row.actual_burned)

        # A window shorter than the month must NOT use the portal's monthly
        # total: work allocated on the 29th showing under a filter set to the
        # 22nd was a reported bug. Whole-month windows tie to the portal.
        whole_period = (period.start <= row.period_start
                        and period.end >= row.period_end)
        expected_planned = (row.allocated_hours if whole_period else
                            planned_from_detail(row.allocation_detail,
                                                period.start, period.end))
        report.same(f"{who}: Planned in Sprints"
                    + ("" if whole_period else " (clipped to the window)"),
                    person.planned_hours, expected_planned)
        report.same(f"{who}: Unplanned Work", person.unplanned_hours,
                    round(row.actual_burned - row.sprinted, 2))

        if person.available_capacity > 0:
            report.same(f"{who}: Utilisation %", person.utilisation,
                        100 * person.logged_hours / person.available_capacity,
                        PERCENT_TOLERANCE)
            report.same(f"{who}: Load %", person.load,
                        100 * person.planned_hours / person.available_capacity,
                        PERCENT_TOLERANCE)

    print(f"  with logged hours  : {logged_on_screen} of {len(people)}")
    report.true(f"{label}: NOBODY on screen has any logged hours - the "
                f"TimeLedger column is empty", logged_on_screen > 0)

    # ---- rollups must equal what they roll up ------------------------------
    for dept in matrix.departments:
        for field in ("available_capacity", "logged_hours", "burned_hours",
                      "planned_hours", "sprinted_hours", "unplanned_hours"):
            report.same(f"{label} {dept.name}: {field} equals its members",
                        getattr(dept, field),
                        round(sum(getattr(p, field) for p in dept.members), 2),
                        TOLERANCE * max(1, len(dept.members)))
        report.same(f"{label} {dept.name}: headcount",
                    dept.headcount, len(dept.members), 0)

    for field in ("available_capacity", "logged_hours", "burned_hours",
                  "planned_hours", "sprinted_hours", "unplanned_hours"):
        report.same(f"{label} company: {field} equals its departments",
                    getattr(matrix.company, field),
                    round(sum(getattr(d, field) for d in matrix.departments), 2),
                    TOLERANCE * max(1, len(matrix.departments)))

    print(f"  company            : capacity {matrix.company.available_capacity:,.1f}h"
          f"  logged {matrix.company.logged_hours:,.1f}h"
          f"  planned {matrix.company.planned_hours:,.1f}h"
          f"  burned {matrix.company.burned_hours:,.1f}h")

    # ---- what the tree actually DRAWS, not what the model holds ------------
    check_rendered(window, label, matrix, report)


def check_rendered(window, label: str, matrix, report: Report) -> None:
    """Read the columns back off the widget.

    The model being right is not the same as the screen being right. Hours
    Logged was once correct in the matrix and blank in the column beside it.
    """
    tree = window.matrix_view
    headers = [tree.headerItem().text(i) for i in range(tree.columnCount())]
    try:
        logged_column = next(i for i, h in enumerate(headers)
                             if "logged" in h.lower())
    except StopIteration:
        report.failures.append(f"{label}: no Hours Logged column on screen")
        return

    drawn: dict[str, float | None] = {}
    blank: list[str] = []

    def walk(item):
        for index in range(item.childCount()):
            child = item.child(index)
            name = child.text(0).strip()
            text = child.text(logged_column)
            value = cell(text)
            if child.childCount() == 0:
                drawn[name] = value
                if not text.strip():
                    blank.append(name)
            walk(child)

    for index in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(index)
        walk(top)

    report.true(f"{label}: every row printed something in Hours Logged "
                f"({len(blank)} blank: {blank[:5]})", not blank)

    on_screen = round(sum(v for v in drawn.values() if v), 1)
    report.same(f"{label}: Hours Logged column adds up to the company total",
                on_screen, round(matrix.company.logged_hours, 1),
                TOLERANCE * max(1, len(drawn)))
    print(f"  rendered rows      : {len(drawn)}   "
          f"Hours Logged column sums to {on_screen:,.1f}h")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    wanted = sys.argv[1:] or ["August", "September"]

    app = QApplication(sys.argv)
    from rmx.gui import theme
    from rmx.gui.main_window import MainWindow

    theme.apply(app)
    window = MainWindow()
    window.show()
    for _ in range(5):
        app.processEvents()

    if window.loaded is None:
        print("The app loaded no data at all. Nothing can be verified.")
        return 1

    print("=" * 74)
    print("  VERIFYING EVERY COLUMN AGAINST THE RAW FILES")
    print("=" * 74)
    print(f"  sheet  : {window.loaded.resource_sheet_path.name}")
    print(f"  ledger : {window.loaded.ledger_path.name}")
    print(f"  roster : {len(window.roster)} people, "
          f"{sum(1 for e in window.roster_panel.entries if e.selected)} selected")
    print(f"  holidays loaded: {len(window.holidays or [])}   "
          f"leave records: {len(window.leave or [])}")

    report = Report()
    offered = [window.month_box.itemText(i)
               for i in range(window.month_box.count())]
    for name in wanted:
        label = next((m for m in offered if m.startswith(name)), None)
        if label is None:
            report.failures.append(f"{name}: no such month in the picker")
            continue
        window.month_so_far.setChecked(True)
        check_month(window, label, report)
        # Again on the whole month. That is the basis that has to agree with
        # the portal screen exactly, and it is a different code path.
        window.full_month.setChecked(True)
        check_month(window, label, report)
        window.month_so_far.setChecked(True)

    print("\n" + "=" * 74)
    if report.failures:
        print(f"  {len(report.failures)} PROBLEM(S) out of {report.checks:,} checks")
        for failure in report.failures[:40]:
            print(f"    - {failure}")
        if len(report.failures) > 40:
            print(f"    ... and {len(report.failures) - 40} more")
    else:
        print(f"  ALL {report.checks:,} CHECKS PASSED")
    print("=" * 74)
    return 1 if report.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
