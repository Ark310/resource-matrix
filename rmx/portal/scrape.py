"""Fetch everything the matrix needs from the portal.

Four cheap reads, no expensive one. The Resource Sheet's calendar is
deliberately NOT scraped: it renders no table, caps out at roughly fourteen
resources per request while silently showing 0.0h for everyone past that, and
its burned hours are badly short — 11.7h against 76.2h for one person in
August. Reading it would take twenty-five minutes to produce worse numbers than
a two-second export.

    /timeledger/holidays        the company calendar, by location
    /timeledger/user-holidays   leave, keyed on username
    /admin/users                username to display name
    /reports/custom             the report exports the matrix is built from
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from rmx.core.absence import CalendarEntry, LeaveRecord
from rmx.portal.tables import (PortalUser, parse_holiday_rows,
                               parse_leave_rows, parse_user_rows,
                               read_all_pages, read_table, set_page_size)

HOLIDAYS_PATH = "/timeledger/holidays"
LEAVES_PATH = "/timeledger/user-holidays"
USERS_PATH = "/admin/users"
REPORTS_PATH = "/reports/custom"

ORGANISATION = "Contoso"
SETTLE_MS = 1500
REPORT_SETTLE_MS = 4000
# How long the server may take to run a report before Export CSV is given up
# on. The button renders DISABLED while the query runs and is enabled only
# when the data arrives. The old code waited 4s and then gave the click 30s,
# so a report the server took longer than ~34s to run - the team-wise rolling
# year, especially with the TimeLedger running beside it - failed with
# "element is not enabled" although nothing was wrong.
REPORT_READY_MS = 10 * 60 * 1000

EXPORT_ENABLED = """() => {
  const b = Array.from(document.querySelectorAll('button'))
    .find(x => (x.innerText || '').trim() === 'Export CSV');
  return !!b && !b.disabled;
}"""

# 'ready' when the data is in, 'error' when the portal shows its "Error
# Loading Report" panel, false (keep waiting) otherwise. Measured live on
# 23 Sep 2026: the team-wise report succeeds in 26-28s but a first run failed
# at ~32s, which looks like a ~30s server-side limit. The panel offers Retry,
# and Retry succeeded. The old wait watched only the button, so it sat for
# the full ten minutes on a report that had already failed.
REPORT_STATE = """() => {
  const b = Array.from(document.querySelectorAll('button'))
    .find(x => (x.innerText || '').trim() === 'Export CSV');
  if (b && !b.disabled) return 'ready';
  if (/Error Loading Report/.test(document.body.innerText || '')) return 'error';
  return false;
}"""

CLICK_RETRY = """() => {
  const b = Array.from(document.querySelectorAll('button'))
    .find(x => (x.innerText || '').trim() === 'Retry');
  if (!b || b.disabled) return false;
  b.click();
  return true;
}"""

ERROR_CLEARED = """() =>
  !/Error Loading Report/.test(document.body.innerText || '')"""

REPORT_RETRIES = 3

# The three page scripts both export paths run. Defined once so the sequential
# and parallel paths cannot drift apart - or, as happened, one of them refer to
# names that were never defined.
SEARCH_FOR_REPORT = """(name) => {
  const box = Array.from(document.querySelectorAll('input'))
    .find(i => /search/i.test(i.placeholder || ''));
  if (!box) return false;
  const set = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype, 'value').set;
  set.call(box, name);
  box.dispatchEvent(new Event('input', {bubbles: true}));
  return true;
}"""

LIST_MATCHING_ROWS = """() => {
  const rows = Array.from(document.querySelectorAll('tbody tr'));
  return {
    count: rows.length,
    first: rows.length ? (rows[0].innerText || '').slice(0, 200) : '',
  };
}"""

CLICK_VIEW_DATA = """() => {
  const b = document.querySelector('tbody tr button[title="View Data"]');
  if (!b) return false;
  b.click();
  return true;
}"""


@dataclass
class ScrapeResult:
    """What one full fetch produced, and everything that went wrong doing it."""

    holidays: list[CalendarEntry] = field(default_factory=list)
    leave: list[LeaveRecord] = field(default_factory=list)
    users: list[PortalUser] = field(default_factory=list)
    exports: dict[str, Path] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.holidays or self.leave or self.users or self.exports)


def _open(browser, path: str):
    page = browser.new_page()
    page.goto(f"{browser.base}{path}", wait_until="domcontentloaded")
    page.wait_for_timeout(SETTLE_MS)
    return page


def fetch_holidays(browser) -> tuple[list[CalendarEntry], list[str]]:
    """The company calendar. Every location, filtered later by the engine."""
    paging: list[str] = []
    page = _open(browser, HOLIDAYS_PATH)
    try:
        headers, rows = read_all_pages(page, problems=paging, label="holidays")
    finally:
        page.close()
    records, problems = parse_holiday_rows(rows, headers)
    return records, paging + problems


def fetch_leave(browser) -> tuple[list[LeaveRecord], list[str]]:
    """Every leave record. Keyed on username, so it joins without name matching."""
    paging: list[str] = []
    page = _open(browser, LEAVES_PATH)
    try:
        headers, rows = read_all_pages(page, problems=paging, label="leave")
    finally:
        page.close()
    records, problems = parse_leave_rows(rows, headers)
    return records, paging + problems


def fetch_users(browser) -> tuple[list[PortalUser], list[str]]:
    """The user list, kept to Contoso."""
    paging: list[str] = []
    page = _open(browser, USERS_PATH)
    try:
        headers, rows = read_all_pages(page, problems=paging, label="users")
    finally:
        page.close()
    records, problems = parse_user_rows(rows, headers,
                                        organisation=ORGANISATION)
    return records, paging + problems


class WrongReport(Exception):
    """The list on screen is not the one report that was asked for.

    Raised rather than returned, because the caller's `None` already means
    "not found" and a mis-filtered list is a different and far worse thing: it
    produces a CSV under the RIGHT filename holding the WRONG report's data,
    which the app then loads as truth. A failure with no visible symptom has
    to be loud somewhere.
    """


def row_names_the_report(row_text: str | None, report_name: str) -> bool:
    """Is the row that is about to be opened actually this report?

    Positional row lookup plus a name the file is saved under is how a wrong
    export becomes invisible: `tbody tr button[title="View Data"]` takes the
    first row whatever it is, and line 123 below names the CSV after the
    report that was ASKED for, never after what came back.
    """
    return (report_name or "").strip().casefold() in (row_text or "").casefold()


def export_report(browser, report_name: str, into: Path) -> Path | None:
    """Run one custom report and save its CSV.

    The search box needs the native value setter plus an input event —
    assigning `.value` does not reach Angular's binding, so the list never
    filters and the first unrelated report gets exported instead. That warning
    used to live only in this docstring: the JS returned false when it could
    not find the box and the answer was discarded, so a renamed search box
    left the list unfiltered and the code below exported row one regardless.
    """
    page = _open(browser, REPORTS_PATH)
    try:
        searched = page.evaluate(SEARCH_FOR_REPORT, report_name)
        if not searched:
            raise WrongReport(
                f"the report list has no search box, so it is unfiltered and "
                f"no row on it can be trusted to be {report_name!r}")
        page.wait_for_timeout(SETTLE_MS)

        # Count and name the row BEFORE clicking anything. One row is not the
        # same fact as the right row - an unfiltered list that happens to show
        # one report passes a count check and fails a name check.
        listed = page.evaluate(LIST_MATCHING_ROWS)
        if listed["count"] == 0:
            return None
        if listed["count"] != 1:
            raise WrongReport(
                f"{listed['count']} reports match {report_name!r}, so which "
                f"one to export is a guess; nothing was exported")
        if not row_names_the_report(listed["first"], report_name):
            raise WrongReport(
                f"the one row that matched does not name {report_name!r}; it "
                f"reads {listed['first'][:80]!r}. Exporting it would save "
                f"another report's data under this report's filename")

        opened = page.evaluate(CLICK_VIEW_DATA)
        if not opened:
            return None
        wait_until_exportable(page, report_name)

        # exact=True because Playwright's `name=` is a case-insensitive
        # SUBSTRING match by default, which is the same shape as the pattern
        # that clicked 'Test Coverage' when it was asked for 'Validate SQL'.
        # Strict mode only saves us when two buttons match; a single
        # 'Export CSV (all pages)' would be clicked silently instead.
        with page.expect_download(timeout=browser.timeout_ms) as caught:
            page.get_by_role("button", name="Export CSV", exact=True).click()
        download = caught.value

        into.mkdir(parents=True, exist_ok=True)
        target = into / f"{_file_stem(report_name)}.csv"
        download.save_as(str(target))
        # The name the row actually carried, written beside the file. The CSV
        # is named after the request, so without this there is nothing on disk
        # that could ever show a substitution after the fact.
        target.with_suffix(".source.txt").write_text(
            f"requested: {report_name}\nrow shown: {listed['first'][:200]}\n",
            encoding="utf-8")
        return target
    finally:
        page.close()


def _poll(page, script: str, timeout_ms: int, every_ms: int):
    """Run `script` until it returns something truthy; None on timeout.

    Not page.wait_for_function: the portal's Content Security Policy has no
    'unsafe-eval', and Playwright's interval polling evaluates a string, so on
    the portal it raises EvalError within a second (proven 23 Sep 2026 against
    the live login page). page.evaluate is allowed, and is what every other
    scraper step already uses.
    """
    waited = 0
    while True:
        value = page.evaluate(script)
        if value:
            return value
        if waited >= timeout_ms:
            return None
        page.wait_for_timeout(every_ms)
        waited += every_ms


def wait_until_exportable(page, report_name: str,
                          timeout_ms: int = REPORT_READY_MS) -> None:
    """Wait for the server to finish the report, i.e. for Export CSV to be
    enabled. When the portal shows "Error Loading Report" instead, press its
    Retry, up to REPORT_RETRIES times. Raises with a plain message rather
    than Playwright's call log."""
    page.wait_for_timeout(REPORT_SETTLE_MS)
    for attempt in range(REPORT_RETRIES + 1):
        state = _poll(page, REPORT_STATE, timeout_ms, every_ms=1000)
        if state is None:
            raise TimeoutError(
                f"the portal was still running {report_name!r} after "
                f"{timeout_ms // 60000} minutes (Export CSV stayed disabled); "
                f"nothing was downloaded")
        if state == "ready":
            return
        if attempt == REPORT_RETRIES or not page.evaluate(CLICK_RETRY):
            break
        # Wait for the old error panel to go, so it is not read again as the
        # answer to the retry.
        _poll(page, ERROR_CLEARED, 30_000, every_ms=500)
    raise RuntimeError(
        f"the portal failed to run {report_name!r} ('Error Loading Report', "
        f"{REPORT_RETRIES + 1} attempts); nothing was downloaded. It usually "
        f"works on the next refresh")


