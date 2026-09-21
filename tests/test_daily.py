"""Per-day figures, and the padded window used to fetch them.

The Resource Sheet has a date offset: a range entered exactly loses work at its
edges. The fix is to ask the portal for a WIDER window than the report needs
and then keep only the days that actually fall inside it.

That only works because the calendar gives per-day rows. An aggregate for a
padded window could never be reduced back to its month; a list of dated days
can be, exactly and without judgement.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.core.daily import (DayEntry, ALLOCATED, BURNED, HOLIDAY, LEAVE,
                            days_in_window, padded_window, totals_for)

AUG_START, AUG_END = date(2026, 8, 1), date(2026, 8, 31)


class TestPaddedWindow:
    def test_widens_the_range_on_both_sides(self):
        start, end = padded_window(AUG_START, AUG_END)
        assert start == date(2026, 7, 29)
        assert end == date(2026, 9, 3)

    def test_the_padding_is_configurable(self):
        start, end = padded_window(AUG_START, AUG_END, days=1)
        assert (start, end) == (date(2026, 7, 31), date(2026, 9, 1))

    def test_zero_padding_leaves_the_window_alone(self):
        assert padded_window(AUG_START, AUG_END, days=0) == (AUG_START, AUG_END)

    def test_crosses_a_year_boundary_safely(self):
        start, end = padded_window(date(2026, 1, 1), date(2026, 1, 31))
        assert start == date(2025, 12, 29)
        assert end == date(2026, 2, 3)

    def test_negative_padding_is_refused(self):
        # Narrowing the window would LOSE the days the padding exists to catch.
        with pytest.raises(ValueError):
            padded_window(AUG_START, AUG_END, days=-1)


class TestDaysInWindow:
    def test_keeps_only_days_inside_the_true_range(self):
        entries = [DayEntry(date(2026, 7, 31), allocated=0.3, burned=0.0),
                   DayEntry(date(2026, 8, 1), allocated=1.0, burned=2.0),
                   DayEntry(date(2026, 8, 31), allocated=3.0, burned=4.0),
                   DayEntry(date(2026, 9, 1), allocated=9.9, burned=9.9)]
        kept = days_in_window(entries, AUG_START, AUG_END)
        assert [d.day for d in kept] == [date(2026, 8, 1), date(2026, 8, 31)]

    def test_both_bounds_are_inclusive(self):
        entries = [DayEntry(AUG_START, 1.0, 1.0), DayEntry(AUG_END, 1.0, 1.0)]
        assert len(days_in_window(entries, AUG_START, AUG_END)) == 2

    def test_an_empty_list_stays_empty(self):
        assert days_in_window([], AUG_START, AUG_END) == []


class TestTotals:
    def test_sums_only_the_days_inside_the_range(self):
        # The padded fetch brought back 31 Jul and 1 Sep; neither is August.
        entries = [DayEntry(date(2026, 7, 31), 0.3, 5.0),
                   DayEntry(date(2026, 8, 3), 7.8, 7.8),
                   DayEntry(date(2026, 8, 4), 7.8, 7.7),
                   DayEntry(date(2026, 9, 1), 4.0, 4.0)]
        totals = totals_for(entries, AUG_START, AUG_END)
        assert totals.allocated == pytest.approx(15.6)
        assert totals.burned == pytest.approx(15.5)

    def test_counts_holidays_and_leave_inside_the_range(self):
        entries = [DayEntry(date(2026, 8, 14), 0, 0, marker=HOLIDAY),
                   DayEntry(date(2026, 8, 25), 0, 0, marker=LEAVE),
                   DayEntry(date(2026, 9, 2), 0, 0, marker=LEAVE)]
        totals = totals_for(entries, AUG_START, AUG_END)
        assert totals.holidays == 1
        assert totals.leave_days == 1

    def test_a_half_day_of_leave_counts_as_half(self):
        entries = [DayEntry(date(2026, 8, 25), 0, 0, marker=LEAVE, weight=0.5)]
        assert totals_for(entries, AUG_START, AUG_END).leave_days == 0.5

    def test_reports_how_many_days_were_dropped_by_the_filter(self):
        # Visible proof the padding did its job and was then undone.
        entries = [DayEntry(date(2026, 7, 31), 0.3, 5.0),
                   DayEntry(date(2026, 8, 3), 7.8, 7.8),
                   DayEntry(date(2026, 9, 1), 4.0, 4.0)]
        totals = totals_for(entries, AUG_START, AUG_END)
        assert totals.days_inside == 1
        assert totals.days_dropped == 2

    def test_an_empty_month_totals_zero_rather_than_failing(self):
        totals = totals_for([], AUG_START, AUG_END)
        assert (totals.allocated, totals.burned, totals.days_inside) == (0.0, 0.0, 0)


class TestDayEntry:
    def test_a_working_day_has_no_marker(self):
        assert DayEntry(date(2026, 8, 3), 7.8, 7.8).marker is None

    def test_markers_are_named_not_invented_at_the_call_site(self):
        assert (ALLOCATED, BURNED, HOLIDAY, LEAVE) == \
            ("Allocated", "Burned", "Holiday", "Leave")
