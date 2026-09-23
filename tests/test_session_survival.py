"""A signed-in session must outlive a failure in our own code.

One authenticator code buys one session and dies 30 seconds after it is read
off a phone. Until now every failure spent it: PortalBrowser.__exit__ took
exc_type, exc and tb and ignored all three, so an exception anywhere inside the
`with` — including the script's own deliberate "STOPPING, nothing was changed"
stops — closed the context the login cookie lived in. The operator was punished
identically for the script being careful and for the script being broken.

Three things are tested here, none of them needing a browser. The context
manager must keep the session when it was asked to, and must still close it
when it was not, because the GUI relies on today's behaviour. The failure
dialog's answer must map onto the right decision, since getting that wrong
either throws the session away or leaves Chrome on someone's desktop forever.
And the edit sequence must return its reason rather than end the process, with
every safety stop intact.
"""
from __future__ import annotations

import pytest

from rmx.portal.browser import PortalBrowser
from scripts import update_report
from scripts.update_report import (BUTTON_LEAVE_OPEN, BUTTON_RETRY,
                                   BUTTON_STOP, LEAVE_OPEN, RETRY, STOP,
                                   after_failure, decide)


class WatchedBrowser(PortalBrowser):
    """A PortalBrowser that counts close() instead of driving Chrome.

    Nothing here opens a browser: __exit__ is the code under test, and it can
    be exercised on an instance that was never opened.
    """

    def __init__(self, **kw):
        super().__init__(**kw)
        self.closes = 0

    def open(self):
        return self

    def close(self) -> None:
        self.closes += 1
        self.context = None


class TestTheContextManager:
    def test_a_clean_finish_closes_the_browser(self):
        browser = WatchedBrowser(keep_open_on_error=True)
        with browser:
            pass
        assert browser.closes == 1

    def test_a_failure_keeps_the_session_when_asked(self):
        # The whole point: the code that bought this session is already spent
        # and cannot be re-read, so a fault in our code must not consume it.
        browser = WatchedBrowser(keep_open_on_error=True)
        with pytest.raises(AttributeError):
            with browser:
                raise AttributeError(
                    "'PortalBrowser' object has no attribute 'url'")
        assert browser.closes == 0

    def test_a_failure_still_closes_by_default(self):
        # rmx/gui/refresh.py opens a headless browser inside a `with` and
        # relies on it being cleaned up. The new flag must not change that.
        browser = WatchedBrowser()
        assert browser.keep_open_on_error is False
        with pytest.raises(RuntimeError):
            with browser:
                raise RuntimeError("the scrape timed out")
        assert browser.closes == 1

    def test_is_open_reports_whether_the_session_survived(self):
        browser = WatchedBrowser(keep_open_on_error=True)
        assert not browser.is_open()      # never opened
        browser.context = object()        # what open() leaves behind
        assert browser.is_open()


class TestTheFailureDecision:
    def test_try_again_retries_on_the_same_session(self):
        assert decide(BUTTON_RETRY) == RETRY

    def test_stop_is_the_only_answer_that_closes_chrome(self):
        assert decide(BUTTON_STOP) == STOP

    def test_leaving_chrome_open_hands_the_session_to_the_operator(self):
        assert decide(BUTTON_LEAVE_OPEN) == LEAVE_OPEN

    def test_an_answer_nobody_recognises_keeps_chrome_open(self):
        # The dialog closed with the X, or a Qt build handed back something
        # unexpected. An answer we did not understand is not permission to
        # spend an authenticator code, so the safe reading is "keep it".
        assert decide("") == LEAVE_OPEN
        assert decide("Cancel") == LEAVE_OPEN

    def test_the_operators_answer_is_what_comes_back(self):
        assert after_failure("boom", ask=lambda summary, detail: BUTTON_RETRY) \
            == RETRY

    def test_the_failure_and_its_traceback_reach_the_dialog(self):
        # A dialog that says only "something went wrong" sends the operator
        # back to the redirected log that failed them in the first place.
        seen = {}

        def ask(summary, detail):
            seen["summary"] = summary
            seen["detail"] = detail
            return BUTTON_STOP

        after_failure("AttributeError: no attribute 'url'",
                      "Traceback (most recent call last): ...", ask=ask)
        assert "AttributeError" in seen["summary"]
        assert "Traceback" in seen["detail"]


