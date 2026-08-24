"""Resource Matrix — v1 build (August 2026, strict).

Implements docs/superpowers/specs/2026-08-24-resource-matrix-design.md.

The load-bearing rule: actual hours come ONLY from the time ledger. sprint_details'
`Dev Actual Hrs`/`QA Actual Hrs` are ticket-LIFETIME totals repeated on every sprint
row (4,233 multi-sprint tickets, all with identical values), so summing them
overcounts by up to 11x. See assert_no_double_count().
"""
from __future__ import annotations

import csv
import collections
import datetime
import json
import os
from pathlib import Path

RAW = Path(__file__).parent / "Raw Data"
PERIOD = "2026-08"
PERIOD_START = datetime.date(2026, 8, 1)
PERIOD_END = datetime.date(2026, 8, 31)
AS_OF = datetime.date(2026, 8, 24)
HOURS_PER_DAY = 7

# --- roster decisions (spec §4.2) -------------------------------------------
UNPARK = {"M.Lark", "B.Casey", "A.Garnet"}      # auto-parked joiners, now included
EXTRA_EXCLUDE = {"Hayden", "sydney"}             # confirmed excluded
NO_DEPT_EXCLUDE = {"sterling", "skyler", "frankie", "sutton", "fallon"}

# sprint_details assignee variants -> roster username (spec §4.1)
ALIASES = {
    "Kerry Bristow": "lennon",   "Shiloh Onyx": "user10",
    "Oakley.Dale": "A.Dale",       "Ivory Casey": "ivory",
    "Yael ur Timber": "yael.timber", "S M Logan Dakota": "logan.dakota",
    "M Gardner": "m.gardner",         "Yardley Carter": "s.carter",
    "Indigo": "user09",            "Zephyr Dakota": "zephyr",
}

# --- completion (spec §5.3) -------------------------------------------------
DEV_DONE_GROUPS = {"QA", "Releasing", "Completed"}
QA_DONE_GROUPS = {"Releasing", "Completed"}
# Group is trusted EXCEPT here: dev and QA are both finished, the ticket is merely
# queued for CSQA to check. Its `Development` group is a mislabel.
GROUP_OVERRIDE = {"18 - Internal CSQA UAT": "Completed"}

BLOCKED_STATUSES = {
    "03 - Clarification Required", "05 - Unable to Replicate",
    "08 - Pending Client Approval", "14 - Waiting for Change Set",
    "Specialist Review Required",
}
STALE_DAYS = 21


