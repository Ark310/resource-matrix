"""Proving that FIX 5 and FIX 6 landed, from the export alone.

The report on the portal was overwritten with SQL nobody validated, so the
only remaining way to find out whether it works is to run it and read what
comes back. These are the checks that read it.

Two fixtures drive every test, and they are the whole point of the file.
BROKEN is shaped like the last known-good export — the 17,571,737-byte file in
Raw Data, taken from the PREVIOUS SQL — which carried both defects:

  FIX 5: a person's burned-ticket list was byte-identical in all fifteen
  months and covered the whole rolling year, with no dates on any entry. underwood's
  September row reported 116.01 burned hours beside 607 entries summing to
  1,841.66.

  FIX 6: a Team Total's [Employees] held fifteen copies of every name. API DEV
  showed Headcount 5 and 75 names, 5 distinct.

FIXED is the same six rows as they should look afterwards. Every check must be
RED on the first and GREEN on the second. A check that passes on both would
have passed on the broken export too, which is exactly how this went unnoticed
for a day: scripts/smoke_portal.py verified row counts and month coverage, and
row counts and month coverage were never what was wrong.
"""
from __future__ import annotations

from scripts.verify_pushed_report import (check_allocation_detail_is_per_month,
                                          check_burned_detail_is_per_month,
                                          check_content, check_export,
                                          check_regressions, check_shape,
                                          check_team_employees, load_rows,
                                          missing_columns)

HEADER = ("Row Type,Team,Employee Name,Username,Department,Headcount,"
          "Employees,Period Start,Period End,Actual Burned Hours,"
          "Sprinted Hours,Non-Sprinted Hours,V: Total Tickets,"
          "V: Sprinted Tickets,V: Non-Sprinted Tickets,V: Allocation Rows,"
          "V: Burned Tickets Detail ,V: Allocation Detail")

# The frozen list: both months, no dates, identical in every row it appears
# in. This is the shape that made underwood's September show a year of tickets.
FROZEN_BURN = ("101 - Alpha (3.00h) [SP] | 102 - Beta (2.00h) [NS]")
FROZEN_ALLOC = ("101 (10.00h 2026-09-01 to 2026-09-30) | "
                "102 (5.00h 2026-10-01 to 2026-10-31)")

BROKEN = "\n".join([
    HEADER,
    f'Employee,API DEV,Underwood,underwood,Development,1,Underwood,2026-09-01T00:00:00,'
    f'2026-09-30T00:00:00,3.00,3.00,0.00,1,1,0,1,"{FROZEN_BURN}",'
    f'"{FROZEN_ALLOC}"',
    f'Employee,API DEV,Underwood,underwood,Development,1,Underwood,2026-10-01T00:00:00,'
    f'2026-10-31T00:00:00,2.00,0.00,2.00,1,0,1,1,"{FROZEN_BURN}",'
    f'"{FROZEN_ALLOC}"',
    f'Employee,API DEV,Kai,kai,Development,1,Kai,2026-09-01T00:00:00,'
    f'2026-09-30T00:00:00,3.00,3.00,0.00,1,1,0,1,"{FROZEN_BURN}",'
    f'"{FROZEN_ALLOC}"',
    f'Employee,API DEV,Kai,kai,Development,1,Kai,2026-10-01T00:00:00,'
    f'2026-10-31T00:00:00,2.00,0.00,2.00,1,0,1,1,"{FROZEN_BURN}",'
    f'"{FROZEN_ALLOC}"',
    'Team Total,API DEV,,,Development,2,"Underwood, Kai, Underwood, Kai",'
    '2026-09-01T00:00:00,2026-09-30T00:00:00,6.00,6.00,0.00,2,2,0,2,,',
    'Team Total,API DEV,,,Development,2,"Underwood, Kai, Underwood, Kai",'
    '2026-10-01T00:00:00,2026-10-31T00:00:00,4.00,0.00,4.00,2,0,2,2,,',
])

SEP_BURN = "101 - Alpha (3.00h) [SP] 2026-09-04 to 2026-09-08"
OCT_BURN = "102 - Beta (2.00h) [NS] 2026-10-02 to 2026-10-02"
SEP_ALLOC = "101 (10.00h 2026-09-01 to 2026-09-30)"
OCT_ALLOC = "102 (5.00h 2026-10-01 to 2026-10-31)"

