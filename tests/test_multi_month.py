"""Picking one month out of an export that holds many.

The corrected report covers a rolling year, so every person appears once per
month. Reading it naively would stack fourteen months of capacity onto one
person and every figure would be roughly fourteen times too big — and it would
look plausible, because the columns would all still line up.

A month with no rows is a real answer, not an error: October has estimates and
no actuals yet, and that is exactly the forward-looking view the report is for.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.core.assemble import Period
from rmx.data.resource_sheet import EmployeeRow
from rmx.data.periods import (covered_span, months_available,
                              rows_for_period)


def row(username, start, end, capacity=154.0, allocated=10.0, burned=5.0):
    return EmployeeRow(
        username=username, display_name=username.title(),
        department="Development", team="T",
        period_start=start, period_end=end, as_of=end,
        monthly_capacity=capacity, expected_burn_till_today=capacity,
        allocated_hours=allocated, actual_burned=burned,
        sprinted=0.0, non_sprinted=0.0,
        total_weekdays=22, public_holidays=0, leave_days=0,
        weekdays_till_today=22, public_holidays_till_today=0,
        leave_days_till_today=0, burned_detail="", allocation_detail="")


ROWS = [
    row("underwood", date(2026, 8, 1), date(2026, 8, 31), allocated=78.55, burned=99.0),
    row("underwood", date(2026, 9, 1), date(2026, 9, 30), allocated=99.26, burned=113.66),
    row("underwood", date(2026, 10, 1), date(2026, 10, 31), allocated=40.0, burned=0.0),
    row("ivory", date(2026, 9, 1), date(2026, 9, 30), allocated=0.0, burned=76.2),
]


class TestPickingAMonth:
    def test_takes_only_the_rows_for_that_month(self):
        found = rows_for_period(ROWS, Period(date(2026, 9, 1), date(2026, 9, 30), "x"))
        assert len(found) == 2
        assert {r.username for r in found} == {"underwood", "ivory"}

    def test_one_person_appears_once_not_fourteen_times(self):
        found = rows_for_period(ROWS, Period(date(2026, 9, 1), date(2026, 9, 30), "x"))
        assert [r.username for r in found].count("underwood") == 1

    def test_takes_the_right_months_numbers(self):
        found = rows_for_period(ROWS, Period(date(2026, 8, 1), date(2026, 8, 31), "x"))
        assert found[0].allocated_hours == 78.55

    def test_a_future_month_with_estimates_and_no_actuals_works(self):
        # October: work is planned, nothing burned yet. A real answer.
        found = rows_for_period(ROWS, Period(date(2026, 10, 1), date(2026, 10, 31), "x"))
        assert len(found) == 1
        assert found[0].allocated_hours == 40.0
        assert found[0].actual_burned == 0.0

    def test_a_part_month_window_still_finds_its_month(self):
        # Asking for 1-22 Sep must still select the September rows.
        found = rows_for_period(ROWS, Period(date(2026, 9, 1), date(2026, 9, 22), "x"))
        assert len(found) == 2

    def test_a_month_with_no_rows_is_empty_not_an_error(self):
        found = rows_for_period(ROWS, Period(date(2026, 1, 1), date(2026, 1, 31), "x"))
        assert found == []

    def test_a_single_month_export_is_unaffected(self):
        # The old exports hold one month; they must keep working untouched.
        only = [row("underwood", date(2026, 9, 1), date(2026, 9, 30))]
        found = rows_for_period(only, Period(date(2026, 9, 1), date(2026, 9, 30), "x"))
        assert len(found) == 1

    def test_rows_with_no_period_are_kept_rather_than_discarded(self):
        # An older export without period columns must not vanish silently.
        legacy = [row("underwood", None, None)]
        found = rows_for_period(legacy, Period(date(2026, 9, 1), date(2026, 9, 30), "x"))
        assert len(found) == 1


class TestWhatTheExportCovers:
    def test_lists_every_month_present(self):
        assert months_available(ROWS) == [
            date(2026, 8, 1), date(2026, 9, 1), date(2026, 10, 1)]

    def test_is_empty_when_nothing_has_a_period(self):
        assert months_available([row("x", None, None)]) == []


class TestWhatTheWholeExportCovers:
    """The span of a rolling-year export, not whichever row happens to be first.

    The window took the FIRST row's period as "what the sheet covers". With a
    rolling year that row is the OLDEST month, so opening the app on September
    2026 produced a banner reading:

        "the loaded resource sheet covers 01 Sep 2025 to 30 Sep 2025, but you
         have selected 01 Sep 2026 to 22 Sep 2026 ... Available Capacity,
         Planned in Sprints, Hours Burned and Unplanned Work still describe
         the sheet's own period."

    Every figure on that screen was right and the banner said they were for
    the wrong year. A warning that fires on correct data is worse than none:
    the next real one gets ignored too.
    """

    def rows(self):
        return [row("underwood", date(2026, 3, 1), date(2026, 3, 31)),
                row("underwood", date(2025, 9, 1), date(2025, 9, 30)),
                row("kai", date(2026, 11, 1), date(2026, 11, 30))]

    def test_it_starts_at_the_earliest_month(self):
        assert covered_span(self.rows())[0] == date(2025, 9, 1)

    def test_it_ends_at_the_latest_month(self):
        assert covered_span(self.rows())[1] == date(2026, 11, 30)

    def test_it_does_not_take_the_first_row(self):
        # The first row is March 2026 and is neither end of the range.
        assert covered_span(self.rows()) != (date(2026, 3, 1), date(2026, 3, 31))

    def test_a_single_month_export_still_works(self):
        one = [row("underwood", date(2026, 8, 1), date(2026, 8, 31))]
        assert covered_span(one) == (date(2026, 8, 1), date(2026, 8, 31))

    def test_rows_without_dates_are_ignored_not_counted_as_zero(self):
        mixed = [row("x", None, None), row("underwood", date(2026, 8, 1), date(2026, 8, 31))]
        assert covered_span(mixed) == (date(2026, 8, 1), date(2026, 8, 31))

    def test_nothing_at_all_gives_no_span(self):
        assert covered_span([]) == (None, None)

    def test_a_september_window_sits_inside_a_rolling_year(self):
        # The banner fires only when the window leaves the covered span.
        start, end = covered_span(self.rows())
        assert start <= date(2026, 9, 1) and end >= date(2026, 9, 30)
