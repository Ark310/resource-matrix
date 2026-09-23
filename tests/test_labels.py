"""Column definitions, wording and formatting.

The brief was explicit: every field must be labelled so that someone who has
never seen this report can read it correctly. That makes the wording part of the
product, not decoration — so it is tested. In particular, a missing value must
always say WHY it is missing; a blank cell or a dash invites the reader to
invent a reason.
"""
from __future__ import annotations

import pytest

from rmx.gui.labels import (COLUMNS, Band, band_for, column, format_hours,
                            format_percent)


class TestTheColumnSet:
    def test_has_the_columns_the_brief_asked_for(self):
        # Hours Burned drives every ratio. Sprinted Work sits beside
        # Unplanned Work so the two visibly add up to Hours Burned.
        assert [c.key for c in COLUMNS] == [
            "name", "available_capacity", "burned_hours", "utilisation",
            "planned_hours", "load", "sprint_accuracy", "sprinted_hours",
            "unplanned_hours", "unplanned_share"]

    def test_every_column_carries_a_plain_english_sub_label(self):
        assert all(c.sub_label for c in COLUMNS)

    def test_every_column_carries_a_fuller_tooltip(self):
        assert all(len(c.tooltip) > 40 for c in COLUMNS)

    def test_no_sub_label_relies_on_jargon_the_reader_may_not_know(self):
        # "SP"/"NS" and "FTE" are portal shorthand; spell them out instead.
        for c in COLUMNS:
            assert "[SP]" not in c.sub_label and "FTE" not in c.sub_label

    def test_the_capacity_column_states_the_working_day_it_assumes(self):
        assert "7" in column("available_capacity").tooltip

    def test_utilisation_explains_which_way_round_the_division_goes(self):
        text = column("utilisation").tooltip.lower()
        assert "burned" in text and "available" in text


class TestFormattingHours:
    def test_shows_one_decimal_and_an_h_suffix(self):
        assert format_hours(119.0) == "119.0h"

    def test_rounds_rather_than_truncates(self):
        assert format_hours(99.85) == "99.9h"

    def test_zero_is_shown_as_zero_not_left_blank(self):
        assert format_hours(0.0) == "0.0h"

    def test_a_negative_correction_keeps_its_sign(self):
        assert format_hours(-8.12) == "-8.1h"


class TestFormattingPercentages:
    def test_shows_one_decimal_and_a_percent_sign(self):
        assert format_percent(109.67, "utilisation") == "109.7%"

    def test_a_missing_utilisation_says_there_was_no_capacity(self):
        assert format_percent(None, "utilisation") == "No capacity in period"

    def test_a_missing_accuracy_says_no_plan_was_recorded(self):
        # 23 of 57 people. This must never render as 0% or as a dash.
        assert format_percent(None, "sprint_accuracy") == \
            "No sprint plan recorded, or nothing burned"

    def test_a_missing_load_says_there_was_no_capacity(self):
        assert format_percent(None, "load") == "No capacity in period"

    def test_a_missing_unplanned_share_says_nothing_was_burned(self):
        assert format_percent(None, "unplanned_share") == "No hours burned"

    def test_every_ratio_column_defines_what_its_blank_means(self):
        for c in COLUMNS:
            if c.kind == "percent":
                assert c.blank_meaning, c.key


class TestBands:
    """Colour bands answer the brief's 'how far behind are we'."""

    def test_well_under_target_is_behind(self):
        assert band_for("utilisation", 55.1) is Band.BEHIND

    def test_around_target_is_on_track(self):
        assert band_for("utilisation", 96.5) is Band.ON_TRACK

    def test_well_over_target_is_over(self):
        assert band_for("utilisation", 116.6) is Band.OVER

    def test_an_unknown_value_has_no_band(self):
        assert band_for("utilisation", None) is Band.NONE

    def test_a_column_without_bands_is_never_coloured(self):
        assert band_for("available_capacity", 119.0) is Band.NONE

    @pytest.mark.parametrize("value,expected", [
        (0.0, Band.BEHIND), (60.0, Band.BEHIND),
        (85.0, Band.ON_TRACK), (110.0, Band.ON_TRACK),
        (140.0, Band.OVER)])
    def test_load_uses_the_same_reading_as_utilisation(self, value, expected):
        assert band_for("load", value) is expected


