# Portal reference — Resource Timeline

Findings from live inspection of `portal.contoso.example` on 2026-09-21. This is
the working knowledge a scraper needs; everything here was observed, not
assumed.

## The API cannot be used

Every API response is AES-GCM encrypted inside a `{"payload": "<ciphertext>"}`
envelope — **62 of 62 calls, none in the clear**. The request carries
`encryptedKey`, `iv`, `encryptedData`, `authTag`, `timestamp`, `nonce` and
`sessionId`. The API also lives on a separate host, `portal.contoso.example`.

Reading it would mean reimplementing the portal's client-side crypto: fragile
against any key rotation, and a deliberate circumvention of a control the
vendor built. **The rendered DOM is the source.**

## Page and controls

| What | Where |
|---|---|
| Page | `https://portal.contoso.example/timeledger/resource-sheet` |
| Start / End date | `input[type=date]`, ISO `YYYY-MM-DD`, first and second |
| Resource picker | button under the `Resources` label, opens 76 checkboxes |
| Person card header | `.flex.items-center.justify-between.p-3` (click toggles) |
| Day cell | `.date-cell-hover` (only days WITH content have this class) |
| Tooltip | `.resource-timeline-tooltip` (hover only) |
| Ticket row in tooltip | `[title="Open ticket in new tab"]` |

**Date order matters.** Setting a start date later than the current end date is
silently rejected and reverts. Moving the window forward: set End first.
Moving it backward: set Start first.

**Real pointer events are required for the tooltip.** JS-dispatched
`mouseenter`/`mouseover` do not trigger it; Playwright's `hover()` does.

## The ~14 resource cap

**The portal only computes data for roughly the first 14 selected resources.
Everyone past that silently shows `0.0h`.** It does not error.

Proven: with all 76 selected, only positions 1–13 had data. After unticking the
first 14, `Indigo Callan`, `Lane Whitaker` and `Eden Dakota` showed 26.6h
between them — the same three had read `0.0h` moments earlier when they sat
below position 14.

**Consequence for the scraper:** page the resource selection in batches of ~10
to stay clear of the limit. Six passes covers 76 people.

**Consequence for anyone using the screen by hand:** a full-team selection
shows zeros that look like real numbers.

## Identity has no stable key

The resource checkboxes carry **no id, value or data attribute** — only the
display name in the adjacent label. And names are not unique: `Rowan Casey`
appears twice, with nothing in the DOM to tell the two apart.

Near-collisions that must not be confused: `Emerson Logan` / `Emerson Jesse`,
`Sterling Casey` / `Sterling Orion`, `Underwood Keller` / `Underwood Marlowe`, `Hartley Salem` /
`Hartley Bellamy`.

So the roster must map display name → username, and the duplicate pair needs
resolving by hand or by position.

## The day cell

```html
<div class="... date-cell-hover">
  <div class="text-sm font-medium mb-1 text-gray-700">03</div>
  <div class="flex-1 flex flex-col justify-center">
    <div><div class="text-xs font-bold text-green-600">1.1h</div>
         <div class="text-[9px] ...">Burned</div></div>
  </div>
</div>
```

Text form: `03 | 7.8h | Allocated | 7.8h | Burned`. A day may also read
`Holiday` or `Leave` instead of hours. **Holidays are per person** — Parker Dakota
had only 14 Aug, while Abdul Khatri and Ivory Riley had 14 and 26 Aug, which
matches the portal's per-location holiday calendar. Leave is per person and
dated.

## The tooltip — the granular source

Hovering a day cell gives the full breakdown:

```
Aug 3, 2026
ALLOCATED
  #75130  DEV  0.3h  Activities are not displayed in the Activity Viewer Dashboard
                     Sprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA
  #74761  DEV  2.5h  Not showing correct time stamp under Position watch
                     Sprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA   Burned: 2.5h
  #74869  DEV  5.0h  Testing - Enhancement - TradeDesk Margin Detail ...
                     Sprint: TradeDesk-SPRINT-3.2.3-AUGUST-2026 - DEV-QA   Burned: 1.6h
UNALLOCATED BURNED
  #68995  Unalloc.  3.7h  Release issues / Code issues / technical tasks
Total Allocated: 7.8h    Total Burned: 7.8h
```

