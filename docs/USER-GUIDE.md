# Contoso Resource Matrix

Capacity, utilisation and sprint load by month, per department and per person.

    dist\ContosoResourceMatrix.exe

Run from source with `python -m rmx.gui`. Tests: `python -m pytest tests/ -q`.

## The columns

| Column | Reads | Built from |
|---|---|---|
| Available Capacity | hours this person could work | (working days − Offshore holidays − their leave) × 7h |
| Hours Logged | recorded in the TimeLedger | YTD ledger export |
| Utilisation | logged ÷ capacity | |
| Planned in Sprints | hours committed | resource sheet `Allocated Hours` |
| Load | planned ÷ capacity | |
| Hours Burned | spent on tickets | resource sheet `Actual Burned Hours` |
| Sprint Accuracy | burned ÷ planned | planned members only |
| Unplanned Work | never in a sprint | `Non-Sprinted Hours` |
| Unplanned Share | unplanned ÷ burned | |
| Not In Burned | logged − burned | the gap between the two sources |

A 5 day week and a 7 hour day throughout. Part-month reports pro-rate to the
as-of date, which is the portal's own definition of Current Utilization Percent.

## Three rules the report follows

**A missing value says why.** 23 of 57 people have no sprint plan at all.
Showing them "0% accurate" would accuse them of missing a plan nobody made, so
the cell reads `No plan` and the tooltip explains it.

**A department ratio comes from summed hours, never averaged percentages.**
Averaging gives a 7-hour part-timer the same weight as a 126-hour engineer.
Sprint Accuracy goes further and counts only members who actually had a plan —
CSQA otherwise reported 232,570% accuracy, because one person held a 0.20h plan
and the department's whole 465h of burned work was divided by it.

**Colour marks the exception, never the norm.** Red below 80%, amber above
110%, plain ink in between, blue for the two columns that open a breakdown.
There is deliberately no green: colouring the normal case paints most of a
57-row grid and stops colour being a signal.

## Capacity, and the portal's flat-holiday error

`current_month_team_wise_report.csv` gives every person 21 weekdays and **3**
public holidays for August 2026. The holidays page shows the month holds three
holiday records in total, split by location: 14 and 26 August are Offshore,
3 August is Onshore.

Everyone here is Offshore, so the correct figure is **2**. The export
overcharges each person a day and understates capacity by 7 hours, which
inflates Utilisation and Load for the whole company.

So **Refresh from portal** reads `/timeledger/holidays` and
`/timeledger/user-holidays` and computes capacity from them. Without that
refresh the app falls back to the export's own day counts and says so in the
status bar.

## Where the data comes from

Four cheap reads. The Resource Sheet's calendar is deliberately not scraped: it
renders no table, silently reports 0.0h for everyone past roughly the
fourteenth selected resource, and its burned hours are badly short — 11.7h
against 76.2h for one person in August. It would take twenty-five minutes to
produce worse numbers than a two-second export.

    /timeledger/holidays        company calendar, by location
    /timeledger/user-holidays   leave, keyed on username
    /admin/users                username to display name
    /reports/custom             Export CSV for the two reports below

Reports used: **Current Month team wise report** and **Time Ledger Review
(YTD)**. The other exports in `Raw Data/` are redundant
(`current_month_resource_utilization_with_details` agrees with team-wise on
every field), conflicting (`employee_monthly_capacity_utilization_report`
disagrees on capacity for 12 of 57) or a trap (`sprint_details` repeats each
ticket's lifetime hours on every sprint row — 4,234 tickets appear in more than
one sprint and not one has differing hours, so summing it multiplies real work).

## The roster

Everyone starts selected; untick anyone and they leave every figure, including
the department and company totals. Selection is saved immediately.

Someone new on the portal is selected by default and announced, because a
person silently missing understates their department. Someone who has left is
kept and greyed rather than deleted, so a choice you made is never discarded.

## Layout

    rmx/core/     capacity, absence, metrics, assembly, attribution, daily, sprints
    rmx/data/     CSV readers and the detail parsers
    rmx/portal/   browser, login, table scrapers, tooltip parser
    rmx/gui/      window, grid, roster, drill-down tabs, theme, refresh
    rmx/store/    settings and the roster file
    docs/portal-reference.md   every selector, quirk and measurement

Build the exe with `python -m PyInstaller rmx.spec --noconfirm`.
