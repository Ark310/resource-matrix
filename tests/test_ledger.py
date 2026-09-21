"""The TimeLedger reader — the "Hours Logged" column.

The ledger and the resource sheet measure the same hours by different routes,
which is the point: they cross-check each other. On closed days they agree
exactly. They diverge only on the partial current day, because the resource
sheet is a snapshot taken at a moment while the ledger keeps accruing.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from rmx.data.ledger import hours_by_user, read_ledger

LEDGER = (Path(__file__).resolve().parents[1]
          / "Raw Data" / "time_ledger_review__ytd_.csv")

pytestmark = pytest.mark.skipif(
    not LEDGER.exists(), reason=f"ledger export not present at {LEDGER}")


@pytest.fixture(scope="module")
def entries():
    return read_ledger(LEDGER)


class TestReading:
    def test_reads_every_row(self, entries):
        assert len(entries) == 41690

    def test_every_row_has_a_usable_date(self, entries):
        assert all(e.task_date is not None for e in entries)

    def test_carries_the_fields_the_drill_down_needs(self, entries):
        one = entries[0]
        assert one.username == "s.carter"
        assert one.task_date == date(2026, 1, 1)
        assert one.hours == 1.33
        assert one.task == "Testing"


class TestHoursByUser:
    def test_sums_within_an_inclusive_window(self, entries):
        totals = hours_by_user(entries, date(2026, 8, 1), date(2026, 8, 24))
        assert totals["kai"] == pytest.approx(106.85)

    def test_the_window_end_is_inclusive(self, entries):
        # Dropping the 24th must change the answer; if it does not, the end
        # bound is being treated as exclusive somewhere.
        to_23 = hours_by_user(entries, date(2026, 8, 1), date(2026, 8, 23))
        to_24 = hours_by_user(entries, date(2026, 8, 1), date(2026, 8, 24))
        assert to_23["kai"] != to_24["kai"]

    def test_closed_days_agree_exactly_with_the_resource_sheet(self, entries):
        # The resource sheet snapshot was taken mid-day on the 24th and reports
        # 99.80h burned for kai. Through the 23rd the ledger says the same.
        totals = hours_by_user(entries, date(2026, 8, 1), date(2026, 8, 23))
        assert totals["kai"] == pytest.approx(99.80)

    def test_a_person_with_no_entries_is_absent_rather_than_zero(self, entries):
        totals = hours_by_user(entries, date(2026, 8, 1), date(2026, 8, 24))
        assert "jennings" not in totals

    def test_an_empty_window_totals_nothing(self, entries):
        assert hours_by_user(entries, date(2030, 1, 1), date(2030, 1, 2)) == {}

    def test_company_total_for_the_august_window(self, entries):
        totals = hours_by_user(entries, date(2026, 8, 1), date(2026, 8, 24))
        assert sum(totals.values()) == pytest.approx(4513.48, abs=0.01)
