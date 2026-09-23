"""Joining the sources into the matrix.

Two things this layer must never do quietly: pick the wrong capacity basis, and
lose a person. Someone who logs hours but has no capacity row is a leaver, a
joiner, or a roster gap — all three are worth seeing, and none is worth silently
dropping. The August export has twelve such people.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.core.assemble import Basis, Period, build_matrix
from rmx.data.resource_sheet import EmployeeRow


def employee(username, department="Development", team="T", capacity_days=21,
             holidays=3, leave=0, td_days=16, td_holidays=2, td_leave=0,
             allocated=0.0, burned=0.0, sprinted=0.0, non_sprinted=0.0):
    return EmployeeRow(
        username=username, display_name=username.title(),
        department=department, team=team,
        period_start=date(2026, 8, 1), period_end=date(2026, 8, 31),
        as_of=date(2026, 8, 24),
        monthly_capacity=0.0, expected_burn_till_today=0.0,
        allocated_hours=allocated, actual_burned=burned,
        sprinted=sprinted, non_sprinted=non_sprinted,
        total_weekdays=capacity_days, public_holidays=holidays, leave_days=leave,
        weekdays_till_today=td_days, public_holidays_till_today=td_holidays,
        leave_days_till_today=td_leave,
        burned_detail="", allocation_detail="")


AUGUST = Period(start=date(2026, 8, 1), end=date(2026, 8, 24),
                label="August 2026 (to 24th)")


class TestCapacityBasis:
    def test_to_date_basis_uses_the_till_today_counts(self):
        m = build_matrix([employee("kai", leave=1, td_leave=1)], {}, AUGUST,
                         basis=Basis.TO_DATE)
        assert m.company.available_capacity == 91.0

    def test_full_month_basis_uses_the_whole_month_counts(self):
        m = build_matrix([employee("kai", leave=1, td_leave=1)], {}, AUGUST,
                         basis=Basis.FULL_MONTH)
        assert m.company.available_capacity == 119.0


class TestJoiningTheLedger:
    def test_logged_hours_come_from_the_ledger_by_username(self):
        m = build_matrix([employee("kai")], {"kai": 106.85}, AUGUST)
        assert m.departments[0].members[0].logged_hours == 106.85

    def test_someone_with_no_ledger_entries_logs_zero(self):
        m = build_matrix([employee("jennings")], {}, AUGUST)
        assert m.departments[0].members[0].logged_hours == 0.0

    def test_a_ledger_user_with_no_capacity_row_is_reported_not_dropped(self):
        # Leavers and joiners land here. Twelve people in the real export.
        m = build_matrix([employee("kai")], {"kai": 10.0, "zephyr": 120.0},
                         AUGUST)
        assert m.unmatched_ledger_users == (("zephyr", 120.0),)

    def test_unmatched_hours_are_totalled_so_the_scale_is_visible(self):
        m = build_matrix([employee("kai")],
                         {"zephyr": 120.0, "teagan": 25.0}, AUGUST)
        assert m.unmatched_hours == 145.0

    def test_unmatched_users_are_listed_largest_first(self):
        m = build_matrix([employee("kai")],
                         {"a": 5.0, "b": 200.0, "c": 50.0}, AUGUST)
        assert [u for u, _ in m.unmatched_ledger_users] == ["b", "c", "a"]


class TestGrouping:
    def test_groups_members_under_their_department(self):
        m = build_matrix(
            [employee("a", department="Development"),
             employee("b", department="CSQA"),
             employee("c", department="Development")], {}, AUGUST)
        assert {d.name: d.headcount for d in m.departments} == \
            {"Development": 2, "CSQA": 1}

    def test_departments_are_ordered_alphabetically(self):
        m = build_matrix(
            [employee("a", department="SQA"),
             employee("b", department="CSQA"),
             employee("c", department="Development")], {}, AUGUST)
        assert [d.name for d in m.departments] == \
            ["CSQA", "Development", "SQA"]

    def test_members_are_ordered_by_name_within_a_department(self):
        m = build_matrix(
            [employee("vaughn"), employee("parker")], {}, AUGUST)
        assert [x.username for x in m.departments[0].members] == \
            ["parker", "vaughn"]

    def test_a_person_with_no_department_is_grouped_explicitly(self):
        # Never silently folded into another department.
        m = build_matrix([employee("x", department="")], {}, AUGUST)
        assert m.departments[0].name == "No department recorded"


class TestCompanyTotals:
    def test_company_sums_every_department(self):
        m = build_matrix(
            [employee("a", department="Development", burned=100.0),
             employee("b", department="CSQA", burned=50.0)], {}, AUGUST)
        assert m.company.burned_hours == 150.0
        assert m.company.headcount == 2

    def test_company_utilisation_uses_summed_hours(self):
        m = build_matrix(
            [employee("a", leave=0, td_leave=0, burned=98.0),
             employee("b", leave=0, td_leave=0, burned=49.0)],
            {"a": 98.0, "b": 49.0}, AUGUST, basis=Basis.TO_DATE)
        # 147 burned against 2 x 98 available.
        assert m.company.utilisation == pytest.approx(75.0)

    def test_the_period_is_carried_for_labelling(self):
        m = build_matrix([employee("a")], {}, AUGUST)
        assert m.period.label == "August 2026 (to 24th)"


class TestPartialMonth:
    """Whether the period stops short of month end.

    Drives the on-screen wording: a part-month report must say so, because
    "85% utilised" means something different on the 24th than on the 31st.
    """

    def make(self, start, end):
        return Period(start=start, end=end, label="x")

    def test_a_month_to_date_window_is_partial(self):
        assert self.make(date(2026, 8, 1), date(2026, 8, 24)).is_partial_month

    def test_a_window_ending_on_month_end_is_complete(self):
        assert not self.make(date(2026, 8, 1), date(2026, 8, 31)).is_partial_month

    def test_february_in_a_leap_year_ends_on_the_29th(self):
        assert not self.make(date(2024, 2, 1), date(2024, 2, 29)).is_partial_month
        assert self.make(date(2024, 2, 1), date(2024, 2, 28)).is_partial_month

    def test_february_in_a_common_year_ends_on_the_28th(self):
        assert not self.make(date(2026, 2, 1), date(2026, 2, 28)).is_partial_month

    def test_december_is_handled_despite_the_year_rollover(self):
        assert not self.make(date(2026, 12, 1), date(2026, 12, 31)).is_partial_month
        assert self.make(date(2026, 12, 1), date(2026, 12, 30)).is_partial_month


class TestRosterSelection:
    """Only the people ticked in the roster are reported on.

    Selection has to bite at assembly, not in the view. Filtering in the view
    would leave department and company totals covering people the operator had
    deselected — the rollups would disagree with the rows beneath them, which
    is the one thing a summary must never do.
    """

    def test_only_selected_people_appear(self):
        m = build_matrix([employee("kai"), employee("ivory"),
                          employee("jennings")], {}, AUGUST,
                         only={"kai", "jennings"})
        assert {x.username for d in m.departments for x in d.members} == \
            {"kai", "jennings"}

    def test_totals_cover_only_the_selected(self):
        m = build_matrix([employee("a", burned=100.0),
                          employee("b", burned=50.0)], {}, AUGUST,
                         only={"a"})
        assert m.company.burned_hours == 100.0
        assert m.company.headcount == 1

    def test_logged_hours_of_a_deselected_person_are_not_counted(self):
        m = build_matrix([employee("a"), employee("b")],
                         {"a": 10.0, "b": 90.0}, AUGUST, only={"a"})
        assert m.company.logged_hours == 10.0

    def test_a_deselected_person_is_not_reported_as_unmatched(self):
        # They were excluded on purpose; listing them as an unexplained gap
        # would turn a deliberate choice into a warning.
        m = build_matrix([employee("a"), employee("b")],
                         {"a": 10.0, "b": 90.0}, AUGUST, only={"a"})
        assert m.unmatched_ledger_users == ()

    def test_a_department_left_with_nobody_disappears(self):
        m = build_matrix([employee("a", department="Development"),
                          employee("b", department="CSQA")], {}, AUGUST,
                         only={"a"})
        assert [d.name for d in m.departments] == ["Development"]

    def test_no_selection_given_means_everyone(self):
        m = build_matrix([employee("a"), employee("b")], {}, AUGUST)
        assert m.company.headcount == 2

    def test_an_empty_selection_means_nobody_not_everybody(self):
        # "Untick all" must produce an empty report, not a full one.
        m = build_matrix([employee("a"), employee("b")], {}, AUGUST, only=set())
        assert m.company.headcount == 0
        assert m.departments == ()


class TestCapacityFromTheCalendar:
    """Capacity built from the holidays page and real leave, not the portal's
    flat columns.

    The team-wise export gives every person 21 weekdays and 3 public holidays
    for August 2026. The holidays page shows August holds three holiday records
    in total and only two of them are Offshore. Everyone here is Offshore, so
    the export overcharges each of them a day and understates capacity by 7
    hours - which inflates Utilisation and Load for the whole company.

    When a calendar is supplied it wins. The period itself is the window, so
    there is no separate basis to get wrong.
    """

    from rmx.core.absence import CalendarEntry as _Cal, LeaveRecord as _Leave

    CALENDAR = [
        _Cal(date(2026, 8, 3), "Simcoe Day", "Holiday", "Onshore"),
        _Cal(date(2026, 8, 14), "Independence Day", "Holiday", "Offshore"),
        _Cal(date(2026, 8, 26), "12 Rabi ul Awwal", "Holiday", "Offshore"),
    ]
    FULL_AUGUST = Period(date(2026, 8, 1), date(2026, 8, 31), "August 2026")

    def test_uses_offshore_holidays_only(self):
        # 21 weekdays - 2 Offshore holidays = 19 days x 7h = 133h.
        # The portal's own figure for the same person is 126h.
        m = build_matrix([employee("kai")], {}, self.FULL_AUGUST,
                         holidays=self.CALENDAR, leave=[])
        assert m.company.available_capacity == 133.0

    def test_subtracts_that_persons_own_leave(self):
        leave = [self._Leave("kai", "Leave", date(2026, 8, 5), date(2026, 8, 6))]
        m = build_matrix([employee("kai")], {}, self.FULL_AUGUST,
                         holidays=self.CALENDAR, leave=leave)
        assert m.company.available_capacity == 119.0

    def test_a_half_day_removes_half_a_day(self):
        leave = [self._Leave("kai", "Half Day", date(2026, 8, 5), date(2026, 8, 5))]
        m = build_matrix([employee("kai")], {}, self.FULL_AUGUST,
                         holidays=self.CALENDAR, leave=leave)
        assert m.company.available_capacity == 129.5

    def test_being_late_costs_no_capacity(self):
        leave = [self._Leave("kai", "LateIn/EarlyOut",
                             date(2026, 8, 5), date(2026, 8, 5))]
        m = build_matrix([employee("kai")], {}, self.FULL_AUGUST,
                         holidays=self.CALENDAR, leave=leave)
        assert m.company.available_capacity == 133.0

    def test_another_persons_leave_is_not_charged_to_this_one(self):
        leave = [self._Leave("ivory", "Leave", date(2026, 8, 5), date(2026, 8, 6))]
        m = build_matrix([employee("kai")], {}, self.FULL_AUGUST,
                         holidays=self.CALENDAR, leave=leave)
        assert m.company.available_capacity == 133.0

    def test_a_part_month_window_counts_only_its_own_days(self):
        # 1-14 Aug is 10 weekdays, one of them the Offshore holiday on the 14th.
        part = Period(date(2026, 8, 1), date(2026, 8, 14), "to 14 Aug")
        m = build_matrix([employee("kai")], {}, part,
                         holidays=self.CALENDAR, leave=[])
        assert m.company.available_capacity == 63.0

    def test_without_a_calendar_it_falls_back_to_the_portal_columns(self):
        # So the app still works from CSV exports alone.
        m = build_matrix([employee("kai", leave=1, td_leave=1)], {},
                         self.FULL_AUGUST, basis=Basis.FULL_MONTH)
        assert m.company.available_capacity == 119.0
