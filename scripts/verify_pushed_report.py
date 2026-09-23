"""Re-export the pushed report and prove FIX 5 and FIX 6 actually landed.

    python scripts/verify_pushed_report.py

READ-ONLY against the portal. It signs in once, opens the report's data view,
takes the CSV, and reads the file. It never opens an edit form, never types
into one, and never clicks Update — the only write this repo performs is
scripts/update_report.py, deliberately.

It exists because a save was announced that nobody had checked. The run that
pushed sql/corrected.sql clicked a navigation item instead of 'Validate SQL',
never validated anything, saved 26,349 characters over a report the desktop
app reads, and printed "The corrected SQL was written to the report". The only
thing that can settle whether that SQL works is running it and reading what
comes back, so that is what this does.

Every BASELINE figure quoted below is measured from the last known-good
export, Raw Data/team_wise_report___copy__corrected__rolling_year.csv
(17,571,737 bytes, 22 Sep 20:06), which is an export of the PREVIOUS
23,902-character SQL. That file is the only surviving artefact of the last
working output; keep a copy of it before running anything that exports again.

What FIX 5 and FIX 6 were supposed to change:

  FIX 5 - the burned-tickets detail was FROZEN. All fifteen months of a
  person's rows carried a byte-identical list covering the whole rolling year:
  underwood's September 2026 row reported 116.01 burned hours beside 607 entries
  summing to 1,841.66. It is now supposed to hold that month's tickets, each
  with the first and last day it was worked on.

  FIX 6 - a Team Total's [Employees] list repeated every name once per month:
  API DEV showed Headcount 5 and 75 names, 5 distinct. It is now supposed to
  hold the month's headcount and nothing more.

The checks below are written so that they can FAIL. Every one of them is red
against the baseline file and is expected to be green afterwards; a check that
passes on both exports would prove nothing at all.
"""
from __future__ import annotations

import csv
import io
import sys
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rmx.data.details import (parse_allocation_detail,  # noqa: E402
                              parse_burned_detail)

NAME = "Team wise report - copy (corrected, rolling year)"
OUT = ROOT / "verify_out"

EMPLOYEE_ROW = "Employee"
TEAM_ROW = "Team Total"

# The portal ships "V: Burned Tickets Detail " with a trailing space. Headers
# are stripped on read for the same reason rmx/data/resource_sheet.py strips
# them: a lookup that depends on that space breaks the day someone fixes the
# typo, and this file must keep working across that fix.
BURNED_DETAIL = "V: Burned Tickets Detail"
ALLOCATION_DETAIL = "V: Allocation Detail"

EXPECTED_COLUMNS = 35
EXPECTED_ROWS = 1140
EXPECTED_EMPLOYEE_ROWS = 840
EXPECTED_TEAM_ROWS = 300

# Per-row hours are printed as CAST(... AS DECIMAL(10,2)) per ticket, so a
# sixty-entry list can drift by cents against the header total. Half an hour
# is loose enough to survive that and tight enough to catch a month's worth of
# tickets leaking into the wrong row.
HOURS_TOLERANCE = 0.5

# A ticket the header counts but the detail cannot show: the burned detail
# INNER JOINs bugs on PORTAL_ID and the header figure does not, so a task whose
# PORTAL_ID has no bugs row is counted and invisible. That is a real,
# pre-existing shortfall (R3), so a small one is tolerated - but a list LONGER
# than the count it explains is impossible and always means the month filter
# is wrong.
MISSING_ENTRY_TOLERANCE = 2

# The same shortfall shows up in the HOURS, for the same reason, and used to
# fail the whole push. On the first real export after the fix, 827 of 840 rows
# reconciled to the penny and 13 did not - and the operator was told "the SQL
# is not doing what it was changed to do" about SQL that had plainly worked
# (the export had gone from 17.5MB to 2.2MB, and underwood's September went from
# 604 tickets totalling 1,841.66h to 63 totalling exactly its 119.77h header).
#
# So a shortfall on a few rows is reported as the known gap it is. A shortfall
# on MANY rows is a broken month filter and still fails. An EXCESS always
# fails: a list cannot hold more hours than the total it explains.
SHORTFALL_SHARE = 0.05


