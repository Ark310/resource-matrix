"""Both reports run at once on the one signed-in session.

Exporting them one after the other made every refresh wait for two full
server-side report runs back to back. Measured on the real portal, the
team-wise report alone took 32 seconds from View Data to the CSV arriving;
the TimeLedger is a second run of comparable weight. Sequentially that is a
minute of staring at a progress dialog for work the server could overlap.

The split below is what makes them overlap WITHOUT threads. Playwright's sync
API is bound to the thread that created it, so running two pages from two
threads is not an option that ends well. Instead every report is STARTED first
- each on its own page, all on the same browser context, so one login and one
authenticator code covers them both - and only then is each one collected. The
server runs them concurrently; the client stays on one thread.

The ordering is the whole point, so it is what these tests assert: every start
must happen before the first collect. A refactor that quietly reverts to
start/collect, start/collect would still pass every other test in the suite
and silently give back the minute.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from rmx.portal.scrape import (ScrapeResult, collect_report,
                               export_reports)


class FakePage:
    def __init__(self, log, name):
        self.log = log
        self.name = name
        self.closed = False

    def close(self):
        self.closed = True


class FakeRunner:
    """Stands in for the portal, recording the order it was driven in."""

    def __init__(self, fails: set[str] | None = None):
        self.log: list[str] = []
        self.fails = fails or set()

    def start(self, browser, name):
        self.log.append(f"start:{name}")
        if name in self.fails:
            raise RuntimeError(f"{name} could not be started")
        return FakePage(self.log, name)

    def collect(self, browser, page, name, into):
        self.log.append(f"collect:{name}")
        return Path(into) / f"{name}.csv"


REPORTS = ["team wise", "time ledger"]


class TestBothReportsRunTogether:
    def test_every_report_is_started_before_any_is_collected(self):
        runner = FakeRunner()
        export_reports(None, REPORTS, Path("out"), ScrapeResult(),
                       start=runner.start, collect=runner.collect)
        starts = [i for i, e in enumerate(runner.log) if e.startswith("start:")]
        collects = [i for i, e in enumerate(runner.log) if e.startswith("collect:")]
        assert max(starts) < min(collects), runner.log

    def test_both_reports_are_saved(self):
        runner = FakeRunner()
        result = ScrapeResult()
        export_reports(None, REPORTS, Path("out"), result,
                       start=runner.start, collect=runner.collect)
        assert sorted(result.exports) == sorted(REPORTS)

    def test_one_login_covers_both(self):
        # Both pages come from the same browser, which is what carries the
        # cookie. A second sign-in would mean a second authenticator code.
        runner = FakeRunner()
        export_reports("the-one-browser", REPORTS, Path("out"), ScrapeResult(),
                       start=runner.start, collect=runner.collect)
        assert runner.log.count("start:team wise") == 1

    def test_a_page_that_fails_to_collect_is_still_closed(self):
        """A leaked page holds a running query and its memory for the session.

        Collecting is where the waiting happens, so it is where a timeout
        lands. Tested against the REAL collect_report, because closing is its
        promise to keep - a fake collector proves only that the fake closes.
        """
        class Exploding:
            closed = False

            def wait_for_timeout(self, _ms):
                raise RuntimeError("the report never finished")

            def close(self):
                self.closed = True

        page = Exploding()
        with pytest.raises(RuntimeError):
            collect_report(None, page, "team wise", Path("out"))
        assert page.closed


class TestOneFailingReportDoesNotLoseTheOther:
    """A renamed report should cost that export, not the whole refresh."""

    def test_the_other_report_still_arrives(self):
        runner = FakeRunner(fails={"team wise"})
        result = ScrapeResult()
        export_reports(None, REPORTS, Path("out"), result,
                       start=runner.start, collect=runner.collect)
        assert list(result.exports) == ["time ledger"]

    def test_the_failure_is_reported_by_name(self):
        runner = FakeRunner(fails={"team wise"})
        result = ScrapeResult()
        export_reports(None, REPORTS, Path("out"), result,
                       start=runner.start, collect=runner.collect)
        assert any("team wise" in p for p in result.problems)

    def test_a_failure_to_start_does_not_stop_the_other_starting(self):
        runner = FakeRunner(fails={"team wise"})
        export_reports(None, REPORTS, Path("out"), ScrapeResult(),
                       start=runner.start, collect=runner.collect)
        assert "start:time ledger" in runner.log


# ------------------------------------------------ the real start_report runs
#
# Every test above swaps start_report for a fake, so start_report itself had
# never executed under test - and it referenced three page scripts that were
# never defined. Every real refresh failed with NameError while this file was
# green. These drive the REAL start_report and export_report against a page
# that answers the scripts they run.

class ScriptedPage:
    """A report-list page that answers the scripts the export paths evaluate."""

    def __init__(self, rows):
        self.rows = rows
        self.closed = False
        self.scripts: list[str] = []

    def goto(self, *args, **kwargs):
        pass

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, script, *args):
        assert isinstance(script, str) and "=>" in script
        self.scripts.append(script)
        from rmx.portal import scrape
        if script == scrape.SEARCH_FOR_REPORT:
            return True
        if script == scrape.LIST_MATCHING_ROWS:
            return {"count": len(self.rows),
                    "first": self.rows[0] if self.rows else ""}
        if script == scrape.CLICK_VIEW_DATA:
            return True
        raise AssertionError(f"unexpected script: {script[:60]!r}")

    def close(self):
        self.closed = True


class ScriptedBrowser:
    base = "https://portal.example"
    timeout_ms = 1000

    def __init__(self, page):
        self.page = page

    def new_page(self):
        return self.page


class TestTheRealStartReportRuns:
    def test_start_report_opens_the_matching_report(self):
        from rmx.portal.scrape import start_report
        page = ScriptedPage(["Time Ledger Review (YTD)  View Data"])
        started = start_report(ScriptedBrowser(page),
                               "Time Ledger Review (YTD)")
        assert started is page
        assert len(page.scripts) == 3
        assert not page.closed

    def test_start_report_refuses_the_wrong_row(self):
        from rmx.portal.scrape import WrongReport, start_report
        page = ScriptedPage(["Some Other Report"])
        with pytest.raises(WrongReport):
            start_report(ScriptedBrowser(page), "Time Ledger Review (YTD)")
        assert page.closed

    def test_start_report_returns_none_when_nothing_matches(self):
        from rmx.portal.scrape import start_report
        page = ScriptedPage([])
        assert start_report(ScriptedBrowser(page), "Missing") is None
        assert page.closed

    def test_a_refresh_through_the_real_start_reports_no_name_error(self, tmp_path):
        page = ScriptedPage(["Team wise report - copy (corrected, rolling year)"])
        result = ScrapeResult()
        export_reports(ScriptedBrowser(page),
                       ["Team wise report - copy (corrected, rolling year)"],
                       tmp_path, result,
                       collect=lambda b, p, n, into: Path(into) / "x.csv")
        assert result.problems == []
        assert len(result.exports) == 1


class TestExportWaitsForTheReportToFinish:
    """Export CSV is disabled while the server runs the report. Clicking it
    after a fixed 4s + 30s failed the team-wise report on the live portal."""

    class SlowPage:
        """Answers each run of the report with the next of `outcomes`:
        'ready', 'error' (the portal's Error Loading Report panel), 'slow'
        (ready after 90 seconds) or 'hang' (never finishes).

        wait_for_function raises the EvalError the live portal raised: its
        Content Security Policy forbids 'unsafe-eval', so the wait must be
        built on evaluate alone."""

        def __init__(self, outcomes=("ready",)):
            self.outcomes = list(outcomes)
            self.waited = 0
            self.attempt_waited = 0
            self.retries = 0

        def wait_for_timeout(self, ms):
            self.waited += ms
            self.attempt_waited += ms

        def wait_for_function(self, *args, **kwargs):
            raise RuntimeError(
                "EvalError: Evaluating a string as JavaScript violates the "
                "following Content Security Policy directive")

        def evaluate(self, script, *args):
            from rmx.portal.scrape import (CLICK_RETRY, ERROR_CLEARED,
                                           REPORT_STATE)
            if script == ERROR_CLEARED:
                return True
            if script == CLICK_RETRY:
                self.retries += 1
                self.outcomes.pop(0)
                self.attempt_waited = 0
                return True
            assert script == REPORT_STATE
            outcome = self.outcomes[0]
            if outcome == "hang":
                return False
            if outcome == "slow":
                return "ready" if self.attempt_waited >= 90_000 else False
            return outcome

    def test_it_waits_minutes_not_seconds(self):
        from rmx.portal.scrape import wait_until_exportable
        page = self.SlowPage(["slow"])
        wait_until_exportable(page, "Team wise")
        assert page.waited >= 90_000
        assert page.retries == 0

    def test_it_never_uses_wait_for_function(self):
        # The live failure: the portal's CSP made wait_for_function raise at
        # once, and the old code reported that as "still running".
        from rmx.portal.scrape import wait_until_exportable
        wait_until_exportable(self.SlowPage(["ready"]), "Team wise")

    def test_a_report_that_never_finishes_waits_the_full_time(self):
        from rmx.portal.scrape import REPORT_READY_MS, wait_until_exportable
        page = self.SlowPage(["hang"])
        with pytest.raises(TimeoutError):
            wait_until_exportable(page, "Team wise")
        assert page.waited >= REPORT_READY_MS

    def test_a_report_that_never_finishes_says_so_plainly(self):
        from rmx.portal.scrape import wait_until_exportable
        with pytest.raises(TimeoutError, match="still running 'Team wise'"):
            wait_until_exportable(self.SlowPage(["hang"]), "Team wise",
                                  timeout_ms=60000)


class TestAFailedReportIsRetried:
    """Live, 23 Sep 2026: the team-wise report's first run showed 'Error
    Loading Report' at ~32s; pressing the portal's Retry then succeeded in
    26s. The old wait watched only the button and sat for ten minutes."""

    def page(self, outcomes):
        return TestExportWaitsForTheReportToFinish.SlowPage(outcomes)

    def test_an_error_then_success_downloads(self):
        from rmx.portal.scrape import wait_until_exportable
        page = self.page(["error", "ready"])
        wait_until_exportable(page, "Team wise")
        assert page.retries == 1

    def test_it_gives_up_after_three_retries_and_says_the_portal_failed(self):
        from rmx.portal.scrape import REPORT_RETRIES, wait_until_exportable
        page = self.page(["error"] * (REPORT_RETRIES + 1))
        with pytest.raises(RuntimeError, match="failed to run 'Team wise'"):
            wait_until_exportable(page, "Team wise")
        assert page.retries == REPORT_RETRIES

    def test_an_error_is_never_reported_as_still_running(self):
        from rmx.portal.scrape import wait_until_exportable
        with pytest.raises(RuntimeError) as caught:
            wait_until_exportable(self.page(["error"] * 4), "Team wise")
        assert "still running" not in str(caught.value)


class TestTeamWiseV2FallsBackToV1:
    """v2 of the team-wise report is used; v1 is downloaded in its place if
    v2 cannot be, in the same refresh, and the substitution is reported."""

    from rmx.portal.scrape import TEAM_WISE_V1 as V1, TEAM_WISE_V2 as V2

    def test_v2_working_means_v1_is_never_touched(self, tmp_path):
        runner, result = FakeRunner(), ScrapeResult()
        export_reports(None, [self.V2, "time ledger"], tmp_path, result,
                       start=runner.start, collect=runner.collect)
        assert self.V1 not in " ".join(runner.log)
        assert set(result.exports) == {self.V2, "time ledger"}
        assert result.problems == []

    def test_v2_failing_to_start_downloads_v1(self, tmp_path):
        runner, result = FakeRunner(fails={self.V2}), ScrapeResult()
        export_reports(None, [self.V2, "time ledger"], tmp_path, result,
                       start=runner.start, collect=runner.collect)
        assert set(result.exports) == {self.V1, "time ledger"}
        assert any("in its place" in p for p in result.problems)
        assert any(self.V2 in p and "could not be started" in p
                   for p in result.problems)

    def test_v2_failing_to_collect_downloads_v1(self, tmp_path):
        class CollectFails(FakeRunner):
            def collect(self, browser, page, name, into):
                if name == TestTeamWiseV2FallsBackToV1.V2:
                    self.log.append(f"collect:{name}")
                    raise RuntimeError("Error Loading Report")
                return super().collect(browser, page, name, into)
        runner, result = CollectFails(), ScrapeResult()
        export_reports(None, [self.V2], tmp_path, result,
                       start=runner.start, collect=runner.collect)
        assert set(result.exports) == {self.V1}

    def test_both_failing_reports_both(self, tmp_path):
        runner, result = FakeRunner(fails={self.V2, self.V1}), ScrapeResult()
        export_reports(None, [self.V2], tmp_path, result,
                       start=runner.start, collect=runner.collect)
        assert result.exports == {}
        assert any("fallback" in p for p in result.problems)

    def test_v2_is_saved_where_the_app_looks_for_team_wise(self, tmp_path):
        from rmx.data.source import RESOURCE_SHEET_WORDS, _normalise
        from rmx.portal.scrape import _file_stem
        name = _file_stem(self.V2) + ".csv"
        assert all(w in _normalise(name) for w in RESOURCE_SHEET_WORDS)

    def test_the_app_asks_for_v2(self):
        from rmx.gui.refresh import REPORTS
        assert REPORTS[0] == self.V2
