"""Parse the portal's two free-text detail columns.

    V: Burned Tickets Detail
        75094 - Code merge, meeting... (3.15h) [SP] | 78108 - Woodgrove Bank: ...

    V: Allocation Detail
        75094 (100.00h 2026-07-21 to 2026-08-13) | 77185 (0.50h ...)

Both hold human-written ticket descriptions, so the separators are not reliably
unique: descriptions contain dashes, commas and parentheses. Every pattern below
therefore anchors on the END of an entry, where the machine-generated part lives,
and treats everything before it as description. Anchoring on the first "(" reads
"Woodgrove Bank: Support Ticket (Rev/Exp) ..." as 'Rev/Exp' hours.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

SEPARATOR = "|"
SPRINTED_TAG = "SP"

# An entry is found by its TERMINATOR -- "(18.95h) [NS]" -- not by splitting on
# "|", because six people in the August export have a "|" inside a ticket
# description. Splitting tore those entries in half, the halves failed to parse,
# and A.Dale's burned hours came out as 80.5 against a reported 81.0.
#
# `head` is everything since the previous terminator: one leading separator plus
# the ticket and its description. Only ONE leading "|" is stripped, so a pipe
# inside the description survives.
# The trailing date range is OPTIONAL. The corrected report prints the first
# and last day a ticket was worked on; exports taken before that fix have
# nothing there, and those must keep parsing rather than disappearing.
BURNED = re.compile(
    r"(?P<head>.*?)\(\s*(?P<hours>-?[\d.]+)\s*h\s*\)\s*"
    r"\[(?P<tag>SP|NS)\]"
    r"(?:\s+(?P<first>\d{4}-\d{2}-\d{2})\s+to\s+(?P<last>\d{4}-\d{2}-\d{2}))?",
    re.DOTALL | re.IGNORECASE)

TICKET_HEAD = re.compile(r"^(?P<ticket>\d+)\s*-\s*(?P<desc>.*)$", re.DOTALL)

# Hours may be NEGATIVE: corrections are booked that way, and B.Casey has three.
# Dropping them overstated his allocation by 8.12h.
ALLOCATION = re.compile(
    r"(?P<ticket>\d+)\s*\(\s*(?P<hours>-?[\d.]+)\s*h\s+"
    r"(?P<start>\d{4}-\d{2}-\d{2})\s+to\s+(?P<end>\d{4}-\d{2}-\d{2})\s*\)",
    re.IGNORECASE)


@dataclass(frozen=True)
class BurnedEntry:
    """One ticket a person logged hours against.

    `first_burn` and `last_burn` are None for an export taken before the
    report started printing them. None means UNKNOWN, never "outside the
    window": an unknown date must not remove a real ticket from the list.
    """

    ticket: str
    description: str
    hours: float
    sprinted: bool
    first_burn: date | None = None
    last_burn: date | None = None

    @property
    def plan_label(self) -> str:
        """Spelled out, because [SP] and [NS] mean nothing to a new reader."""
        return "In a sprint" if self.sprinted else "Not in any sprint"


@dataclass(frozen=True)
class AllocationEntry:
    """One ticket a person was committed to, with the dates as recorded."""

    ticket: str
    hours: float
    start: date | None
    end: date | None

    @property
    def is_single_day(self) -> bool:
        """A stub with no duration information.

        Two thirds of August's rows are these. They are not errors, but they
        cannot support pro-rating, which is why the default attribution mode
        does not attempt it.
        """
        return self.start is not None and self.start == self.end

    def spans(self, start: date, end: date) -> bool:
        """True when this allocation overlaps the window at all."""
        if self.start is None or self.end is None:
            return False
        return self.start <= end and self.end >= start

    def wholly_within(self, start: date, end: date) -> bool:
        """True when the allocation begins and ends inside the window."""
        if self.start is None or self.end is None:
            return False
        return self.start >= start and self.end <= end


def _day(text: str) -> date | None:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _strip_leading_separator(head: str) -> str:
    """Remove the one delimiter that joined this entry to the previous one.

    Exactly one, and only at the start: a description containing "|" must keep
    it. That is the whole reason this parser does not split.
    """
    text = head.strip()
    if text.startswith(SEPARATOR):
        text = text[len(SEPARATOR):].strip()
    return text


def parse_burned_detail(text: str | None) -> list[BurnedEntry]:
    """Read the burned-tickets column."""
    if not text:
        return []
    out: list[BurnedEntry] = []
    for found in BURNED.finditer(text):
        head = TICKET_HEAD.match(_strip_leading_separator(found["head"]))
        if head is None:
            continue
        out.append(BurnedEntry(
            ticket=head["ticket"],
            description=head["desc"].strip(),
            hours=float(found["hours"]),
            sprinted=found["tag"].upper() == SPRINTED_TAG,
            first_burn=_day(found["first"] or ""),
            last_burn=_day(found["last"] or ""),
        ))
    return out


def parse_allocation_detail(text: str | None) -> list[AllocationEntry]:
    """Read the allocation column."""
    if not text:
        return []
    return [AllocationEntry(
        ticket=found["ticket"],
        hours=float(found["hours"]),
        start=_day(found["start"]),
        end=_day(found["end"]),
    ) for found in ALLOCATION.finditer(text)]


@dataclass(frozen=True)
class Reconciliation:
    """Whether an itemised list accounts for the headline figure it explains."""

    itemised: float
    reported: float
    gap: float
    complete: bool
    note: str


def reconcile(itemised: float, reported: float,
              tolerance: float = 0.005) -> Reconciliation:
    """Compare an itemised detail list against the portal's own total.

    These disagree for seven people in the August export because the portal
    applies DISTINCT to the detail column but not to the total, so genuinely
    duplicated allocation rows are collapsed out of the list while still being
    counted in Allocated Hours. The grid always shows the portal's total; this
    lets the drill-down admit when its own rows cannot reproduce it, rather than
    showing a sum that silently contradicts the row above.
    """
    gap = round(itemised - reported, 2)
    complete = abs(gap) <= tolerance
    if complete:
        note = "Every hour in this list adds up to the total shown in the grid."
    else:
        direction = "not itemised" if gap < 0 else "itemised more than once"
        note = (f"{abs(gap):.2f}h of the {reported:,.2f}h total is {direction} "
                f"below. The portal leaves duplicate rows out of this list but "
                f"still counts them in the total.")
    return Reconciliation(itemised=round(itemised, 2), reported=round(reported, 2),
                          gap=gap, complete=complete, note=note)


def allocations_in(entries, start, end):
    """Keep only allocations that touch [start, end].

    The portal's detail columns are NOT scoped to the row's month, even though
    the aggregate beside them is. Measured on the real rolling-year export,
    Underwood's SEPTEMBER row carried 659 allocation entries spanning 2025-09 to
    2026-10 and totalling 1,033.61h against a header figure of 99.26h.

    Shown unclipped, the drill-down lists a year of tickets under a one-month
    heading and the reconciliation line reports a 900-hour gap that is not
    real. Clipping here fixes it without touching the portal's SQL.

    No period means an older single-month export, whose detail was already
    correct: everything is kept, because emptying a drill-down that used to
    work is a worse failure than showing it unfiltered.
    """
    if start is None or end is None:
        return list(entries)
    return [e for e in entries if e.spans(start, end)]


def burned_is_datable(entries) -> bool:
    """Whether this export's burned entries carry dates that can be filtered.

    They did not used to: the column recorded ticket, hours and sprint flag
    and nothing else, while the list itself covered the whole rolling year.
    The corrected report now prints each ticket's first and last burn day, so
    the drill-down can be narrowed to the window on screen.

    Asked of an older export this is False, and the drill-down says plainly
    that it is showing more than the month rather than quietly presenting a
    year of tickets under a one-month heading.
    """
    return any(e.first_burn is not None for e in entries)


def burned_in(entries, start, end):
    """Keep only burned tickets worked on inside [start, end].

    An entry with no dates is KEPT. None means the export predates the fix,
    not that the work happened elsewhere - dropping those would turn an old
    export into a month where nobody burned anything, which reads exactly
    like a real and alarming result.
    """
    if start is None or end is None:
        return list(entries)
    kept = []
    for entry in entries:
        first, last = entry.first_burn, entry.last_burn
        if first is None or last is None:
            kept.append(entry)
        elif first <= end and last >= start:
            kept.append(entry)
    return kept
