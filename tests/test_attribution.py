"""How an allocation that straddles the period boundary is counted.

25.5% of August's planned hours sit on allocations starting or ending outside
August, so this choice moves the Planned, Load and Sprint Accuracy columns
materially. It is a setting rather than a rule because the right answer depends
on what is being asked.

PORTAL_AS_IS is the default and the only mode that reproduces the portal
exactly, which matters because people cross-check this report against a screen
they already trust. The other two modes are honest alternatives that necessarily
disagree with the portal, and they say so.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.core.attribution import (Attribution, planned_for_window,
                                  planned_hours)
from rmx.data.resource_sheet import EmployeeRow

AUGUST_START, AUGUST_END = date(2026, 8, 1), date(2026, 8, 31)

# kai's real August allocations. 75094 starts in July; 78072 ends in August.
HAMZA_DETAIL = ("75094 (100.00h 2026-07-21 to 2026-08-13) | "
                "78072 (65.00h 2026-08-17 to 2026-08-31) | "
                "78109 (30.00h 2026-08-06 to 2026-08-13)")


def row(allocated=195.0, detail=HAMZA_DETAIL):
    return EmployeeRow(
        username="kai", display_name="Brooks Kai",
        department="Development", team="API DEV",
        period_start=AUGUST_START, period_end=AUGUST_END, as_of=AUGUST_END,
        monthly_capacity=119.0, expected_burn_till_today=91.0,
        allocated_hours=allocated, actual_burned=99.8,
        sprinted=80.85, non_sprinted=18.95,
        total_weekdays=21, public_holidays=3, leave_days=1,
        weekdays_till_today=16, public_holidays_till_today=2,
        leave_days_till_today=1,
        burned_detail="", allocation_detail=detail)


class TestPortalAsIs:
    def test_uses_the_portals_own_total_untouched(self):
        result = planned_hours(row(allocated=210.5), AUGUST_START, AUGUST_END,
                               Attribution.PORTAL_AS_IS)
        assert result.hours == 210.5

    def test_ignores_the_detail_column_entirely(self):
        # The detail column is lossy — the portal de-duplicates it. Reading the
        # total instead is what makes this mode exact.
        result = planned_hours(row(allocated=210.5, detail=""),
                               AUGUST_START, AUGUST_END,
                               Attribution.PORTAL_AS_IS)
        assert result.hours == 210.5

    def test_is_marked_as_matching_the_portal(self):
        result = planned_hours(row(), AUGUST_START, AUGUST_END,
                               Attribution.PORTAL_AS_IS)
        assert result.matches_portal is True


class TestProRate:
    def test_splits_a_straddling_allocation_by_working_days(self):
        # 75094: 100h over 18 working days, 9 of them in August -> 50h.
        result = planned_hours(row(), AUGUST_START, AUGUST_END,
                               Attribution.PRO_RATE)
        assert result.hours == pytest.approx(50.0 + 65.0 + 30.0)

    def test_an_allocation_wholly_inside_the_period_is_untouched(self):
        result = planned_hours(
            row(detail="78109 (30.00h 2026-08-06 to 2026-08-13)"),
            AUGUST_START, AUGUST_END, Attribution.PRO_RATE)
        assert result.hours == pytest.approx(30.0)

    def test_is_marked_as_not_matching_the_portal(self):
        result = planned_hours(row(), AUGUST_START, AUGUST_END,
                               Attribution.PRO_RATE)
        assert result.matches_portal is False

    def test_says_why_it_differs_from_the_portal(self):
        result = planned_hours(row(), AUGUST_START, AUGUST_END,
                               Attribution.PRO_RATE)
        assert "portal" in result.note.lower()

    def test_a_single_day_stub_is_counted_whole_not_split(self):
        # Two thirds of rows are single-day stubs carrying no duration; there is
        # nothing to pro-rate, so they count in full.
        result = planned_hours(
            row(detail="77185 (0.50h 2026-08-04 to 2026-08-04)"),
            AUGUST_START, AUGUST_END, Attribution.PRO_RATE)
        assert result.hours == pytest.approx(0.5)

    def test_an_allocation_entirely_outside_the_period_contributes_nothing(self):
        result = planned_hours(
            row(detail="70000 (40.00h 2026-06-01 to 2026-06-30)"),
            AUGUST_START, AUGUST_END, Attribution.PRO_RATE)
        assert result.hours == 0.0


class TestStartsInPeriod:
    def test_keeps_only_allocations_beginning_inside_the_period(self):
        # 75094 starts 21 July and is excluded; the other two remain.
        result = planned_hours(row(), AUGUST_START, AUGUST_END,
                               Attribution.STARTS_IN_PERIOD)
        assert result.hours == pytest.approx(95.0)

    def test_is_marked_as_not_matching_the_portal(self):
        result = planned_hours(row(), AUGUST_START, AUGUST_END,
                               Attribution.STARTS_IN_PERIOD)
        assert result.matches_portal is False


class TestEveryModeIsDescribable:
    @pytest.mark.parametrize("mode", list(Attribution))
    def test_each_mode_has_wording_for_the_settings_screen(self, mode):
        assert len(mode.description) > 40

    @pytest.mark.parametrize("mode", list(Attribution))
    def test_each_mode_handles_an_empty_detail_column(self, mode):
        result = planned_hours(row(allocated=0.0, detail=""),
                               AUGUST_START, AUGUST_END, mode)
        assert result.hours == 0.0


class TestTheDateFilterIsRespected:
    """Narrowing the dates must narrow Planned, not just Hours Logged.

    Reported from real use: with the filter set to 22 September, work allocated
    on the 29th was still counted. Planned took the portal's whole-month total
    regardless of the window, so only Hours Logged moved when the dates moved.
    A filter that silently applies to one column and not its neighbours is
    worse than no filter, because the two are read side by side as one story.

    So when the window is SHORTER than the period the export covers, Planned is
    rebuilt from the dated allocation rows. When the window IS the full period,
    the portal's own total is used unchanged, which keeps the headline figure
    tying out against the portal screen.
    """

    SEPT = (date(2026, 9, 1), date(2026, 9, 30))
    DETAIL = ("77001 (10.00h 2026-09-02 to 2026-09-03) | "
              "77002 (20.00h 2026-09-10 to 2026-09-12) | "
              "77003 (40.00h 2026-09-29 to 2026-09-30)")

    def row(self):
        return EmployeeRow(
            username="underwood", display_name="Underwood Keller",
            department="Business Services", team="BS",
            period_start=self.SEPT[0], period_end=self.SEPT[1],
            as_of=self.SEPT[1],
            monthly_capacity=154.0, expected_burn_till_today=154.0,
            allocated_hours=70.0, actual_burned=0.0,
            sprinted=0.0, non_sprinted=0.0,
            total_weekdays=22, public_holidays=0, leave_days=0,
            weekdays_till_today=22, public_holidays_till_today=0,
            leave_days_till_today=0,
            burned_detail="", allocation_detail=self.DETAIL)

    def test_the_full_period_uses_the_portals_own_total(self):
        found = planned_for_window(self.row(), *self.SEPT)
        assert found.hours == 70.0
        assert found.matches_portal is True

    def test_a_narrowed_window_drops_work_dated_after_it(self):
        # To the 22nd: the 29th-30th allocation must NOT count.
        found = planned_for_window(self.row(), date(2026, 9, 1), date(2026, 9, 22))
        assert found.hours == 30.0
        assert found.matches_portal is False

    def test_a_narrowed_window_drops_work_dated_before_it(self):
        found = planned_for_window(self.row(), date(2026, 9, 5), date(2026, 9, 30))
        assert found.hours == 60.0

    def test_a_single_day_window_keeps_only_what_touches_that_day(self):
        found = planned_for_window(self.row(), date(2026, 9, 11), date(2026, 9, 11))
        assert found.hours == 20.0

    def test_a_window_with_nothing_in_it_is_zero_not_the_month(self):
        found = planned_for_window(self.row(), date(2026, 9, 20), date(2026, 9, 21))
        assert found.hours == 0.0

    def test_a_narrowed_window_says_it_will_not_match_the_portal(self):
        found = planned_for_window(self.row(), date(2026, 9, 1), date(2026, 9, 22))
        assert "portal" in found.note.lower()
