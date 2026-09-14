"""Month-scoped resource metrics for the redefined report.

Every figure is for the calendar month. Definitions follow the brief:

  Available Capacity for the Month  (working days - absences) x 7 h, the same
                                    "expected hours" the Weekly Time Report uses
                                    (wtr/core/metrics.py: reported * standard_hours)
  Hours Logged                      time ledger, summed for the month
  Actual Capacity                   available capacity / hours logged
  Capacity as per Sprints           declared sprint effort (sp_dev/qa_max_effort)
  Scheduled Hours                   ticket estimates in sprints concluding this month
  Load                              scheduled hours / available capacity
  Spillover                         tickets not finished at sprint end, carrying forward
  Unplanned Work                    hours logged on tickets in no sprint
  Throughput                        tickets reaching Releasing / Completed
  Estimate vs Actual                ticket estimate against ledger hours on that ticket

Blocked has been removed.
"""
from __future__ import annotations

import collections
import csv
import datetime

import build_tables as B

RAW = B.RAW
PERIOD_START, PERIOD_END = B.PERIOD_START, B.PERIOD_END
DONE_GROUPS = {"Releasing", "Completed"}


def d10(s):
    return B.d10(s)


def num(s):
    return B.num(s)


def ledger_all_dates(resolve, roster):
    """Every ledger entry, not just the month, keyed by ticket.

    Estimate-vs-actual needs this: a ticket's estimate covers its whole life, so
    comparing it against one month of hours understates the actual on anything that
    started earlier. The ledger runs from 1 Jan 2026.
    """
    by_ticket = collections.defaultdict(lambda: collections.defaultdict(float))
    for r in csv.DictReader(open(RAW / "time_ledger_review__ytd_.csv",
                                 encoding="utf-8-sig")):
        tid = (r["SupportId"] or "").strip()
        h = num(r["DURATION"])
        if not tid or not h:
            continue
        u = resolve(r["UserName"])
        if u is None:
            continue
        rec = roster[u]
        by_ticket[tid][(rec["dept"], rec["team"])] += h
    return by_ticket


def sprints_ending_in_month():
    """Sprint -> window, status, declared effort. Keyed on the dev end date so each
    sprint counts once, in the month it concluded."""
    out = {}
    for r in csv.DictReader(open(RAW / "sprint_details.csv", encoding="utf-8-sig")):
        name = (r["Sprint"] or "").strip()
        ds, de = d10(r["sp_dev_start_date"]), d10(r["sp_dev_end_date"])
        if not (name and ds and de):
            continue
        if not (PERIOD_START <= de <= PERIOD_END):
            continue
        out.setdefault(name, {
            "start": ds, "end": de,
            "status": (r["Sprint_Status"] or "").strip(),
            "dev_effort": num(r["sp_dev_max_effort"]),
            "qa_effort": num(r["sp_qa_max_effort"]),
            "rows": [],
        })["rows"].append(r)
    return out


def compute(st):
    """Month metrics per (dept, team), per dept, and company-wide.

    Ticket-level counts (throughput, spillover) are held as SETS at every level and
    counted distinctly, because one ticket can carry a dev assignment in one team and
    a QA assignment in another. Summing team rows would double-count it; each level
    is therefore counted from its own set, and rows deliberately do not add up.

    Hour-level figures are attributed per PHASE -- dev estimate to the dev assignee's
    team, QA estimate to the QA assignee's -- so those do add up cleanly.
    """
    roster, resolve, groups = st["roster"], st["resolve"], st["groups"]
    sprints = sprints_ending_in_month()

    per = collections.defaultdict(collections.Counter)
    done_t = collections.defaultdict(set)      # scope -> completed tickets
    spill_t = collections.defaultdict(set)     # scope -> unfinished tickets
    ticket_est, ticket_done = {}, {}

    for u, rec in roster.items():
        k = (rec["dept"], rec["team"])
        per[k]["ppl"] += 1
        per[k]["avail"] += rec["capacity"]
        per[k]["logged"] += st["burned"].get(u, 0.0)
        per[k]["sprinted"] += st["sprinted"].get(u, 0.0)

    for name, sp in sprints.items():
        share = collections.Counter()
        for r in sp["rows"]:
            for who, est in ((r["AssignedDev"], num(r["DEV Estimate Hrs"])),
                             (r["AssignedQA"], num(r["QA Estimate Hrs"]))):
                u = resolve(who)
                if u is not None and est:
                    share[(roster[u]["dept"], roster[u]["team"])] += est
        total_share = sum(share.values())
        declared = sp["dev_effort"] + sp["qa_effort"]
        for k, v in share.items():
            per[k]["sprint_cap"] += declared * v / total_share if total_share else 0.0

        for r in sp["rows"]:
            tid = (r["Ticket"] or "").strip()
            grp = groups.get((r["status"] or "").strip())
            if grp is None:
                continue
            finished = grp in DONE_GROUPS
            if tid:
                ticket_est[tid] = num(r["DEV Estimate Hrs"]) + num(r["QA Estimate Hrs"])
                # a ticket counts as delivered if ANY sprint row shows it finished
                ticket_done[tid] = ticket_done.get(tid, False) or finished
            for who, est in ((r["AssignedDev"], num(r["DEV Estimate Hrs"])),
                             (r["AssignedQA"], num(r["QA Estimate Hrs"]))):
                u = resolve(who)
                if u is None or not est:
                    continue
                dep, team = roster[u]["dept"], roster[u]["team"]
                per[(dep, team)]["scheduled"] += est
                if not finished:
                    per[(dep, team)]["spill_hours"] += est
                if tid:
                    bucket = done_t if finished else spill_t
                    bucket[(dep, team)].add(tid)
                    bucket[dep].add(tid)
                    bucket["*"].add(tid)

    # Actual hours against those tickets, over the ticket's whole life to date, so
    # it is comparable with the lifetime estimate. Month-only hours are reported
    # separately as "logged".
    lifetime = ledger_all_dates(resolve, roster)
    for tid in ticket_est:
        for k, h in lifetime.get(tid, {}).items():
            per[k]["actual"] += h
    for u, tid, _day, h in st["ledger"]:
        if tid and tid in ticket_est:
            rec = roster[u]
            per[(rec["dept"], rec["team"])]["actual_month"] += h

    for k in per:
        per[k]["unplanned"] = per[k]["logged"] - per[k]["sprinted"]
        per[k]["throughput"] = len(done_t[k])
        per[k]["spill_tickets"] = len(spill_t[k] - done_t[k])

    scopes = {"team": per, "done": done_t, "spill": spill_t}
    company = {
        "tickets": len(ticket_est),
        "throughput": sum(1 for v in ticket_done.values() if v),
        "spill_tickets": sum(1 for v in ticket_done.values() if not v),
        # tickets whose assignee could not be resolved to an included team; they
        # appear in the company count but in no team row
        "unattributed_done": sum(1 for t, v in ticket_done.items()
                                 if v and t not in done_t["*"]),
        "unattributed_spill": sum(1 for t, v in ticket_done.items()
                                  if not v and t not in spill_t["*"]),
        "spill_est": sum(ticket_est[t] for t, v in ticket_done.items() if not v),
        "est_total": sum(ticket_est.values()),
        "sprints": len(sprints),
        "declared": sum(s["dev_effort"] + s["qa_effort"] for s in sprints.values()),
    }
    return per, company, sprints, scopes


