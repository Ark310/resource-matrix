"""The drill-down tabs: what a person's planned and burned hours are made of.

Both tabs end with a reconciliation line. That line is the point of them: the
portal de-duplicates these detail lists but not the totals it publishes, so for
some people the rows genuinely cannot reproduce the figure in the grid. Saying
so is better than showing a total that quietly contradicts the row above.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from rmx.data.details import (allocations_in, burned_in, burned_is_datable,
                              parse_allocation_detail, parse_burned_detail,
                              reconcile)
from rmx.gui import palette
from rmx.gui.labels import format_hours

RIGHT = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def _heading(text: str, sub: str) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(12, 10, 12, 8)
    layout.setSpacing(2)

    title = QLabel(text)
    font = title.font()
    font.setPointSize(font.pointSize() + 2)
    font.setBold(True)
    title.setFont(font)
    title.setStyleSheet(f"color: {palette.BRAND_DEEP};")

    caption = QLabel(sub)
    caption.setWordWrap(True)
    caption.setStyleSheet(f"color: {palette.MUTED};")

    layout.addWidget(title)
    layout.addWidget(caption)
    return box


def _footer(note: str, complete: bool) -> QLabel:
    label = QLabel(note)
    label.setWordWrap(True)
    colour = palette.CALM_FG if complete else palette.WARN_FG
    background = palette.CALM_BG if complete else palette.WARN_BG
    label.setStyleSheet(
        f"color: {colour}; background: {background};"
        f" padding: 8px 12px; border-top: 1px solid {palette.LINE};")
    return label


def _tree(headers: list[str]) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setHeaderLabels(headers)
    tree.setRootIsDecorated(False)
    tree.setAlternatingRowColors(True)
    tree.setSortingEnabled(True)
    return tree


class SprintPlanTab(QWidget):
    """Every ticket a person was committed to, and for how many hours."""

    def __init__(self, person, allocation_detail: str, parent=None,
                 period_start=None, period_end=None):
        super().__init__(parent)
        # The portal's detail column is not scoped to the row's month even
        # though the figure beside it is. Unclipped, this listed a year of
        # tickets under a one-month heading.
        entries = allocations_in(parse_allocation_detail(allocation_detail),
                                 period_start, period_end)
        itemised = sum(e.hours for e in entries)
        check = reconcile(itemised=itemised, reported=person.planned_hours)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(_heading(
            f"Hours planned in sprints — {person.display_name}",
            "Each row is one commitment made on the portal's resource sheet. "
            "The dates are as recorded; many are entered as a single day, so "
            "they show when work was booked rather than how long it ran."))

        tree = _tree(["Ticket", "Hours planned", "From", "To", "Recorded as"])
        for entry in sorted(entries, key=lambda e: -e.hours):
            item = QTreeWidgetItem([
                entry.ticket,
                format_hours(entry.hours),
                entry.start.isoformat() if entry.start else "—",
                entry.end.isoformat() if entry.end else "—",
                "Single day" if entry.is_single_day else "Date range",
            ])
            item.setTextAlignment(1, RIGHT)
            if entry.hours < 0:
                item.setForeground(1, QColor(palette.BEHIND))
                item.setText(4, "Correction")
            tree.addTopLevelItem(item)

        if not entries:
            tree.addTopLevelItem(QTreeWidgetItem(
                ["—", "No sprint plan recorded for this person", "", "", ""]))

        layout.addWidget(tree)
        layout.addWidget(_footer(
            f"Grid shows {format_hours(person.planned_hours)}. "
            f"Rows above add up to {format_hours(itemised)}. {check.note}",
            check.complete))
        for i in range(5):
            tree.resizeColumnToContents(i)


def _when(entry) -> str:
    """When this ticket was worked on, in words a reader needs no key for."""
    if entry.first_burn is None or entry.last_burn is None:
        return "not recorded"
    if entry.first_burn == entry.last_burn:
        return f"{entry.first_burn:%d %b %Y}"
    return f"{entry.first_burn:%d %b} to {entry.last_burn:%d %b %Y}"


class BurnedHoursTab(QWidget):
    """Every ticket a person burned hours against, and whether it was planned."""

    def __init__(self, person, burned_detail: str, parent=None,
                 period_start=None, period_end=None):
        super().__init__(parent)
        # Older exports print no dates against a burned ticket, and the list
        # itself spans the whole rolling year, so it cannot be clipped to the
        # month on screen. The footer says so rather than presenting a year of
        # tickets as though it were the month. The corrected report now dates
        # every row, and then the list IS narrowed.
        found = parse_burned_detail(burned_detail)
        self._undatable = period_start is not None and not burned_is_datable(found)
        entries = burned_in(found, period_start, period_end)
        itemised = sum(e.hours for e in entries)
        check = reconcile(itemised=itemised, reported=person.burned_hours)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(_heading(
            f"Hours burned by ticket — {person.display_name}",
            "Each row is one ticket this person spent time on. The last column "
            "says whether that ticket was part of a sprint; anything marked "
            "'Not in any sprint' is unplanned work."))

        tree = _tree(["Ticket", "Hours burned", "Was it planned?",
                      "Days worked on", "Description"])
        for entry in sorted(entries, key=lambda e: -e.hours):
            item = QTreeWidgetItem([
                entry.ticket,
                format_hours(entry.hours),
                entry.plan_label,
                _when(entry),
                entry.description,
            ])
            item.setTextAlignment(1, RIGHT)
            if not entry.sprinted:
                item.setBackground(2, QColor(palette.WARN_BG))
                item.setForeground(2, QColor(palette.WARN_FG))
            tree.addTopLevelItem(item)

        if not entries:
            tree.addTopLevelItem(QTreeWidgetItem(
                ["—", "No hours burned in this period", "", "", ""]))

        layout.addWidget(tree)
        note = check.note
        if self._undatable and not check.complete:
            note = ("The portal does not date these rows, so this list covers "
                    "every month in the export rather than the one on screen. "
                    "The grid figure above is the correct month total.")
        layout.addWidget(_footer(
            f"Grid shows {format_hours(person.burned_hours)}. "
            f"Rows above add up to {format_hours(itemised)}. {note}",
            check.complete))
        for i in range(4):
            tree.resizeColumnToContents(i)
