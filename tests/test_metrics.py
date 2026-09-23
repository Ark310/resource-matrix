"""The nine columns, and the rules that keep them honest.

Two rules carry most of the weight here:

  * A ratio with a zero denominator is UNKNOWN, never zero. 23 of 57 people have
    no allocation at all; showing them 0% would read as "planned nothing, did
    nothing" when the truth is "no sprint plan was recorded".
  * A department ratio is computed from summed hours, never averaged from its
    members' percentages. Averaging gives a 7-hour part-timer the same weight as
    a 126-hour engineer.
"""
from __future__ import annotations

import pytest

from rmx.core.metrics import PersonMetrics, RollUp, person_metrics, roll_up


def make(username="x", department="Development", team="T", available=100.0,
         logged=0.0, burned=0.0, planned=0.0, sprinted=0.0, non_sprinted=0.0):
    return person_metrics(
        username=username, display_name=username.title(),
        department=department, team=team,
        available_capacity=available, logged_hours=logged,
        burned_hours=burned, planned_hours=planned,
        sprinted_hours=sprinted, non_sprinted_hours=non_sprinted)


class TestUtilisation:
    def test_is_burned_over_available_as_a_percentage(self):
        # kai: 99.8h logged against 91h available. The portal publishes
        # 109.67 for exactly this person and period.
        m = make(available=91.0, burned=99.8)
        assert m.utilisation == pytest.approx(109.67, abs=0.01)

    def test_is_unknown_when_there_is_no_capacity_in_the_period(self):
        # Someone wholly on leave has no capacity; 0/0 is not 0%.
        assert make(available=0.0, burned=0.0).utilisation is None

    def test_logged_time_with_no_capacity_is_still_unknown_not_infinite(self):
        assert make(available=0.0, burned=12.0).utilisation is None


class TestLoad:
    def test_is_planned_over_available_as_a_percentage(self):
        m = make(available=91.0, planned=210.5)
        assert m.load == pytest.approx(231.32, abs=0.01)

    def test_is_unknown_without_capacity(self):
        assert make(available=0.0, planned=22.0).load is None


class TestSprintAccuracy:
    def test_is_planned_over_burned_as_a_percentage(self):
        m = make(planned=210.5, burned=99.8)
        assert m.sprint_accuracy == pytest.approx(210.92, abs=0.01)

    def test_is_unknown_when_no_sprint_plan_was_recorded(self):
        # 23 of 57 people are in this state. This must never render as 0%.
        m = make(planned=0.0, burned=45.0)
        assert m.sprint_accuracy is None
        assert m.has_sprint_plan is False

    def test_a_recorded_plan_is_flagged_even_when_nothing_was_burned(self):
        m = make(planned=22.0, burned=0.0)
        assert m.has_sprint_plan is True
        # A plan with nothing logged has no finite ratio; never a fake 0%.
        assert m.sprint_accuracy is None


class TestUnplannedWork:
    def test_is_taken_from_non_sprinted_hours_directly(self):
        # kai: 80.85 sprinted + 18.95 non-sprinted = 99.8 burned.
        m = make(burned=99.8, sprinted=80.85, non_sprinted=18.95)
        assert m.unplanned_hours == 18.95

    def test_is_also_expressed_as_a_share_of_work_actually_done(self):
        m = make(burned=99.8, sprinted=80.85, non_sprinted=18.95)
        assert m.unplanned_share == pytest.approx(18.99, abs=0.01)

    def test_share_is_unknown_when_nothing_was_burned(self):
        assert make(burned=0.0).unplanned_share is None


class TestDepartmentRollUp:
    def test_sums_the_hour_columns(self):
        r = roll_up("Development", [
            make(available=91.0, burned=99.8, planned=210.5),
            make(available=14.0, burned=14.0, planned=22.0)])
        assert r.available_capacity == 105.0
        assert r.burned_hours == pytest.approx(113.8)
        assert r.planned_hours == pytest.approx(232.5)

    def test_computes_ratios_from_the_totals_not_the_average_of_ratios(self):
        # Averaging the two utilisations would give (109.67 + 100)/2 = 104.8.
        # The honest figure is 113.8 / 105 = 108.38.
        r = roll_up("Development", [
            make(available=91.0, burned=99.8),
            make(available=14.0, burned=14.0)])
        assert r.utilisation == pytest.approx(108.38, abs=0.01)

    def test_counts_members_without_a_sprint_plan(self):
        r = roll_up("CSQA", [
            make(planned=0.0), make(planned=0.0), make(planned=10.0)])
        assert r.headcount == 3
        assert r.without_sprint_plan == 2

    def test_a_department_where_nobody_has_a_plan_has_unknown_accuracy(self):
        r = roll_up("CSQA", [make(planned=0.0, burned=40.0)])
        assert r.sprint_accuracy is None

    def test_an_empty_department_does_not_divide_by_zero(self):
        r = roll_up("Empty", [])
        assert r.headcount == 0
        assert r.utilisation is None
        assert r.available_capacity == 0.0


