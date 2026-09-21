"""Portal parity: our arithmetic must reproduce the portal's published numbers.

Matching the portal exactly is a stated requirement — people cross-check this
report against a screen they already trust, and a figure that differs by 0.5h is
a figure nobody believes. These tests run the real August 2026 export through the
engine and demand an exact match for every employee, not a sample.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from rmx.core.capacity import hours_for
from rmx.data.resource_sheet import read_resource_sheet

EXPORT = (Path(__file__).resolve().parents[1]
          / "Raw Data" / "current_month_team_wise_report.csv")

pytestmark = pytest.mark.skipif(
    not EXPORT.exists(), reason=f"portal export not present at {EXPORT}")


@pytest.fixture(scope="module")
def employees():
    return read_resource_sheet(EXPORT)


class TestTheExportItself:
    def test_reads_every_employee_row(self, employees):
        assert len(employees) == 57

    def test_skips_the_team_subtotal_rows(self, employees):
        # The file interleaves Row Type=Team subtotals with Employee rows;
        # counting a subtotal as a person would double every department.
        assert all(e.username for e in employees)

    def test_carries_department_and_team(self, employees):
        kai = next(e for e in employees if e.username == "kai")
        assert kai.department == "Development"
        assert kai.team == "API DEV"

    def test_strips_padded_display_names(self, employees):
        # "Jennings " ships with a trailing space; unstripped it breaks every join
        # against the roster and the ledger.
        assert any(e.display_name == "Jennings" for e in employees)


class TestCapacityParity:
    def test_full_month_capacity_matches_for_every_employee(self, employees):
        wrong = []
        for e in employees:
            ours = hours_for(e.total_weekdays, e.public_holidays,
                             e.leave_days).hours
            if abs(ours - e.monthly_capacity) > 0.005:
                wrong.append((e.username, ours, e.monthly_capacity))
        assert wrong == []

    def test_month_to_date_capacity_matches_expected_burn(self, employees):
        # The portal calls it "Expected Burn Till Today"; it is the pro-rated
        # capacity that our Utilisation % divides by.
        wrong = []
        for e in employees:
            ours = hours_for(e.weekdays_till_today,
                             e.public_holidays_till_today,
                             e.leave_days_till_today).hours
            if abs(ours - e.expected_burn_till_today) > 0.005:
                wrong.append((e.username, ours, e.expected_burn_till_today))
        assert wrong == []


class TestBurnedHoursParity:
    def test_sprinted_plus_non_sprinted_equals_total_burned(self, employees):
        # Unplanned Work is taken straight from Non-Sprinted Hours rather than
        # recomputed. That is only safe while this identity holds.
        wrong = [(e.username, e.sprinted, e.non_sprinted, e.actual_burned)
                 for e in employees
                 if abs(e.sprinted + e.non_sprinted - e.actual_burned) > 0.005]
        assert wrong == []


class TestDetailReconciliationAgainstRealData:
    """A regression pin on the two known, explained residuals.

    These are not aspirations — they are the measured state of the August 2026
    export after the parser handles pipes-in-descriptions and negative hours.
    Naming the exceptions means a NEW unreconciled person fails the build
    instead of quietly joining the list.
    """

    # ridley: 0.65h across 27 tickets, a portal rounding artifact already
    # documented in the August 2026 design review.
    KNOWN_BURNED_GAPS = {"ridley"}

    # The portal applies DISTINCT to the detail column but not to the total, so
    # duplicated allocation rows vanish from the list while still counting.
    KNOWN_ALLOCATION_GAPS = {
        "underwood", "gardner.casey", "A.Garnet", "Dakota.Radley", "hartley"}

    def test_burned_detail_reconciles_except_the_known_rounding_case(
            self, employees):
        from rmx.data.details import parse_burned_detail
        off = {e.username for e in employees
               if abs(sum(x.hours for x in parse_burned_detail(e.burned_detail))
                      - e.actual_burned) > 0.005}
        assert off == self.KNOWN_BURNED_GAPS

    def test_sprinted_hours_reconcile_for_every_single_employee(
            self, employees):
        # Stronger than the burned-total check: the [SP] tags tie out exactly
        # for all 57, ridley included. Her 0.65h artifact is wholly inside the
        # non-sprinted bucket, so Sprinted Hours carries no known error at all.
        from rmx.data.details import parse_burned_detail
        off = {e.username for e in employees
               if abs(sum(x.hours
                          for x in parse_burned_detail(e.burned_detail)
                          if x.sprinted) - e.sprinted) > 0.005}
        assert off == set()

    def test_the_only_non_sprinted_gap_is_the_known_rounding_case(
            self, employees):
        from rmx.data.details import parse_burned_detail
        off = {e.username for e in employees
               if abs(sum(x.hours
                          for x in parse_burned_detail(e.burned_detail)
                          if not x.sprinted) - e.non_sprinted) > 0.005}
        assert off == self.KNOWN_BURNED_GAPS

    def test_allocation_detail_reconciles_except_the_deduplicated_rows(
            self, employees):
        from rmx.data.details import parse_allocation_detail
        off = {e.username for e in employees
               if abs(sum(x.hours
                          for x in parse_allocation_detail(e.allocation_detail))
                      - e.allocated_hours) > 0.005}
        assert off == self.KNOWN_ALLOCATION_GAPS

    def test_every_known_gap_is_a_shortfall_never_an_overstatement(
            self, employees):
        # Dedup can only ever REMOVE rows. An itemised list exceeding the
        # portal total would mean double-counting, which is a different bug.
        from rmx.data.details import parse_allocation_detail
        for e in employees:
            itemised = sum(x.hours
                           for x in parse_allocation_detail(e.allocation_detail))
            assert itemised - e.allocated_hours <= 0.005, e.username
