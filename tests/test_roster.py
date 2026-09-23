"""The roster: who the report covers, and what they are called.

Two rules drive this file.

People are shown by their FULL NAME. A username is a login, not a person, and
a report read by managers should never make them translate "m.sage" in their
head. The username survives as the join key and in tooltips, nowhere else.

Selection is remembered. The roster is seeded from the portal once, then the
operator ticks people off; a later run must respect those ticks rather than
resetting to everyone. But someone NEW to the portal is selected by default and
reported as new — a person silently missing from their department understates
its capacity, and an unexplained understatement is worse than an extra row.
"""
from __future__ import annotations

import json

import pytest

from rmx.store.roster import (RosterEntry, display_name_for, load_roster,
                              merge_roster, save_roster, seed_from_employees,
                              selected_usernames)


class FakeEmployee:
    def __init__(self, username, display_name, department="Development",
                 team="T"):
        self.username = username
        self.display_name = display_name
        self.department = department
        self.team = team


EMPLOYEES = [
    FakeEmployee("kai", "Brooks Kai", "Development", "API DEV"),
    FakeEmployee("ivory", "Ivory Riley", "CSQA", "KHI CSQA"),
    FakeEmployee("jennings", "Jennings", "Development", "Tailspin"),
]


class TestSeeding:
    def test_creates_one_entry_per_employee(self):
        assert len(seed_from_employees(EMPLOYEES)) == 3

    def test_everyone_starts_selected(self):
        assert all(e.selected for e in seed_from_employees(EMPLOYEES))

    def test_carries_the_full_name_and_department(self):
        entry = seed_from_employees(EMPLOYEES)[0]
        assert entry.username == "kai"
        assert entry.display_name == "Brooks Kai"
        assert entry.department == "Development"

    def test_a_blank_full_name_falls_back_to_the_username(self):
        # Never render an empty cell where a person's name belongs.
        entry = seed_from_employees([FakeEmployee("ghost", "")])[0]
        assert entry.display_name == "ghost"


class TestDisplayName:
    def test_prefers_the_full_name(self):
        assert display_name_for("Brooks Kai", "kai") == "Brooks Kai"

    def test_falls_back_to_the_username_when_blank(self):
        assert display_name_for("", "kai") == "kai"

    def test_strips_the_padding_the_portal_ships(self):
        # The export contains "Jennings " with a trailing space.
        assert display_name_for("Jennings ", "jennings") == "Jennings"


class TestSelection:
    def test_returns_only_the_ticked_usernames(self):
        entries = [RosterEntry("a", "A", "D", True),
                   RosterEntry("b", "B", "D", False),
                   RosterEntry("c", "C", "D", True)]
        assert selected_usernames(entries) == {"a", "c"}

    def test_nobody_selected_is_an_empty_set_not_everybody(self):
        entries = [RosterEntry("a", "A", "D", False)]
        assert selected_usernames(entries) == set()


class TestMerging:
    def test_keeps_an_existing_choice_to_exclude_someone(self):
        existing = [RosterEntry("kai", "Brooks Kai", "Development", False)]
        merged, added = merge_roster(existing, EMPLOYEES)
        assert next(e for e in merged if e.username == "kai").selected is False

    def test_adds_people_who_are_new_to_the_portal(self):
        existing = [RosterEntry("kai", "Brooks Kai", "Development", True)]
        merged, added = merge_roster(existing, EMPLOYEES)
        assert {e.username for e in merged} == {"kai", "ivory", "jennings"}
        assert set(added) == {"ivory", "jennings"}

    def test_a_newcomer_is_selected_so_their_department_is_not_understated(self):
        existing = [RosterEntry("kai", "Brooks Kai", "Development", True)]
        merged, added = merge_roster(existing, EMPLOYEES)
        assert next(e for e in merged if e.username == "ivory").selected is True

    def test_refreshes_the_name_and_department_from_the_portal(self):
        # The portal is authoritative for who someone is and where they sit.
        existing = [RosterEntry("kai", "M Kai", "Deployment", True)]
        merged, _ = merge_roster(existing, EMPLOYEES)
        entry = next(e for e in merged if e.username == "kai")
        assert entry.display_name == "Brooks Kai"
        assert entry.department == "Development"

    def test_someone_who_has_left_the_portal_is_kept_but_reported(self):
        # Dropping them would silently discard the operator's own choice.
        existing = [RosterEntry("zephyr", "Zephyr Dakota", "SQA", True)]
        merged, _ = merge_roster(existing, EMPLOYEES)
        assert "zephyr" in {e.username for e in merged}
        assert next(e for e in merged if e.username == "zephyr").absent is True

    def test_someone_present_in_the_portal_is_not_marked_absent(self):
        merged, _ = merge_roster([], EMPLOYEES)
        assert not any(e.absent for e in merged)