Section headers are `ALLOCATED` (purple) and `UNALLOCATED BURNED` (orange).
It reconciles exactly: `0.3 + 2.5 + 5.0 = 7.8` allocated,
`2.5 + 1.6 + 3.7 = 7.8` burned.

This single source carries every column the matrix needs — planned hours, the
sprint each belongs to, burned hours per ticket, and the unplanned split — at
**per-day** granularity. Daily granularity is what makes a month total exact:
sum the days inside the month and no date-offset correction is required.

## Validation against the YTD TimeLedger export

`Parker Dakota`, burned hours:

| Window | Timeline | `Raw Data/` CSV | |
|---|---|---|---|
| 1–31 Aug | 135.5h | — | full month |
| 1–22 Aug | **105.8h** | **105.6h** | matches within display rounding |

The CSV is a snapshot taken mid-day on 24 Aug, so the correct comparison is a
narrowed window — and it ties out. **No ±3 day padding was needed for this
person**; asking for 1–22 Aug returned 1–22 Aug.

Five other people did NOT reconcile (see open questions). The working theory is
that they were the wrong people — selection is by display name only, and the
list contains duplicates and near-collisions.

## Open questions

1. Why do `Perry Onyx`, `Umber Oakley`, `Ivory Riley` and `Brooks Kai`
   show far fewer burned hours here than in the YTD export? Wrong person
   picked, or a genuine difference in what the timeline counts?
2. Where exactly does the reported ±3 day offset apply? It did not appear on
   this screen for `Parker Dakota`.
3. `Rowan Casey` × 2 — which is which?

---

# The Reports section — the better source

Found after the timeline work, and it supersedes it.

    Reports -> Custom Reports -> search -> "View Data" -> "Export CSV"

The rendered report is a 35-column table identical to the files in `Raw Data/`,
with an **Export CSV** button. These are the reports that produced them:

| Report | File |
|---|---|
| Current Month team wise report | `current_month_team_wise_report.csv` |
| Current Month Resource Utilization with details | `current_month_resource_utilization_with_details.csv` |
| Employee Monthly Capacity Utilization Report | `employee_monthly_capacity_utilization_report.csv` |
| Time Ledger Review (YTD) | `time_ledger_review__ytd_.csv` |

Period variants exist: **Current Month, Last Month, MTD, T-7, YTD, Last Year**,
plus one named `Resource Matrix(Last Month)`. 108 custom reports in total.

## Why this beats scraping the Resource Timeline

| | Resource Timeline | Report export |
|---|---|---|
| Run time | 20-30 min (~1,500 hovers) | seconds |
| Coverage | ~14 resources per request | all 57 |
| **Burned hours** | **undercounts badly** | complete |
| Identity | display name only | carries `USERNAME` |

The timeline is not merely slower, it is **wrong**. Measured against the YTD
export for August 2026: `Ivory Riley` 11.7h vs 76.2h burned, `Brooks Kai`
3.9h vs 99.8h. Only `Parker Dakota` reconciled (105.8h vs 105.6h), which is what
made the discrepancy visible rather than plausible.

The reports also carry a `USERNAME` column, which removes the name-matching
problem and the `Rowan Casey` ambiguity entirely — neither has to be solved.

## Selectors

| What | Where |
|---|---|
| Page | `/reports/custom` |
| Search box | the `input` whose placeholder matches /search/i |
| Run | `tbody tr button[title="View Data"]` |
| Export | the `Export CSV` button that appears with the data table |
| Rendered table | the LAST `table` on the page, 35 columns, 25 rows a page |

Setting the search box needs the native value setter
(`Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set`)
followed by an `input` event — assigning `.value` directly does not reach
Angular's binding.

## Still open

Whether these reports accept an arbitrary date range, or whether the periods
are fixed in their SQL. If fixed, the app should offer the named periods it
can actually answer rather than a free date picker that silently returns the
wrong month.

---

# Holidays and leave — verified 2026-09-21

Two pages, both plain `<table>` markup, both pageable to 100 rows. The Weekly
Time Reports app already scrapes them and its parsers transfer directly.

| Page | Columns |
|---|---|
| `/timeledger/holidays` | `Id, Name, Type, Date, Location` |
| `/timeledger/user-holidays` | `ID, Type, From Date, To Date, User` |

