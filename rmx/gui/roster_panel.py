"""Choose who the report covers: a checkbox tree grouped by department.

Two rules, both taken from hard experience in the Weekly Time Reports app.

The tree holds no selection truth of its own. Every toggle writes straight to
the roster entries and every repaint reads them back. A second copy of the
selection is exactly how a window and the report it produces come to disagree
about who was in the run.

Filtering is a VIEW concern. Someone hidden by the filter box stays selected.
Dropping a person from the report because a search box had text in it would be
invisible data loss, and this report decides how loaded real people look.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from rmx.gui import palette
from rmx.store.roster import RosterEntry

USERNAME_ROLE = int(Qt.ItemDataRole.UserRole) + 10
CHECKED = Qt.CheckState.Checked
UNCHECKED = Qt.CheckState.Unchecked
PARTIAL = Qt.CheckState.PartiallyChecked


class RosterPanel(QWidget):
    """Department-grouped checkboxes, with type-to-filter."""

    selection_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: list[RosterEntry] = []
        self._applying = False      # guards against itemChanged recursion

        self.summary = QLabel("")
        self.summary.setStyleSheet(
            f"color: {palette.MUTED}; padding: 10px 14px 4px 14px;")
        self.summary.setWordWrap(True)

        self.filter_box = QLineEdit()
        self.filter_box.setPlaceholderText("Filter by name or department…")
        self.filter_box.textChanged.connect(self._repaint)

        select_all = QPushButton("Select all")
        select_none = QPushButton("Select none")
        select_all.clicked.connect(lambda: self._set_all(True))
        select_none.clicked.connect(lambda: self._set_all(False))

        controls = QWidget()
        row = QHBoxLayout(controls)
        row.setContentsMargins(14, 0, 14, 8)
        row.setSpacing(8)
        row.addWidget(self.filter_box, 1)
        row.addWidget(select_all)
        row.addWidget(select_none)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Department / person", "Selected"])
        self.tree.setAlternatingRowColors(True)
        header = self.tree.header()
        # Column 0 takes the remaining width and column 1 only what it needs.
        # Split evenly, column 0 collapses to checkbox width and the names —
        # the entire point of the tree — become invisible.
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(False)
        self.tree.itemChanged.connect(self._on_item_changed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.summary)
        layout.addWidget(controls)
        layout.addWidget(self.tree, 1)

    # ----------------------------------------------------------------- state

    def set_entries(self, entries: list[RosterEntry]) -> None:
        self._entries = entries
        self._repaint()

    @property
    def entries(self) -> list[RosterEntry]:
        return self._entries

    def _matches(self, entry: RosterEntry) -> bool:
        needle = self.filter_box.text().strip().lower()
        if not needle:
            return True
        return (needle in entry.display_name.lower()
                or needle in entry.department.lower()
                or needle in entry.username.lower())

    def _set_all(self, selected: bool) -> None:
        """Apply to the VISIBLE rows only, so a filtered view is honest.

        "Select none" while filtered to one department should clear that
        department, not everybody — the button acts on what is in front of you.
        """
        for index, entry in enumerate(self._entries):
            if self._matches(entry):
                self._entries[index] = RosterEntry(
                    entry.username, entry.display_name, entry.department,
                    selected, entry.absent)
        self._repaint()
        self.selection_changed.emit()

    # ------------------------------------------------------------- rendering

    def _repaint(self) -> None:
        self._applying = True
        try:
            self.tree.clear()
            by_department: dict[str, list[RosterEntry]] = {}
            for entry in self._entries:
                if self._matches(entry):
                    by_department.setdefault(
                        entry.department or "No department recorded",
                        []).append(entry)

            for department in sorted(by_department):
                members = sorted(by_department[department],
                                 key=lambda e: e.display_name.lower())
                parent = QTreeWidgetItem([department, ""])
                font = parent.font(0)
                font.setBold(True)
                parent.setFont(0, font)
                parent.setFlags(parent.flags()
                                | Qt.ItemFlag.ItemIsUserCheckable)

                picked = sum(1 for m in members if m.selected)
                parent.setText(1, f"{picked} of {len(members)}")
                parent.setCheckState(0, CHECKED if picked == len(members)
                                     else UNCHECKED if picked == 0 else PARTIAL)

                for member in members:
                    label = member.display_name
                    if member.absent:
                        label += "   (no longer on the portal)"
                    child = QTreeWidgetItem([label, ""])
                    child.setFlags(child.flags()
                                   | Qt.ItemFlag.ItemIsUserCheckable)
                    child.setCheckState(0, CHECKED if member.selected
                                        else UNCHECKED)
                    child.setData(0, USERNAME_ROLE, member.username)
                    child.setToolTip(0, f"{member.display_name} "
                                        f"({member.username}) · "
                                        f"{member.department or 'no department'}")
                    if member.absent:
                        child.setForeground(0, Qt.GlobalColor.gray)
                    parent.addChild(child)

                self.tree.addTopLevelItem(parent)
                parent.setExpanded(True)
        finally:
            self._applying = False
        self._update_summary()

    def _update_summary(self) -> None:
        total = len(self._entries)
        picked = sum(1 for e in self._entries if e.selected)
        absent = sum(1 for e in self._entries if e.absent)
        text = (f"The report covers {picked} of {total} people. "
                f"Unticking someone removes them from every figure, including "
                f"the department and company totals.")
        if absent:
            text += (f" {absent} are still listed here but no longer appear on "
                     f"the portal; they are kept so your choice is not lost.")
        if self.filter_box.text().strip():
            text += " Filtering only hides rows - it never changes a tick."
        self.summary.setText(text)

    # -------------------------------------------------------------- toggling

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._applying or column != 0:
            return
        username = item.data(0, USERNAME_ROLE)
        wanted = item.checkState(0) == CHECKED

        if username:
            self._apply({username}, wanted)
        else:
            names = {item.child(i).data(0, USERNAME_ROLE)
                     for i in range(item.childCount())}
            self._apply({n for n in names if n}, wanted)

        self._repaint()
        self.selection_changed.emit()

    def _apply(self, usernames: set[str], selected: bool) -> None:
        for index, entry in enumerate(self._entries):
            if entry.username in usernames:
                self._entries[index] = RosterEntry(
                    entry.username, entry.display_name, entry.department,
                    selected, entry.absent)