def num(s) -> float:
    try:
        return float((s or "").strip().replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def read(name):
    with open(RAW / name, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def d10(s):
    s = (s or "")[:10]
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        return None


# ---------------------------------------------------------------- roster ----
def build_roster():
    """username -> {display, dept, team, capacity, workdays}. Included members only."""
    wtr_path = Path(os.path.expanduser("~/.contoso/wtr_roster.json"))
    wtr = json.loads(wtr_path.read_text(encoding="utf-8"))["members"]
    excluded = {m["username"] for m in wtr if not m["included"]}
    excluded |= EXTRA_EXCLUDE | NO_DEPT_EXCLUDE
    excluded -= UNPARK

    roster, dropped = {}, []
    for r in read("current_month_team_wise_report.csv"):
        if r["Row Type"] != "Employee":
            continue
        u = r["Username"]
        rec = {
            "display": r["Employee Name"].strip(),
            "dept": r["Department"], "team": r["Team"],
            "capacity": num(r["Monthly Capacity (Hours)"]),
            # The portal's own denominator: capacity elapsed as at the as-of date.
            # Reported alongside full-month capacity because the portal's
            # "Current Utilization Percent" divides by THIS, and a report that
            # silently uses a different denominator reads as broken next to it
            # (73% here vs 95% there, on identical hours).
            "expected": num(r["Expected Burn Till Today"]),
            "workdays": num(r["Working Days"]),
            "total_workdays": num(r["V: Total Working Days"]),
        }
        if u in excluded:
            dropped.append((u, rec))
        else:
            roster[u] = rec
    # Names we know about but chose not to count. Includes people absent from the
    # August export entirely (leavers, no-department staff), so the ledger can tell
    # "excluded on purpose" apart from "identity we failed to resolve".
    known_excluded = set(excluded) | {rec["display"] for _u, rec in dropped}
    return roster, dropped, known_excluded


def resolver(roster):
    """Resolve a ledger/sprint/ticket assignee string to a roster username."""
    by_user = {u.lower(): u for u in roster}
    by_disp = {v["display"].lower(): u for u, v in roster.items()}
    alias = {k.lower(): v for k, v in ALIASES.items()}

    def resolve(name):
        n = (name or "").strip()
        if not n:
            return None
        key = n.lower()
        if key in alias:
            tgt = alias[key]
            return tgt if tgt in roster else None
        return by_user.get(key) or by_disp.get(key)
    return resolve


# ------------------------------------------------------------ status map ----
def status_groups():
    """status -> group, learned from Open_Tickets, frozen with explicit additions."""
    seen = collections.defaultdict(set)
    for r in read("Open_Tickets_2026-08-24.csv"):
        s, g = (r["status"] or "").strip(), (r["status group"] or "").strip()
        if s:
            seen[s].add(g)
    ambiguous = {s: g for s, g in seen.items() if len(g) > 1}
    if ambiguous:
        raise SystemExit(f"status->group is ambiguous, refusing to guess: {ambiguous}")
    m = {s: next(iter(g)) for s, g in seen.items()}
    m["Closed"] = "Completed"          # 94.3% of sprint rows; absent from an OPEN export
    m.update(GROUP_OVERRIDE)
    return m


def phase_done(status, groups):
    g = groups.get((status or "").strip())
    if g is None:
        return None, None              # unclassifiable -> quarantine
    return g in DEV_DONE_GROUPS, g in QA_DONE_GROUPS


# ---------------------------------------------------------------- ledger ----
def load_ledger(resolve, known_names):
    """(user, ticket, date) -> hours for the period.

    Excluded-by-decision and genuinely-unresolvable are counted separately. Merging
    them would hide an identity bug behind a roster decision: a typo'd assignee and
    a deliberately excluded leaver would look identical in the validation output.
    """
    hours = []
    excluded_h = collections.Counter()
    unresolved_h = collections.Counter()
    blank = 0
    for r in read("time_ledger_review__ytd_.csv"):
        day = d10(r["TASK_DATE"])
        if not day or not (PERIOD_START <= day <= PERIOD_END):
            continue
        dur = num(r["DURATION"])
        if dur == 0:
            blank += 1
            continue
        u = resolve(r["UserName"])
        if u is None:
            raw = (r["UserName"] or "").strip()
            (excluded_h if raw in known_names else unresolved_h)[raw] += dur
            continue
        hours.append((u, (r["SupportId"] or "").strip(), day, dur))
    return hours, {"blank_duration_rows": blank,
                   "excluded_by_decision": excluded_h,
                   "unresolved_identity": unresolved_h}


# --------------------------------------------------------------- sprints ----
def august_sprints():
    """Sprints that CONCLUDED in the period, with their rows.

    Membership is "dev window ENDS inside the period", not "lies wholly inside it".
    The wholly-inside rule was wrong: it came from the August-only capacity limit,
    but commitment is built from estimates and needs no capacity at all. It hid
    every sprint straddling July -- `API DEV JUL - AUG 2026`, `DEV - WEB - JUL - AUG`,
    `TradeDesk-SPRINT-3.2.3-AUGUST-2026` -- understating company commitment 1,206h against
    a true 4,758h, and Development 588h against 2,369h.

    Ending-in-period also keeps each sprint counted exactly once across months, which
    prorating by window overlap would not.

    Sprint_Status is captured because it is load-bearing for reliability: a sprint
    still In Progress has most of its work unfinished by definition, so mixing it
    with a Closed sprint makes a team look like it delivered nothing. As of
    2026-08-24 every DEV sprint runs to Aug 31 -- seven days past the as-of date.
    """
    rows = collections.defaultdict(list)
    win, status = {}, {}
    for r in read("sprint_details.csv"):
        name = (r["Sprint"] or "").strip()
        if not name:
            continue
        ds, de = d10(r["sp_dev_start_date"]), d10(r["sp_dev_end_date"])
        if not (ds and de):
            continue
        if not (PERIOD_START <= de <= PERIOD_END):
            continue
        rows[name].append(r)
        win[name] = (ds, de)
        status[name] = (r["Sprint_Status"] or "").strip()
    return rows, win, status


def assert_no_double_count(sprint_rows):
    """The regression guard from spec §3.1. Ticket 14176 spans 11 sprints."""
    seen = collections.defaultdict(set)
    for name, rs in sprint_rows.items():
        for r in rs:
            t = (r["Ticket"] or "").strip()
            if t:
                seen[t].add(name)
    multi = {t: s for t, s in seen.items() if len(s) > 1}
    return multi


# ---------------------------------------------------------------- tables ----
def main():
    roster, dropped, known_excluded = build_roster()
    resolve = resolver(roster)
    groups = status_groups()
    ledger, quarantine = load_ledger(resolve, known_excluded)
    sprint_rows, sprint_win, sprint_status = august_sprints()

    # ---- per-person actual hours
    burned = collections.Counter()
    for u, _t, _d, h in ledger:
        burned[u] += h

    # ---- sprinted vs unsprinted (spec §3.2)
    # Deliberately a WIDER net than the August-only sprints used for commitment:
    # any sprint whose window OVERLAPS the period counts a ticket as sprinted.
    # Using the August-only set here understated coverage badly (12% vs the true
    # figure), because work on straddling sprints such as `API DEV JUL - AUG 2026`
    # got miscounted as unplanned. Commitment still uses the strict set, since that
    # is bounded by the capacity we actually have.
    sprint_tickets = set()
    for r in read("sprint_details.csv"):
        starts = [d10(r["sp_dev_start_date"]), d10(r["sp_qa_start_date"])]
        ends = [d10(r["sp_dev_end_date"]), d10(r["sp_qa_end_date"])]
        for s, e in zip(starts, ends):
            if s and e and s <= PERIOD_END and e >= PERIOD_START:
                t = (r["Ticket"] or "").strip()
                if t:
                    sprint_tickets.add(t)
                break
    sprinted = collections.Counter()
    for u, t, _d, h in ledger:
        if t and t in sprint_tickets:
            sprinted[u] += h

    # ---- commitment / completion / spillover, attributed by assignee team
    commit = collections.Counter()
    done = collections.Counter()
    spill = collections.Counter()
    # Same three, restricted to Closed sprints. Reliability is only meaningful here;
    # an In Progress sprint has not had the chance to finish its work yet.
    commit_closed = collections.Counter()
    done_closed = collections.Counter()
    inflight = collections.Counter()
    unclassified = collections.Counter()
    for name, rs in sprint_rows.items():
        is_closed = sprint_status.get(name) == "Closed"
        for r in rs:
            dev_done, qa_done = phase_done(r["status"], groups)
            if dev_done is None:
                unclassified[(r["status"] or "(blank)").strip()] += 1
                continue
            for who, est, is_done in (
                (r["AssignedDev"], num(r["DEV Estimate Hrs"]), dev_done),
                (r["AssignedQA"], num(r["QA Estimate Hrs"]), qa_done),
            ):
                u = resolve(who)
                if u is None or est == 0:
                    continue
                commit[u] += est
                (done if is_done else spill)[u] += est
                if is_closed:
                    commit_closed[u] += est
                    if is_done:
                        done_closed[u] += est
                else:
                    inflight[u] += est

    # ---- blocked / stalled from open tickets
    blocked = collections.Counter()
    stalled = collections.Counter()
    for r in read("Open_Tickets_2026-08-24.csv"):
        u = resolve(r["assigned to"])
        if u is None:
            continue
        est = num(r["Dev Estimate Hrs"]) + num(r["QA Estimate Hrs"])
        if (r["status"] or "").strip() in BLOCKED_STATUSES:
            blocked[u] += est
        if num(r["days since update"]) >= STALE_DAYS:
            stalled[u] += est

    return dict(roster=roster, dropped=dropped, burned=burned, sprinted=sprinted,
                commit=commit, done=done, spill=spill, blocked=blocked,
                stalled=stalled, ledger=ledger, sprint_rows=sprint_rows,
                sprint_win=sprint_win, sprint_status=sprint_status,
                commit_closed=commit_closed, done_closed=done_closed,
                inflight=inflight, quarantine=quarantine,
                unclassified=unclassified, groups=groups,
                multi=assert_no_double_count(sprint_rows))


if __name__ == "__main__":
    st = main()
    print(f"roster included      : {len(st['roster'])}")
    print(f"roster excluded      : {len(st['dropped'])}")
    print(f"ledger rows (Aug)    : {len(st['ledger'])}")
    print(f"august sprints       : {len(st['sprint_rows'])}")
    print(f"burned total         : {sum(st['burned'].values()):.1f}h")
    print(f"commitment total     : {sum(st['commit'].values()):.1f}h")
    print(f"completed total      : {sum(st['done'].values()):.1f}h")
    print(f"spillover total      : {sum(st['spill'].values()):.1f}h")
    print(f"multi-sprint tickets : {len(st['multi'])} (counted once each)")
    q = st["quarantine"]
    print(f"blank DURATION rows  : {q['blank_duration_rows']}")
    print(f"excluded by decision : {sum(q['excluded_by_decision'].values()):.1f}h "
          f"{dict(q['excluded_by_decision'])}")
    print(f"UNRESOLVED identity  : {sum(q['unresolved_identity'].values()):.1f}h "
          f"{dict(q['unresolved_identity'])}")
    if st["unclassified"]:
        print("unclassified status:", dict(st["unclassified"]))
