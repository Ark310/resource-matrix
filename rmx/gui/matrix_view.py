"""The matrix grid: departments that expand into people.

The colour system is deliberately thin, because this is a 57-row, 10-column
numeric grid and the failure mode is plaid. Three rules:

  1. Colour lives in the TEXT, never in a cell fill. Ten columns of tinted
     backgrounds fight each other and the row striping underneath.
  2. Only exceptions are coloured. There is no "on track" colour: a value in the
     expected range stays in plain ink, so the eye lands on the few that are
     not. A red/amber/green light would paint most of the grid.
  3. Each colour means exactly one thing. Red and amber appear only in the two
     banded ratio columns; link blue appears only in the two columns that open
     a drill-down. They never overlap, so no cell carries two meanings.

Department rows are marked by weight and a left edge, not by a background fill —
an earlier fill painted over the band colours in the same row and erased them.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

from rmx.gui import palette
from rmx.gui.labels import (COLUMNS, Band, band_for, format_hours, header_text,
                            format_percent, format_percent_short)

ROLE_PERSON = int(Qt.ItemDataRole.UserRole) + 1
ROLE_COLUMN = int(Qt.ItemDataRole.UserRole) + 2

RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

# Exceptions only. Band.ON_TRACK is deliberately absent: the model still knows a
# value is on track, and the view chooses not to say so in colour.
BAND_INK = {
    Band.BEHIND: palette.BEHIND,
    Band.OVER: palette.OVER,
}

# Columns whose value opens a drill-down tab when clicked.
CLICKABLE = ("planned_hours", "burned_hours")

EDGE_MARKER = "▏ "

# A numeric cell holds about eight characters. Giving it only that much is
# what keeps all ten columns on screen at once.
NUMBER_COLUMN_WIDTH = 142


def _tabular(font: QFont) -> QFont:
    """Ask for tabular figures so digits line up in a column.

    Proportional digits make a column of numbers visibly ragged — a '1' is
    narrower than an '8', so 111.0h and 888.0h end at different places despite
    being right-aligned.

    Qt exposes the OpenType feature from 6.7, but the overload wants a
    QFont.Tag rather than a plain string and raises ValueError on one. Older
    builds have no setFeature at all. Every one of those is a cosmetic
    shortfall, never a reason to fail to draw the grid — so all of them fall
    back to plain right-alignment, which carries most of the benefit anyway.
    """
    try:
        font.setFeature(QFont.Tag("tnum"), 1)
    except (AttributeError, TypeError, ValueError):
        pass
    return font


class MatrixView(QTreeWidget):
    """Departments at the top level, their people underneath."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(len(COLUMNS))
        self.setHeaderLabels([header_text(c) for c in COLUMNS])
        self.setAlternatingRowColors(True)
        self.setUniformRowHeights(False)
        self.setExpandsOnDoubleClick(True)
        self.setIndentation(16)
        self.setRootIsDecorated(True)

        self.setFont(_tabular(self.font()))
        self.header().setDefaultAlignment(LEFT)
        self.header().setFont(QFont("Segoe UI", 8))
        self.header().setFixedHeight(46)

        self.setStyleSheet(f"""
            QTreeWidget {{
                background: {palette.PAPER};
                alternate-background-color: {palette.ROW_ALT};
                color: {palette.INK};
                border: none;
                outline: none;
                selection-background-color: #dce9f5;
                selection-color: {palette.INK};
            }}
            QTreeWidget::item {{
                padding: 5px 8px;
                border-bottom: 1px solid {palette.LINE};
            }}
            QHeaderView::section {{
                background: {palette.PANEL};
                color: {palette.MUTED};
                padding: 6px 8px;
                border: none;
                border-bottom: 2px solid {palette.LINE};
                border-right: 1px solid {palette.LINE};
            }}
        """)

        for index, col in enumerate(COLUMNS):
            self.headerItem().setToolTip(index, col.tooltip)

    # ------------------------------------------------------------ rendering

    def show_matrix(self, matrix, rows_by_user: dict) -> None:
        """Rebuild the grid from a Matrix, leaving departments collapsed."""
        self.clear()
        for department in matrix.departments:
            parent = self._group_item(department)
            self.addTopLevelItem(parent)
            for person in department.members:
                parent.addChild(self._person_item(person))
        self.addTopLevelItem(self._group_item(matrix.company, company=True))

        self._size_columns()

    def _size_columns(self) -> None:
        """Fixed widths for the numbers, the remainder to the name.

        Sizing to contents put column 0 at roughly 640px and pushed six of the
        ten columns off screen, because "contents" includes the header text and
        the department labels are long. A numeric column only ever holds about
        eight characters, so it is given exactly the width that needs and no
        more, and the name column absorbs whatever is left.
        """
        from PySide6.QtWidgets import QHeaderView

        header = self.header()
        # Qt stretches the LAST section by default, which silently overrode the
        # stretch below and left department names truncated while Unplanned
        # Share sprawled across the spare width.
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for index in range(1, len(COLUMNS)):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Fixed)
            self.setColumnWidth(index, NUMBER_COLUMN_WIDTH)

    def _group_item(self, record, company: bool = False) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        if company:
            name = f"{EDGE_MARKER}All departments — {record.headcount} people"
        else:
            name = (f"{EDGE_MARKER}{record.name} — {record.headcount} people, "
                    f"{record.members_with_plan} with a sprint plan")
        item.setText(0, name)
        item.setToolTip(0, f"{record.without_sprint_plan} of {record.headcount} "
                           f"people here have no sprint plan recorded.")
        self._fill(item, record, strong=True)

        for index in range(len(COLUMNS)):
            item.setForeground(index, QBrush(QColor(palette.BRAND_DEEP))
                               if index == 0 else item.foreground(index))
        return item

    def _person_item(self, person) -> QTreeWidgetItem:
        item = QTreeWidgetItem()
        # Full name only. A username is a login, not a person, and a manager
        # reading this should never have to translate "m.sage" in their
        # head. It stays in the tooltip, where it helps rather than intrudes.
        item.setText(0, person.display_name)
        item.setToolTip(
            0,
            f"{person.display_name} ({person.username})\n"
            f"{person.department} · {person.team or 'no team'}")
        item.setData(0, ROLE_PERSON, person.username)
        self._fill(item, person)
        return item

    def _fill(self, item: QTreeWidgetItem, record, strong: bool = False) -> None:
        clickable = getattr(record, "username", None) is not None

        for index, col in enumerate(COLUMNS):
            if col.key == "name":
                item.setFont(0, self._font(bold=strong))
                continue

            value = getattr(record, col.key, None)
            item.setTextAlignment(index, RIGHT)
            item.setData(index, ROLE_COLUMN, col.key)
            item.setFont(index, self._font(bold=strong))

            if col.kind == "percent":
                item.setText(index, format_percent_short(value, col.key))
                item.setToolTip(index, self._ratio_tip(col, value))
            else:
                item.setText(index, format_hours(value or 0.0))
                item.setToolTip(index, col.tooltip)

            if value is None:
                item.setForeground(index, QBrush(QColor(palette.MUTED)))
                item.setFont(index, self._font(bold=strong, italic=True))
                continue

            ink = BAND_INK.get(band_for(col.key, value))
            if ink is None and clickable and col.key in CLICKABLE:
                ink = palette.LINK
                item.setToolTip(
                    index, col.tooltip + "\n\nClick this number to open the "
                                         "full breakdown in its own tab.")
            item.setForeground(index, QBrush(QColor(ink or palette.INK)))

    def _ratio_tip(self, col, value) -> str:
        """The full sentence the cell no longer has room for."""
        if value is None:
            return f"{col.tooltip}\n\n{col.blank_meaning}."
        band = band_for(col.key, value)
        if band is Band.BEHIND:
            return f"{col.tooltip}\n\nBelow the expected range."
        if band is Band.OVER:
            return f"{col.tooltip}\n\nAbove the expected range."
        return col.tooltip

    def _font(self, bold: bool = False, italic: bool = False) -> QFont:
        font = QFont(self.font())
        font.setBold(bold)
        font.setItalic(italic)
        return _tabular(font)