def _slug(name: str) -> str:
    keep = [c.lower() if c.isalnum() else "_" for c in name]
    return "".join(keep).strip("_")


# The team-wise report, in two versions on the portal. v2 is the same SQL
# computed once into temp tables: measured 23 Sep 2026 it ran in 7-8s against
# v1's 26-30s (v1 fails at the portal's ~30s limit), and its export was
# byte-identical to v1's - 1,140 rows, 35 columns, 0 differing cells.
TEAM_WISE_V2 = "Resource Matrix monthly v2 (fast)"
TEAM_WISE_V1 = "Team wise report - copy (corrected, rolling year)"

# If a report cannot be downloaded, the one to download in its place.
FALLBACKS = {TEAM_WISE_V2: TEAM_WISE_V1}

# Files are named after their report unless listed here. v2's name holds
# neither "team" nor "wise", which is what rmx/data/source.py looks for, so
# without this the app would keep reading an older team-wise file in silence.
SAVE_AS = {TEAM_WISE_V2: "team_wise_monthly_v2"}


def _file_stem(name: str) -> str:
    return SAVE_AS.get(name, _slug(name))


def fetch_all(browser, reports: list[str], into: Path) -> ScrapeResult:
    """Everything, in one pass. A failure in one part does not lose the others.

    Each step is caught separately on purpose: a report that has been renamed
    should cost that one export, not the holidays and leave that make capacity
    correct.
    """
    result = ScrapeResult()

    for label, call in (("holidays", fetch_holidays),
                        ("leave", fetch_leave),
                        ("users", fetch_users)):
        try:
            records, problems = call(browser)
            setattr(result, label if label != "leave" else "leave", records)
            result.problems.extend(problems)
        except Exception as problem:
            result.problems.append(f"{label}: {problem}")

    # Both reports at once, on this one signed-in session.
    export_reports(browser, reports, into, result)

    return result

