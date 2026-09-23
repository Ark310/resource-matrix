"""Turning scraped table rows into records.

Rows arrive as lists of cell text, exactly as read from the DOM. Every sample
below is real, taken from the portal on 2026-09-21.

These parsers filter nothing. Location and leave type are preserved as the
portal writes them and the engine decides what they mean — an adapter that
quietly drops a row it does not recognise is an adapter that silently changes
someone's capacity.
"""
from __future__ import annotations

from datetime import date

from rmx.portal.tables import (header_index, parse_holiday_rows,
                               parse_leave_rows, parse_user_rows)

HOLIDAY_HEADERS = ["Id", "Name", "Type", "Date", "Location", "Actions"]
HOLIDAY_ROWS = [
    ["67", "12 Rabi ul Awwal", "Holiday", "8/26/2026", "Offshore", ""],
    ["65", "14th August - Independence Day Pakistan", "Holiday",
     "8/14/2026", "Offshore", ""],
    ["66", "Simcoe Day", "Holiday", "8/3/2026", "Onshore", ""],
    ["13", "Fabrikam Release", "Working Day", "10/5/2019", "Karachi", ""],
]

LEAVE_HEADERS = ["ID", "Type", "From Date", "To Date", "User", "Actions"]
LEAVE_ROWS = [
    ["1105", "Half Day", "9/21/2026", "9/21/2026", "hartley.salem", ""],
    ["1104", "LateIn/EarlyOut", "9/18/2026", "9/18/2026", "lane.whitaker", ""],
    ["1101", "Half Day", "9/18/2026", "9/18/2026", "s.carter", ""],
]

USER_HEADERS = ["Username", "Name", "Organization", "Email", "Admin"]
USER_ROWS = [
    ["a.arden", "Micah Arden", "Contoso", "-", ""],
    ["a.dakota", "Finley Dakota", "Northwind", "Finley.Dakota@northwind.example", ""],
    ["B.Casey", "Rowan Casey", "Contoso", "-", ""],
    ["user01", "Rowan Casey", "Contoso", "-", ""],
]


class TestHeaderIndex:
    def test_maps_a_header_to_its_column(self):
        assert header_index(HOLIDAY_HEADERS)["Location"] == 4

    def test_is_case_insensitive_so_a_relabelled_column_still_matches(self):
        assert header_index(["ID", "type"])["Type"] == 1


class TestHolidayRows:
    def test_reads_every_row(self):
        entries, problems = parse_holiday_rows(HOLIDAY_ROWS, HOLIDAY_HEADERS)
        assert len(entries) == 4
        assert problems == []

    def test_reads_the_portal_date_format(self):
        entries, _ = parse_holiday_rows(HOLIDAY_ROWS, HOLIDAY_HEADERS)
        assert entries[0].day == date(2026, 8, 26)

    def test_preserves_location_rather_than_filtering_here(self):
        # The engine applies the Offshore rule. Filtering in the adapter would
        # hide an unexpected location instead of surfacing it.
        entries, _ = parse_holiday_rows(HOLIDAY_ROWS, HOLIDAY_HEADERS)
        assert {e.location for e in entries} == {"Offshore", "Onshore", "Karachi"}

    def test_preserves_the_working_day_type(self):
        entries, _ = parse_holiday_rows(HOLIDAY_ROWS, HOLIDAY_HEADERS)
        assert entries[3].entry_type == "Working Day"

    def test_a_bad_date_is_reported_not_silently_dropped(self):
        rows = HOLIDAY_ROWS + [["99", "Broken", "Holiday", "not-a-date",
                                "Offshore", ""]]
        entries, problems = parse_holiday_rows(rows, HOLIDAY_HEADERS)
        assert len(entries) == 4
        assert len(problems) == 1
        assert "99" in problems[0]


class TestLeaveRows:
    def test_reads_every_row(self):
        records, problems = parse_leave_rows(LEAVE_ROWS, LEAVE_HEADERS)
        assert len(records) == 3
        assert problems == []

    def test_keys_on_username_not_display_name(self):
        records, _ = parse_leave_rows(LEAVE_ROWS, LEAVE_HEADERS)
        assert records[0].user == "hartley.salem"

    def test_keeps_the_leave_type_verbatim_for_weighting(self):
        records, _ = parse_leave_rows(LEAVE_ROWS, LEAVE_HEADERS)
        assert records[1].leave_type == "LateIn/EarlyOut"

    def test_reads_both_ends_of_the_range(self):
        records, _ = parse_leave_rows(LEAVE_ROWS, LEAVE_HEADERS)
        assert records[0].from_date == date(2026, 9, 21)
        assert records[0].to_date == date(2026, 9, 21)

    def test_a_row_with_no_user_is_reported_not_counted(self):
        # It would otherwise cost capacity to nobody in particular.
        rows = LEAVE_ROWS + [["1106", "Leave", "9/1/2026", "9/2/2026", "", ""]]
        records, problems = parse_leave_rows(rows, LEAVE_HEADERS)
        assert len(records) == 3
        assert len(problems) == 1


class TestUserRows:
    def test_keeps_only_the_named_organisation(self):
        users, _ = parse_user_rows(USER_ROWS, USER_HEADERS, organisation="Contoso")
        assert {u.username for u in users} == \
            {"a.arden", "B.Casey", "user01"}

    def test_carries_username_and_display_name(self):
        users, _ = parse_user_rows(USER_ROWS, USER_HEADERS, organisation="Contoso")
        found = next(u for u in users if u.username == "a.arden")
        assert found.display_name == "Micah Arden"

    def test_a_shared_display_name_keeps_both_people_and_is_not_a_problem(self):
        # Rowan Casey is two people. Joins are on username, so both are kept
        # apart, and a refresh has nothing to warn about.
        users, problems = parse_user_rows(USER_ROWS, USER_HEADERS,
                                          organisation="Contoso")
        bilals = {u.username for u in users if u.display_name == "Rowan Casey"}
        assert len(bilals) == 2
        assert not any("Rowan Casey" in p for p in problems)

    def test_a_row_with_no_username_is_skipped(self):
        rows = USER_ROWS + [["", "Ghost", "Contoso", "-", ""]]
        users, _ = parse_user_rows(rows, USER_HEADERS, organisation="Contoso")
        assert all(u.username for u in users)
