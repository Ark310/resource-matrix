# Resource Matrix — Design

**Date:** 2026-08-24
**Status:** Awaiting review
**Author:** Abdul Khatri (with Claude)

## 1. Goal

Produce four resource-matrix tables from portal exports, with correct, defensible
calculations and a validation output that proves their accuracy. Automation (a SQL
report on the portal) is a later phase and explicitly out of scope here.

The images in `Expected Output/` are **illustrative mockups**, not reconciliation
targets. Confirmed with the requester. Evidence: Table 2 and Table 3 are the same
image; mockup company capacity is 3,100h against 6,874h in the real export; mockup
"API Development" net capacity is 420h against 504h real. The mockups define the
*shape* — columns, hierarchy, intent. This spec defines the *numbers*.

## 2. Data sources

| File | Authoritative for | Not usable for |
|---|---|---|
| `time_ledger_review__ytd_.csv` | **Actual hours.** Per person, per ticket, per date. 41,690 entries, 2026-01-01 → 2026-08-24. | Anything before 2026-01-01. |
| `sprint_details.csv` | Sprint windows, estimates, ticket status, assignees. 23,806 rows, 1,606 sprints. | **Actual hours — see §3.1.** |
| `Open_Tickets_2026-08-24.csv` | Status→group map, staleness. 961 open tickets. | Closed work (by definition absent); forward demand — 95% of its estimate dates have lapsed (§6, Table 4). |
| `employee_monthly_capacity_utilization_report.csv` | Capacity per person. 57 people. | Anyone outside those 57 — see §3.4. |
| `current_month_team_wise_report.csv` | Department/Team assignment, SP/NS cross-check. | History (single month snapshot). |
| `current_month_resource_utilization_with_details.csv` | Department/Team for the roster seed. | Metrics — mostly empty. |

## 3. Critical findings that shape the design

### 3.1 `sprint_details` hours are ticket-lifetime totals, not per-sprint

`Dev Actual Hrs`, `QA Actual Hrs`, `DEV Estimate Hrs` and `QA Estimate Hrs` repeat
the ticket's whole-life value on every sprint row it appears in.

Of the **4,233 tickets appearing in more than one sprint, all 4,233 have identical
actual hours on every row. Zero exceptions.** Ticket `14176` carries 1,347.18 dev
hours across 11 sprints — naive summing yields 14,819h for 1,347h of work. These
tickets span **17,109 of 23,806 rows (72%)**.

**Rule: never sum `Dev Actual Hrs` or `QA Actual Hrs`.** All actual hours come from
the time ledger. This must be pinned by a regression test using ticket `14176`.

Estimates are also lifetime values, but by decision (§5.4) an estimate is counted
once per sprint the ticket is committed to — a team re-commits to finishing it each
sprint. That is deliberate, not an oversight.

### 3.2 62% of logged time is on tickets never in any sprint

30,971 of 50,147 ledger hours sit on tickets absent from every sprint. Restricting
to 2026 sprints moves coverage from 38% to 35% — so this is structural, not a
windowing artifact. The work is real: Analysis 7,689h, Testing 5,865h, Coding
4,120h, Deployment 1,830h, Release Testing 1,249h.

**Consequence:** sprint-derived Load and Reliability describe roughly a third of
actual effort, and company-wide unplanned-work rate lands near 62%. Every table
must carry a visible sprint-coverage figure so this is never mistaken for an error.

### 3.3 The time ledger is trustworthy

Validated against `current_month_team_wise_report`: 39 of 57 people reconcile
exactly. All 18 discrepancies are **Aug 24 snapshot timing** — the two exports were
pulled at different moments on a partial day. Traced at ticket level for
`Dakota.Radley`: totals differ by 0.18h; the ledger holds 8 Aug-24 entries the
team-wise snapshot lacks, and team-wise holds one entry (ticket 77430, 2.01h) the
ledger lacks.

Independently, `V: Burned Tickets Detail` parses to exactly `Actual Burned Hours`
for 49 of 50 people, and its `[SP]`/`[NS]` tags reconcile exactly to
`Sprinted Hours`/`Non-Sprinted Hours`. The one exception, Ridley Nova, is off by
0.65h across 27 tickets — a rounding artifact, reported not hidden.

