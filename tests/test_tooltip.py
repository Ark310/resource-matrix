"""Parsing the day-cell tooltip — the ticket-level source.

Every string here is copied from the live portal on 2026-09-21. The tooltip is
the only place that carries hours down to the ticket, which is what the
drill-down tabs need, so its structure is pinned rather than trusted.

Its two sections mean different things and must not be merged:

  ALLOCATED          work committed to a sprint, each row optionally carrying
                     the hours actually burned against it that day
  UNALLOCATED BURNED work done against a ticket with no allocation at all -
                     the unplanned work the report exists to measure
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.portal.tooltip import (TicketEntry, parse_day_detail,
                                parse_ticket_row, parse_tooltip_date)

# As returned by the extractor: one string per ticket row, plus the header
# date and the two day totals.
AUG_3 = {
    "date": "Aug 3, 2026",
    "rows": [
        {"section": "ALLOCATED",
         "text": "#75130\nDEV\n0.3h\nActivities are not displayed in the "
                 "Activity Viewer Dashboard\nSprint: TradeDesk-SPRINT-3.2.3-AUGUST-"
                 "2026 - DEV-QA"},
        {"section": "ALLOCATED",
         "text": "#74761\nDEV\n2.5h\nNot showing correct time stamp under "
                 "Position watch\nSprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - "
                 "DEV-QA\nBurned:\n2.5h"},
        {"section": "ALLOCATED",
         "text": "#74869\nDEV\n5.0h\nTesting - Enhancement - TradeDesk Margin Detail"
                 "\nSprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA\nBurned:"
                 "\n1.6h"},
        {"section": "UNALLOCATED BURNED",
         "text": "#68995\nUnalloc.\n3.7h\nRelease issues / Code issues / "
                 "technical issues / non - technical tasks"},
    ],
    "total_allocated": "7.8h",
    "total_burned": "7.8h",
}


class TestTooltipDate:
    def test_reads_the_portal_date_format(self):
        assert parse_tooltip_date("Aug 3, 2026") == date(2026, 8, 3)

    def test_reads_a_two_digit_day(self):
        assert parse_tooltip_date("Aug 31, 2026") == date(2026, 8, 31)

    def test_reads_a_day_from_the_padding_month(self):
        # The padded fetch pulls days either side of the month asked for.
        assert parse_tooltip_date("Jul 31, 2026") == date(2026, 7, 31)

    def test_an_unreadable_date_is_none_rather_than_a_guess(self):
        assert parse_tooltip_date("sometime last week") is None


class TestTicketRow:
    def test_reads_an_allocation_with_no_burn_against_it(self):
        entry = parse_ticket_row(AUG_3["rows"][0], allocated=True)
        assert entry.ticket == "75130"
        assert entry.kind == "DEV"
        assert entry.allocated_hours == 0.3
        assert entry.burned_hours == 0.0

    def test_reads_the_burn_recorded_against_an_allocation(self):
        entry = parse_ticket_row(AUG_3["rows"][1], allocated=True)
        assert entry.allocated_hours == 2.5
        assert entry.burned_hours == 2.5

    def test_a_partial_burn_is_kept_apart_from_its_allocation(self):
        # 5.0h planned, 1.6h actually spent. Collapsing these would destroy
        # the only per-day evidence of sprint accuracy.
        entry = parse_ticket_row(AUG_3["rows"][2], allocated=True)
        assert entry.allocated_hours == 5.0
        assert entry.burned_hours == 1.6

    def test_keeps_the_sprint_name_for_the_per_sprint_breakdown(self):
        entry = parse_ticket_row(AUG_3["rows"][0], allocated=True)
        assert entry.sprint == "TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA"

    def test_keeps_the_description(self):
        entry = parse_ticket_row(AUG_3["rows"][1], allocated=True)
        assert entry.description == \
            "Not showing correct time stamp under Position watch"

    def test_a_description_containing_slashes_and_dashes_survives(self):
        entry = parse_ticket_row(AUG_3["rows"][3], allocated=False)
        assert entry.description == ("Release issues / Code issues / "
                                     "technical issues / non - technical tasks")

    def test_unallocated_work_counts_as_burned_not_allocated(self):
        # Its hours are time SPENT on something never planned; reading them as
        # a plan would invent a commitment that was never made.
        entry = parse_ticket_row(AUG_3["rows"][3], allocated=False)
        assert entry.allocated_hours == 0.0
        assert entry.burned_hours == 3.7
        assert entry.sprint is None
        assert entry.in_sprint is False

    def test_allocated_work_is_flagged_as_in_a_sprint(self):
        assert parse_ticket_row(AUG_3["rows"][0], allocated=True).in_sprint


class TestDayDetail:
    def test_reads_every_ticket_on_the_day(self):
        assert len(parse_day_detail(AUG_3).tickets) == 4

    def test_carries_the_date(self):
        assert parse_day_detail(AUG_3).day == date(2026, 8, 3)

    def test_totals_match_the_portals_own_day_totals(self):
        detail = parse_day_detail(AUG_3)
        assert detail.total_allocated == 7.8
        assert detail.total_burned == 7.8

    def test_the_rows_reconcile_to_those_totals(self):
        # 0.3 + 2.5 + 5.0 allocated; 2.5 + 1.6 + 3.7 burned.
        detail = parse_day_detail(AUG_3)
        assert sum(t.allocated_hours for t in detail.tickets) == \
            pytest.approx(detail.total_allocated)
        assert sum(t.burned_hours for t in detail.tickets) == \
            pytest.approx(detail.total_burned)
        assert detail.reconciles is True

    def test_a_day_that_does_not_reconcile_says_so(self):
        broken = dict(AUG_3, total_burned="99.0h")
        assert parse_day_detail(broken).reconciles is False

    def test_unplanned_hours_are_separable_from_planned(self):
        detail = parse_day_detail(AUG_3)
        assert detail.unplanned_burned == pytest.approx(3.7)
        assert detail.sprinted_burned == pytest.approx(4.1)

    def test_an_empty_day_parses_to_nothing_rather_than_failing(self):
        empty = {"date": "Aug 9, 2026", "rows": [],
                 "total_allocated": "0.0h", "total_burned": "0.0h"}
        detail = parse_day_detail(empty)
        assert detail.tickets == ()
        assert detail.total_burned == 0.0


class TestReconciliationTolerance:
    """Rounding error accumulates with the number of rows.

    The portal renders every figure to one decimal, so each row carries up to
    +/-0.05 of hidden error. Three rows can therefore be 0.15 out while being
    perfectly correct. A fixed tolerance flagged a real, healthy day from the
    live portal as broken: Parker Dakota's 28 Jul rows sum to 7.6h against a stated
    total of 7.7h, purely from display rounding.

    Tolerating too much is just as bad - it would hide a genuinely missing
    ticket - so the allowance scales with the row count rather than being
    widened to fit.
    """

    REAL_JUL_28 = {
        "date": "Jul 28, 2026",
        "rows": [
            {"section": "ALLOCATED",
             "text": "#75130\nDEV\n0.3h\nActivities are not displayed\n"
                     "Sprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA"},
            {"section": "ALLOCATED",
             "text": "#75282\nDEV\n0.0h\nEnhancement - Bank Transfer\n"
                     "Sprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA\n"
                     "Burned:\n3.9h"},
            {"section": "ALLOCATED",
             "text": "#75134\nDEV\n0.0h\nTradeDesk - Account Lockout\n"
                     "Sprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA\n"
                     "Burned:\n1.8h"},
            {"section": "UNALLOCATED BURNED",
             "text": "#68995\nUnalloc.\n1.9h\nRelease issues / Code issues"},
        ],
        "total_allocated": "0.3h",
        "total_burned": "7.7h",
    }

    def test_a_real_day_off_by_rounding_alone_reconciles(self):
        detail = parse_day_detail(self.REAL_JUL_28)
        assert sum(t.burned_hours for t in detail.tickets) == pytest.approx(7.6)
        assert detail.total_burned == 7.7
        assert detail.reconciles is True

    def test_a_missing_ticket_still_fails_reconciliation(self):
        # One whole ticket absent is far outside any rounding allowance.
        broken = dict(self.REAL_JUL_28, total_burned="11.5h")
        assert parse_day_detail(broken).reconciles is False

    def test_the_allowance_does_not_grow_without_rows(self):
        lonely = {"date": "Aug 1, 2026",
                  "rows": [{"section": "ALLOCATED",
                            "text": "#1\nDEV\n1.0h\nthing"}],
                  "total_allocated": "1.4h", "total_burned": "0.0h"}
        assert parse_day_detail(lonely).reconciles is False