FIXED = "\n".join([
    HEADER,
    f'Employee,API DEV,Underwood,underwood,Development,1,Underwood,2026-09-01T00:00:00,'
    f'2026-09-30T00:00:00,3.00,3.00,0.00,1,1,0,1,"{SEP_BURN}","{SEP_ALLOC}"',
    f'Employee,API DEV,Underwood,underwood,Development,1,Underwood,2026-10-01T00:00:00,'
    f'2026-10-31T00:00:00,2.00,0.00,2.00,1,0,1,1,"{OCT_BURN}","{OCT_ALLOC}"',
    f'Employee,API DEV,Kai,kai,Development,1,Kai,2026-09-01T00:00:00,'
    f'2026-09-30T00:00:00,3.00,3.00,0.00,1,1,0,1,"{SEP_BURN}","{SEP_ALLOC}"',
    f'Employee,API DEV,Kai,kai,Development,1,Kai,2026-10-01T00:00:00,'
    f'2026-10-31T00:00:00,2.00,0.00,2.00,1,0,1,1,"{OCT_BURN}","{OCT_ALLOC}"',
    'Team Total,API DEV,,,Development,2,"Underwood, Kai",'
    '2026-09-01T00:00:00,2026-09-30T00:00:00,6.00,6.00,0.00,2,2,0,2,,',
    'Team Total,API DEV,,,Development,2,"Underwood, Kai",'
    '2026-10-01T00:00:00,2026-10-31T00:00:00,4.00,0.00,4.00,2,0,2,2,,',
])


def rows_of(text: str) -> list[dict]:
    return load_rows(text)[1]


def said(problems, phrase: str) -> bool:
    return any(phrase in problem for problem in problems)


class TestReadingTheExport:
    def test_the_trailing_space_in_the_detail_header_is_stripped(self):
        # The portal ships "V: Burned Tickets Detail " with a trailing space.
        # A lookup that depends on it breaks the day somebody fixes the typo,
        # and these checks have to survive that.
        headers, rows = load_rows(FIXED)
        assert "V: Burned Tickets Detail" in headers
        assert rows[0]["V: Burned Tickets Detail"].startswith("101 - Alpha")

    def test_a_missing_column_is_reported_on_its_own(self):
        # Without it every check fails for the same reason, and the one
        # finding that matters would be buried under a hundred others.
        headers, _ = load_rows("Row Type,Username\nEmployee,underwood")
        assert missing_columns(headers)
        assert said(missing_columns(headers), "Headcount")

    def test_the_real_columns_are_all_present(self):
        assert missing_columns(load_rows(FIXED)[0]) == []


class TestFixFiveTheBurnedDetailIsPerMonth:
    """The detail must hold THIS month's tickets, each with its burn dates."""

    def test_the_broken_export_fails(self):
        assert check_burned_detail_is_per_month(rows_of(BROKEN))

    def test_the_fixed_export_passes(self):
        assert check_burned_detail_is_per_month(rows_of(FIXED)) == []

    def test_a_frozen_list_is_named_as_frozen(self):
        # The defect itself: the same list in every month. Both people in the
        # fixture carry it, exactly as 56 of 56 did in the real export.
        problems = check_burned_detail_is_per_month(rows_of(BROKEN))
        assert said(problems, "FROZEN")

    def test_more_entries_than_the_ticket_count_is_impossible(self):
        # Two entries against V: Total Tickets 1. This cannot happen if the
        # month predicate works, so it is never tolerated.
        problems = check_burned_detail_is_per_month(rows_of(BROKEN))
        assert said(problems, "V: Total Tickets")

    def test_hours_that_do_not_add_up_are_reported(self):
        # 5.00h of entries against 3.00h reported - the same disagreement as
        # underwood's 116.01 against 1,841.66, scaled down.
        problems = check_burned_detail_is_per_month(rows_of(BROKEN))
        assert said(problems, "Actual Burned Hours")

    def test_entries_with_no_dates_are_reported(self):
        # No entry in the whole baseline export contained a yyyy-mm-dd.
        assert said(check_burned_detail_is_per_month(rows_of(BROKEN)),
                    "no dates")

    def test_a_date_outside_the_rows_own_month_is_reported(self):
        # The sharper failure: dates are printed, but the window is wrong. An
        # export that passed the "has dates" check and failed this one would
        # look fixed and still be wrong.
        wrong = FIXED.replace("2026-09-04 to 2026-09-08",
                              "2026-07-04 to 2026-07-08")
        assert said(check_burned_detail_is_per_month(rows_of(wrong)),
                    "outside")

    def test_a_ticket_ending_before_it_starts_is_reported(self):
        backwards = FIXED.replace("2026-09-04 to 2026-09-08",
                                  "2026-09-08 to 2026-09-04")
        assert said(check_burned_detail_is_per_month(rows_of(backwards)),
                    "ends before it starts")

    def test_a_person_who_burned_in_only_one_month_is_not_called_frozen(self):
        # One list cannot differ from itself. Flagging it would make the check
        # cry wolf on someone who simply logged no hours in October, and a
        # check that cries wolf is a check that gets ignored.
        one_month = FIXED.replace(f'2.00,0.00,2.00,1,0,1,1,"{OCT_BURN}"',
                                  '0.00,0.00,0.00,0,0,0,1,""')
        assert not said(check_burned_detail_is_per_month(rows_of(one_month)),
                        "FROZEN")


