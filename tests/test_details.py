"""The two free-text detail columns, and the windows they are read through."""
from __future__ import annotations

from datetime import date

from rmx.data.details import (burned_in, burned_is_datable,
                              parse_burned_detail)

class TestBurnedEntriesCarryTheirDates:
    """The corrected report now prints when each ticket was worked on.

    Without dates every month showed the SAME year-long ticket list: the
    header said 116 burned hours for September and the breakdown behind it
    listed a year of tickets adding to roughly a thousand. The header was
    right and the explanation was wrong, which is the worst way round - the
    number people check is the one they were given a reason to distrust.

    The dates are OPTIONAL. Exports taken before the fix have none, and those
    must keep parsing rather than vanishing from the drill-down entirely.
    """

    DATED = ("53483 - Northwind - Emails (1.13h) [SP] 2026-09-01 to 2026-09-05"
             " | 54574 - BUG - transfers (2.96h) [NS] 2026-08-02 to 2026-08-02")
    UNDATED = "53483 - Northwind - Emails (1.13h) [SP] | 54574 - BUG (2.96h) [NS]"

    def test_both_entries_are_read(self):
        assert len(parse_burned_detail(self.DATED)) == 2

    def test_the_hours_are_unchanged_by_the_dates(self):
        assert [e.hours for e in parse_burned_detail(self.DATED)] == [1.13, 2.96]

    def test_the_description_does_not_swallow_the_dates(self):
        first = parse_burned_detail(self.DATED)[0]
        assert "2026" not in first.description
        assert first.description == "Northwind - Emails"

    def test_the_dates_are_kept(self):
        first = parse_burned_detail(self.DATED)[0]
        assert first.first_burn == date(2026, 9, 1)
        assert first.last_burn == date(2026, 9, 5)

    def test_an_export_without_dates_still_parses(self):
        entries = parse_burned_detail(self.UNDATED)
        assert [e.hours for e in entries] == [1.13, 2.96]
        assert entries[0].first_burn is None

    def test_an_undated_entry_is_not_hidden_by_a_date_filter(self):
        # Silently dropping what cannot be dated would make an old export
        # read as a month in which nobody burned anything.
        kept = burned_in(parse_burned_detail(self.UNDATED),
                         date(2026, 9, 1), date(2026, 9, 30))
        assert len(kept) == 2

    def test_a_date_filter_keeps_only_what_touches_the_window(self):
        kept = burned_in(parse_burned_detail(self.DATED),
                         date(2026, 9, 1), date(2026, 9, 30))
        assert [e.ticket for e in kept] == ["53483"]

    def test_no_window_means_everything(self):
        kept = burned_in(parse_burned_detail(self.DATED), None, None)
        assert len(kept) == 2

    def test_the_column_is_datable_once_the_dates_are_there(self):
        assert burned_is_datable(parse_burned_detail(self.DATED))
        assert not burned_is_datable(parse_burned_detail(self.UNDATED))
