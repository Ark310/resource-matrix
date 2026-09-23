"""Column definitions and the words the report uses.

The brief asked that every field be labelled so a reader who has never seen this
report can interpret it correctly. Three rules follow from that, and they are
enforced by tests rather than left to good intentions:

  1. Every column carries a plain-English sub-label under its heading, and a
     fuller tooltip that spells out the arithmetic.
  2. A missing value always says WHY it is missing. "No sprint plan recorded" and
     "0%" are opposite claims; a dash lets the reader guess, and they guess wrong.
  3. Nothing relies on portal shorthand. [SP], [NS] and FTE mean nothing to
     someone reading this for the first time.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

HOURS = "hours"
PERCENT = "percent"
TEXT = "text"


class Band(Enum):
    """How a value reads against expectation. Drives cell colour only."""

    BEHIND = "behind"
    ON_TRACK = "on_track"
    OVER = "over"
    NONE = "none"


@dataclass(frozen=True)
class Column:
    """One column: what it is called, what it means, and how it is written."""

    key: str
    heading: str
    sub_label: str
    tooltip: str
    kind: str
    blank_meaning: str = ""
    short_blank: str = ""
    banded: bool = False


COLUMNS: tuple[Column, ...] = (
    Column(
        key="name",
        heading="Department / Person",
        sub_label="Expand to see people",
        tooltip=("Departments roll up their people. Expand one to see each "
                 "person's own figures on the same columns."),
        kind=TEXT),
    Column(
        key="available_capacity",
        heading="Available Capacity",
        sub_label="net days × 7h",
        tooltip=("Net days = working days in the period, minus public "
                 "holidays, minus days this person was on leave. Multiplied by "
                 "a 7 hour working day. A 5 day working week is assumed. For a "
                 "part-month report this counts only the days that have "
                 "already happened."),
        kind=HOURS),
    Column(
        key="burned_hours",
        heading="Hours Burned",
        sub_label="Σ ticket hours",
        tooltip=("Every hour this person booked against tickets in the month, "
                 "from the portal's team-wise report. It always equals Sprinted "
                 "Work plus Unplanned Work, and matches its ticket list - click "
                 "the value to see it. Every ratio in this report that uses "
                 "hours worked is calculated from this figure."),
        kind=HOURS),
    Column(
        key="utilisation",
        heading="Utilisation",
        sub_label="Burned ÷ Capacity",
        tooltip=("Hours Burned divided by Available Capacity. Below 100% means "
                 "fewer hours were worked than the period allowed for. Above "
                 "100% means more hours were worked than the period allowed."),
        kind=PERCENT,
        blank_meaning="No capacity in period",
        short_blank="No capacity",
        banded=True),
    Column(
        key="planned_hours",
        heading="Planned in Sprints",
        sub_label="sprint allocation",
        tooltip=("The hours allocated to this person on the portal's resource "
                 "sheet for this period. This is the commitment that was made, "
                 "taken from the portal exactly as it reports it."),
        kind=HOURS),
    Column(
        key="load",
        heading="Load",
        sub_label="Planned ÷ Capacity",
        tooltip=("Planned in Sprints divided by Available Capacity. Above 100% "
                 "means more work was committed than there are hours to do it "
                 "in. Below 100% means there is uncommitted time."),
        kind=PERCENT,
        blank_meaning="No capacity in period",
        short_blank="No capacity",
        banded=True),
    Column(
        key="sprint_accuracy",
        heading="Sprint Accuracy",
        sub_label="Planned ÷ Burned",
        tooltip=("Planned in Sprints divided by Hours Burned. Around 100% or "
                 "above is good. Below 70% is flagged: far more was worked "
                 "than was planned. For a department this counts only the "
                 "people who actually had a plan."),
        kind=PERCENT,
        blank_meaning="No sprint plan recorded, or nothing burned",
        short_blank="No plan / burn",
        banded=True),
    Column(
        key="sprinted_hours",
        heading="Sprinted Work",
        sub_label="burned in sprints",
        tooltip=("Hours burned on tickets that are in a sprint. Sprinted Work "
                 "plus Unplanned Work equals Hours Burned on every row. Taken "
                 "from the portal's own sprinted / non-sprinted split."),
        kind=HOURS),
    Column(
        key="unplanned_hours",
        heading="Unplanned Work",
        sub_label="non-sprint hours",
        tooltip=("Hours spent on tickets that were not part of any sprint. "
                 "Taken from the portal's own sprinted / non-sprinted split "
                 "rather than calculated here."),
        kind=HOURS),
    Column(
        key="unplanned_share",
        heading="Unplanned Share",
        sub_label="Unplanned ÷ Burned",
        tooltip=("Unplanned Work divided by Hours Burned. A high figure means "
                 "most of what this person worked on had not been planned into "
                 "a sprint."),
        kind=PERCENT,
        blank_meaning="No hours burned",
        short_blank="Nothing burned"),
)


def header_text(c: Column) -> str:
    """The grid header: the title, then what it equals, so no column needs
    its tooltip to be understood."""
    if c.kind == TEXT:
        return f"{c.heading}\n{c.sub_label}"
    return f"{c.heading} =\n{c.sub_label}"


_BY_KEY = {c.key: c for c in COLUMNS}

# Where "on track" starts and stops, as a percentage. Deliberately wide: the
# question the brief asked is "how far behind are we", not "who missed by 3%".
BEHIND_BELOW = 80.0
OVER_ABOVE = 110.0

# Sprint Accuracy reads differently: around 100% or above is good, and only a
# value below 70% - far more worked than planned - is flagged.
ACCURACY_FLAG_BELOW = 70.0


def column(key: str) -> Column:
    """Look up a column by key. Raises on an unknown key rather than guessing."""
    return _BY_KEY[key]


def _one_decimal(value: float) -> str:
    """Round half UP, which is what a reader checking the arithmetic expects.

    Python's default rounds half to EVEN on the underlying binary value, so
    99.85 formats as "99.8". Rounding a person's hours down because of a float
    artifact is exactly the kind of small wrongness that costs a report its
    credibility the first time someone re-adds a column by hand.
    """
    return str(Decimal(str(value)).quantize(Decimal("0.1"),
                                            rounding=ROUND_HALF_UP))


def format_hours(value: float | None) -> str:
    """Hours to one decimal. Zero is shown, never blanked."""
    if value is None:
        return "—"
    return f"{_one_decimal(value)}h"


def format_percent(value: float | None, key: str) -> str:
    """A percentage, or the column's explanation of why there isn't one.

    The explanation matters more than the number. 23 of 57 people have no
    recorded sprint plan; showing them "0%" would say they planned work and
    failed to do it, which is the opposite of the truth.
    """
    if value is None:
        return _BY_KEY[key].blank_meaning or "Not available"
    return f"{_one_decimal(value)}%"


def format_percent_short(value: float | None, key: str) -> str:
    """The grid form: a percentage, or a short reason it is missing.

    The long form belongs in the tooltip. Putting "No sprint plan recorded"
    inside a column of percentages forces that column three times wider than
    its numbers, which damages the grid it was meant to explain.
    """
    if value is None:
        found = _BY_KEY[key]
        return found.short_blank or found.blank_meaning or "Not available"
    return f"{_one_decimal(value)}%"


def band_for(key: str, value: float | None) -> Band:
    """Which colour band a value falls in, if its column is banded at all."""
    found = _BY_KEY.get(key)
    if found is None or not found.banded or value is None:
        return Band.NONE
    if key == "sprint_accuracy":
        return Band.BEHIND if value < ACCURACY_FLAG_BELOW else Band.ON_TRACK
    if value < BEHIND_BELOW:
        return Band.BEHIND
    if value > OVER_ABOVE:
        return Band.OVER
    return Band.ON_TRACK