Leave keys on **username**, not display name, so it joins cleanly to the ledger
with no name matching. Types observed: `Leave`, `Half Day`, `Sick`,
`LateIn/EarlyOut`. Weekly Time Reports weights LateIn/EarlyOut at **zero** on
purpose — being late does not excuse the day, it means less of it was
delivered, and weighting it above zero would make a late person read better
than a punctual one.

Per-user `Location` lives on the Administration → Users → **Edit User** form,
alongside `Department` and `Team`. Options are Onshore and Offshore. It is not
on the user list, so reading it costs one form open per person.

## The flat-holiday error in the team-wise report

The whole August 2026 calendar is three records:

| Date | Holiday | Location | Day |
|---|---|---|---|
| 3 Aug | Simcoe Day | Onshore | Monday |
| 14 Aug | Independence Day Pakistan | Offshore | Friday |
| 26 Aug | 12 Rabi ul Awwal | Offshore | Wednesday |

So the correct count is **Offshore 2, Onshore 1, Karachi 0** — no Karachi
entry exists after 2019.

`current_month_team_wise_report.csv` gives **every one of the 57 people
`V: Public Holidays = 3`**, and an identical `V: Total Working Days = 21`. It
is counting every holiday record in the month and ignoring location.

Consequence, at a 7 hour day:

| Location | Charged | Actual | Capacity understated by |
|---|---|---|---|
| Offshore | 3 | 2 | **7h per person** |
| Onshore | 3 | 1 | **14h per person** |

Understating capacity inflates Utilisation and Load for everybody, which is the
direction that makes a team look busier than it is. It also explains why
`employee_monthly_capacity_utilization_report.csv` disagrees with team-wise for
12 of 57 people by exactly one or two days.

**Consequence for this app:** capacity must be built from the holidays page
filtered by each person's location, plus their own leave records — not from the
team-wise `V:` columns. The engine already takes day counts as inputs, so this
is a change of source, not of arithmetic.

---

# Audit findings — 2026-09-22

## 1. Leave was double counted (FIXED)

The leave table holds duplicates AND overlapping ranges. Measured live:
**15 of 100 records were exact repeats** — same user, same type, same dates.
And ranges overlap:

    1090  Leave  21 Sep -> 21 Sep   cameron.monroe
    1109  Leave  21 Sep -> 22 Sep   cameron.monroe
    1107  Leave  22 Sep -> 22 Sep   cameron.monroe

Three records, two days. Summing records counts both days twice.

Effect of exact duplicates alone: lane.whitaker 3.0 days against a true 1.5,
hartley.salem 2.0 against 1.0, oliver.dakota 2.0 against 1.0. **Leave was doubled**,
and every phantom day came straight out of that person's capacity.

**Fix:** leave is resolved per DAY, not per record. Each date carries the
heaviest weight claimed for it and is counted once. A half day recorded
alongside a full day resolves to a full day — the person was away.

## 2. Capacity was lost on restart (FIXED)

Holidays and leave fetched by a refresh lived in memory only. The next launch
silently reverted to the export's own day counts, and every number moved with
no explanation. They are now saved to `portal_holidays.json` and
`portal_leave.json` and reloaded at startup.

## 3. The two reports disagree about a working day

| Source | Hours per day |
|---|---|
| Current Month team wise report | **7** (126h = 18 days x 7) |
| User Scheduled and Actual Effort | **8** (CAPACITY column, 1,172 of 1,232 rows) |

The brief specified 7. This is unresolved and moves every capacity figure by
14%. It needs a decision, not a guess.

## 4. Working days per person are not weekday counts

September 2026 has 22 Mon-Fri weekdays. The team-wise export reports
`V: Total Working Days` of 22, 23, 24, 25 and **26**. Every person above 22
also has leave, and the excess tracks their leave — so the portal appears to
be adding days back for leave taken, which inflates capacity for exactly the
people who were absent.

Capacity parity still holds (56 of 56) because the export is internally
consistent: `Working Days = V: Total Working Days - V: User Holidays`. It is
consistent and wrong.

