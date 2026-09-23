"""The roster: who the report covers, and what they are called.

People are identified to the reader by their FULL NAME. A username is a login,
not a person; a manager reading this should never have to translate
"m.sage" in their head. The username stays as the join key between the
resource sheet and the TimeLedger, and appears in tooltips, nowhere else.

Selection is the operator's, and it persists. The roster is seeded from the
portal on first run and saved thereafter, so ticking someone off survives the
next run instead of resetting to everyone.

Two merge rules follow from what each kind of mistake costs:

  * Someone NEW on the portal is selected by default and reported as new. A
    person silently missing from their department understates its capacity,
    and an unexplained understatement is far worse than an unexpected row.
  * Someone who has LEFT the portal is kept and marked absent rather than
    deleted. Deleting them would quietly discard a choice the operator made.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

ROSTER_FILE = "roster.json"


@dataclass(frozen=True)
class RosterEntry:
    """One person, and whether the report covers them."""

    username: str
    display_name: str
    department: str
    selected: bool = True
    # True when the roster still holds someone the portal no longer lists —
    # a leaver, or a name that changed. Kept visible rather than dropped.
    absent: bool = False


def display_name_for(display_name: str | None, username: str) -> str:
    """The name to show. Never blank, never a raw login if avoidable.

    The portal ships padded names such as "Jennings " with a trailing space, which
    breaks every join and looks like a typo on screen.
    """
    cleaned = (display_name or "").strip()
    return cleaned or username


def seed_from_employees(employees: Sequence) -> list[RosterEntry]:
    """Build a fresh roster from a resource-sheet read. Everyone selected."""
    return [
        RosterEntry(
            username=row.username,
            display_name=display_name_for(row.display_name, row.username),
            department=(row.department or "").strip(),
            selected=True,
        )
        for row in employees
    ]


def merge_roster(existing: Sequence[RosterEntry],
                 employees: Sequence) -> tuple[list[RosterEntry], list[str]]:
    """Fold a fresh portal read into the saved roster.

    Returns the merged roster and the usernames that are new since last time,
    so the window can say so rather than leaving the operator to notice a
    headcount that changed on its own.
    """
    by_username = {entry.username: entry for entry in existing}
    seen: set[str] = set()
    merged: list[RosterEntry] = []
    added: list[str] = []

    for row in employees:
        # One entry per PERSON, not per row. The corrected report returns one
        # row per person per MONTH, so folding rows in directly listed everyone
        # fifteen times - 843 entries for 59 people, a panel with fifteen
        # identical rows to tick, and a status line reading "of 843 people".
        # The later rows carry the same person, so the first one is kept.
        if row.username in seen:
            continue
        seen.add(row.username)
        previous = by_username.get(row.username)
        if previous is None:
            added.append(row.username)
        merged.append(RosterEntry(
            username=row.username,
            # The portal is authoritative for who someone is and where they
            # sit; only the tick belongs to the operator.
            display_name=display_name_for(row.display_name, row.username),
            department=(row.department or "").strip(),
            selected=True if previous is None else previous.selected,
            absent=False,
        ))

    for entry in existing:
        if entry.username not in seen:
            merged.append(RosterEntry(
                username=entry.username,
                display_name=entry.display_name,
                department=entry.department,
                selected=entry.selected,
                absent=True,
            ))

    merged.sort(key=lambda e: (e.department.lower(), e.display_name.lower()))
    return merged, added


def selected_usernames(entries: Sequence[RosterEntry]) -> set[str]:
    """The usernames the report should cover."""
    return {e.username for e in entries if e.selected}


def roster_path(folder: Path | None = None) -> Path:
    from rmx.store.settings import app_dir

    return (folder or app_dir()) / ROSTER_FILE


def load_roster(path: Path | str | None = None) -> list[RosterEntry]:
    """Read the roster. Anything unreadable is an empty roster, never a crash.

    A corrupt file must not stop the app starting — the operator would have no
    way to repair it from inside an app that will not open.
    """
    target = Path(path) if path is not None else roster_path()
    if not target.exists():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []

    # Repaired on the way in. A file written before the per-person merge holds
    # the same person once per month, and the operator would otherwise have to
    # untick them fifteen times for it to take effect.
    #
    # Where copies disagree the UNTICK wins: leaving someone out is a
    # deliberate act, selected-by-default is the accident.
    entries: list[RosterEntry] = []
    by_username: dict[str, int] = {}
    for item in raw:
        if not isinstance(item, dict) or not item.get("username"):
            continue
        username = str(item["username"])
        entry = RosterEntry(
            username=username,
            display_name=display_name_for(item.get("display_name"), username),
            department=str(item.get("department", "") or ""),
            selected=bool(item.get("selected", True)),
            absent=bool(item.get("absent", False)),
        )
        if username in by_username:
            kept = entries[by_username[username]]
            if kept.selected and not entry.selected:
                entries[by_username[username]] = replace(kept, selected=False)
            continue
        by_username[username] = len(entries)
        entries.append(entry)
    return entries


def save_roster(entries: Sequence[RosterEntry],
                path: Path | str | None = None) -> Path:
    """Write the roster, creating its folder if need be."""
    target = Path(path) if path is not None else roster_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps([asdict(e) for e in entries], indent=2, ensure_ascii=False),
        encoding="utf-8")
    return target