**Closed months (Jan–Jul) are stable. The current month will never tie exactly**
while it is in flight. The validation sheet states the drift rather than hiding it.

### 3.4 The capacity export is August-only, and the "missing" people are leavers

Two facts that together set v1's scope.

**First: capacity covers one period only** — `2026-08-01` to `2026-08-31`.
`V: Total Working Days` is 21 for everyone, `V: Public Holidays` 3 for everyone,
and `V: User Holidays` (personal leave) varies 0–17 days. There is **no capacity
for any month before August, for anyone.**

**Second: the twelve people who log time but have no capacity row are leavers and
one joiner**, not an export defect. Their monthly ledger patterns are unambiguous:

| Who | 2026 monthly pattern | Reading |
|---|---|---|
| `easton` | 124h, then nothing | left January |
| `user05` | 103, 71, 5, — | left March |
| `m.muzammil` | 183, 146, 143, 116, — | left April |
| `Blake` | 200, 108, 90, 26, — | left April |
| `teagan` | tapers to 25h, stops July | left July |
| `zephyr` | steady ~120h/mo, stops August | left end of July |
| `azmul.perry` | *starts* April, runs to July | joiner, then stops |

So the 57-person export is the **correct current roster for August**. These people
were not employed in August; having no August capacity is right.

**Decision: v1 is August-only and strict.** No historical capacity is reconstructed
and no approximation is used. History accumulates as the report is run each month —
this is a weekly/monthly practice starting now, not a backfill exercise.

Consequences, all exact:

- **Table 4** gets three complete weeks: W32 (Aug 3–9), W33 (Aug 10–16), W34
  (Aug 17–23). W31 straddles July; W35 is the incomplete current week. That is one
  week *more* than the mockup showed.
- **Table 1** gets every team's current sprint, all wholly inside August.
  Business Services additionally gets a genuine **4-sprint history**, because its
  weekly cadence puts four whole sprints inside August:
  `Aug 3-8 Week 1` (23 tickets), `Aug 10-16 Week 2` (24), `Aug 17-22 Week 3` (33),
  `Aug 24-31 Week 4` (15).
- **DEV teams have no previous sprint in v1** — theirs straddle July
  (`API DEV JUL - AUG 2026`, `DEV - WEB - JUL - AUG`,
  `TradeDesk-SPRINT-3.2.3-AUGUST-2026`). Those columns read
  *"accumulating from Aug 2026"* rather than showing an approximation.
- **All pre-August hours are out of scope**, which makes every leaver — and
  `azmul.perry`, who logged zero August hours — irrelevant to v1.

### 3.5 Data quality issues to quarantine, not silently drop