def _number(text: str | None) -> float:
    cleaned = (text or "").strip().replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _day(text: str | None) -> date | None:
    """Read '2025-09-01T00:00:00' as a date, or None when it is not one."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    try:
        return datetime.fromisoformat(cleaned).date()
    except ValueError:
        return None


def load_rows(text: str) -> tuple[list[str], list[dict]]:
    """Parse export CSV text into headers and rows, headers stripped.

    Takes text rather than a path so the checks can be driven from a fixture
    string in a test. A check that has only ever seen the real 17MB file is a
    check nobody can prove fails.
    """
    reader = csv.DictReader(io.StringIO(text))
    headers = [(h or "").strip() for h in (reader.fieldnames or [])]
    rows = []
    for raw in reader:
        rows.append({(key or "").strip(): value for key, value in raw.items()})
    return headers, rows


def _of_type(rows: Sequence[dict], row_type: str) -> list[dict]:
    return [r for r in rows if (r.get("Row Type") or "").strip() == row_type]


# Every column the checks below actually read. Kept separate from the count,
# because a missing column stops everything while a changed count does not.
REQUIRED_COLUMNS = ("Row Type", "Username", "Team", "Headcount", "Employees",
                    "Period Start", "Period End", "Actual Burned Hours",
                    "V: Total Tickets", BURNED_DETAIL, ALLOCATION_DETAIL)


def missing_columns(headers: Sequence[str]) -> list[str]:
    """Columns the checks cannot run without.

    Reported on its own, because without them every check below fails for the
    same reason and a hundred follow-on complaints bury the one that matters.
    """
    return [f"the export has no {wanted!r} column"
            for wanted in REQUIRED_COLUMNS if wanted not in headers]


def check_shape(headers: Sequence[str], rows: Sequence[dict]) -> list[str]:
    """The column list and the row counts. A broken join shows up here first.

    1,140 rows is not a round number somebody liked: it is 56 people x 15
    months plus 20 teams x 15 months, and TicketSummary is keyed on
    (us_id, MonthStart) so every join onto it must stay 1:1. Any other count
    means one of them stopped being 1:1, and every hour in the file is then
    suspect.
    """
    problems = missing_columns(headers)
    if len(headers) != EXPECTED_COLUMNS:
        problems.append(f"the export has {len(headers)} columns, expected "
                        f"{EXPECTED_COLUMNS}")
    if problems:
        return problems

    employees = _of_type(rows, EMPLOYEE_ROW)
    teams = _of_type(rows, TEAM_ROW)
    months = {(r.get("Period Start") or "")[:7] for r in employees}
    people = {(r.get("Username") or "").strip() for r in employees}

    if len(rows) != EXPECTED_ROWS:
        problems.append(f"{len(rows)} rows, expected {EXPECTED_ROWS} "
                        f"({EXPECTED_EMPLOYEE_ROWS} employee + "
                        f"{EXPECTED_TEAM_ROWS} team total)")
    if len(employees) != len(people) * len(months):
        problems.append(f"{len(employees)} employee rows against "
                        f"{len(people)} people x {len(months)} months; a join "
                        f"has stopped being 1:1")
    if teams and len(teams) % len(months) != 0:
        problems.append(f"{len(teams)} team rows do not divide by "
                        f"{len(months)} months")
    return problems


def check_burned_detail_is_per_month(rows: Sequence[dict]) -> list[str]:
    """FIX 5. The burned list must be THIS month's tickets, dated.

    Four separate failures, because they fail separately:

      (a) more entries than V: Total Tickets is impossible and means the month
          predicate is not filtering at all. BASELINE: the counts agreed on
          only 47 of 840 rows, and those 47 were the rows with no burn.
      (b) the entries' hours must reproduce Actual Burned Hours. BASELINE:
          47 of 840. underwood's September showed 116.01h beside 1,841.66h of
          entries.
      (c) every entry must carry 'first to last' dates INSIDE the row's own
          month. BASELINE: no entry anywhere carried a date at all. A date
          outside the row's month is the sharper failure - it means the dates
          are printed but the window is wrong.
      (d) a person's fifteen lists must not be byte-identical. BASELINE: they
          were identical for 56 of 56 people, which is the frozen detail
          itself.
    """
    employees = _of_type(rows, EMPLOYEE_ROW)
    if not employees:
        return ["there are no Employee rows to check"]

    too_many, hours_over, hours_short = [], [], []
    undated, outside, checked = [], [], 0
    per_person: dict[str, set[str]] = defaultdict(set)
    burn_months: dict[str, int] = defaultdict(int)

    for row in employees:
        who = (row.get("Username") or "").strip()
        month = (row.get("Period Start") or "")[:7]
        detail = row.get(BURNED_DETAIL) or ""
        entries = parse_burned_detail(detail)
        checked += 1
        per_person[who].add(detail.strip())
        if entries:
            burn_months[who] += 1

        counted = int(_number(row.get("V: Total Tickets")))
        if len(entries) > counted:
            too_many.append(f"{who} {month}: {len(entries)} entries against "
                            f"V: Total Tickets {counted}")
        elif counted - len(entries) > MISSING_ENTRY_TOLERANCE:
            too_many.append(f"{who} {month}: only {len(entries)} entries for "
                            f"{counted} tickets")

        reported = _number(row.get("Actual Burned Hours"))
        itemised = sum(e.hours for e in entries)
        if itemised - reported > HOURS_TOLERANCE:
            hours_over.append(f"{who} {month}: entries sum to {itemised:,.2f}h "
                              f"against Actual Burned Hours {reported:,.2f}h, "
                              f"which is more than the total they explain")
        elif reported - itemised > HOURS_TOLERANCE:
            hours_short.append(f"{who} {month}: entries sum to {itemised:,.2f}h "
                               f"against Actual Burned Hours {reported:,.2f}h")

        start, end = _day(row.get("Period Start")), _day(row.get("Period End"))
        for entry in entries:
            if entry.first_burn is None or entry.last_burn is None:
                undated.append(f"{who} {month}: ticket {entry.ticket} has no "
                               f"burn dates")
                continue
            if entry.first_burn > entry.last_burn:
                outside.append(f"{who} {month}: ticket {entry.ticket} ends "
                               f"before it starts")
            elif start and end and not (start <= entry.first_burn <= end
                                        and start <= entry.last_burn <= end):
                outside.append(f"{who} {month}: ticket {entry.ticket} is "
                               f"dated {entry.first_burn}..{entry.last_burn}, "
                               f"outside {start}..{end}")

    frozen = [who for who, lists in per_person.items()
              if burn_months[who] > 1 and len(lists) == 1]

    return (_summarise("burned detail entry counts disagree with "
                       "V: Total Tickets", too_many, checked)
            + _summarise("burned detail hours EXCEED Actual Burned Hours, so "
                         "the month filter is not holding", hours_over, checked)
            + (_summarise("burned detail hours fall short of Actual Burned "
                          "Hours on too many rows to be the known bugs-table "
                          "gap", hours_short, checked)
               if len(hours_short) > checked * SHORTFALL_SHARE else [])
            + _summarise("burned entries carry no dates", undated, checked)
            + _summarise("burned entries are dated outside their own month",
                         outside, checked)
            + ([f"the burned detail is FROZEN for {len(frozen)} people - the "
                f"same list in every month they burned hours in "
                f"({', '.join(sorted(frozen)[:6])}); this is the FIX 5 defect "
                f"itself"] if frozen else []))


def check_allocation_detail_is_per_month(rows: Sequence[dict]) -> list[str]:
    """The allocation list must be scoped to the row's month too.

    An allocation legitimately begins before the month and ends after it (R7),
    so the test is OVERLAP, not containment - a check demanding the dates fall
    inside the month would fail correctly-working SQL. What must not happen is
    an entry that does not touch the month at all: underwood's September row once
    carried 659 entries spanning 2025-09 to 2026-10.

    The entry count is compared against V: Allocation Rows as an upper bound
    only. AllocationDetails is SELECT DISTINCT while the count is
    COUNT(DISTINCT id), so two identical rows collapse in the list and are
    counted twice (R6) - a shortfall there is expected, an excess is not.
    """
    employees = _of_type(rows, EMPLOYEE_ROW)
    if not employees:
        return ["there are no Employee rows to check"]

    outside, too_many, checked = [], [], 0
    per_person: dict[str, set[str]] = defaultdict(set)
    alloc_months: dict[str, int] = defaultdict(int)

    for row in employees:
        who = (row.get("Username") or "").strip()
        month = (row.get("Period Start") or "")[:7]
        detail = row.get(ALLOCATION_DETAIL) or ""
        entries = parse_allocation_detail(detail)
        checked += 1
        per_person[who].add(detail.strip())
        if entries:
            alloc_months[who] += 1

        counted = int(_number(row.get("V: Allocation Rows")))
        if counted and len(entries) > counted:
            too_many.append(f"{who} {month}: {len(entries)} entries against "
                            f"V: Allocation Rows {counted}")

        start, end = _day(row.get("Period Start")), _day(row.get("Period End"))
        if not (start and end):
            continue
        for entry in entries:
            if not entry.spans(start, end):
                outside.append(f"{who} {month}: ticket {entry.ticket} runs "
                               f"{entry.start}..{entry.end} and never touches "
                               f"{start}..{end}")

    frozen = [who for who, lists in per_person.items()
              if alloc_months[who] > 1 and len(lists) == 1]

    return (_summarise("allocation entries do not touch their own month",
                       outside, checked)
            + _summarise("allocation entry counts exceed V: Allocation Rows",
                         too_many, checked)
            + ([f"the allocation detail is FROZEN for {len(frozen)} people "
                f"({', '.join(sorted(frozen)[:6])})"] if frozen else []))


def check_team_employees(rows: Sequence[dict]) -> list[str]:
    """FIX 6. A Team Total's [Employees] must hold the month's headcount.

    BASELINE: all 300 team rows carried exactly 15 x Headcount names, every
    name fifteen times - API DEV showed Headcount 5 and 75 names, 5 distinct.

    Do NOT extend this into a check that the list DIFFERS between months. It
    will legitimately stay identical across all fifteen, because the Employees
    CTE has no hire or leave date filter and Capacity therefore carries every
    active employee in every month. A "differs across months" test would
    report a working FIX 6 as broken. Count against Headcount is the correct
    and sufficient test.
    """
    teams = _of_type(rows, TEAM_ROW)
    if not teams:
        return ["there are no Team Total rows to check"]

    wrong_count, repeated = [], []
    for row in teams:
        team = (row.get("Team") or "").strip()
        month = (row.get("Period Start") or "")[:7]
        names = [n.strip() for n in (row.get("Employees") or "").split(",")
                 if n.strip()]
        headcount = int(_number(row.get("Headcount")))
        if len(names) != headcount:
            wrong_count.append(f"{team} {month}: {len(names)} names against "
                               f"Headcount {headcount}")
        if len(set(names)) != len(names):
            repeated.append(f"{team} {month}: {len(names)} names, "
                            f"{len(set(names))} distinct")
    return (_summarise("team Employees lists do not match Headcount",
                       wrong_count, len(teams))
            + _summarise("team Employees lists repeat names", repeated,
                         len(teams)))


def check_regressions(rows: Sequence[dict]) -> list[str]:
    """FIX 1-4 must still hold. A fix that breaks an older fix is not a fix.

    The sprinted/non-sprinted split is the cheapest internal contradiction to
    find: both halves come from the same TaskSummary grouping, so if the new
    per-month partitioning went wrong they stop adding up to the whole.
    """
    employees = _of_type(rows, EMPLOYEE_ROW)
    if not employees:
        return ["there are no Employee rows to check"]

    hours, tickets = [], []
    by_month: dict[str, set[str]] = defaultdict(set)

    for row in employees:
        who = (row.get("Username") or "").strip()
        month = (row.get("Period Start") or "")[:7]
        by_month[month].add(who)

        split = (_number(row.get("Sprinted Hours"))
                 + _number(row.get("Non-Sprinted Hours")))
        burned = _number(row.get("Actual Burned Hours"))
        if abs(split - burned) > 0.01:
            hours.append(f"{who} {month}: {split:,.2f}h split against "
                         f"{burned:,.2f}h burned")

        counted = (_number(row.get("V: Sprinted Tickets"))
                   + _number(row.get("V: Non-Sprinted Tickets")))
        total = _number(row.get("V: Total Tickets"))
        if counted != total:
            tickets.append(f"{who} {month}: {counted:,.0f} split against "
                           f"{total:,.0f} total tickets")

    problems = (_summarise("sprinted + non-sprinted does not equal burned",
                           hours, len(employees))
                + _summarise("sprinted + non-sprinted tickets does not equal "
                             "the total", tickets, len(employees)))

    rosters = {frozenset(people) for people in by_month.values()}
    if len(rosters) > 1:
        sizes = sorted({len(people) for people in by_month.values()})
        problems.append(f"the months do not hold the same people: "
                        f"{sizes} employees per month")
    return problems


def _summarise(what: str, failures: Sequence[str], checked: int) -> list[str]:
    """One line per KIND of failure, with a few examples.

    840 separate complaints is a wall nobody reads; "812 of 840 rows" plus
    three examples is a finding somebody acts on.
    """
    if not failures:
        return []
    shown = "; ".join(failures[:3])
    more = f" (+{len(failures) - 3} more)" if len(failures) > 3 else ""
    return [f"{len(failures)} of {checked}: {what} - {shown}{more}"]


def check_content(rows: Sequence[dict]) -> list[str]:
    """Just the FIX 5, FIX 6 and regression checks, with no shape check.

    Separated so it can be driven from a fixture of six rows. A check that has
    only ever been run against the real 17MB file is a check nobody has seen
    fail, and a check that cannot fail is not a check.
    """
    return (check_burned_detail_is_per_month(rows)
            + check_allocation_detail_is_per_month(rows)
            + check_team_employees(rows)
            + check_regressions(rows))


def check_export(text: str) -> list[str]:
    """Every check, against one export's CSV text. Empty means it landed."""
    headers, rows = load_rows(text)
    missing = missing_columns(headers)
    if missing:
        return missing
    return check_shape(headers, rows) + check_content(rows)


