"""The main window: filters, the matrix, and the drill-down tabs.

One honesty rule shapes this file. The CSV exports the portal produces are a
snapshot of ONE period -- the resource sheet knows only the month it was pulled
for. The TimeLedger, by contrast, is year-to-date and can answer any window. So
if the chosen dates leave the sheet's period, capacity, planned and burned stop
describing the dates on screen while Hours Logged keeps following them. The
window says so in a banner rather than silently mixing two periods.
"""
from __future__ import annotations

import calendar
from dataclasses import replace
from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateEdit,
                               QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QRadioButton, QTabWidget,
                               QVBoxLayout, QWidget)

from rmx import PRODUCT_NAME, __version__
from rmx.core.assemble import Basis, Period, build_matrix
from rmx.core.limits import check_period
from rmx.core.attribution import (Attribution, planned_for_window,
                                  planned_hours)
from rmx.data.ledger import hours_by_user
from rmx.data.periods import (covered_span, months_available,
                              rows_for_period)
from rmx.data.source import CsvSource, MissingExport
from rmx.gui import assets, palette
from rmx.gui.detail_tabs import BurnedHoursTab, SprintPlanTab
from rmx.gui.labels import format_hours
from rmx.gui.matrix_view import ROLE_COLUMN, ROLE_PERSON, MatrixView
from rmx.gui.refresh import forget_sign_in, refresh_from_portal
from rmx.gui.roster_panel import RosterPanel
from rmx.store import settings as settings_store
from rmx.store.calendar_store import (load_holidays, load_leave,
                                      save_holidays, save_leave)
from rmx.store.roster import (load_roster, merge_roster, save_roster,
                              selected_usernames)

MATRIX_TAB = "Matrix"
ROSTER_TAB = "Roster"
MONTHS_OFFERED = 18
# Months ahead of today the picker also offers. Sprint planning is done
# before the month starts, so October has to be answerable in September:
# a real plan against zero actuals. The rolling-year export already
# carries those months; only the picker was refusing to show them.
MONTHS_AHEAD = 3
DRILLABLE = ("planned_hours", "burned_hours")
# Matrix and Roster cannot be closed.
FIXED_TABS = 2


def month_end(day: date) -> date:
    return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])


def month_label(day: date) -> str:
    return f"{calendar.month_name[day.month]} {day.year}"


