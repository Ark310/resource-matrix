"""Group a person's ticket entries by the sprint they belong to.

The brief asked for a breakdown of someone's committed hours per sprint. Sprint
names come from the day-cell tooltips, the only place the portal ties a ticket
to its sprint.

Work with no sprint gets its own group rather than being dropped or folded into
a real one. It is the unplanned work the report exists to measure, and hiding it
inside a sprint would claim it was committed when it never was.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class SprintTotal:
    """One sprint's share of a person's work. `sprint` is None for unplanned."""

    sprint: str | None
    planned: float
    burned: float
    tickets: int

    @property
    def accuracy(self) -> float | None:
        """Burned over planned. None when nothing was planned to compare to."""
        if not self.planned:
            return None
        return round(self.burned / self.planned * 100.0, 2)

    @property
    def label(self) -> str:
        return self.sprint or "Not in any sprint"


def group_by_sprint(entries: Sequence) -> tuple[SprintTotal, ...]:
    """Total a person's entries per sprint, biggest commitment first.

    Unplanned work always sorts last however large it is: it is context for the
    plan, not part of it, and letting it head the list would read as the team's
    main commitment.
    """
    buckets: dict[str | None, list[float]] = {}
    for entry in entries:
        key = entry.sprint if entry.in_sprint else None
        planned, burned, count = buckets.get(key, [0.0, 0.0, 0])
        buckets[key] = [planned + entry.allocated_hours,
                        burned + entry.burned_hours,
                        count + 1]

    totals = [SprintTotal(sprint=key, planned=round(p, 2), burned=round(b, 2),
                          tickets=int(n))
              for key, (p, b, n) in buckets.items()]
    totals.sort(key=lambda t: (t.sprint is None, -t.planned, -t.burned))
    return tuple(totals)