- ~10 `sprint_details` rows with shifted columns (`Sprint_Status` = `10`/`15`/`3`;
  `Sprint_Type` = a person's name).
- 9 `sprint_details` rows with blank status.
- 85 ledger rows with blank `DURATION`.
- Mojibake in some sprint names (`DL␣DEV - 2024 JUNE WEEK 2-3`).
- `DONOT_BILL` is 100% empty; `$FLAG` is uniformly `0`. Both ignored.
- `Is this ticket Parked` is 332 `N` / 629 blank, **zero `Y`** — unusable as a
  blocked signal. Hence §5.6.

Every quarantined row appears in the validation sheet with its reason.

## 4. Roster and identity resolution

Forked from `~/.contoso/wtr_roster.json` into a matrix-specific file so tuning one
report cannot move the other's published numbers.

Schema follows WTR: `username`, `display_name`, `department`, `team`, `aliases`,
`included`. Departments and teams seed from the August export's `Department` and
`Team` columns.

**Identity is the sharpest edge in this build.** The three sources disagree:

- `time_ledger.UserName` — usernames. Clean.
- `Open_Tickets.assigned to` — usernames. 46 of 53 match directly.
- `sprint_details.AssignedDev` / `AssignedQA` — **mixed** usernames, display names,
  and spelling variants.

### 4.1 Confirmed aliases (all 10 fold in)

| In `sprint_details` | Resolves to |
|---|---|
| `Kerry Bristow` | `lennon` (Lennon Bristow) |
| `Shiloh Onyx` | `user10` (Perry Onyx) |
| `Oakley.Dale` | `A.Dale` (Oakley Dale) |
| `Ivory Casey` | `ivory` (Ivory Riley) |
| `Yael ur Timber` | `yael.timber` (Yael Timber) |
| `S M Logan Dakota` | `logan.dakota` (Fletcher Brooks Logan Dakota) |
| `M Gardner` | `m.gardner` (Brooks Gardner) |
| `Yardley Carter` | `s.carter` (Brooks Yardley) |
| `Indigo` | `user09` (Indigo Callan) |
| `Zephyr Dakota` | `zephyr` |

Fuzzy matching is **not** used at runtime. It produced plausible-but-wrong pairings
during analysis — `harlow.casey`→`rowan.casey`, `user91`→`kai`,
`Hollis Arden`→`Micah Arden`, `Upton Ossian`→`Ridley Nova`, all scoring
0.64–0.77. High enough to auto-accept and be wrong. The alias table is explicit and
hand-confirmed.

### 4.2 Inclusion decisions

**v1 roster: 50 of the 57 in the August export.**

**Newly included — three auto-parked joiners.** WTR's `merge_portal_users` adds any
new portal user with `department=""` and `included=False` *by design*, so a joiner
is never silently folded into a published number. These three were parked that way,
never deliberately excluded, and the August export now supplies what was missing:

| Who | Department | Team | August hours |
|---|---|---|---|
| `M.Lark` | SQA | WEB/API SQA | 98.1h |
| `B.Casey` | Development | DL DEV | 93.6h |
| `A.Garnet` | SQA | TradeDesk SQA | 81.1h |

273 hours of active August work that would otherwise vanish.

**Kept included despite zero August hours:** `ashby` (CSQA / KHI CSQA) — 126h
capacity, 18 working days, zero recorded leave, and no logged time after July.
Confirmed still employed. Their team reads 0% utilisation, which is correct and
surfaces the under-logging rather than hiding it.

**Excluded:** `sterling`, `skyler`, `frankie`, `sutton`, `fallon` (no department in any
source, and `Management` is not one of the seven real departments); `Hayden`,
`sydney` (confirmed); service and test accounts (`admin`, `TFS`, `portal_health`,
`Contoso1`, `support`, `qa_test`).

**Moot for v1:** every leaver from §3.4, plus `azmul.perry` — assigned to
Deployment when needed, but with zero August hours they contribute nothing under
August-only scope. Ten of the eleven originally-unknown sprint names (`Alex Chen`,
`alex.chen2`, `harlow.casey`, `user90`, `Hollis Arden`, `user91`, `kai.kendall`,
`priya.patel`, `Upton Ossian`, `sam.rivera`) have **zero 2026 hours** — all
historical leavers.

**Unresolved assignees** go to a quarantine bucket, reported per-name with hours,
never silently dropped.

## 5. Core definitions

### 5.1 Net capacity — roster-derived

Verified exactly against all 57 rows:

```
working_days   = V:Total Working Days − V:Public Holidays − V:User Holidays
net_capacity   = working_days × 7 hours
```

Both identities hold for **57 of 57** people with zero exceptions (Aug: 21 − 3 − 0
= 18 × 7 = 126h). Team capacity is the sum over *included* members.

`sp_dev_max_effort` / `sp_qa_max_effort` are carried as a **cross-check column**,
not the primary source — they are populated on only 8,397 (dev) and 10,537 (qa) of
23,806 rows, so older sprints have none.

### 5.2 Team attribution — by assignee's roster team

DEV hours and DEV estimates attribute to `AssignedDev`'s roster team; QA to
`AssignedQA`'s. **Not** by sprint name.

Rationale: sprints leak across teams. The `API DEV - (17 AUG - 31 AUG 2026)` sprint
carries tickets assigned to `walker` (Deployment) and `Chandler Darcy` (SQA).
Sprint names are also 1,606 inconsistent strings — a fragile parsing surface.

**Consequence to state on the report:** a Table 1 column headed "API Development"
means *work done by API DEV people*, not *the sprint named API DEV*.

### 5.3 Completion — status group, not status number

Status→group is learned from `Open_Tickets` (28 statuses, **no ambiguity** — every
status maps to exactly one group), then **frozen into a reviewable config file** so
a new portal status cannot silently become unclassifiable.

```
DEV phase complete  ⟸  status group ∈ {QA, Releasing, Completed}
QA  phase complete  ⟸  status group ∈ {Releasing, Completed}
Closed              ⟹  Completed        (hardcoded — see below)
blank status        ⟹  quarantine
```

`Closed` covers **22,459 rows (94.3%)** and has no group, because closed tickets are
absent from an *open* tickets export. Hardcoded per explicit confirmation.

**Status-group overrides.** The group is trusted except where it is demonstrably
wrong about the work state. Overrides are explicit, listed here, and live in the
same reviewable config as the map itself:

| Status | Group says | Treated as | Why |
|---|---|---|---|
| `18 - Internal CSQA UAT` | `Development` | **DEV complete + QA complete** | Dev and QA are both finished; the ticket is queued for CSQA to check. The `Development` group is a mislabel. Confirmed by the requester. |

**One consequence accepted knowingly:** `14 - Waiting for Change Set` has group
`Releasing`, so it **is** both dev- and qa-complete despite sounding like a wait
state. It is simultaneously counted as Blocked under §5.6 — intentional: the work
is done, the ticket is stuck.

When the SQL version is built, read `status group` from the portal's own status
table rather than inferring it.

### 5.4 Sprint-scoped hours and commitment

```
sprint_dev_hours(S, T) = Σ ledger.DURATION
                         where person   = resolve(T.AssignedDev)
                           and ticket    = T.Ticket
                           and TASK_DATE ∈ [S.sp_dev_start_date, S.sp_dev_end_date]
```

QA equivalently over the QA window. Ledger `SupportId` joins to `sprint_details.Ticket`.

**Commitment: the full estimate counts in every sprint the ticket is committed to.**
Standard practice absent remaining-estimate snapshots, and it keeps Load meaningful.
Carried-over work is counted more than once across sprints by design.

### 5.5 Original vs added work — two labelled proxies, side by side

No "added to sprint on" timestamp exists, so this cannot be computed directly. Both
proxies are reported as **separate labelled rows**, never blended:

- **Est-date proxy:** added if `Estimate Start Date > sp_dev_start_date`. Measures
  when work was *scheduled to begin*, not when it entered scope. Will misclassify.
- **Non-sprinted proxy:** from the `[SP]`/`[NS]` split. A real portal-computed
  field, but monthly and per-person, not per-sprint.

They measure different things and will disagree. Showing the spread is the point —
it lets us judge which is credible before committing to one.

### 5.6 Blocked and Stalled — two separate columns

The Parked flag is unusable (§3.5), so two distinct measures, never unioned:

- **Blocked (status)** — *confirmed.* `03 - Clarification Required`,
  `05 - Unable to Replicate`, `08 - Pending Client Approval`,
  `14 - Waiting for Change Set`, `Specialist Review Required`.
  → 69 open tickets, ~618 estimated hours.
- **Stalled (≥21d no update):** from `days since update`. → 202 open tickets (~79th
  percentile).

They overlap on only 27 tickets. Unioning them would call 315 of 961 open tickets
blocked and conflate two different problems.

**Known limitation, accepted deliberately.** Blocked is defined *semantically* —
blocked by an external dependency — not by where work actually accumulates. The
data shows these five statuses move fast (median idle 4–5 days for the three
largest), while the real congestion sits elsewhere:

| Status | Tickets | Est hrs | Median idle |
|---|---|---|---|
| `10 - In TFS Queue` | 66 | **1,960** | **98 days** |
| `04 - Scoping` | 202 | 1,062 | 4 days |
| `09 - Scheduling` | 31 | 750 | 5 days |

`10 - In TFS Queue` holds 1,960 estimated hours idle for a median of over three
months. It is **excluded from Blocked on purpose** — sitting in a queue is normal
workflow, not an impediment — and the Stalled column catches 46 of those 66 anyway.
Keeping the two columns semantically distinct is the point.

## 6. Table specifications

### Table 1 — Sprint scorecard (per team; current / previous / N-sprint average)

| Row | Formula |
|---|---|
| Net capacity | §5.1, prorated to the sprint window |
| Original committed effort | Σ estimates where `Estimate Start Date ≤ sprint start` |
| Work added — est-date proxy | Σ estimates where `Estimate Start Date > sprint start` |
| Work added — non-sprinted proxy | §5.5 |
| Original commitment completed | Σ estimates of original tickets that are phase-complete |
| Added work completed | same, for added tickets |
| Original spillover | Σ estimates of original tickets **not** phase-complete at sprint end |
| Commitment reliability | original completed ÷ original committed |
| Unplanned-work rate | added ÷ (original + added) |

**Averaging:** per-working-day normalised, then scaled to the current sprint's
length. Sprints are wildly unequal — API DEV runs 19 sprints ever, at irregular
intervals, while BS-BM runs clean weekly sprints. A raw sum ÷ 6 would be
meaningless.

**Window limit in v1 (§3.4):** capacity exists for August only, so the average is
built solely from sprints wholly inside August.

- **Business Services: a real 4-sprint average** — its weekly cadence puts four
  whole sprints inside the month.
- **Every other team: current sprint only.** Previous Sprint and N-Sprint Average
  read *"accumulating from Aug 2026"*, never a number derived from partial capacity.

The column **always states the actual sprint count used per team** — e.g.
"Business Services: 4-sprint average". A partial average is never presented as a
full one.

### Table 2 — Department and team rollup

Hierarchy is the **raw export structure as-is**: no invented mapping to the mockup's
3-department shape. In v1 this yields **5 departments over 16 teams** — HR and PMO
drop out automatically (§10).

Columns: Net Capacity · Original Commitment · Load (commitment ÷ capacity) ·
Completed · Reliability (completed ÷ commitment) · Spillover · Unplanned *(two
proxy columns)* · Blocked (status) · Stalled (≥21d).

Plus a **sprint-coverage column** per §3.2, so a low Completed figure is
immediately attributable to unsprinted work rather than read as underperformance.

### Table 3 — parked

Identical to Table 2 in the mockups. **Not built in v1** — Morgan to be asked what he
intended before a third view is built on a guess.

Candidate dimensions, if it turns out to be a real table (all computable from
existing data): by **client** — which would surface that 44.6% of August hours are
booked to Contoso itself rather than client delivery; by **activity type**
(Analysis 22.8%, Testing 18.9%, Coding 17.6%, Code Review 5.0%); or by **project**
(TradeDesk Client Server, Business Modeling, TradeDesk Web Portal V4.0, SalesHub, Rest API).

### Table 4 — Trailing weekly load by department

**This is a trailing view, not a forecast.** The "Forecast" column headings from the
mockup are dropped.

Why: 95% of unsprinted demand (7,338 of 7,755h) has estimate dates already in the
past, and Committed is 54% lapsed. Genuinely forward-dated demand is 417h total,
covering only W35–W37 and then near-empty until W53. A forward forecast would
report that the portal's estimate dates aren't maintained, not that teams have no
work.

The mockup confirms the trailing reading. Its two weeks — Aug 10–16 and Aug 17–23 —
are **ISO W33 and W34, the last two complete weeks** before the Aug 24 as-of date.

| Column | Formula |
|---|---|
| Week | ISO week, labelled by date range |
| Department | roster department |
| Effective Capacity | monthly net capacity ÷ working days in month × working days in that week |
| Committed Effort | estimates of tickets in sprints whose window overlaps the week, prorated across the sprint window, attributed by assignee team |
| Actual Burned | Σ ledger `DURATION` in that week — **authoritative** |
| Available Capacity | effective capacity − actual burned |
| Utilisation | actual burned ÷ effective capacity |
| Teams Over Capacity | count of teams in dept with utilisation > 100%, over team count |

**Incomplete weeks are excluded.** 2026-08-24 is a **Monday** — the first day of
W35, which holds 145.4h against ~1,500h for a typical full week. Including it would
report ~10% utilisation. The table ends at the last complete week.

**Window in v1: three weeks — W32, W33, W34.** Capacity exists for August only
(§3.4), so only weeks wholly inside August qualify. The ledger holds 34 complete
weeks, but W01–W31 have no capacity to divide by. The window widens by roughly four
weeks per month as capacity exports accumulate.

Weekly capacity is **prorated**, because the capacity export gives holiday *counts*
but not *dates*. A week containing a holiday reads slightly high. A holiday-calendar
export would make this exact.

## 7. Validation output

The deliverable that answers "verify its accuracy":

1. **Ledger vs team-wise** per-person reconciliation, with expected Aug-24 snapshot drift called out.
2. **Roster capacity vs `Monthly Capacity`** field — expect exact.
3. **Roster capacity vs `sp_*_max_effort`** — divergence between theoretical and declared capacity.
4. **SP/NS parse vs `Sprinted`/`Non-Sprinted Hours`** — expect exact.
5. **Multi-sprint de-duplication proof** — ticket `14176` counted once, not 11 times.
6. **Quarantine register** — every dropped row with its reason.
7. **Unattributed hours** — per-name breakdown of unresolved assignees.
8. **Excluded-hours report** — the §3.4 people, by department.
9. **Sprint count used** per team for the average.
10. **Sprint coverage %** per team.

## 8. Module structure

```
rm/
  core/
    roster.py     identity resolution, aliases, inclusion
    ledger.py     period-scoped actual hours
    sprints.py    windows, commitment, completion, DE-DUPLICATION
    capacity.py   net capacity, weekly proration
    tables.py     T1, T2, T4 assembly (T3 parked)
    validate.py   the §7 checks
  store/
    roster.py     matrix_roster.json load/save (WTR's fail-loud semantics)
tests/
```

`load_roster` keeps WTR's behaviour: a **missing** file falls back to the seed, an
**unparseable** file raises. Curated departments, exclusions and aliases must never
be silently overwritten by a stray comma.

## 9. Open items

**Nothing blocks v1.** All decisions needed to build Tables 1, 2 and 4 are settled.

**Outstanding, none blocking:**

1. **Ask Morgan what Table 3 was meant to be** (§6). Parked until answered.
2. *Improves future runs:* monthly capacity exports kept from now on, so history
   accumulates and Table 1's Previous Sprint / N-Sprint Average fill in.
3. *Optional:* holiday-calendar export (dates, not counts), to make Table 4's
   weekly capacity exact rather than prorated.

**Anomalies to surface on the first run, not fix in code** — all are what the data
says, and each needs a human to confirm or correct at source:

- `SF DEV` reads **11%** utilisation (2 people, 252h capacity, 28.6h logged) and
  `SF SQA` **18%** (1 person, 126h, 23.2h).
- `ashby` reads **0%** — full capacity, no logged time since July (§4.2).
- **62% of logged time is on unsprinted tickets** (§3.2).
- **44.6% of August hours are booked to Contoso itself** rather than to a client.

## 10. v1 scope — what gets built now

Tables 1, 2 and 4, August 2026 only, from a **50-person roster**.

Verified department figures for Aug 1–24 (net capacity from §5.1, hours from the
ledger):

| Department | People | Net capacity | Burned | Utilisation |
|---|---|---|---|---|
| Development | 19 | 2,222 | 1,625.1 | 73% |
| SQA | 16 | 1,914 | 1,415.7 | 74% |
| CSQA | 6 | 721 | 457.2 | 63% |
| Business Services | 5 | 630 | 436.8 | 69% |
| Deployment | 4 | 504 | 457.0 | 91% |
| **Company** | **50** | **5,992** | **4,391.7** | **73%** |

HR and PMO drop out automatically: one person each (`Emerson.Jesse`, `user11`), both
already excluded, both with zero 2026 hours. Under the raw-departments hierarchy
they would otherwise have rendered as permanent 0% rows.

## 11. Out of scope

- SQL report / portal automation — the explicit next phase.
- Table 3 — parked pending Morgan (§6).
- Any pre-August period. Not a backfill exercise; history accumulates from now (§3.4).
- Any reconciliation against the mockup numbers (§1).