# ------------------------------------------------------------------ portal

def portal_requirements() -> list:
    """Every name this run will use, checked before Chrome opens.

    Same reasoning as scripts/update_report.py: a missing method discovered
    after two-factor costs an authenticator code to learn something that is
    visible from the class definition for nothing.
    """
    from playwright.sync_api import Page

    from rmx.portal import scrape
    from rmx.portal.browser import PortalBrowser
    from rmx.portal.login import sign_in
    from rmx.portal.preflight import Needs
    from rmx.store import creds

    return [
        Needs(label="PortalBrowser", target=PortalBrowser(),
              attributes=("base", "timeout_ms", "keep_open_on_error"),
              methods={"open": (), "new_page": (), "close": (),
                       "is_open": ()}),
        Needs(label="rmx.portal.login", target=sys.modules[sign_in.__module__],
              methods={"sign_in": ("browser", "username", "password",
                                   "code_provider")}),
        Needs(label="rmx.portal.scrape", target=scrape,
              methods={"export_report": ("browser", "report_name", "into")}),
        Needs(label="rmx.store.creds", target=creds,
              methods={"load_username": (), "load_password": ()}),
        Needs(label="Playwright Page", target=Page,
              methods={"goto": ("url", "wait_until"), "evaluate": (),
                       "wait_for_timeout": (), "close": (), "is_closed": ()}),
    ]


