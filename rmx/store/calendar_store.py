"""Save the holiday calendar and leave records fetched from the portal.

Without this they lived in memory only: a refresh computed capacity correctly,
then the next launch silently fell back to the export's own day counts and the
numbers changed with no explanation. Capacity that depends on whether the app
has been restarted is not capacity anybody can act on.

Stored as plain JSON beside the other app data so it can be inspected, diffed
and deleted by hand.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

from rmx.core.absence import CalendarEntry, LeaveRecord

HOLIDAYS_FILE = "portal_holidays.json"
LEAVE_FILE = "portal_leave.json"


def _folder(folder: Path | None = None) -> Path:
    from rmx.store.settings import app_dir

    return folder or app_dir()


def _day(text: str) -> date | None:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def save_holidays(entries: Sequence[CalendarEntry],
                  folder: Path | None = None) -> Path:
    target = _folder(folder) / HOLIDAYS_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps([
        {"day": e.day.isoformat(), "name": e.name,
         "entry_type": e.entry_type, "location": e.location}
        for e in entries], indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def load_holidays(folder: Path | None = None) -> list[CalendarEntry]:
    """Read the saved calendar. Anything unreadable is an empty calendar.

    Empty means the app falls back to the export's counts and says so, which is
    recoverable. A crash on a malformed file would not be.
    """
    target = _folder(folder) / HOLIDAYS_FILE
    if not target.exists():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for item in raw if isinstance(raw, list) else []:
        day = _day(str(item.get("day", "")))
        if day is None:
            continue
        out.append(CalendarEntry(day=day, name=str(item.get("name", "")),
                                 entry_type=str(item.get("entry_type", "")),
                                 location=str(item.get("location", ""))))
    return out


def save_leave(records: Sequence[LeaveRecord],
               folder: Path | None = None) -> Path:
    target = _folder(folder) / LEAVE_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps([
        {"user": r.user, "leave_type": r.leave_type,
         "from_date": r.from_date.isoformat(), "to_date": r.to_date.isoformat()}
        for r in records], indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def load_leave(folder: Path | None = None) -> list[LeaveRecord]:
    target = _folder(folder) / LEAVE_FILE
    if not target.exists():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for item in raw if isinstance(raw, list) else []:
        start, end = _day(str(item.get("from_date", ""))), _day(str(item.get("to_date", "")))
        user = str(item.get("user", ""))
        if not user or start is None or end is None:
            continue
        out.append(LeaveRecord(user=user,
                               leave_type=str(item.get("leave_type", "")),
                               from_date=start, to_date=end))
    return out