class TestTheAllocationDetailIsPerMonth:
    def test_the_broken_export_fails(self):
        assert check_allocation_detail_is_per_month(rows_of(BROKEN))

    def test_the_fixed_export_passes(self):
        assert check_allocation_detail_is_per_month(rows_of(FIXED)) == []

    def test_an_allocation_that_never_touches_the_month_is_reported(self):
        # October's allocation listed under September - the shape that put 659
        # entries spanning a year on underwood's September row.
        assert said(check_allocation_detail_is_per_month(rows_of(BROKEN)),
                    "never touches")

    def test_an_allocation_spanning_the_month_boundary_is_accepted(self):
        # R7: [V: First Allocation Date] and [V: Last Allocation Date] are
        # MIN(start)/MAX(end) over allocations OVERLAPPING the month, so they
        # legitimately print dates outside it. A containment check here would
        # fail correctly-working SQL.
        spanning = FIXED.replace(SEP_ALLOC,
                                 "101 (10.00h 2026-08-15 to 2026-10-15)")
        assert check_allocation_detail_is_per_month(rows_of(spanning)) == []


class TestFixSixTheTeamEmployeesList:
    """A Team Total's [Employees] must hold the month's headcount, once each."""

    def test_the_broken_export_fails(self):
        assert check_team_employees(rows_of(BROKEN))

    def test_the_fixed_export_passes(self):
        assert check_team_employees(rows_of(FIXED)) == []

    def test_a_list_longer_than_headcount_is_reported(self):
        # Four names against Headcount 2, which is the fixture's version of
        # API DEV's 75 names against Headcount 5.
        assert said(check_team_employees(rows_of(BROKEN)), "Headcount")

    def test_repeated_names_are_reported(self):
        assert said(check_team_employees(rows_of(BROKEN)), "distinct")

    def test_the_same_list_in_every_month_is_NOT_a_failure(self):
        # THE TRAP. The Employees CTE has no hire or leave date filter, so
        # Capacity carries every active employee in every month and the list
        # legitimately stays identical across all fifteen. A "differs across
        # months" check would report a working FIX 6 as broken. FIXED holds
        # the same two names in both months and must pass.
        assert check_team_employees(rows_of(FIXED)) == []


class TestTheRegressionGuards:
    """FIX 1-4 must survive FIX 5 and FIX 6. A fix that breaks a fix is not."""

    def test_the_fixed_export_passes(self):
        assert check_regressions(rows_of(FIXED)) == []

    def test_sprinted_plus_non_sprinted_must_equal_burned(self):
        # Both halves come from the same TaskSummary grouping, so this is the
        # cheapest way to catch the new per-month partitioning going wrong.
        drifted = FIXED.replace("3.00,3.00,0.00,1,1,0", "3.00,1.00,0.00,1,1,0")
        assert said(check_regressions(rows_of(drifted)), "split against")

    def test_the_ticket_split_must_equal_the_total(self):
        drifted = FIXED.replace("2.00,0.00,2.00,1,0,1", "2.00,0.00,2.00,3,0,1")
        assert said(check_regressions(rows_of(drifted)), "total tickets")

    def test_a_month_missing_somebody_is_reported(self):
        # Every month must hold the same people; one short means a join
        # dropped a row, and that department's capacity is understated.
        short = FIXED.replace(
            "Employee,API DEV,Kai,kai,Development,1,Kai,"
            "2026-10-01T00:00:00", "Employee,API DEV,Dakota,dakota,Development,1,"
            "Dakota,2026-10-01T00:00:00")
        assert said(check_regressions(rows_of(short)), "same people")


