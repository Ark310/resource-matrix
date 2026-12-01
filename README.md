# Resource Matrix

> A Windows desktop app that turns a support portal's time-tracking exports into a monthly capacity, utilisation and sprint-load matrix per department and per person, with figures that reconcile to the hour.

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![Qt](https://img.shields.io/badge/PySide6-desktop%20GUI-41cd52?logo=qt)
![Playwright](https://img.shields.io/badge/Playwright-portal%20refresh-45ba4b?logo=playwright)
![SQL Server](https://img.shields.io/badge/T--SQL-report%20queries-CC2927?logo=microsoftsqlserver&logoColor=white)
![Tests](https://img.shields.io/badge/tests-510%20passing-0a9edc)
![Version](https://img.shields.io/badge/version-1.6.1-informational)
![License](https://img.shields.io/badge/license-MIT-green)
![Built with Claude Code](https://img.shields.io/badge/Built%20with-Claude%20Code-d97757?logo=anthropic)

<!-- showcase:banner:start -->
> 🧭 Part of **Abdul Raqeeb Khatri's portfolio**: [📂 Hub](https://github.com/Ark310/portfolio) · [🌐 Site](https://portfolio.khatris.ca) · [💼 Experience](https://github.com/Ark310/experience)
<!-- showcase:banner:end -->

> 🧩 Now also part of [reporting-tools-suite](https://github.com/Ark310/reporting-tools-suite), the unified desktop app.

## Overview

An engineering manager wanted one screen that answers, for any month: how much could each
person and department work, how much did they log, how much was planned into sprints, and
how much of the work was never planned at all. The data existed, spread across a support
portal's time ledger, leave and holiday pages, and several custom report exports, but the
exports disagreed with each other and with the portal's own screens.

Resource Matrix downloads the right exports, reads leave and holidays page by page,
computes every figure from summed hours, and shows a department/person grid with drill-down
tabs, a roster to include or exclude people, and a one-click PDF.

Much of the work was forensic: proving which source is right. Along the way it found that
the portal's own report charged every person a flat three public holidays in a month where
their location had two, double-counted holidays inside leave ranges, and that one widely
used export repeats each ticket's lifetime hours on every sprint row.

<!-- showcase:why-impact:start -->
## 💡 Why I Built It

An engineering manager wanted one screen for capacity, logged hours, sprint plans and unplanned work, but the portal's exports disagreed with each other and with its own screens.

## 📈 Impact

- One screen and a one-click PDF answer capacity questions for any month.
- Found that the portal's own report charged a flat three holidays where a location had two, double-counted holidays inside leave, and repeated lifetime hours on every sprint row.
- Reconciled 448 person-months and fixed leave paging that had stopped at 100 of 1,028 records.

`510 tests` · `448 person-months reconciled`
<!-- showcase:why-impact:end -->

## Features

- **The matrix.** Available Capacity, Hours Burned, Utilisation, Planned in Sprints, Load,
  Sprinted Work, Unplanned Work, Unplanned Share and Sprint Accuracy per person, rolled up
  per department and company. Headers read "Title = calculation".
- **Honest aggregates.** Department ratios come from summed hours, never averaged
  percentages; Sprint Accuracy counts only people who had a plan (one department otherwise
  reported 232,570%). A missing value says why (`No plan / burn`), never `0%`.
- **Colour marks the exception.** Red below 80%, amber above 110%, deliberately no green.
- **Capacity from the real calendar.** Company holidays by location plus each person's
  leave (half days and weighted leave included), a 5-day week and a 7-hour day, pro-rated to
  the as-of date for part months. A holiday inside a leave range comes off once.
- **Portal refresh.** Headed Playwright session that logs in, reads holidays, leave and users
  to the last page (reporting any short read), and downloads two custom reports in parallel,
  pressing Retry when the portal's ~30 s query limit fails them, with a fallback report.
- **Faster report SQL.** A rewritten T-SQL report computes each CTE once into temp tables:
  7 to 8 s instead of 26 to 30 s, with byte-identical output (1,140 rows x 35 columns).
- **Roster.** Everyone starts selected; unticking removes a person from every figure.
  New people are selected and announced, leavers are kept and greyed rather than deleted.
- **Drill-downs.** Per-ticket detail tabs parsed from the report's packed detail columns,
  including negative correction entries.
- **Save as PDF.** Letter landscape, every row and column, header repeated on each page,
  department headings never orphaned, the same colouring and a key with the real thresholds.
- **Versioned builds.** The version shows in the title bar, splash and every run's log line;
  see [`CHANGELOG.md`](CHANGELOG.md).

## Tech Stack

| Layer | Technology |
|---|---|
| GUI | PySide6 (Qt, Fusion style), QPdfWriter for the PDF export |
| Portal access | Playwright (sync API, headed Chrome) |
| Report queries | T-SQL (SQL Server) custom reports in the portal, in `sql/` |
| Credentials | `keyring` (Windows Credential Manager) |
| Packaging | PyInstaller one-file exe (`rmx.spec`) |
| Testing | pytest, 510 tests (22 more run only when real exports are present) |

## Architecture

```mermaid
flowchart LR
    subgraph portal["Support portal"]
      H["/timeledger/holidays"]
      L["/timeledger/user-holidays"]
      U["/admin/users"]
      R["/reports/custom<br/>(T-SQL reports)"]
    end
    REF["gui/refresh.py"] --> SC["portal/scrape.py · tables.py<br/>login · preflight · forms"]
    SC --> H & L & U & R
    SC --> FILES[("exports + calendar store")]
    FILES --> DATA["data/<br/>resource_sheet · ledger · details · periods"]
    DATA --> CORE["core/<br/>capacity · absence · attribution · metrics · assemble"]
    CORE --> GUI["gui/<br/>matrix_view · detail_tabs · roster_panel"]
    GUI --> PDF["pdf_export.py"]
```

```
rmx/core/     capacity, absence, attribution, metrics, assembly, limits, daily, sprints
rmx/data/     CSV readers, detail parsers, period handling, export discovery
rmx/portal/   browser, login, preflight, paged table scrapers, report forms, tooltip parser
rmx/gui/      main window, matrix grid, roster, drill-down tabs, theme, refresh, PDF export
rmx/store/    settings, roster file, calendar store, credentials
sql/          the portal report's original SQL and the corrected versions
scripts/      live probes, smoke test, report create/update/verify tools
docs/         design spec, portal reference (every selector, quirk and measurement), user guide
*.py (root)   the August prototype: static tables, HTML page and PDF report
```

## Getting Started

Requires Windows, Python 3.12 and Google Chrome.

```bash
git clone https://github.com/Ark310/resource-matrix.git
cd resource-matrix
pip install -r requirements.txt
python -m pytest tests -q       # 510 passed, 22 skipped
python -m rmx.gui               # launch the app
```

Build the exe:

```bash
pip install pyinstaller pillow
python -m PyInstaller rmx.spec --noconfirm   # -> dist/ContosoResourceMatrix.exe
```

The app needs the portal's exports to show figures: use **Refresh from portal** (which needs
the two custom reports from `sql/` set up in your portal), or drop exports into the data
folder. No real exports are included in this repository.

## Configuration

| Setting | Where | Notes |
|---|---|---|
| Portal URL | `rmx/portal/browser.py` `DEFAULT_BASE` | Placeholder `https://portal.contoso.example` |
| Portal username and password | Windows Credential Manager, service `ContosoResourceMatrix` | Entered once in the app |
| Data folder | app settings (`rmx/store/settings.py`) | Defaults to a `Raw Data/` folder |
| Report names | `rmx/portal/scrape.py`, `rmx/gui/refresh.py` | The custom reports downloaded on refresh |
| Working day | `rmx/core/capacity.py` | 7 hours, 5-day week |

## Project Journey / Version History

Reconstructed from file timestamps (the project was not under version control); commit
dates are the real modification times of the files in each step.

| When | Stage |
|---|---|
| Aug 24 | **Design spec** and a first script that turned the exports into four reference tables. |
| Aug 25 | **Prototype report**: HTML matrix page and a printed PDF for August 2026, built by scripts. |
| Sep 14 | **Any month**: the metrics were generalised from the hard-coded August run. |
| Sep 21 | **Desktop app begins** (`rmx`): capacity engine, ledger reader, a portal-parity suite demanding an exact match with the portal's figures for every employee, theme, roster, tooltip parser. |
| Sep 22 | Packaging, keyring credentials, holiday calendar store, ticket-level attribution, drill-down tabs, persistent roster, headed browser and login. Corrected report SQL. |
| Sep 23 | **1.5.0**: every ratio moved to Hours Burned after measuring 448 person-months (the ledger export ran up to 126.9 h short); leave paging fixed (it had stopped at 100 of 1,028 records). **1.5.1**: report downloads fixed after finding the portal's CSP blocks `wait_for_function`. **1.6.0**: the fast v2 report with automatic fallback. **1.6.1**: Save as PDF. |

What didn't work: scraping the portal's Resource Sheet calendar. It renders no table, silently
reports 0.0 h for everyone past about the fourteenth selected person, and its burned hours
were badly short (11.7 h against 76.2 h for one person), at twenty-five minutes a run. Two
cheap exports and three paged reads replaced it.

## 🤖 Built with AI

Built with [Claude Code](https://claude.com/claude-code), working from a written design spec
and a portal reference document that records every selector, quirk and measurement so no
finding had to be rediscovered.

- **3** Claude Code sessions driving **68** subagent runs (implementation, review, live
  probes against the portal)
- **510** tests passing, plus 22 that run against real exports when present
- About **6,800** lines in the `rmx` package and **17,600** lines of Python overall, across 93 files
- **16** reconstructed commits covering one month of work, versions up to 1.6.1, plus the portal report text as saved on 30 Sep (`Resource Matrix monthly v2 (fast).txt`)

Claude did the reconciliation grunt work (running both sources over hundreds of
person-months and explaining every difference) and wrote the code and tests; the human side
set the rules the report must follow and decided which source to trust.

## License

[MIT](LICENSE) © 2026 Abdul Raqeeb Khatri

<!-- showcase:footer:start -->
---

<p align="center"><a href="https://github.com/Ark310/portfolio">← Back to the portfolio hub</a> · <a href="https://portfolio.khatris.ca">Interactive site</a> · <a href="https://github.com/Ark310/experience">Experience</a></p>

**Related projects:** [Weekly Time Reports](https://github.com/Ark310/weekly-time-reports) · [Support Portal Dashboard Widgets](https://github.com/Ark310/support-portal-dashboard-widgets) · [Weekly Ticket Status Reporter](https://github.com/Ark310/weekly-ticket-status-reporter)
<!-- showcase:footer:end -->

## Author

**Abdul Raqeeb Khatri** · [GitHub @Ark310](https://github.com/Ark310)

*Early history in this repository was reconstructed from file modification times.*