class TestShortBlanksForTheGrid:
    """A missing value needs two forms, not one.

    "No sprint plan recorded" inside a numeric column forces that column three
    times wider than the numbers it holds, which wrecks the grid it was meant
    to clarify. The cell gets a short form; the full sentence moves to the
    tooltip, where there is room for it. Both must exist for every ratio
    column, so neither reading loses the explanation.
    """

    def test_a_short_form_exists_for_every_ratio_column(self):
        for c in COLUMNS:
            if c.kind == "percent":
                assert c.short_blank, c.key

    def test_the_short_form_is_short_enough_to_sit_in_a_number_column(self):
        for c in COLUMNS:
            if c.kind == "percent":
                assert len(c.short_blank) <= 14, (c.key, c.short_blank)

    def test_the_short_form_still_says_which_thing_is_missing(self):
        from rmx.gui.labels import format_percent_short
        assert format_percent_short(None, "sprint_accuracy") == "No plan / burn"
        assert format_percent_short(None, "utilisation") == "No capacity"
        assert format_percent_short(None, "unplanned_share") == "Nothing burned"

    def test_a_present_value_is_formatted_identically_either_way(self):
        from rmx.gui.labels import format_percent_short
        assert format_percent_short(109.67, "utilisation") == \
            format_percent(109.67, "utilisation")

    def test_the_long_form_is_still_available_for_the_tooltip(self):
        assert format_percent(None, "sprint_accuracy") == \
            "No sprint plan recorded, or nothing burned"


class TestSprintAccuracyIsBanded:
    """The column the brief cared most about must carry the exception colour.

    "Burned hours over planned hours, to identify how far off we are in sprint
    planning" is the whole point of the column. Leaving it unbanded put the
    most extreme figure on the screen — 49,795% for CSQA — in plain black.
    """

    # Planned / Burned: around 100% or above is good; only below 70% - far
    # more worked than planned - is flagged.
    def test_well_above_100_is_good_not_flagged(self):
        assert band_for("sprint_accuracy", 289.2) is Band.ON_TRACK

    def test_below_70_is_flagged(self):
        assert band_for("sprint_accuracy", 69.9) is Band.BEHIND
        assert band_for("sprint_accuracy", 47.4) is Band.BEHIND

    def test_70_and_above_is_not_flagged(self):
        assert band_for("sprint_accuracy", 70.0) is Band.ON_TRACK
        assert band_for("sprint_accuracy", 101.8) is Band.ON_TRACK

    def test_unplanned_share_is_never_banded(self):
        # 80% unplanned is alarming, not "on track" — the 80/110 reading does
        # not apply to a column where any figure above zero is a concern.
        assert band_for("unplanned_share", 80.3) is Band.NONE


class TestSubLabelsFitTheirColumn:
    """The header sub-label sets the column's minimum width.

    A sub-label reading "Hours this person could work in this period" forced
    its column wider than the window could hold, so only four of ten columns
    were visible. The short form states the arithmetic instead — "logged ÷
    available" is both narrower and more precise than the sentence was — and
    the full explanation lives in the tooltip, which has room for it.
    """

    def test_no_sub_label_is_wider_than_a_number_column(self):
        for c in COLUMNS:
            if c.key != "name":
                assert len(c.sub_label) <= 18, (c.key, c.sub_label)

    def test_every_ratio_sub_label_states_the_division(self):
        for key in ("utilisation", "load", "sprint_accuracy", "unplanned_share"):
            assert "\u00f7" in column(key).sub_label, key

    def test_the_full_sentence_survives_in_the_tooltip(self):
        assert len(column("available_capacity").tooltip) > 100


class TestHeadersStateTheirCalculation:
    """Every figure column's header reads "Title =" then what it equals."""

    def test_every_figure_header_is_title_equals_calculation(self):
        from rmx.gui.labels import header_text
        for c in COLUMNS:
            if c.kind != "text":
                assert header_text(c) == f"{c.heading} =\n{c.sub_label}"

    def test_the_ratios_name_their_inputs(self):
        from rmx.gui.labels import header_text
        assert header_text(column("utilisation")) == \
            "Utilisation =\nBurned ÷ Capacity"
        assert header_text(column("sprint_accuracy")) == \
            "Sprint Accuracy =\nPlanned ÷ Burned"

    def test_no_column_mentions_the_ledger(self):
        for c in COLUMNS:
            text = (c.heading + c.sub_label).lower()
            assert "logged" not in text and "ledger" not in text, c.key


class TestSignedHours:
    def test_a_negative_gap_keeps_its_sign_on_screen(self):
        # The portal holding more than the ledger is a different fault from
        # the ledger holding more, and must not look the same.
        assert format_hours(-6.35) == "-6.4h"
