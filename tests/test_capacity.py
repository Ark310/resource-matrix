"""The capacity engine, pinned against the portal's own published figures.

Capacity is the first column of the matrix and every ratio downstream divides by
it, so an error here is an error everywhere. These tests exist to make that
impossible to introduce quietly.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.core.capacity import HOURS_PER_DAY, hours_for
from rmx.core.calendar import weekdays_between


class TestWeekdaysBetween:
    def test_counts_monday_to_friday_only(self):
        # Aug 2026 starts on a Saturday; the first working day is Mon the 3rd.
        assert weekdays_between(date(2026, 8, 1), date(2026, 8, 31)) == 21

    def test_excludes_the_weekend_that_opens_the_month(self):
        assert weekdays_between(date(2026, 8, 1), date(2026, 8, 2)) == 0

    def test_month_to_date_stops_at_the_as_of_day(self):
        # The portal's "V: Working Days Till Today" for 2026-08-24 is 16.
        assert weekdays_between(date(2026, 8, 1), date(2026, 8, 24)) == 16

    def test_a_single_working_day_counts_as_one(self):
        assert weekdays_between(date(2026, 8, 3), date(2026, 8, 3)) == 1

    def test_an_end_before_the_start_is_an_empty_window(self):
        assert weekdays_between(date(2026, 8, 24), date(2026, 8, 1)) == 0


class TestHoursFor:
    def test_seven_hours_a_day_is_the_working_day(self):
        assert HOURS_PER_DAY == 7.0

    def test_subtracts_public_holidays_and_leave_before_multiplying(self):
        # kai, August 2026: 21 weekdays - 3 public holidays - 1 leave day.
        cap = hours_for(weekdays=21, public_holidays=3, leave_days=1)
        assert cap.net_days == 17
        assert cap.hours == 119.0

    def test_month_to_date_uses_the_till_today_counts(self):
        # kai as of 2026-08-24: 16 - 2 - 1 = 13 days. The portal publishes
        # this same 91.0 as "Expected Burn Till Today".
        cap = hours_for(weekdays=16, public_holidays=2, leave_days=1)
        assert cap.hours == 91.0

    def test_half_day_leave_removes_half_a_day(self):
        cap = hours_for(weekdays=21, public_holidays=3, leave_days=0.5)
        assert cap.net_days == 17.5
        assert cap.hours == 122.5

    def test_leave_can_never_drive_capacity_below_zero(self):
        # cameron.monroe carries 17 leave days against 18 available; a roster or
        # leave-sync error must surface as 0h, never as a negative capacity that
        # would invert every ratio downstream.
        cap = hours_for(weekdays=21, public_holidays=3, leave_days=40)
        assert cap.net_days == 0
        assert cap.hours == 0.0

    def test_the_component_counts_are_kept_for_the_drill_down(self):
        cap = hours_for(weekdays=21, public_holidays=3, leave_days=1)
        assert (cap.weekdays, cap.public_holidays, cap.leave_days) == (21, 3, 1)

    def test_hours_per_day_is_configurable_for_a_different_contract(self):
        cap = hours_for(weekdays=10, public_holidays=0, leave_days=0,
                        hours_per_day=8.0)
        assert cap.hours == 80.0

    @pytest.mark.parametrize("bad", [-1, -0.5])
    def test_negative_leave_is_rejected_rather_than_adding_capacity(self, bad):
        with pytest.raises(ValueError):
            hours_for(weekdays=21, public_holidays=3, leave_days=bad)