# ---------------------------------------------------------------- in parallel
#
# The two reports are started together and collected together, rather than run
# one after the other. On the real portal the team-wise report takes 32 seconds
# between View Data and the CSV arriving; that time is the SERVER running the
# query, and the server is perfectly happy to run the second report while the
# first is still going. Sequentially a refresh paid both waits end to end.
#
# No threads. Playwright's sync API is bound to the thread that created it, so
# driving two pages from two threads is a class of bug nobody needs. Each
# report gets its own PAGE on the SAME browser context instead - one login, one
# authenticator code, two queries in flight.


def start_report(browser, report_name: str):
    """Open the report and press View Data, without waiting for the result.

    Returns the page with the query already running on the server, or None if
    the report is not on the portal. Every identity check the sequential path
    made is made here too, BEFORE anything is clicked.
    """
    page = _open(browser, REPORTS_PATH)
    try:
        searched = page.evaluate(SEARCH_FOR_REPORT, report_name)
        if not searched:
            raise WrongReport(
                f"the report list has no search box, so it is unfiltered and "
                f"no row on it can be trusted to be {report_name!r}")
        page.wait_for_timeout(SETTLE_MS)

        listed = page.evaluate(LIST_MATCHING_ROWS)
        if listed["count"] == 0:
            page.close()
            return None
        if listed["count"] != 1:
            raise WrongReport(
                f"{listed['count']} reports match {report_name!r}, so which "
                f"one to export is a guess; nothing was exported")
        if not row_names_the_report(listed["first"], report_name):
            raise WrongReport(
                f"the one row that matched does not name {report_name!r}; it "
                f"reads {listed['first'][:80]!r}. Exporting it would save "
                f"another report's data under this report's filename")

        opened = page.evaluate(CLICK_VIEW_DATA)
        if not opened:
            page.close()
            return None
        page.shown_row = listed["first"]
        return page
    except Exception:
        page.close()
        raise


