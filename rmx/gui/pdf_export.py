"""The matrix as a PDF: Letter landscape, every department fully expanded.

Only what the grid holds is printed, so people and departments left unticked
on the Roster tab never reach the page. Cell text and colours come from the
same functions the grid uses (rmx/gui/labels.py), so the PDF cannot say
something the screen does not.

Layout rules, in order of priority:
  1. Every row and every column is on the page - nothing is clipped.
  2. One page when the rows fit at a comfortable size, otherwise two; more
     only when two would push the text below 7pt.
  3. The column header repeats on every page, a department heading is never
     left alone at the foot of a page, a department that carries over says
     "(continued)", and each page says "Page x of y".
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QPageLayout,
                           QPageSize, QPainter, QPdfWriter, QPen)

from rmx.gui import palette
from rmx.gui.labels import (ACCURACY_FLAG_BELOW, BEHIND_BELOW, COLUMNS,
                            OVER_ABOVE, Band, band_for, format_hours,
                            format_percent_short)

DPI = 300
MARGIN_IN = 0.4
COMFORTABLE_ROW_IN = 0.235   # 9pt text with air around it
ONE_PAGE_MIN_ROW_IN = 0.2    # about 8pt: the smallest a single page may use
SMALLEST_ROW_IN = 0.165      # 7pt text; below this is not easy to read
FONT_TO_ROW = 0.52           # point size as a share of row height in points
MIN_PT, MAX_PT = 7.0, 9.0
HEADING_UNITS = 1.5          # a department row carries a second, small line
NUMBER_FLOOR_IN = 0.8        # keeps every wrapped header to about three lines

BAND_INK = {Band.BEHIND: palette.BEHIND, Band.OVER: palette.OVER}
DEPARTMENT_FILL = "#eaf1f8"
COMPANY_FILL = "#dde8f3"


@dataclass(frozen=True)
class Cell:
    text: str
    ink: str = palette.INK
    italic: bool = False


@dataclass(frozen=True)
class Row:
    kind: str                  # "department", "person", "company", "continued"
    cells: tuple[Cell, ...]
    sub: str = ""              # the department row's small second line
    department: str = ""       # which department a person row belongs to

    @property
    def units(self) -> float:
        return HEADING_UNITS if self.sub else 1.0


def _cells(record, name: str) -> tuple[Cell, ...]:
    """One row's cells, formatted exactly as the grid formats them."""
    out = [Cell(name)]
    for col in COLUMNS[1:]:
        value = getattr(record, col.key, None)
        if col.kind == "percent":
            text = format_percent_short(value, col.key)
        else:
            text = format_hours(value or 0.0)
        if value is None:
            out.append(Cell(text, palette.MUTED, italic=True))
            continue
        ink = BAND_INK.get(band_for(col.key, value), palette.INK)
        out.append(Cell(text, ink))
    return tuple(out)


def build_rows(matrix) -> list[Row]:
    """Departments, each followed by all its people, then the company total."""
    rows: list[Row] = []
    for department in matrix.departments:
        people = department.headcount
        rows.append(Row(
            "department", _cells(department, department.name),
            sub=(f"{people} {'person' if people == 1 else 'people'} · "
                 f"{department.members_with_plan} with a sprint plan")))
        for person in department.members:
            rows.append(Row("person", _cells(person, person.display_name),
                            department=department.name))
    rows.append(Row("company", _cells(
        matrix.company, f"All departments — {matrix.company.headcount} people")))
    return rows


def legend_parts() -> list[tuple[str, str]]:
    """(colour, text) pieces of the one-line key, built from the real rules."""
    return [
        (palette.MUTED, "Key:"),
        (palette.BEHIND, f"Red = behind: Utilisation or Load under "
                         f"{BEHIND_BELOW:.0f}%, Sprint Accuracy under "
                         f"{ACCURACY_FLAG_BELOW:.0f}%."),
        (palette.OVER, f"Amber = above: Utilisation or Load over "
                       f"{OVER_ABOVE:.0f}%."),
        (palette.MUTED, "Grey italic = no figure; the cell says why."),
    ]


def paginate(rows: list[Row], capacity: float) -> list[list[Row]]:
    """Split rows into pages of at most `capacity` units.

    A department heading never sits alone at the foot of a page, and a page
    that opens partway through a department starts with "(continued)".
    """
    pages: list[list[Row]] = [[]]
    used = 0.0
    for index, row in enumerate(rows):
        following = rows[index + 1].units if index + 1 < len(rows) else 0.0
        heading_alone = (row.kind == "department" and following
                         and used + row.units + following > capacity)
        if pages[-1] and (used + row.units > capacity or heading_alone):
            pages.append([])
            used = 0.0
            if row.kind == "person":
                note = Row("continued", (Cell(f"{row.department} (continued)"),))
                pages[-1].append(note)
                used += note.units
        pages[-1].append(row)
        used += row.units
    return pages