## 5. The right source: User Scheduled and Actual Effort

    USER | DEPARTMENT | TEAM | DATE | CAPACITY | ACTUAL HOURS |
    ACTUAL BILLABLE | NON-BILLABLE | SCHEDULED HOURS |
    UNSCHEDULED HOURS | SCHEDULED ACTUAL HOURS

Per user, PER DAY, with capacity, burned, planned and the unplanned split in
one place — every column the matrix needs. Being daily, it back-dates
natively: any period is a row filter, and no date-offset correction applies.

1,232 rows, 55 users, 2026-09-08 to 2026-10-07.

## 6. Why no report can be back-dated today

The report's SQL hardcodes its window and takes **no parameters**:

    and dbo.CALENDAR.CALENDAR_DATE > GETDATE() - 15
    and dbo.CALENDAR.CALENDAR_DATE < GETDATE() + 15

That is the whole reason "current month" reports cannot answer for a past
month — the period is baked into the query, not passed in. The SQL is editable
and a New Report button exists, so a parameterised copy would solve it. That is
a change to a production portal and needs a decision from its owner.

---

# Root cause of the capacity mismatch — proven from the SQL, 2026-09-22

The report's own header states the intent:

    - Capacity = 7 hours per working day
    - Excludes weekends, public holidays and user holidays
    - Half Day leave counts as 0.5 day

Seven hours is correct and confirmed. The implementation does not match the
intent, in three separate ways.

## Defect 1 — "late" is charged as a full day of absence

    SUM(CASE WHEN uh.ID IS NULL         THEN 0
             WHEN uht.NAME = 'Half Day' THEN 0.5
             ELSE 1 END) AS UserHolidays

`ELSE 1` catches **LateIn/EarlyOut**, which is the most common record in the
whole leave table. Being late is not absence — it means less of the day was
delivered, not that the day did not exist.

**Underwood, September 2026.** His only two leave records are:

    1063  LateIn/EarlyOut  9 Sep
    1034  LateIn/EarlyOut  3 Sep

He was late twice. The report charges him 2.0 user-holiday days:

| | Report | Correct |
|---|---|---|
| Working days | 20 | 22 |
| Capacity | 140h | **154h** |
| Utilisation | 81.2% | **73.8%** |

Fourteen hours removed from a man who was merely late twice, and his
utilisation inflated by 7.4 points as a result.

**Company-wide: 45 LateIn/EarlyOut records across 21 people = 315 phantom
hours** removed from September capacity.

## Defect 2 — duplicate leave rows multiply the working-day count

    CROSS JOIN WorkingDays w
    LEFT JOIN user_holidays uh
        ON uh.USER_ID = e.us_id
       AND w.WorkDate BETWEEN uh.FROM_DATE AND uh.TO_DATE
    ...
    COUNT(*) AS WorkingDaysInMonth

The LEFT JOIN multiplies rows: a day carrying two leave records becomes two
rows, so `COUNT(*)` counts that working day twice and `UserHolidays` counts the
absence twice. Both inflate together, which is why the error hides — the export
stays internally consistent while being wrong.

Measured: 15 of 100 live leave records are exact duplicates, and ranges overlap
on top of that. It is why `V: Total Working Days` reads 22, 23, 24, 25 and 26
in a month with exactly 22 weekdays, and why every person above 22 has leave.

## Defect 3 — holidays are not filtered by location

    LEFT JOIN HOLIDAYS h
        ON h.IS_DELETED = 0
       AND CAST(h.DATE AS DATE) = w.WorkDate

No location predicate. Every person is charged every holiday in the month,
Offshore or Onshore. August 2026 holds three holiday records, only two of them
Offshore, so all 57 people were charged 3 instead of 2.

## What this app does instead

| | Portal | This app |
|---|---|---|
| LateIn/EarlyOut | 1.0 day | **0.0** |
| Duplicate leave rows | counted twice | **counted once** |
| Overlapping ranges | counted twice | **counted once** |
| Half day + full day, same date | 1.5 days | **1.0 day** |
| Holidays | all locations | **Offshore only** |
| Hours per day | 7 | 7 |

Verified: Underwood September = **154h** here against the portal's 140h.

These corrections only apply once holidays and leave have been fetched
(**Refresh from portal**). Without them the app falls back to the export's own
columns and inherits all three defects — which is why the fetched calendar is
now saved to disk rather than held in memory.
