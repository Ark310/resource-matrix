"""Reading every page of a portal table.

The pager on the portal is icon buttons titled "Next page"; there are no
numbered page buttons. The old reader clicked a button labelled "2", found
none, and returned the first 100 rows as if they were all of them: 100 of
1028 leave records, only the current month, so earlier leave never reached
Available Capacity. These tests drive the real read_all_pages against a pager
that behaves the ways the live portal was seen to.
"""
from __future__ import annotations

import pytest

from rmx.portal import tables
from rmx.portal.tables import CLICK_NEXT_PAGE, READ_TOTAL, read_all_pages

HEADERS = ["ID", "Type", "From Date", "To Date", "User"]


def rows(n):
    return [[str(i), "Leave", "9/1/2026", "9/1/2026", f"u{i}"]
            for i in range(n, 0, -1)]


class FakePager:
    """`dump_rest` reproduces the live portal: after the first Next it
    rendered every remaining row (101 to 1028) on one page."""

    def __init__(self, all_rows, size=100, dump_rest=False, total=None,
                 stuck=False):
        self.all_rows, self.size = all_rows, size
        self.dump_rest, self.stuck = dump_rest, stuck
        self.total = len(all_rows) if total is None else total
        self.page = 0

    def shown(self):
        start = self.page * self.size
        if self.dump_rest and self.page >= 1:
            return self.all_rows[start:]
        return self.all_rows[start:start + self.size]

    def evaluate(self, script, *args):
        if script == READ_TOTAL:
            return self.total
        if script == CLICK_NEXT_PAGE:
            if (self.page + 1) * self.size >= len(self.all_rows):
                return False
            if not self.stuck:
                self.page += 1
            return True
        raise AssertionError("unexpected script")

    def wait_for_timeout(self, ms):
        pass


@pytest.fixture(autouse=True)
def fake_table(monkeypatch):
    monkeypatch.setattr(tables, "set_page_size", lambda page: True)
    monkeypatch.setattr(tables, "read_table",
                        lambda page: (HEADERS, [list(r) for r in page.shown()]))


class TestReadsEveryPage:
    def test_follows_next_page_to_the_end(self):
        problems = []
        _, got = read_all_pages(FakePager(rows(1028)), problems=problems)
        assert len(got) == 1028
        assert problems == []

    def test_the_portal_dumping_every_remaining_row_is_read_once(self):
        _, got = read_all_pages(FakePager(rows(1028), dump_rest=True))
        assert len(got) == 1028
        assert len({r[0] for r in got}) == 1028

    def test_a_single_page_table_needs_no_click(self):
        _, got = read_all_pages(FakePager(rows(40)))
        assert len(got) == 40


class TestAShortReadIsNeverSilent:
    def test_a_next_that_does_not_advance_is_reported(self):
        problems = []
        _, got = read_all_pages(FakePager(rows(250), stuck=True),
                                problems=problems, label="leave")
        assert len(got) == 100
        assert problems and "100 of the 250" in problems[0]
        assert problems[0].startswith("leave:")

    def test_the_old_button_labelled_2_is_not_what_it_looks_for(self):
        assert "'Next page'" in CLICK_NEXT_PAGE