class TestTheWholeCheck:
    def test_the_broken_export_is_rejected(self):
        problems = check_export(BROKEN)
        assert said(problems, "FROZEN")
        assert said(problems, "Headcount")

    def test_the_fixed_export_raises_none_of_the_content_findings(self):
        # check_export also checks the 1,140-row shape, which a six-row
        # fixture cannot satisfy, so the content checks are asserted directly.
        # Those are the ones this whole exercise is about.
        assert check_content(rows_of(FIXED)) == []

    def test_the_shape_check_still_notices_a_file_that_is_not_the_report(self):
        # The fixture is eighteen columns; the real export is thirty-five.
        # check_shape stops there rather than reporting row counts for a file
        # whose columns it does not recognise, so a truncated or re-ordered
        # export cannot pass by having a plausible number of rows.
        headers, rows = load_rows(FIXED)
        assert said(check_shape(headers, rows), "expected 35")


class TestATicketTheHeaderCountsButTheListCannotShow:
    """A small hours shortfall is the portal's own data, not a failed fix.

    The burned list INNER JOINs bugs on PORTAL_ID; Actual Burned Hours does
    not. A task whose PORTAL_ID has no bugs row is therefore counted in the
    total and cannot appear in the list. The entry-COUNT check already allows
    for this (MISSING_ENTRY_TOLERANCE); the HOURS check did not, and on the
    real export it failed the whole push over 13 rows out of 840 while the fix
    it was testing had plainly worked - the file had gone from 17.5MB to
    2.2MB and 827 of 840 rows reconciled to the penny.

    Crying failure over a known quirk is not caution. It sent the operator a
    dialog saying "the SQL is not doing what it was changed to do" about SQL
    that was doing exactly that.

    An EXCESS is different and always fails: the list can never hold more
    hours than the total it explains, so that means the month filter is gone.
    """

    def many(self, count=40):
        """`count` sound September rows, one person each."""
        template = rows_of(FIXED)[0]
        out = []
        for i in range(count):
            row = dict(template)
            row["Username"] = f"user{i:02d}"
            row["Employee Name"] = f"User {i:02d}"
            out.append(row)
        return out

    def test_a_shortfall_on_one_row_in_forty_passes(self):
        rows = self.many()
        rows[0]["Actual Burned Hours"] = "9.00"      # list shows 3.00h
        assert check_burned_detail_is_per_month(rows) == []

    def test_sound_rows_pass_untouched(self):
        assert check_burned_detail_is_per_month(self.many()) == []

    def test_the_fixed_export_still_passes(self):
        assert check_burned_detail_is_per_month(rows_of(FIXED)) == []

    def test_a_shortfall_on_most_rows_still_fails(self):
        rows = self.many()
        for row in rows:
            row["Actual Burned Hours"] = "9.00"
        assert check_burned_detail_is_per_month(rows)

    def test_the_failure_says_it_is_too_many_rows_to_be_the_known_gap(self):
        rows = self.many()
        for row in rows:
            row["Actual Burned Hours"] = "9.00"
        assert said(check_burned_detail_is_per_month(rows), "known")

    def test_more_hours_than_the_total_always_fails_even_on_one_row(self):
        # Impossible unless the list is showing another month's tickets, so
        # this is never tolerated however few rows show it.
        rows = self.many()
        rows[0]["Actual Burned Hours"] = "0.10"      # list shows 3.00h
        assert check_burned_detail_is_per_month(rows)

    def test_that_failure_names_the_month_filter(self):
        rows = self.many()
        rows[0]["Actual Burned Hours"] = "0.10"
        assert said(check_burned_detail_is_per_month(rows), "month filter")