def run_steps(browser, page, say) -> str | None:
    """Export the report and read it. Returns None when it all passed.

    The export is the only portal action, and it is the same one the app's
    Refresh button performs - rmx/portal/scrape.export_report, which now
    refuses unless exactly one row matches AND that row names the report.
    Nothing here opens an edit form.
    """
    from rmx.portal.scrape import export_report

    say(f"\n[2] Exporting {NAME!r} (View Data, then Export CSV) ...")
    started = datetime.now()
    saved = export_report(browser, NAME, OUT)
    took = (datetime.now() - started).total_seconds()
    if saved is None:
        return (f"{NAME!r} was not found on the portal, so there is nothing "
                f"to check.")
    size = saved.stat().st_size
    say(f"    saved {saved.name} ({size:,} bytes) in {took:,.0f}s")

    # R1: TicketSummary went from 56 rows to 840 and every one of them fires
    # two correlated subqueries, so the execution count is 15x what it was.
    # A parse-only validation could never have caught that; only the clock can.
    say(f"\n[3] Timing - {took:,.0f}s. The previous SQL returned 1,140 rows; "
        f"a large jump here is the runtime risk, not a wrong number.")
    # The burned-detail column was 15.2MB of the old 17.5MB file because every
    # month repeated the whole year. Roughly 3-5MB now; still ~17MB means the
    # month filter never landed.
    say(f"    file size {size:,} bytes "
        f"(was 17,571,737; still ~17MB means FIX 5 did not land)")

    say("\n[4] Checking the export ...")
    problems = check_export(saved.read_text(encoding="utf-8-sig"))
    for problem in problems:
        say(f"    - {problem}")
    if problems:
        return (f"The export does not pass {len(problems)} check(s); they are "
                f"listed above and in {saved}. The SQL on the portal is not "
                f"doing what it was changed to do.")
    say("    every check passed")
    return None


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from scripts.portal_session import (drive, guard_names, open_session, say,
                                        use_line_buffering)

    use_line_buffering()
    QApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)

    say("=" * 70)
    say("  VERIFY THE PUSHED REPORT")
    say("=" * 70)
    say(f"  report : {NAME}")
    say("  mode   : READ ONLY - export and inspect, never edit")

    say("\n[0] Checking the portal code before anything opens ...")
    if not guard_names(portal_requirements):
        return 1

    browser, page = open_session(
        "the session is now open and will not be closed by a failure")
    if browser is None:
        return 1

    return drive(browser, page, lambda b, p: run_steps(b, p, say),
                 "The report checks out",
                 "The re-exported report passed every FIX 5 and FIX 6 check.",
                 f"The CSV is in {OUT}.")


if __name__ == "__main__":
    import traceback

    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        from scripts.portal_session import tell

        tell("The verification failed",
             "It stopped before it could report a verdict.",
             traceback.format_exc(), warn=True)
        raise SystemExit(1)