def rows(per, scopes):
    """Ordered dept -> team rows plus a company total.

    Hour columns sum. Ticket counts are re-derived from each scope's own set, so a
    department is not the sum of its teams where a ticket spans two of them.
    """
    done_t, spill_t = scopes["done"], scopes["spill"]
    depts = sorted({d for d, _t in per},
                   key=lambda d: -sum(per[k]["avail"] for k in per if k[0] == d))
    out, total = [], collections.Counter()
    for d in depts:
        agg = collections.Counter()
        for k in [k for k in per if k[0] == d]:
            agg.update(per[k])
        agg["throughput"] = len(done_t[d])
        agg["spill_tickets"] = len(spill_t[d] - done_t[d])
        out.append(("dept", d, agg))
        for k in sorted([k for k in per if k[0] == d], key=lambda k: -per[k]["avail"]):
            out.append(("team", k[1], per[k]))
    for k in per:
        total.update(per[k])
    total["throughput"] = len(done_t["*"])
    total["spill_tickets"] = len(spill_t["*"] - done_t["*"])
    out.append(("total", "Company Total", total))
    return out


if __name__ == "__main__":
    st = B.main()
    st["resolve"] = B.resolver(st["roster"])
    per, company, sprints, scopes = compute(st)
    print(f"roster                      : {sum(int(a['ppl']) for a in per.values())} people")
    print(f"sprints concluding in month : {company['sprints']}")
    print(f"declared sprint effort      : {company['declared']:,.0f} h")
    print(f"distinct tickets            : {company['tickets']}")
    print(f"throughput (completed)      : {company['throughput']}")
    print(f"spillover tickets           : {company['spill_tickets']}")
    print()
    hdr = (f"{'Department / Team':<24}{'Ppl':>4}{'Avail':>8}{'Logged':>8}{'ActCap':>8}"
           f"{'SprCap':>8}{'Sched':>8}{'Load':>7}{'Thru':>6}{'EstHrs':>8}{'ActHrs':>8}"
           f"{'Var':>7}{'SpillT':>7}{'SpillH':>8}{'Unpl':>8}")
    print(hdr); print("-" * len(hdr))
    for kind, label, a in rows(per, scopes):
        name = label if kind != "team" else "  " + label
        ac = f"{100*a['avail']/a['logged']:.0f}%" if a["logged"] else "-"
        ld = f"{100*a['scheduled']/a['avail']:.0f}%" if a["avail"] else "-"
        var = a["actual"] - a["scheduled"]
        print(f"{name:<24}{int(a['ppl']):>4}{a['avail']:>8,.0f}{a['logged']:>8,.0f}"
              f"{ac:>8}{a['sprint_cap']:>8,.0f}{a['scheduled']:>8,.0f}{ld:>7}"
              f"{int(a['throughput']):>6}{a['scheduled']:>8,.0f}{a['actual']:>8,.0f}"
              f"{var:>+7,.0f}{int(a['spill_tickets']):>7}{a['spill_hours']:>8,.0f}"
              f"{a['unplanned']:>8,.0f}")