class TestPersistence:
    def test_round_trips_through_a_file(self, tmp_path):
        path = tmp_path / "roster.json"
        entries = [RosterEntry("a", "Person A", "Development", False),
                   RosterEntry("b", "Person B", "CSQA", True)]
        save_roster(entries, path)
        assert load_roster(path) == entries

    def test_a_missing_file_is_an_empty_roster_not_a_crash(self, tmp_path):
        assert load_roster(tmp_path / "nope.json") == []

    def test_a_corrupt_file_is_an_empty_roster_not_a_crash(self, tmp_path):
        # The app must still start so the operator can fix it from inside.
        path = tmp_path / "roster.json"
        path.write_text("{ this is not json", encoding="utf-8")
        assert load_roster(path) == []

    def test_saved_file_is_readable_json(self, tmp_path):
        path = tmp_path / "roster.json"
        save_roster([RosterEntry("a", "Person A", "Development", True)], path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data[0]["display_name"] == "Person A"
        assert data[0]["selected"] is True


class TestARollingYearExportHoldsEachPersonManyTimes:
    """One person per PERSON, not one per row.

    The corrected report returns one row per person per month - fifteen rows
    for the same human being. Folding rows straight into the roster listed
    everyone fifteen times: 843 entries for 59 people, the status line
    reporting "44 of 843 people on the roster", and the panel showing fifteen
    identical rows to tick. It grows with every month the report covers.
    """

    def months(self, count=15):
        """The same three people, once per month, as the export returns them."""
        return [FakeEmployee(e.username, e.display_name, e.department, e.team)
                for _ in range(count) for e in EMPLOYEES]

    def test_each_person_appears_once(self):
        merged, _added = merge_roster([], self.months())
        assert len(merged) == len(EMPLOYEES)

    def test_every_person_is_still_there(self):
        merged, _added = merge_roster([], self.months())
        assert {e.username for e in merged} == {e.username for e in EMPLOYEES}

    def test_a_new_person_is_reported_once_not_fifteen_times(self):
        _merged, added = merge_roster([], self.months())
        assert sorted(added) == sorted(e.username for e in EMPLOYEES)

    def test_an_existing_tick_survives(self):
        saved = [RosterEntry("ivory", "Ivory Riley", "CSQA", selected=False)]
        merged, _added = merge_roster(saved, self.months())
        ivory = next(e for e in merged if e.username == "ivory")
        assert ivory.selected is False

    def test_deselecting_one_person_really_excludes_them(self):
        # With duplicates, unticking one of someone's fifteen rows left the
        # other fourteen ticked and the person stayed in the report.
        saved = [RosterEntry("ivory", "Ivory Riley", "CSQA", selected=False)]
        merged, _added = merge_roster(saved, self.months())
        assert "ivory" not in selected_usernames(merged)

    def test_the_portal_stays_authoritative_for_the_department(self):
        saved = [RosterEntry("ivory", "Old Name", "Development", selected=True)]
        merged, _added = merge_roster(saved, self.months())
        ivory = next(e for e in merged if e.username == "ivory")
        assert ivory.department == "CSQA"
        assert ivory.display_name == "Ivory Riley"


class TestARosterAlreadyFullOfDuplicates:
    """The saved file on disk already holds 843 entries. It must self-repair.

    Left alone the operator would have to untick the same person fifteen times,
    and the count beside the report would stay wrong until someone noticed.
    """

    def saved(self, tmp_path, flag):
        path = tmp_path / "roster.json"
        save_roster([RosterEntry("ivory", "Ivory Riley", "CSQA", selected=flag)
                     for _ in range(15)], path)
        return path

    def test_it_loads_once_per_person(self, tmp_path):
        assert len(load_roster(self.saved(tmp_path, True))) == 1

    def test_a_deselected_person_stays_deselected(self, tmp_path):
        assert load_roster(self.saved(tmp_path, False))[0].selected is False

    def test_a_selected_person_stays_selected(self, tmp_path):
        assert load_roster(self.saved(tmp_path, True))[0].selected is True

    def test_a_person_deselected_in_ANY_copy_is_deselected(self, tmp_path):
        # Copies should agree, but if they ever disagree the operator's
        # untick is the deliberate act and the default is the accident.
        path = tmp_path / "roster.json"
        save_roster([RosterEntry("ivory", "Ivory Riley", "CSQA", selected=True),
                     RosterEntry("ivory", "Ivory Riley", "CSQA", selected=False),
                     RosterEntry("kai", "Brooks Kai", "Development")], path)
        entries = load_roster(path)
        assert len(entries) == 2
        assert selected_usernames(entries) == {"kai"}
