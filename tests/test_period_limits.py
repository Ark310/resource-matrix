"""The reporting window has to stay inside what the data can answer.

The corrected report covers a rolling year. A window wider than that, or
outside it, returns partial data that looks complete — every column fills in,
the totals simply describe fewer days than were asked for. That is the failure
mode worth guarding: not an error, a quietly wrong answer.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.core.assemble import Period
from rmx.core.limits import MAX_WINDOW_DAYS, check_period


class TestLength:
    def test_a_normal_month_is_fine(self):
        assert check_period(Period(date(2026, 9, 1), date(2026, 9, 30), "x")).ok

    def test_exactly_a_year_is_allowed(self):
        found = check_period(Period(date(2026, 1, 1), date(2026, 12, 31), "x"))
        assert found.ok

    def test_longer_than_a_year_is_refused(self):
        found = check_period(Period(date(2025, 1, 1), date(2026, 12, 31), "x"))
        assert not found.ok
        assert "year" in found.reason.lower()

    def test_the_reason_names_both_the_limit_and_what_was_asked(self):
        found = check_period(Period(date(2024, 1, 1), date(2026, 12, 31), "x"))
        assert str(MAX_WINDOW_DAYS) in found.reason or "year" in found.reason.lower()
        assert "1095" in found.reason or "days" in found.reason.lower()


class TestOrder:
    def test_an_end_before_the_start_is_refused(self):
        found = check_period(Period(date(2026, 9, 30), date(2026, 9, 1), "x"))
        assert not found.ok
        assert "before" in found.reason.lower() or "after" in found.reason.lower()

    def test_a_single_day_is_allowed(self):
        assert check_period(Period(date(2026, 9, 5), date(2026, 9, 5), "x")).ok


class TestAgainstWhatTheDataCovers:
    COVERED = (date(2025, 10, 1), date(2026, 12, 31))

    def test_a_window_inside_the_data_is_fine(self):
        found = check_period(Period(date(2026, 9, 1), date(2026, 9, 30), "x"),
                             covered=self.COVERED)
        assert found.ok

    def test_a_window_starting_before_the_data_warns(self):
        # Not refused: the app should still show what it has, but must say
        # the answer is short rather than presenting it as complete.
        found = check_period(Period(date(2025, 1, 1), date(2025, 12, 31), "x"),
                             covered=self.COVERED)
        assert found.ok
        assert found.warning
        assert "2025-10-01" in found.warning

    def test_a_window_ending_after_the_data_warns(self):
        # Days that have BEEN worked and are not in the download. `today` is
        # given so this stays about missing data rather than the future.
        found = check_period(Period(date(2026, 12, 1), date(2027, 3, 31), "x"),
                             covered=self.COVERED, today=date(2027, 6, 1))
        assert found.warning
        assert "2026-12-31" in found.warning

    def test_a_PAST_window_wholly_outside_the_data_warns_loudly(self):
        # Past and future are not the same failure. A past window outside the
        # export is data that is genuinely missing and had to be downloaded.
        found = check_period(Period(date(2020, 1, 1), date(2020, 1, 31), "x"),
                             covered=self.COVERED, today=date(2026, 9, 22))
        assert found.warning
        assert "no data" in found.warning.lower()

    def test_no_coverage_known_means_no_warning(self):
        assert check_period(
            Period(date(2026, 9, 1), date(2026, 9, 30), "x")).warning == ""


class TestMonthsThatHaveNotHappenedYet:
    """Planning is done before the month starts, so a future window is normal.

    Told "there is no data for 01 Oct 2026 to 31 Oct 2026", someone reasonably
    concludes the app is broken or the download failed. Nothing is missing:
    October's actuals do not exist because October has not happened. The plan
    and the capacity beside them are real and are the whole reason for looking.
    """

    COVERED = (date(2026, 1, 1), date(2026, 9, 22))
    TODAY = date(2026, 9, 22)

    def october(self):
        return check_period(Period(date(2026, 10, 1), date(2026, 10, 31), "x"),
                            covered=self.COVERED, today=self.TODAY)

    def test_a_wholly_future_month_is_allowed(self):
        assert self.october().ok

    def test_it_is_not_described_as_missing_data(self):
        assert "no data" not in self.october().warning.lower()

    def test_it_says_the_month_has_not_happened_yet(self):
        assert "not happened yet" in self.october().warning.lower()

    def test_it_names_the_columns_that_read_zero(self):
        warning = self.october().warning.lower()
        assert "burned" in warning and "logged" not in warning

    def test_it_says_capacity_and_the_plan_are_still_real(self):
        warning = self.october().warning.lower()
        assert "capacity" in warning and "planned" in warning

    def test_the_current_month_to_its_end_says_where_the_actuals_stop(self):
        # Whole-month view of the month we are living in: capacity runs to the
        # 30th, logged hours can only run to today.
        found = check_period(Period(date(2026, 9, 1), date(2026, 9, 30), "x"),
                             covered=self.COVERED, today=self.TODAY)
        assert found.ok
        assert "22 Sep 2026" in found.warning
        assert "not happened yet" in found.warning.lower()

    def test_a_window_that_has_fully_happened_is_unremarkable(self):
        found = check_period(Period(date(2026, 8, 1), date(2026, 8, 31), "x"),
                             covered=self.COVERED, today=self.TODAY)
        assert found.ok and found.warning == ""

    def test_today_need_not_be_supplied(self):
        assert check_period(Period(date(2026, 8, 1), date(2026, 8, 31), "x"),
                            covered=self.COVERED).ok