class FakePage:
    """Just enough page to drive the edit sequence, with no browser at all.

    evaluate() answers by which script it was handed, which is what lets the
    safety stops be tested: the run has to be able to reach "three rows
    matched" without a portal in front of it.
    """

    def __init__(self, row_count=1, edit=None, first_row=None, searched=None):
        self.visited: list[str] = []
        self.evaluated: list[str] = []
        self._row_count = row_count
        self._edit = edit if edit is not None else {"clicked": "Edit"}
        # The real DESCRIBE_ROW slices 200 characters out of the row, so the
        # 52-character report name is there in full. The fixture used to hold
        # a prefix of it, which no longer stands in for a real row now that
        # the run asserts the row IS the report before it edits anything.
        self._first_row = (first_row if first_row is not None
                           else f"{update_report.NAME} | View Data Edit Delete")
        self._searched = searched
        self.closed = False

    def goto(self, url, wait_until=None):
        self.visited.append(url)

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, script, argument=None):
        self.evaluated.append(script)
        if script is update_report.FIND_ROW:
            return (self._searched if self._searched is not None
                    else {"searched": argument})
        if script is update_report.DESCRIBE_ROW:
            return {"rowCount": self._row_count,
                    "firstRowText": self._first_row,
                    "buttons": [{"title": "View Data"}]}
        if script is update_report.CLICK_EDIT:
            return self._edit
        raise AssertionError("the run reached a step it should not have")

    def is_closed(self):
        return self.closed

    def close(self):
        self.closed = True


class FakeBrowser:
    base = "https://portal.contoso.example"


class TestTheEditSequence:
    def test_the_reports_page_url_is_built_from_base(self):
        # THE regression. This line read browser.url(REPORTS_PATH); there is
        # no url() on PortalBrowser and never was, and the AttributeError
        # landed after two-factor had already succeeded. The idiom is the one
        # rmx/portal/login.py and rmx/portal/scrape.py both use.
        page = FakePage(row_count=3)
        update_report.run_steps(FakeBrowser(), page, "select 1")
        assert page.visited == ["https://portal.contoso.example/reports/custom"]

    def test_a_search_matching_more_than_one_report_stops_without_editing(self):
        # Unchanged safety rule: on a page full of other people's reports,
        # editing the wrong row is worse than doing nothing.
        page = FakePage(row_count=3)
        reason = update_report.run_steps(FakeBrowser(), page, "select 1")
        assert reason is not None
        assert "not one" in reason
        assert update_report.CLICK_EDIT not in page.evaluated

    def test_an_unidentified_edit_control_stops_without_clicking_anything(self):
        page = FakePage(row_count=1, edit={"error": "no edit control on the row"})
        reason = update_report.run_steps(FakeBrowser(), page, "select 1")
        assert reason is not None
        assert "edit control" in reason

    def test_a_stop_reports_its_reason_instead_of_ending_the_run(self):
        # These used to print and `return 1` from inside the `with`, which
        # called __exit__, which closed the session. A careful stop cost the
        # operator their authenticator code just as surely as a crash did.
        page = FakePage(row_count=0)
        assert isinstance(update_report.run_steps(FakeBrowser(), page, "x"), str)


class TestTheRowMustBeTheRightReport:
    """One row is not the same fact as the RIGHT row.

    The run printed the row's text and then edited it, so the only thing
    standing between a destructive Update and somebody else's report was a
    human reading a redirected log file — and the log was redirected precisely
    because nobody was reading it. Two ways the list can lie: the search box
    can be gone, leaving every report listed, and the single row that is
    listed can simply be a different report.
    """

    def test_a_search_box_that_is_not_there_stops_the_run(self):
        # The FIND_ROW answer used to be printed and discarded. Its
        # {'error': 'no search box'} meant the list on screen was the whole
        # /reports/custom list, and an unfiltered list showing one row walks
        # straight past the rowCount guard.
        page = FakePage(row_count=1, searched={"error": "no search box"})
        reason = update_report.run_steps(FakeBrowser(), page, "select 1")
        assert reason is not None
        assert "search" in reason
        assert update_report.CLICK_EDIT not in page.evaluated

    def test_one_row_that_is_a_different_report_stops_the_run(self):
        page = FakePage(row_count=1, first_row="Time Ledger Review (YTD)")
        reason = update_report.run_steps(FakeBrowser(), page, "select 1")
        assert reason is not None
        assert "does not name" in reason
        assert update_report.CLICK_EDIT not in page.evaluated

    def test_the_report_itself_is_accepted(self):
        # The guard has to let the real row through, or the script never runs
        # again and the next fix is applied by hand on a live form.
        assert update_report.row_is_the_report(
            f"{update_report.NAME} | View Data Edit Delete", update_report.NAME)

    def test_a_prefix_of_the_name_is_not_the_report(self):
        # "Team wise report" is a DIFFERENT report that exists on the same
        # list — the original, the one this repo must never touch.
        assert not update_report.row_is_the_report(
            "Team wise report", update_report.NAME)