class MainWindow(QMainWindow):
    def __init__(self, splash=None):
        super().__init__()
        self.settings = settings_store.load()
        self.loaded = None
        self.matrix = None
        self.rows_by_user: dict = {}
        self.roster: list = []
        self.new_since_last_run: list[str] = []
        # Restored from the last portal refresh. Held only in memory, a
        # refresh made capacity correct until the next launch, when it
        # silently reverted to the export's counts.
        saved = load_holidays()
        self.holidays: list | None = saved or None
        self.leave: list = load_leave()
        self._portal_worker = None
        self.detail_tabs: dict[str, QWidget] = {}
        # What the operator last chose for themselves. A month that has not
        # started forces "whole month"; this is what gets put back afterwards.
        self._basis_preference_full_month = False
        self._month_missing = ""
        self._loading = True

        self.setWindowTitle(f"Contoso {PRODUCT_NAME}  v{__version__}")
        self.resize(1680, 900)
        icon = assets.icon_path()
        if icon is not None:
            self.setWindowIcon(QIcon(str(icon)))

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._header())
        layout.addWidget(self._filters())
        self.legend = self._legend()
        layout.addWidget(self.legend)
        self.banner = self._banner()
        layout.addWidget(self.banner)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.matrix_view = MatrixView()
        self.matrix_view.itemClicked.connect(self._cell_clicked)
        self.tabs.addTab(self.matrix_view, MATRIX_TAB)

        self.roster_panel = RosterPanel()
        self.roster_panel.selection_changed.connect(self._selection_changed)
        self.tabs.addTab(self.roster_panel, ROSTER_TAB)
        # The legend explains grid colours; on the Roster tab it explains
        # nothing that is on screen, so it goes away rather than sitting there
        # inviting the reader to look for colours that are not there.
        self.tabs.currentChanged.connect(
            lambda i: self.legend.setVisible(
                self.tabs.tabText(i) != ROSTER_TAB))

        # Both are permanent; removing their close buttons says so.
        for fixed in (0, 1):
            self.tabs.tabBar().setTabButton(
                fixed, self.tabs.tabBar().ButtonPosition.RightSide, None)
        layout.addWidget(self.tabs, 1)

        self.status = QLabel("")
        self.status.setObjectName("statusLine")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self._loading = False

        # The window is built EMPTY and shown, then the data loads a moment
        # later. Loading here instead would freeze the splash for as long as
        # the read takes - four seconds on a quiet machine, far longer on a
        # busy one - with nothing on screen to say the app is alive. A frozen
        # splash is indistinguishable from a crash.
        self.status.setText("Loading the latest saved data…")
        QTimer.singleShot(0, self._first_load)

    def _first_load(self) -> None:
        """Load once the window is up, and never fail silently.

        Any failure here reaches the operator. An app that vanishes, or sits
        on a splash forever, gives them nothing to act on.
        """
        try:
            self.reload()
            self._maybe_auto_refresh()
        except Exception as problem:
            self.banner.setText(
                f"The saved data could not be loaded: {problem}  —  "
                f"check the Raw Data folder beside the app, or press "
                f"“Refresh from portal” to download it again.")
            self.banner.setVisible(True)
            self.status.setText(f"Could not load: {problem}")

    # ---------------------------------------------------------------- chrome

    def _header(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("headerBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 10, 14, 10)

        logo_file = assets.logo_path()
        if logo_file is not None:
            logo = QLabel()
            logo.setPixmap(QPixmap(str(logo_file)).scaledToHeight(
                30, Qt.TransformationMode.SmoothTransformation))
            row.addWidget(logo)
            row.addSpacing(12)

        title = QLabel(PRODUCT_NAME)
        font = title.font()
        font.setPointSize(font.pointSize() + 4)
        font.setBold(True)
        title.setFont(font)
        title.setStyleSheet(f"color: {palette.BRAND_DEEP};")
        row.addWidget(title)
        row.addStretch(1)

        version = QLabel(f"v{__version__}")
        version.setStyleSheet(f"color: {palette.MUTED};")
        row.addWidget(version)
        return bar

    def _filters(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("filterBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(9)

        row.addWidget(QLabel("Month:"))
        self.month_box = QComboBox()
        today = date.today()
        # Newest first, future months at the top. The app still OPENS on the
        # latest month that has actually happened - landing on an empty future
        # month looks identical to a broken load.
        for ahead in range(MONTHS_AHEAD, -MONTHS_OFFERED, -1):
            year = today.year + (today.month - 1 + ahead) // 12
            month = (today.month - 1 + ahead) % 12 + 1
            self.month_box.addItem(month_label(date(year, month, 1)),
                                   date(year, month, 1))
        self.month_box.currentIndexChanged.connect(self._month_changed)
        row.addWidget(self.month_box)

        row.addSpacing(6)
        self.full_month = QRadioButton("Whole month")
        self.month_so_far = QRadioButton("Month so far")
        self.month_so_far.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.full_month)
        group.addButton(self.month_so_far)
        self.full_month.toggled.connect(self._basis_clicked)
        self.full_month.toggled.connect(self._refresh)
        row.addWidget(self.full_month)
        row.addWidget(self.month_so_far)

        row.addSpacing(10)
        self.custom = QCheckBox("Custom dates")
        self.custom.toggled.connect(self._custom_toggled)
        row.addWidget(self.custom)

        row.addWidget(QLabel("From"))
        self.from_date = QDateEdit()
        self.from_date.setCalendarPopup(True)
        self.from_date.setDisplayFormat("d MMM yyyy")
        self.from_date.setEnabled(False)
        self.from_date.dateChanged.connect(self._refresh)
        row.addWidget(self.from_date)

        row.addWidget(QLabel("To"))
        self.to_date = QDateEdit()
        self.to_date.setCalendarPopup(True)
        self.to_date.setDisplayFormat("d MMM yyyy")
        self.to_date.dateChanged.connect(self._refresh)
        row.addWidget(self.to_date)

        row.addStretch(1)
        portal_button = QPushButton("Refresh from portal")
        portal_button.clicked.connect(lambda: refresh_from_portal(self))
        portal_button.setToolTip(
            "Signs in with your saved credentials and asks only for your "
            "authenticator code, then downloads holidays, leave and the "
            "reports. Right-click to forget the saved sign-in.")
        portal_button.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        portal_button.customContextMenuRequested.connect(
            lambda _: forget_sign_in(self))
        row.addWidget(portal_button)

        reload_button = QPushButton("Reload exports")
        reload_button.clicked.connect(self.reload)
        row.addWidget(reload_button)

        pdf_button = QPushButton("Save as PDF…")
        pdf_button.setToolTip(
            "Save the matrix for the selected period as a PDF: every ticked "
            "department fully expanded, Letter landscape, one or two pages.")
        pdf_button.clicked.connect(self._save_pdf)
        row.addWidget(pdf_button)

        self._set_dates_for_month(self.month_box.currentData())
        return bar

    def _save_pdf(self) -> None:
        """Save the matrix on screen as a PDF, fully expanded.

        The matrix already holds only the people ticked on the Roster tab, so
        the PDF cannot include anyone the operator left out.
        """
        from PySide6.QtCore import QStandardPaths, QUrl
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QFileDialog

        from rmx.gui.pdf_export import export_pdf

        if self.matrix is None or not self.matrix.company.headcount:
            QMessageBox.information(
                self, "Save as PDF",
                "There is nothing to save yet: no one is in the matrix for "
                "this period. Pick a period with data, or tick people on the "
                "Roster tab.")
            return

        period = self._selected_period()
        safe = "".join(c if c.isalnum() or c in " -_" else "-"
                       for c in period.label).strip()
        documents = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation)
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the matrix as a PDF",
            f"{documents}/Resource Matrix - {safe}.pdf", "PDF files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"

        try:
            pages = export_pdf(path, self.matrix, period.label, __version__)
        except Exception as problem:
            QMessageBox.critical(self, "Save as PDF",
                                 f"The PDF could not be saved:\n{problem}")
            return

        box = QMessageBox(self)
        box.setWindowTitle("Save as PDF")
        box.setText(f"Saved {pages} page{'s' if pages != 1 else ''}:\n{path}")
        open_button = box.addButton("Open PDF",
                                    QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _legend(self) -> QWidget:
        """Say what the two colours mean, so nobody has to infer it.

        Only two, and only exceptions. A value in the normal range is left in
        plain ink on purpose — colouring the normal case is what turns a grid
        of 57 rows into noise.
        """
        bar = QWidget()
        bar.setObjectName("legendBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 6, 14, 6)
        row.setSpacing(18)

        def mark(colour: str, text: str, bold: bool = True) -> QLabel:
            label = QLabel(text)
            weight = "font-weight: 600;" if bold else ""
            label.setStyleSheet(f"color: {colour}; {weight}")
            return label

        row.addWidget(mark(palette.MUTED, "Percentages:", bold=False))
        row.addWidget(mark(palette.BEHIND, "under 80% — behind"))
        row.addWidget(mark(palette.INK, "80–110% — as expected"))
        row.addWidget(mark(palette.OVER, "over 110% — above capacity"))
        row.addSpacing(10)
        row.addWidget(mark(palette.LINK, "Blue numbers open a breakdown"))
        row.addSpacing(10)
        row.addWidget(mark(palette.MUTED, "Grey italic = no figure, with the "
                                          "reason in the cell", bold=False))
        row.addStretch(1)
        return bar

    def _banner(self) -> QLabel:
        label = QLabel("")
        label.setWordWrap(True)
        label.setVisible(False)
        label.setStyleSheet(
            f"background: {palette.WARN_BG}; color: {palette.WARN_FG};"
            f" padding: 9px 14px; border-bottom: 1px solid {palette.LINE};")
        return label

    # ------------------------------------------------------------ the period

    def _set_dates_for_month(self, first: date | None) -> None:
        if first is None:
            return
        today = date.today()
        last = month_end(first)
        end = min(last, today) if (first.year, first.month) == \
            (today.year, today.month) else last
        blocked = self._loading
        self._loading = True
        self.from_date.setDate(QDate(first.year, first.month, 1))
        self.to_date.setDate(QDate(end.year, end.month, end.day))
        # "Month so far" means nothing for a month that has not started: the
        # export's own "till today" day counts are zero for it, so capacity
        # would read 0h and Load would divide by nothing. The whole month is
        # the only sensible denominator. The operator's own choice is put back
        # the moment they pick a month that has actually begun.
        if first > today:
            self.full_month.setChecked(True)
        elif self._basis_preference_full_month:
            self.full_month.setChecked(True)
        else:
            self.month_so_far.setChecked(True)
        self._loading = blocked

    def _selected_period(self) -> Period:
        if self.custom.isChecked():
            start = self.from_date.date().toPython()
            end = self.to_date.date().toPython()
            return Period(start, end, f"{start:%d %b %Y} to {end:%d %b %Y}")

        first = self.month_box.currentData()
        if self.full_month.isChecked():
            last = month_end(first)
            return Period(first, last, f"{month_label(first)} (whole month)")

        end = self.to_date.date().toPython()
        if end < first or end > month_end(first):
            end = min(month_end(first), date.today())
        return Period(first, end, f"{month_label(first)} up to {end:%d %b %Y}")

    # ------------------------------------------------------------- behaviour

    def _month_changed(self) -> None:
        self._set_dates_for_month(self.month_box.currentData())
        self._refresh()

    def _custom_toggled(self, on: bool) -> None:
        self.from_date.setEnabled(on)
        self.month_box.setEnabled(not on)
        self.full_month.setEnabled(not on)
        self.month_so_far.setEnabled(not on)
        self._refresh()

    def reload(self) -> None:
        """Re-read the exports from disk, then redraw."""
        folder = self.settings.resolved_data_folder()
        try:
            self.loaded = CsvSource(folder).load()
        except MissingExport as problem:
            # Deliberately NOT a message box. This runs during __init__, while
            # the splash is still up with WindowStaysOnTopHint — a modal raised
            # here opens BEHIND the splash, so the app shows a frozen splash
            # with no visible way forward. The banner says the same thing and
            # blocks nothing.
            self.banner.setText(
                f"No portal exports found in {folder}.  Put the report CSVs "
                f"there and press “Reload exports”, or press "
                f"“Refresh from portal” to download them.")
            self.banner.setVisible(True)
            self.status.setText(str(problem).replace("\n", "  "))
            return
        # Rebuilt per period in _refresh; a map over every row would keep
        # the LAST month in the file and open the wrong month's tickets.
        self.rows_by_user = {}
        self.roster, self.new_since_last_run = merge_roster(
            load_roster(), self.loaded.employees)
        save_roster(self.roster)
        self.roster_panel.set_entries(self.roster)
        self._open_on_the_loaded_period()
        self._refresh()

    def _open_on_the_loaded_period(self) -> None:
        """Select the month the loaded resource sheet actually covers.

        The export now holds a rolling year, so "the period it covers" is
        fifteen months, not one. Taking whichever row happened to be first
        opened the app on September 2025 — real data, a year stale, and
        indistinguishable on screen from the current month.

        So it opens on the LATEST month that is not in the future. That is the
        month someone actually wants when they open this: the one they are
        living in. Future months exist in the export and are reachable from the
        picker, but nobody wants to land on them.
        """
        months = months_available(self.loaded.employees)
        if months:
            today = date.today()
            this_month = date(today.year, today.month, 1)
            past = [m for m in months if m <= this_month]
            chosen = past[-1] if past else months[0]
            start, end = chosen, month_end(chosen)
        else:
            start, end = self._sheet_period()
        if start is None:
            return
        index = next((i for i in range(self.month_box.count())
                      if self.month_box.itemData(i) == date(start.year,
                                                            start.month, 1)),
                     None)
        if index is None:
            return

        self._loading = True
        try:
            self.month_box.setCurrentIndex(index)
            as_of = self.loaded.as_of or end
            last = min(as_of, end)
            self.from_date.setDate(QDate(start.year, start.month, start.day))
            self.to_date.setDate(QDate(last.year, last.month, last.day))
            # A snapshot taken mid-period is a part-month report; say so by
            # selecting the matching basis rather than leaving the user to
            # notice that "whole month" is comparing 31 days of capacity
            # against 24 days of work.
            self.month_so_far.setChecked(last < end)
            self.full_month.setChecked(last >= end)
        finally:
            self._loading = False

    def _refresh(self) -> None:
        if self._loading or self.loaded is None:
            return
        period = self._selected_period()

        # A window the data cannot answer must not be filled in as though it
        # could. Every column would still show a number and the totals would
        # quietly describe fewer days than were asked for.
        covered = None
        if self.loaded is not None and self.loaded.ledger:
            days = [e.task_date for e in self.loaded.ledger]
            covered = (min(days), max(days))
        verdict = check_period(period, covered)
        if not verdict.ok:
            self.banner.setText(verdict.reason)
            self.banner.setVisible(True)
            self.status.setText(verdict.reason)
            return
        self._period_warning = verdict.warning

        basis = Basis.FULL_MONTH if self.full_month.isChecked() else Basis.TO_DATE
        mode = self.settings.attribution_mode

        # The corrected export holds a rolling year, one row per person per
        # month. Taking the file whole would stack every month onto each
        # person and inflate every figure about fourteen-fold, while still
        # looking entirely plausible on screen.
        employees = rows_for_period(self.loaded.employees, period)

        # A month the download does not contain must SAY so. Left alone the
        # window reads "All departments - 0 people" with every figure zero,
        # which is indistinguishable from a real month in which nobody worked.
        self._month_missing = ""
        if not employees:
            months = months_available(self.loaded.employees)
            if months:
                self._month_missing = (
                    f"{month_label(period.start)} is not in the downloaded "
                    f"report, so there is nothing to show. The report covers "
                    f"{month_label(months[0])} to {month_label(months[-1])}. "
                    f"Pick a month in that range, or press “Refresh from "
                    f"portal” to download a report that reaches further.")
            else:
                self._month_missing = (
                    "The downloaded report holds no monthly rows at all. "
                    "Press “Refresh from portal” to download it again.")

        if mode is not Attribution.PORTAL_AS_IS:
            employees = [
                replace(row, allocated_hours=planned_hours(
                    row, period.start, period.end, mode).hours)
                for row in employees]
        else:
            # Respect the date filter. Taking the portal's monthly total
            # regardless of the window meant work allocated on the 29th still
            # showed when the filter said the 22nd, while Hours Logged beside
            # it correctly stopped. Whole-period windows still use the portal
            # figure untouched, so the headline keeps tying out.
            employees = [
                replace(row, allocated_hours=planned_for_window(
                    row, period.start, period.end).hours)
                for row in employees]
        self.planned_is_narrowed = any(
            not planned_for_window(row, period.start, period.end).matches_portal
            for row in self.loaded.employees[:1])

        ledger = hours_by_user(self.loaded.ledger, period.start, period.end)
        self.rows_by_user = {r.username: r for r in employees}
        self.matrix = build_matrix(
            employees, ledger, period, basis,
            only=selected_usernames(self.roster_panel.entries),
            holidays=self.holidays, leave=self.leave)
        self._remember_period(period)
        self.matrix_view.show_matrix(self.matrix, self.rows_by_user)
        self._update_banner(period)
        self._update_status(self.matrix, period, mode)

    def apply_portal_result(self, result) -> None:
        """Take a completed portal fetch and rebuild everything from it.

        Holidays and leave are what make capacity correct: the portal's own
        export charges every person three public holidays for August 2026 when
        only two of that month's records are Offshore.
        """
        if result.holidays:
            self.holidays = result.holidays
            save_holidays(result.holidays)
        if result.leave:
            self.leave = result.leave
            save_leave(result.leave)
        self.reload()

    def _selection_changed(self) -> None:
        """A tick changed: persist it, then rebuild every figure.

        Saved immediately rather than on exit. A selection that survives only
        a clean shutdown is a selection the operator cannot trust.
        """
        self.roster = self.roster_panel.entries
        save_roster(self.roster)
        self._refresh()

    def _maybe_auto_refresh(self) -> None:
        """Fetch fresh data on open, when that can be done without prompting.

        Only when a sign-in is already saved: the point is that opening the app
        gives current numbers, not that it interrupts with a login box before
        anything is on screen. The authenticator code is still asked for, which
        is unavoidable and takes a moment.
        """
        if not self.settings.auto_refresh:
            return
        from rmx.store import creds

        username = creds.load_username()
        if not creds.is_remembered(username):
            self.status.setText(
                self.status.text()
                + "   Press “Refresh from portal” for the latest data.")
            return
        self.status.setText("Fetching the latest data from the portal…")
        QTimer.singleShot(400, lambda: refresh_from_portal(self))

    def _remember_period(self, period: Period) -> None:
        """Persist the window so the app reopens where it was left."""
        self.settings.last_start = period.start.isoformat()
        self.settings.last_end = period.end.isoformat()
        self.settings.last_basis = (
            Basis.FULL_MONTH.value if self.full_month.isChecked()
            else Basis.TO_DATE.value)
        try:
            settings_store.save(self.settings)
        except Exception:
            pass    # remembering a date must never break a refresh

    def _sheet_period(self) -> tuple[date | None, date | None]:
        """Everything the loaded export covers, end to end.

        Not the first row's month. The rolling year arrives oldest first, so
        that read September 2025 and the banner announced the wrong year over
        a screen of correct September 2026 figures.
        """
        return covered_span(self.loaded.employees)

    def _update_banner(self, period: Period) -> None:
        # An empty month outranks everything else: without this the screen
        # shows zeros and no reason for them.
        if getattr(self, "_month_missing", ""):
            self.banner.setText(self._month_missing)
            self.banner.setVisible(True)
            return
        # A window running past the edge of the data outranks the period note:
        # a total built on missing days is the more serious thing to say.
        if getattr(self, "_period_warning", ""):
            self.banner.setText(self._period_warning)
            self.banner.setVisible(True)
            return
        start, end = self._sheet_period()
        if start is None or (period.start >= start and period.end <= end):
            self.banner.setVisible(False)
            return
        self.banner.setText(
            f"Heads up: the loaded resource sheet covers {start:%d %b %Y} to "
            f"{end:%d %b %Y}, but you have selected {period.start:%d %b %Y} to "
            f"{period.end:%d %b %Y}. Planned in Sprints, Hours Burned, "
            f"Sprinted Work and Unplanned Work still describe the sheet's own "
            f"period. Export "
            f"the resource sheet for the period you want to fix this.")
        self.banner.setVisible(True)

    def _basis_clicked(self, _checked: bool) -> None:
        if not self._loading:
            self._basis_preference_full_month = self.full_month.isChecked()

    def _update_status(self, matrix, period: Period, mode: Attribution) -> None:
        # Described from the window that was used, not from the radio. For a
        # month that has not started the radio is overridden, and saying "only
        # the days that have happened so far" about 31 counted days is the
        # kind of quiet mislabelling this app exists to avoid.
        counts_whole_month = period.end >= month_end(period.start)
        basis_words = ("the whole month" if counts_whole_month
                       else "only the days that have happened so far")
        if getattr(self, "_month_missing", ""):
            self.status.setText(self._month_missing)
            return
        bits = [
            f"Showing {period.label}.",
            f"Capacity counts {basis_words}, at 7 hours a day, 5 days a week"
            + (" (Offshore holidays and real leave, read from the portal)."
               if self.holidays else
               " (from the export's own day counts; refresh from the portal "
               "for the Offshore holiday calendar)."),
            f"{matrix.company.headcount} of {len(self.roster)} people on the "
            f"roster; {matrix.company.without_sprint_plan} have no sprint "
            f"plan recorded.",
        ]
        if self.new_since_last_run:
            names = ", ".join(self.new_since_last_run[:4])
            bits.append(f"{len(self.new_since_last_run)} new on the portal "
                        f"since the last run ({names}) - added to the roster "
                        f"and included.")
        if matrix.unmatched_ledger_users:
            names = ", ".join(u for u, _ in matrix.unmatched_ledger_users[:4])
            bits.append(
                f"{format_hours(matrix.unmatched_hours)} logged by "
                f"{len(matrix.unmatched_ledger_users)} people with no capacity "
                f"row ({names}) is NOT included above.")
        # Burned comes from the report one row per person per MONTH, so it
        # cannot follow a window that is not the whole month (or this month to
        # date). Said out loud rather than shown as if it matched the dates.
        whole_month = period.start.day == 1 and (
            period.end == month_end(period.start)
            or (period.end < month_end(period.start)
                and period.end >= date.today() - timedelta(days=1)))
        if not whole_month:
            bits.append(
                f"Hours Burned, Sprinted Work and Unplanned Work are the "
                f"{month_label(period.start)} figures from the report; they "
                f"do not follow the exact dates picked.")
        if mode is not Attribution.PORTAL_AS_IS:
            bits.append(f"Planned hours recalculated: {mode.title}. "
                        f"These will not match the portal screen.")
        if getattr(self, "planned_is_narrowed", False):
            bits.append(
                "Planned hours are rebuilt from the dated allocation rows for "
                "this shorter window, so they will not match the portal's "
                "monthly figure.")
        bits.append(f"Read from {self.loaded.resource_sheet_path.name} and "
                    f"{self.loaded.ledger_path.name}.")
        self.status.setText("    ".join(bits))

    # ------------------------------------------------------------ drill-down

    def _cell_clicked(self, item, column: int) -> None:
        username = item.data(0, ROLE_PERSON)
        key = item.data(column, ROLE_COLUMN)
        if not username or key not in DRILLABLE:
            return

        person = next((m for d in self.matrix.departments for m in d.members
                       if m.username == username), None)
        row = self.rows_by_user.get(username)
        if person is None or row is None:
            return

        if key == "planned_hours":
            title = f"Sprint plan: {person.display_name}"
            widget = SprintPlanTab(person, row.allocation_detail,
                                   period_start=row.period_start,
                                   period_end=row.period_end)
        else:
            title = f"Burned: {person.display_name}"
            widget = BurnedHoursTab(person, row.burned_detail,
                                    period_start=row.period_start,
                                    period_end=row.period_end)

        existing = self.detail_tabs.get(title)
        if existing is not None:
            self.tabs.setCurrentIndex(self.tabs.indexOf(existing))
            return

        self.detail_tabs[title] = widget
        self.tabs.setCurrentIndex(self.tabs.addTab(widget, title))

    def _close_tab(self, index: int) -> None:
        """Close a drill-down tab. The Matrix tab at index 0 is permanent.

        Tabs are tracked by widget, not by index, because every close shifts the
        indices of the tabs after it -- an index-keyed map goes stale the first
        time someone closes a tab in the middle.
        """
        if index < FIXED_TABS:
            return
        widget = self.tabs.widget(index)
        self.tabs.removeTab(index)
        for title, tracked in list(self.detail_tabs.items()):
            if tracked is widget:
                del self.detail_tabs[title]
        widget.deleteLater()