class TestAccuracyComparesLikeWithLike:
    """A department's Sprint Accuracy must only weigh people who had a plan.

    Found by running the real August export: CSQA reported 232,570% accuracy.
    One person (user09) had a 0.20h plan; the other eight had none. Dividing
    the department's whole 465h of logged work by that 0.20h compares nine
    people's output against one person's plan. The figure was arithmetically
    correct and completely meaningless.
    """

    def test_accuracy_ignores_members_who_had_no_plan(self):
        r = roll_up("CSQA", [
            make(username="user09", planned=0.20, burned=99.59),
            make(username="ivory", planned=0.0, burned=76.20),
            make(username="m.oakley", planned=0.0, burned=110.0)])
        # user09 alone: 0.20 / 99.59, not 0.20 over all three people's hours.
        assert r.sprint_accuracy == pytest.approx(0.2, abs=0.01)

    def test_reports_how_many_members_the_accuracy_rests_on(self):
        r = roll_up("CSQA", [
            make(username="a", planned=0.20, burned=99.59),
            make(username="b", planned=0.0, burned=76.20),
            make(username="c", planned=0.0, burned=110.0)])
        assert r.members_with_plan == 1
        assert r.headcount == 3

    def test_exposes_the_hours_behind_the_accuracy_figure(self):
        # So the UI can say "based on 99.59h of 285.79h logged".
        r = roll_up("CSQA", [
            make(username="a", planned=0.20, burned=99.59),
            make(username="b", planned=0.0, burned=76.20)])
        assert r.planned_members_burned == pytest.approx(99.59)
        assert r.burned_hours == pytest.approx(175.79)

    def test_a_department_where_everyone_planned_is_unaffected(self):
        r = roll_up("Development", [
            make(username="a", planned=100.0, burned=50.0),
            make(username="b", planned=100.0, burned=150.0)])
        assert r.sprint_accuracy == pytest.approx(100.0)
        assert r.members_with_plan == 2

    def test_load_still_counts_everyone_because_that_is_the_point(self):
        # Load asks "how full is this department's plan against its capacity".
        # Excluding unplanned people would hide exactly the under-planning the
        # column exists to reveal.
        r = roll_up("CSQA", [
            make(available=100.0, planned=20.0),
            make(available=100.0, planned=0.0)])
        assert r.load == pytest.approx(10.0)


class TestTheLedgerNeverDrivesARatio:
    """Every ratio uses Hours Burned. Measured Jan-Aug 2026, burned equals
    sprinted + non-sprinted in 448 of 448 person-months; the TimeLedger export
    ran up to 126.9h short on the same tickets."""

    def test_person_ratios_ignore_the_ledger(self):
        a = make(burned=80.0, logged=10.0, planned=100.0, non_sprinted=20.0)
        b = make(burned=80.0, logged=300.0, planned=100.0, non_sprinted=20.0)
        assert a.sprint_accuracy == b.sprint_accuracy == pytest.approx(125.0)
        assert a.unplanned_share == b.unplanned_share == pytest.approx(25.0)
        assert a.utilisation == b.utilisation == pytest.approx(80.0)

    def test_a_department_ignores_the_ledger_too(self):
        r = roll_up("D", [make(burned=50.0, logged=1.0, planned=100.0,
                               non_sprinted=10.0)])
        assert r.sprint_accuracy == pytest.approx(200.0)
        assert r.unplanned_share == pytest.approx(20.0)


class TestSprintedPlusUnplannedIsBurned:
    def test_a_department_reconciles(self):
        r = roll_up("D", [make(burned=100.0, sprinted=70.0, non_sprinted=30.0),
                          make(burned=40.0, sprinted=0.0, non_sprinted=40.0)])
        assert r.sprinted_hours + r.unplanned_hours == pytest.approx(r.burned_hours)
