"""Parse the Resource Sheet's day-cell tooltip.

Hovering a day on someone's calendar is the only place the portal exposes hours
down to the individual ticket, which is what the drill-down tabs are built from.
Its shape, copied from the live page:

    Aug 3, 2026
    ALLOCATED
      #75130  DEV  0.3h  Activities are not displayed ...
                         Sprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA
      #74761  DEV  2.5h  Not showing correct time stamp ...
                         Sprint: ...            Burned: 2.5h
    UNALLOCATED BURNED
      #68995  Unalloc.  3.7h  Release issues / Code issues / ...
    Total Allocated: 7.8h    Total Burned: 7.8h

The two sections mean different things and are never merged. Under ALLOCATED,
the row's hours are what was PLANNED and a trailing "Burned:" is what was
actually spent against it — keeping those apart is the only per-day evidence of
how close a sprint plan ran. Under UNALLOCATED BURNED the hours are time spent
on something never planned at all, so they are burned hours with no allocation
behind them; reading them as a plan would invent a commitment nobody made.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

ALLOCATED_SECTION = "ALLOCATED"
UNALLOCATED_SECTION = "UNALLOCATED BURNED"

TICKET = re.compile(r"^#(?P<id>\d+)$")
HOURS = re.compile(r"^(?P<value>-?[\d.]+)\s*h$", re.IGNORECASE)
SPRINT = re.compile(r"^Sprint:\s*(?P<name>.+)$", re.IGNORECASE)
BURNED_LABEL = re.compile(r"^Burned:?$", re.IGNORECASE)

# "Aug 3, 2026". %-d is not portable, so both padded and unpadded are tried.
DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y")

# The portal renders every figure to one decimal, so each row hides up to
# +/-0.05. Error therefore accumulates with the row count: a real, healthy
# day of Parker Dakota's summed to 7.6h against a stated 7.7h purely from
# display rounding, and a fixed allowance called it broken. Scaling with
# the rows keeps a genuinely missing ticket detectable, which simply
# widening the tolerance would not.
ROUNDING_PER_ROW = 0.05
MINIMUM_TOLERANCE = 0.011


@dataclass(frozen=True)
class TicketEntry:
    """One ticket's hours on one day for one person."""

    ticket: str
    kind: str
    description: str
    allocated_hours: float
    burned_hours: float
    sprint: str | None
    in_sprint: bool


@dataclass(frozen=True)
class DayDetail:
    """Everything one day cell knows."""

    day: date | None
    tickets: tuple[TicketEntry, ...]
    total_allocated: float
    total_burned: float

    @property
    def sprinted_burned(self) -> float:
        return round(sum(t.burned_hours for t in self.tickets if t.in_sprint), 2)

    @property
    def unplanned_burned(self) -> float:
        """Hours spent on work that was never in a sprint."""
        return round(
            sum(t.burned_hours for t in self.tickets if not t.in_sprint), 2)

    @property
    def reconciles(self) -> bool:
        """Whether the rows add up to the portal's own day totals.

        Reported rather than enforced. A mismatch means the tooltip was read
        mid-render or its layout has changed, and either way the figure should
        be treated as suspect instead of quietly trusted.
        """
        allowance = max(MINIMUM_TOLERANCE,
                        ROUNDING_PER_ROW * len(self.tickets))
        allocated = sum(t.allocated_hours for t in self.tickets)
        burned = sum(t.burned_hours for t in self.tickets)
        return (abs(allocated - self.total_allocated) <= allowance
                and abs(burned - self.total_burned) <= allowance)


def parse_tooltip_date(text: str | None) -> date | None:
    """Read the tooltip's header date. None when it cannot be read.

    A guess here would file a day's work under the wrong month, so an
    unreadable date is refused rather than approximated.
    """
    cleaned = (text or "").strip()
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, pattern).date()
        except ValueError:
            continue
    return None


def _hours(text: str) -> float | None:
    found = HOURS.match(text.strip())
    return float(found["value"]) if found else None


def parse_ticket_row(row: dict, allocated: bool) -> TicketEntry:
    """Read one ticket row.

    Lines arrive as: ticket, kind, hours, description, then optionally a sprint
    and a trailing "Burned:" pair. The description is whatever is left over,
    which is the only safe rule — it contains slashes, dashes and colons, so
    anchoring on punctuation inside it would split real text.
    """
    lines = [line.strip() for line in (row.get("text") or "").split("\n")
             if line.strip()]

    ticket = kind = ""
    sprint = None
    primary_hours = 0.0
    burned_after_label = None
    description_parts: list[str] = []
    expecting_burned = False

    for line in lines:
        if expecting_burned:
            value = _hours(line)
            if value is not None:
                burned_after_label = value
                expecting_burned = False
                continue
            expecting_burned = False

        found = TICKET.match(line)
        if found and not ticket:
            ticket = found["id"]
            continue

        if BURNED_LABEL.match(line):
            expecting_burned = True
            continue

        sprint_found = SPRINT.match(line)
        if sprint_found:
            sprint = sprint_found["name"].strip()
            continue

        value = _hours(line)
        if value is not None and not primary_hours:
            primary_hours = value
            continue

        # The line straight after the ticket is its type ("DEV", "Unalloc.").
        if ticket and not kind:
            kind = line
            continue

        description_parts.append(line)

    description = " ".join(description_parts).strip()

    if allocated:
        return TicketEntry(
            ticket=ticket, kind=kind, description=description,
            allocated_hours=primary_hours,
            burned_hours=burned_after_label or 0.0,
            sprint=sprint, in_sprint=True)

    # Unallocated: the row's hours ARE the burn, and there is no sprint.
    return TicketEntry(
        ticket=ticket, kind=kind, description=description,
        allocated_hours=0.0, burned_hours=primary_hours,
        sprint=None, in_sprint=False)


def parse_day_detail(payload: dict) -> DayDetail:
    """Read a whole tooltip into one day's ticket-level detail."""
    tickets = tuple(
        parse_ticket_row(row, allocated=(row.get("section") == ALLOCATED_SECTION))
        for row in payload.get("rows", []))

    return DayDetail(
        day=parse_tooltip_date(payload.get("date")),
        tickets=tickets,
        total_allocated=_hours(str(payload.get("total_allocated", "0h"))) or 0.0,
        total_burned=_hours(str(payload.get("total_burned", "0h"))) or 0.0,
    )
