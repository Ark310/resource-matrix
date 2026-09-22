"""Grouping a person's planned hours by sprint.

The brief asked for a tab that breaks a person's committed hours down by the
sprint they belong to, not just by ticket. Sprint names come from the day-cell
tooltips, which are the only place the portal ties a ticket to its sprint.
"""
from __future__ import annotations

import pytest

from rmx.core.sprints import SprintTotal, group_by_sprint
from rmx.portal.tooltip import TicketEntry


def ticket(number, sprint, allocated=0.0, burned=0.0, in_sprint=True):
    return TicketEntry(ticket=number, kind="DEV", description=f"work {number}",
                       allocated_hours=allocated, burned_hours=burned,
                       sprint=sprint, in_sprint=in_sprint)


ENTRIES = [
    ticket("75130", "TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA", 0.3, 0.0),
    ticket("74761", "TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA", 2.5, 2.5),
    ticket("77354", "API DEV - (14 SEP - 2 OCT 2026)", 5.0, 1.6),
    ticket("68995", None, 0.0, 3.7, in_sprint=False),
]


class TestGrouping:
    def test_one_row_per_sprint(self):
        # Ordered by planned hours, so API DEV (5.0h) leads TradeDesk-SPRINT (2.8h).
        groups = group_by_sprint(ENTRIES)
        assert [g.sprint for g in groups[:2]] == [
            "API DEV - (14 SEP - 2 OCT 2026)",
            "TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA"]

    def test_adds_up_the_hours_within_a_sprint(self):
        groups = group_by_sprint(ENTRIES)
        td = next(g for g in groups
                   if g.sprint == "TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA")
        assert td.planned == pytest.approx(2.8)
        assert td.burned == pytest.approx(2.5)
        assert td.tickets == 2

    def test_unplanned_work_is_its_own_group_not_hidden(self):
        # Work with no sprint is the whole point of the unplanned column; it
        # must appear, and must never be folded into a real sprint.
        groups = group_by_sprint(ENTRIES)
        unplanned = [g for g in groups if g.sprint is None]
        assert len(unplanned) == 1
        assert unplanned[0].burned == pytest.approx(3.7)
        assert unplanned[0].planned == 0.0

    def test_sprints_are_ordered_by_planned_hours(self):
        groups = [g for g in group_by_sprint(ENTRIES) if g.sprint]
        assert groups[0].planned >= groups[1].planned

    def test_unplanned_always_sorts_last(self):
        # However big it is, it is context rather than a commitment.
        big = ENTRIES + [ticket("99999", None, 0.0, 500.0, in_sprint=False)]
        assert group_by_sprint(big)[-1].sprint is None

    def test_a_sprint_with_no_burn_still_appears(self):
        groups = group_by_sprint([ticket("1", "SPRINT A", 10.0, 0.0)])
        assert groups[0].planned == 10.0
        assert groups[0].burned == 0.0

    def test_accuracy_is_reported_per_sprint(self):
        groups = group_by_sprint([ticket("1", "SPRINT A", 10.0, 5.0)])
        assert groups[0].accuracy == pytest.approx(50.0)

    def test_accuracy_is_unknown_when_nothing_was_planned(self):
        groups = group_by_sprint(ENTRIES)
        assert [g for g in groups if g.sprint is None][0].accuracy is None

    def test_no_entries_is_no_groups(self):
        assert group_by_sprint([]) == ()
