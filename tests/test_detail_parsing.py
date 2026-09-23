"""Parsing the two detail columns that feed the drill-down tabs.

Both are pipe-separated free text holding ticket descriptions written by people,
so the hard cases are all real: descriptions contain parentheses, dashes and
commas, and a parser that scans left-to-right for the first "(" finds the wrong
one. Every awkward string below is copied verbatim from the August 2026 export.
"""
from __future__ import annotations

from datetime import date

import pytest

from rmx.data.details import parse_allocation_detail, parse_burned_detail

HAMZA_BURNED = (
    "75094 - Code merge, meeting, training and R&D, Release testing, "
    "Sprint Allocation (3.15h) [SP] | "
    "77354 - Web4 - Enhancement - Allow multiple attachments in dealings "
    "(6.65h) [SP] | "
    "78108 - Woodgrove Bank: Support Ticket (Rev/Exp) Work over create and update "
    "corporate deal (18.95h) [NS]")

HAMZA_ALLOCATION = (
    "75094 (100.00h 2026-07-21 to 2026-08-13) | "
    "77185 (0.50h 2026-08-04 to 2026-08-04) | "
    "78072 (65.00h 2026-08-17 to 2026-08-31)")


class TestBurnedDetail:
    def test_reads_every_entry(self):
        assert len(parse_burned_detail(HAMZA_BURNED)) == 3

    def test_takes_the_hours_from_the_trailing_marker_not_the_first_bracket(self):
        # "Woodgrove Bank: Support Ticket (Rev/Exp) Work over..." has a parenthesis
        # long before the hours. Scanning left to right reads "Rev/Exp" as hours.
        entry = parse_burned_detail(HAMZA_BURNED)[2]
        assert entry.ticket == "78108"
        assert entry.hours == 18.95

    def test_keeps_the_description_intact_including_its_parentheses(self):
        entry = parse_burned_detail(HAMZA_BURNED)[2]
        assert entry.description == (
            "Woodgrove Bank: Support Ticket (Rev/Exp) Work over create "
            "and update corporate deal")

    def test_keeps_a_description_that_contains_dashes(self):
        entry = parse_burned_detail(HAMZA_BURNED)[1]
        assert entry.ticket == "77354"
        assert entry.description == (
            "Web4 - Enhancement - Allow multiple attachments in dealings")

    def test_reads_the_sprint_tag(self):
        entries = parse_burned_detail(HAMZA_BURNED)
        assert [e.sprinted for e in entries] == [True, True, False]

    def test_hours_sum_to_the_persons_burned_total(self):
        assert sum(e.hours for e in parse_burned_detail(HAMZA_BURNED)) == \
            pytest.approx(28.75)

    def test_an_empty_column_is_no_entries_not_an_error(self):
        assert parse_burned_detail("") == []
        assert parse_burned_detail(None) == []


class TestAllocationDetail:
    def test_reads_every_entry(self):
        assert len(parse_allocation_detail(HAMZA_ALLOCATION)) == 3

    def test_reads_ticket_hours_and_both_dates(self):
        entry = parse_allocation_detail(HAMZA_ALLOCATION)[0]
        assert entry.ticket == "75094"
        assert entry.hours == 100.0
        assert entry.start == date(2026, 7, 21)
        assert entry.end == date(2026, 8, 13)

    def test_flags_an_allocation_that_starts_before_the_period(self):
        # 25.5% of August's planned hours sit on rows like this one.
        entry = parse_allocation_detail(HAMZA_ALLOCATION)[0]
        assert entry.spans(date(2026, 8, 1), date(2026, 8, 31)) is True
        assert entry.wholly_within(date(2026, 8, 1), date(2026, 8, 31)) is False

    def test_recognises_a_single_day_stub(self):
        # 214 of 330 August rows are these; they carry no duration information,
        # which is why pro-rating is not the default attribution mode.
        entry = parse_allocation_detail(HAMZA_ALLOCATION)[1]
        assert entry.is_single_day is True

    def test_a_dated_range_is_not_a_stub(self):
        assert parse_allocation_detail(HAMZA_ALLOCATION)[2].is_single_day is False

    def test_hours_sum_to_the_persons_allocated_total(self):
        assert sum(e.hours for e in parse_allocation_detail(HAMZA_ALLOCATION)) \
            == pytest.approx(165.5)

    def test_an_empty_column_is_no_entries_not_an_error(self):
        assert parse_allocation_detail("") == []


class TestDescriptionsContainingTheSeparator:
    """Six people in the August export have a '|' inside a ticket description.

    Splitting the column on '|' tears those entries in half, and the halves then
    fail to parse and are dropped — which is how A.Dale's burned hours came out
    as 80.5 against a reported 81.0.
    """

    PIPED = ("77897 - Ticket 102242346 has an update | Reval request "
             "{102242346} (0.50h) [NS]")

    def test_a_piped_description_is_one_entry_not_two(self):
        entries = parse_burned_detail(self.PIPED)
        assert len(entries) == 1
        assert entries[0].ticket == "77897"
        assert entries[0].hours == 0.50

    def test_the_whole_description_survives_including_the_pipe(self):
        entry = parse_burned_detail(self.PIPED)[0]
        assert entry.description == (
            "Ticket 102242346 has an update | Reval request {102242346}")

    def test_a_piped_entry_alongside_normal_ones_still_separates(self):
        text = ("75094 - Code merge (3.15h) [SP] | " + self.PIPED +
                " | 77354 - Web4 (6.65h) [SP]")
        entries = parse_burned_detail(text)
        assert [e.ticket for e in entries] == ["75094", "77897", "77354"]
        assert sum(e.hours for e in entries) == pytest.approx(10.30)


