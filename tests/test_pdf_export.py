"""The PDF export: what goes on the page, and how the pages break."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from rmx.core.metrics import person_metrics, roll_up
from rmx.gui.pdf_export import (Row, Cell, build_rows, choose_layout,
                                legend_parts, paginate, total_units)


def person(username, department, burned=100.0, planned=50.0):
    return person_metrics(
        username=username, display_name=username.title(),
        department=department, team="T", available_capacity=119.0,
        logged_hours=burned, burned_hours=burned, planned_hours=planned,
        sprinted_hours=burned * 0.7, non_sprinted_hours=burned * 0.3)


def matrix(departments: dict[str, int]):
    groups = [roll_up(name, [person(f"{name[:3]}{i}", name) for i in range(n)])
              for name, n in departments.items()]
    everyone = [m for g in groups for m in g.members]
    return SimpleNamespace(departments=groups,
                           company=roll_up("All", everyone))


class TestWhatIsPrinted:
    def test_every_person_is_listed_under_their_department(self):
        rows = build_rows(matrix({"SQA": 3, "Development": 2}))
        kinds = [r.kind for r in rows]
        assert kinds == ["department", "person", "person", "person",
                         "department", "person", "person", "company"]

    def test_only_the_matrix_people_are_printed(self):
        # The matrix already excludes whoever is unticked on the Roster tab.
        rows = build_rows(matrix({"SQA": 2}))
        names = {r.cells[0].text for r in rows if r.kind == "person"}
        assert names == {"Sqa0", "Sqa1"}

    def test_every_row_has_every_column(self):
        from rmx.gui.labels import COLUMNS
        for row in build_rows(matrix({"SQA": 2})):
            assert len(row.cells) == len(COLUMNS)

    def test_cells_use_the_grid_formatting(self):
        rows = build_rows(matrix({"SQA": 1}))
        assert rows[1].cells[2].text == "100.0h"   # Hours Burned

    def test_a_department_heading_says_how_many_people(self):
        rows = build_rows(matrix({"SQA": 1, "Dev": 3}))
        assert rows[0].sub.startswith("1 person ")
        assert rows[2].sub.startswith("3 people ")

    def test_the_legend_states_the_real_thresholds(self):
        text = " ".join(t for _, t in legend_parts())
        assert "under 80%" in text and "under 70%" in text and "over 110%" in text


def rows_of(kinds):
    out, dept = [], ""
    for i, kind in enumerate(kinds):
        if kind == "department":
            dept = f"D{i}"
            out.append(Row(kind, (Cell(dept),), sub="n people"))
        else:
            out.append(Row(kind, (Cell(f"p{i}"),), department=dept))
    return out


class TestPageBreaks:
    def test_a_department_heading_is_never_last_on_a_page(self):
        rows = rows_of(["department"] + ["person"] * 5 + ["department"]
                       + ["person"] * 5)
        for page in paginate(rows, capacity=7.5):
            assert page[-1].kind != "department"

    def test_a_page_opening_mid_department_says_continued(self):
        rows = rows_of(["department"] + ["person"] * 12)
        pages = paginate(rows, capacity=8)
        assert len(pages) == 2
        assert pages[1][0].kind == "continued"
        assert pages[1][0].cells[0].text == "D0 (continued)"

    def test_no_page_is_over_capacity(self):
        rows = rows_of((["department"] + ["person"] * 9) * 5)
        for page in paginate(rows, capacity=20):
            assert total_units(page) <= 20

    def test_nothing_is_lost_across_pages(self):
        rows = rows_of((["department"] + ["person"] * 9) * 5)
        printed = [r for p in paginate(rows, 20) for r in p
                   if r.kind != "continued"]
        assert printed == rows


class TestHowManyPages:
    BODY_IN = 6.6   # Letter landscape minus title, header and footer

    def test_a_small_team_fits_one_page_at_full_size(self):
        capacity, height = choose_layout(20, self.BODY_IN)
        assert capacity >= 22 and height == pytest.approx(0.235)

    def test_the_real_45_row_matrix_takes_two_readable_pages(self):
        capacity, height = choose_layout(50, self.BODY_IN)
        assert 2 * capacity >= 52
        assert height >= 0.165          # 7pt or larger

    def test_a_huge_roster_uses_more_pages_rather_than_tiny_text(self):
        capacity, height = choose_layout(200, self.BODY_IN)
        assert height >= 0.165


class TestTheRealFile:
    def test_it_writes_a_letter_landscape_pdf_with_every_name(self, tmp_path):
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance() or QGuiApplication([])
        from PySide6.QtPdf import QPdfDocument

        from rmx.gui.pdf_export import export_pdf
        m = matrix({"SQA": 4, "Development": 6})
        path = str(tmp_path / "m.pdf")
        pages = export_pdf(path, m, "September 2026", "9.9.9")

        doc = QPdfDocument()
        doc.load(path)
        assert doc.pageCount() == pages == 1
        size = doc.pagePointSize(0)
        assert (round(size.width()), round(size.height())) == (792, 612)
        text = doc.getAllText(0).text()
        for row in build_rows(m):
            assert row.cells[0].text in text
        assert "Page 1 of 1" in text and "v9.9.9" in text
        del app
