# Changelog

Every build of the Resource Matrix is versioned here. The version shows in
the window title, on the splash screen, and in the header of every run in
`resource-matrix.log`, so any result can be tied to the build that made it.

Numbering: minor (1.6.0) for a change in behaviour or figures, patch (1.5.1)
for a fix that changes neither.

## 1.6.1 — 2026-09-23

Built to its own folder, `dist 1.6.1\ContosoResourceMatrix-v1.6.1.exe`;
the 1.6.0 build in `dist\` is untouched.

### New
- **Save as PDF…** button beside "Reload exports". Saves the matrix for the
  selected period, every department fully expanded, only the people and
  departments ticked on the Roster tab.
  - Letter landscape. One page when the rows fit comfortably (8pt or more),
    otherwise two; more only if two would push the text below 7pt.
  - Every row and every column, names never cut off, the column header
    ("Title = calculation") repeated on each page.
  - Department rows show the name with "n people · n with a sprint plan"
    beneath; a department carried onto the next page is marked
    "(continued)"; a department heading is never left alone at a page foot.
  - Same figures, wording and red/amber colouring as the grid, with a key
    stating the real thresholds, plus title, period, generated date/time,
    version, and "Page x of y".
- Nothing else changed: figures, refresh and every other screen are as 1.6.0.

## 1.6.0 — 2026-09-23

### Portal refresh
- **The app now downloads "Resource Matrix monthly v2 (fast)"**, a new portal
  report with the same SQL as the team-wise copy, computed once into temp
  tables instead of re-running each part 2–3 times. Measured live: 7–8s
  against 26–30s (copy 1 fails at the portal's ~30s limit), and its export was
  **byte-identical** to copy 1's: 1,140 rows, 35 columns, 0 differing cells.
  SQL: `sql/corrected-copy2.sql`.
- **Copy 1 is the automatic fallback.** If v2 is missing or fails after its
  retries, copy 1 is downloaded in the same refresh and the message says so.
- v2's download is saved as `team_wise_monthly_v2.csv`, so the app's
  team-wise file finder (words "team" + "wise", newest wins) picks it up.
- Copy 1 on the portal is unchanged.

### Scripts
- `scripts/smoke_portal.py` now uses the app's own report list and download
  path (parallel, retry, fallback), and verifies only the file downloaded in
  that run. It had been checking a stale file from the day before.
- `scripts/create_report.py` takes an optional SQL file and report name.

### Portal note
- The portal's report search matches report SQL text, comments included. A
  report whose SQL mentions another report's name makes that name's search
  return two reports, and the app then refuses to download. Never quote one
  report's name inside another's SQL.

## 1.5.1 — 2026-09-23

### Portal refresh
- **Fixed both report downloads failing with "still running after 10
  minutes".** The wait for Export CSV used Playwright's `wait_for_function`,
  which the portal's Content Security Policy blocks (`EvalError`, no
  `'unsafe-eval'`) within about a second. The wait now polls with
  `page.evaluate`, which the policy allows and every other scraper step uses.
- A failure that is not a real timeout is no longer reported as "still
  running"; only a genuine 10-minute wait produces that message.

## 1.5.0 — 2026-09-23

### Figures
- **All hours-worked ratios now use Hours Burned** (the team-wise report),
  not the Time Ledger export. Measured Jan–Aug 2026 over 448 person-months:
  Burned equals Sprinted + Unplanned every time and matches its ticket list
  440 times; the Time Ledger export ran up to 126.9h short on the same tickets.
- **Sprint Accuracy = Planned ÷ Burned.** Flagged only below 70%. No plan
  shows "No plan / burn", never 0%.
- **New column: Sprinted Work.** Sprinted Work + Unplanned Work = Hours Burned
  on every row.
- Removed the "Not In Burned" column.
- Column headers read "Title = calculation", e.g. "Utilisation = Burned ÷ Capacity".
- A public holiday inside a leave range comes off capacity once, not twice.
  (The portal's own report counts it twice; 5 of 448 person-months differ.)
- The status bar says when a custom date range cannot be followed by Burned,
  which the report gives per month only.

### Portal refresh
- **Leave, holidays and users now read every page.** Leave had stopped at the
  first 100 of 1,028 records (current month only), so earlier leave never
  reduced capacity. Users were at risk of the same (256 on the portal). A read
  that comes up short of the portal's own total is now reported.
- **Report downloads wait for the portal to finish** instead of failing after
  ~34s with "element is not enabled".
- **The team-wise report is retried when the portal fails it.** The portal
  stops that query at ~30s and it normally takes 26–28s, so it sometimes fails
  with "Error Loading Report". The app now presses Retry, up to 3 times, and
  says plainly if every attempt failed.
- Fixed the parallel report download crashing with
  `name 'SEARCH_FOR_REPORT' is not defined`.
- Removed the "Rowan Casey is the display name of 2 people" warning: both are
  kept apart by username, and the name picker it referred to is no longer used.

### Build
- The version is written into `resource-matrix.log` at every start.