def total_units(rows: list[Row]) -> float:
    return sum(r.units for r in rows)


def choose_layout(units: float, body_height_in: float) -> tuple[float, float]:
    """(units per page, row height in inches): one page if it reads well,
    else two, else as many as keep the text at 7pt or more."""
    # Headroom for the page-break rules, which can each cost a row.
    need = units + 2
    pages = 1
    while True:
        height = min(COMFORTABLE_ROW_IN, body_height_in / math.ceil(need / pages))
        if height >= (ONE_PAGE_MIN_ROW_IN if pages == 1 else SMALLEST_ROW_IN):
            return body_height_in / height, height
        pages += 1


def export_pdf(path: str, matrix, period_label: str, version: str,
               generated: datetime | None = None) -> int:
    """Write the PDF and return how many pages it has."""
    generated = generated or datetime.now()
    rows = build_rows(matrix)

    writer = QPdfWriter(path)
    writer.setResolution(DPI)
    writer.setTitle(f"Resource Matrix — {period_label}")
    writer.setCreator(f"Contoso Resource Matrix v{version}")
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.Letter), QPageLayout.Orientation.Landscape,
        QMarginsF(MARGIN_IN, MARGIN_IN, MARGIN_IN, MARGIN_IN),
        QPageLayout.Unit.Inch))

    painter = QPainter(writer)
    try:
        return _draw(painter, writer, rows, period_label, version, generated,
                     matrix)
    finally:
        painter.end()


def _font(pt: float, bold: bool = False, italic: bool = False) -> QFont:
    font = QFont("Segoe UI")
    font.setPointSizeF(pt)
    font.setBold(bold)
    font.setItalic(italic)
    return font


def _column_widths(rows, writer, width, pad, inch) -> list[float]:
    """Name column as wide as its longest name; each number column as wide as
    its own widest value, with a floor; any spare width goes to the numbers.
    Measured at the largest size the text can be drawn at."""
    bold = QFontMetricsF(_font(MAX_PT, bold=True), writer)
    italic = QFontMetricsF(_font(MAX_PT, bold=True, italic=True), writer)
    numeric = [max(NUMBER_FLOOR_IN * inch,
                   max(italic.horizontalAdvance(r.cells[i].text) for r in rows
                       if len(r.cells) > i) + 2 * pad)
               for i in range(1, len(COLUMNS))]
    widest_name = max(bold.horizontalAdvance(r.cells[0].text) for r in rows) \
        + 5 * pad
    name_w = min(widest_name, width - sum(numeric))
    spare = (width - name_w - sum(numeric)) / len(numeric)
    return [name_w] + [w + spare for w in numeric]


def _draw(painter, writer, rows, period_label, version, generated,
          matrix) -> int:
    inch = float(DPI)
    page = writer.pageLayout().paintRectPixels(DPI)
    width, height = float(page.width()), float(page.height())
    pad = 0.06 * inch

    title_h = 0.62 * inch
    footer_h = 0.34 * inch
    header_font = _font(7.2, bold=True)
    widths = _column_widths(rows, writer, width, pad, inch)

    hfm = QFontMetricsF(header_font, writer)
    header_h = max(
        hfm.boundingRect(QRectF(0, 0, w - 2 * pad, 10 * inch),
                         int(Qt.TextFlag.TextWordWrap), _header_label(c)).height()
        for w, c in zip(widths, COLUMNS)) + 2 * pad

    body_h_in = (height - title_h - header_h - footer_h) / inch
    capacity, row_h_in = choose_layout(total_units(rows), body_h_in)
    row_h = row_h_in * inch
    pt = max(MIN_PT, min(MAX_PT, row_h_in * 72 * FONT_TO_ROW))
    pages = paginate(rows, capacity)

    for number, page_rows in enumerate(pages, start=1):
        if number > 1:
            writer.newPage()
        _title(painter, width, title_h, period_label, version, generated,
               matrix)
        y = title_h
        _header(painter, widths, y, header_h, header_font, pad)
        y += header_h
        stripe = 0
        for row in page_rows:
            h = row_h * row.units
            _row(painter, row, widths, y, h, pt, pad, stripe)
            stripe = stripe + 1 if row.kind == "person" else 0
            y += h
        _footer(painter, width, height - footer_h, footer_h, number,
                len(pages), inch)
    return len(pages)


def _title(painter, width, height, period_label, version, generated,
           matrix) -> None:
    painter.setPen(QColor(palette.BRAND_DEEP))
    painter.setFont(_font(14, bold=True))
    painter.drawText(QRectF(0, 0, width * 0.62, height * 0.55),
                     int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
                     "Contoso Resource Matrix")
    painter.setPen(QColor(palette.INK))
    painter.setFont(_font(10))
    painter.drawText(QRectF(0, height * 0.55, width * 0.62, height * 0.4),
                     int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                     f"{period_label}  ·  {matrix.company.headcount} people")
    painter.setPen(QColor(palette.MUTED))
    painter.setFont(_font(8.5))
    painter.drawText(QRectF(width * 0.5, 0, width * 0.5, height * 0.9),
                     int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom),
                     f"Generated {generated:%d %b %Y %H:%M}  ·  v{version}")