class TestNegativeAllocations:
    """Corrections are booked as negative hours; B.Casey has three."""

    def test_a_negative_allocation_is_read_not_dropped(self):
        entries = parse_allocation_detail("77133 (-1.04h 2026-08-04 to 2026-08-05)")
        assert len(entries) == 1
        assert entries[0].hours == -1.04

    def test_negatives_reduce_the_itemised_total(self):
        text = ("77444 (10.00h 2026-08-04 to 2026-08-04) | "
                "77133 (-1.04h 2026-08-04 to 2026-08-05)")
        assert sum(e.hours for e in parse_allocation_detail(text)) == \
            pytest.approx(8.96)


class TestReconciliation:
    """The drill-down must state when it cannot account for the headline.

    The portal de-duplicates the detail column but not the total, so for seven
    people the itemised rows genuinely do not add up to Allocated Hours. The tab
    says so rather than showing a total that contradicts the grid.
    """

    def test_reports_a_clean_reconciliation(self):
        from rmx.data.details import reconcile
        r = reconcile(itemised=165.5, reported=165.5)
        assert r.complete is True
        assert r.gap == 0.0

    def test_reports_the_shortfall_when_rows_are_missing(self):
        from rmx.data.details import reconcile
        r = reconcile(itemised=43.97, reported=47.97)
        assert r.complete is False
        assert r.gap == pytest.approx(-4.0)

    def test_explains_the_gap_in_words_for_the_reader(self):
        from rmx.data.details import reconcile
        r = reconcile(itemised=43.97, reported=47.97)
        assert "4.00" in r.note and "not itemised" in r.note.lower()


class TestDetailIsClippedToItsOwnPeriod:
    """The portal's detail columns are NOT scoped to the row's month.

    Measured on the real rolling-year export: Underwood's SEPTEMBER 2026 row carries
    659 allocation entries spanning 2025-09 to 2026-10 and totalling 1,033.61h,
    against a header figure of 99.26h for that month. The aggregate columns are
    month-scoped; the text columns behind them are not.

    Left alone, the drill-down shows a year of tickets under a one-month
    heading and the reconciliation line reports a 900-hour discrepancy that
    does not exist. So the entries are clipped to the row's own period before
    anything is shown.
    """

    DETAIL = ("54574 (1.43h 2025-12-22 to 2025-12-22) | "
              "55741 (3.00h 2025-11-13 to 2025-11-13) | "
              "77001 (10.00h 2026-09-02 to 2026-09-03) | "
              "77002 (20.00h 2026-09-29 to 2026-10-02) | "
              "77003 (5.00h 2026-10-15 to 2026-10-16)")

    BURNED = ("54574 - old work (1.43h) [SP] | "
              "77001 - september work (10.00h) [SP] | "
              "77003 - october work (5.00h) [NS]")

    def test_keeps_only_allocations_touching_the_month(self):
        from rmx.data.details import allocations_in
        kept = allocations_in(parse_allocation_detail(self.DETAIL),
                              date(2026, 9, 1), date(2026, 9, 30))
        assert [e.ticket for e in kept] == ["77001", "77002"]

    def test_an_allocation_spanning_into_the_next_month_is_kept(self):
        # 29 Sep to 2 Oct genuinely overlaps September.
        from rmx.data.details import allocations_in
        kept = allocations_in(parse_allocation_detail(self.DETAIL),
                              date(2026, 9, 1), date(2026, 9, 30))
        assert any(e.ticket == "77002" for e in kept)

    def test_drops_everything_outside_the_month(self):
        from rmx.data.details import allocations_in
        kept = allocations_in(parse_allocation_detail(self.DETAIL),
                              date(2026, 9, 1), date(2026, 9, 30))
        assert sum(e.hours for e in kept) == pytest.approx(30.0)

    def test_an_empty_period_keeps_everything_rather_than_nothing(self):
        # A row with no period is an older single-month export; clipping it to
        # nothing would empty a drill-down that used to work perfectly.
        from rmx.data.details import allocations_in
        entries = parse_allocation_detail(self.DETAIL)
        assert allocations_in(entries, None, None) == entries

    def test_burned_entries_cannot_be_clipped_by_date(self):
        # The burned column carries no dates at all, so there is nothing to
        # filter on. Saying so is better than silently showing a year of
        # tickets under a one-month heading.
        from rmx.data.details import burned_is_datable
        assert burned_is_datable(parse_burned_detail(self.BURNED)) is False