def collect_report(browser, page, report_name: str, into: Path) -> Path:
    """Wait for the running report and save its CSV."""
    try:
        wait_until_exportable(page, report_name)
        with page.expect_download(timeout=browser.timeout_ms) as caught:
            page.get_by_role("button", name="Export CSV", exact=True).click()
        download = caught.value

        into.mkdir(parents=True, exist_ok=True)
        target = into / f"{_file_stem(report_name)}.csv"
        download.save_as(str(target))
        shown = getattr(page, "shown_row", "")[:200]
        target.with_suffix(".source.txt").write_text(
            "requested: " + report_name + "\n"
            + "row shown: " + shown + "\n",
            encoding="utf-8")
        return target
    finally:
        page.close()


def export_reports(browser, reports: Sequence[str], into: Path,
                   result, start=start_report, collect=collect_report) -> None:
    """Start every report, then collect every report, into `result`.

    The two phases are separate so the queries overlap on the server. A report
    that fails to start costs only itself: the others are already running and
    are still collected.
    """
    running = []
    for name in reports:
        try:
            page = start(browser, name)
            if page is None:
                result.problems.append(
                    f"report {name!r}: not found on the portal")
            else:
                running.append((name, page))
        except Exception as problem:
            result.problems.append(f"report {name!r}: {problem}")

    for name, page in running:
        try:
            result.exports[name] = collect(browser, page, name, into)
        except Exception as problem:
            result.problems.append(f"report {name!r}: {problem}")

    # A report that could not be downloaded is replaced by its fallback, in
    # this same refresh. The failure above stays in the problems, and the
    # substitution is said out loud beside it.
    for name in reports:
        backup = FALLBACKS.get(name)
        if name in result.exports or not backup or backup in result.exports:
            continue
        try:
            page = start(browser, backup)
            if page is None:
                result.problems.append(
                    f"report {backup!r} (fallback for {name!r}): not found "
                    f"on the portal")
                continue
            result.exports[backup] = collect(browser, page, backup, into)
            result.problems.append(
                f"report {name!r} could not be downloaded, so {backup!r} was "
                f"downloaded in its place (same figures, slower report)")
        except Exception as problem:
            result.problems.append(
                f"report {backup!r} (fallback for {name!r}): {problem}")