def _header_label(col) -> str:
    """The grid's "Title = calculation", with "=" starting the second line so
    a wrapped title never leaves it stranded. The first column says only what
    it is: in the PDF every department is already expanded."""
    if col.kind == "text":
        return col.heading
    return f"{col.heading}\n= {col.sub_label}"


def _header(painter, widths, y, height, font, pad) -> None:
    painter.fillRect(QRectF(0, y, sum(widths), height), QColor(palette.PANEL))
    painter.setFont(font)
    painter.setPen(QColor(palette.MUTED))
    x = 0.0
    for w, col in zip(widths, COLUMNS):
        align = (Qt.AlignmentFlag.AlignLeft if col.kind == "text"
                 else Qt.AlignmentFlag.AlignRight)
        painter.drawText(QRectF(x + pad, y + pad, w - 2 * pad, height - 2 * pad),
                         int(align | Qt.AlignmentFlag.AlignBottom
                             | Qt.TextFlag.TextWordWrap), _header_label(col))
        x += w
    painter.setPen(QPen(QColor(palette.LINE), 4))
    painter.drawLine(0, int(y + height), int(sum(widths)), int(y + height))


def _row(painter, row, widths, y, height, pt, pad, stripe) -> None:
    full = QRectF(0, y, sum(widths), height)
    if row.kind == "department":
        painter.fillRect(full, QColor(DEPARTMENT_FILL))
    elif row.kind == "company":
        painter.fillRect(full, QColor(COMPANY_FILL))
    elif row.kind == "person" and stripe % 2:
        painter.fillRect(full, QColor(palette.ROW_ALT))

    if row.kind == "continued":
        painter.setFont(_font(pt, italic=True))
        painter.setPen(QColor(palette.MUTED))
        painter.drawText(QRectF(pad, y, sum(widths) - 2 * pad, height),
                         int(Qt.AlignmentFlag.AlignLeft
                             | Qt.AlignmentFlag.AlignVCenter), row.cells[0].text)
        return

    strong = row.kind in ("department", "company")
    x = 0.0
    for i, (w, cell) in enumerate(zip(widths, row.cells)):
        painter.setFont(_font(pt, bold=strong, italic=cell.italic))
        painter.setPen(QColor(palette.BRAND_DEEP if i == 0 and strong
                              else cell.ink))
        indent = pad * 3 if i == 0 and row.kind == "person" else pad
        box = QRectF(x + indent, y, w - indent - pad, height)
        if i == 0:
            fm = QFontMetricsF(painter.font(), painter.device())
            text = fm.elidedText(cell.text, Qt.TextElideMode.ElideRight,
                                 box.width())
            if row.sub:
                top = QRectF(box.x(), y, box.width(), height * 0.62)
                painter.drawText(top, int(Qt.AlignmentFlag.AlignLeft
                                          | Qt.AlignmentFlag.AlignBottom), text)
                painter.setFont(_font(max(MIN_PT - 0.5, pt - 1.6)))
                painter.setPen(QColor(palette.MUTED))
                bottom = QRectF(box.x(), y + height * 0.6, box.width(),
                                height * 0.4)
                painter.drawText(bottom, int(Qt.AlignmentFlag.AlignLeft
                                             | Qt.AlignmentFlag.AlignTop),
                                 row.sub)
            else:
                painter.drawText(box, int(Qt.AlignmentFlag.AlignLeft
                                          | Qt.AlignmentFlag.AlignVCenter), text)
        else:
            painter.drawText(box, int(Qt.AlignmentFlag.AlignRight
                                      | Qt.AlignmentFlag.AlignVCenter), cell.text)
        x += w
    painter.setPen(QPen(QColor(palette.LINE), 2))
    painter.drawLine(0, int(y + height), int(sum(widths)), int(y + height))


def _footer(painter, width, y, height, number, total, inch) -> None:
    x = 0.0
    for colour, text in legend_parts():
        font = _font(7.5, bold=colour in (palette.BEHIND, palette.OVER))
        painter.setFont(font)
        painter.setPen(QColor(colour))
        fm = QFontMetricsF(font, painter.device())
        painter.drawText(QRectF(x, y, width, height),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         text)
        x += fm.horizontalAdvance(text) + 0.14 * inch
    painter.setFont(_font(8))
    painter.setPen(QColor(palette.MUTED))
    painter.drawText(QRectF(0, y, width, height),
                     int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                     f"Page {number} of {total}")
