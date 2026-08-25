"""Render Tables 1, 2 and 4 from build_tables.main()."""
from __future__ import annotations

import collections
import datetime

import build_tables as B

WEEKS = [32, 33, 34]          # complete ISO weeks wholly inside August 2026
WEEKDAYS_IN_MONTH = 21        # August 2026 calendar weekdays


def pct(n, d):
    return f"{100 * n / d:.0f}%" if d else "--"


def fmt(x):
    return f"{x:,.0f}"


def span(a, b):
    """'Aug 10-16' / 'Jul 27-Aug 2'. %-d is not portable to Windows."""
    return (f"{a:%b} {a.day}-{b.day}" if a.month == b.month
            else f"{a:%b} {a.day}-{b:%b} {b.day}")


# ------------------------------------------------------------------ table 2 --
def table2(st):
    roster = st["roster"]
    rows, dept_of = [], {}
    agg = collections.defaultdict(lambda: collections.Counter())

    for u, rec in roster.items():
        for key in (("D", rec["dept"]), ("T", rec["dept"], rec["team"])):
            a = agg[key]
            a["ppl"] += 1
            a["cap"] += rec["capacity"]
            a["exp"] += rec["expected"]
            a["burn"] += st["burned"].get(u, 0.0)
            a["sprinted"] += st["sprinted"].get(u, 0.0)
            a["commit"] += st["commit"].get(u, 0.0)
            a["done"] += st["done"].get(u, 0.0)
            a["spill"] += st["spill"].get(u, 0.0)
            a["blocked"] += st["blocked"].get(u, 0.0)
            a["stalled"] += st["stalled"].get(u, 0.0)
            a["commit_closed"] += st["commit_closed"].get(u, 0.0)
            a["done_closed"] += st["done_closed"].get(u, 0.0)
            a["inflight"] += st["inflight"].get(u, 0.0)
        dept_of[u] = rec["dept"]

    depts = sorted({r["dept"] for r in roster.values()},
                   key=lambda d: -agg[("D", d)]["cap"])
    out = []
    for d in depts:
        out.append(("dept", d, agg[("D", d)]))
        teams = sorted({r["team"] for r in roster.values() if r["dept"] == d},
                       key=lambda t: -agg[("T", d, t)]["cap"])
        for t in teams:
            out.append(("team", t, agg[("T", d, t)]))

    total = collections.Counter()
    for d in depts:
        total.update(agg[("D", d)])
    out.append(("total", "Company Total", total))
    return out


# ------------------------------------------------------------------ table 1 --
def table1(st):
    """Per (team, sprint) scorecard rows, attributed by assignee team."""
    roster, resolve = st["roster"], st["resolve"]
    groups = st["groups"]
    per = collections.defaultdict(lambda: collections.Counter())

    for name, rs in st["sprint_rows"].items():
        ds, _de = st["sprint_win"][name]
        for r in rs:
            dev_done, qa_done = B.phase_done(r["status"], groups)
            if dev_done is None:
                continue
            est_start = B.d10(r["Estimate Start Date"])
            added = bool(est_start and est_start > ds)
            for who, est, is_done in (
                (r["AssignedDev"], B.num(r["DEV Estimate Hrs"]), dev_done),
                (r["AssignedQA"], B.num(r["QA Estimate Hrs"]), qa_done),
            ):
                u = resolve(who)
                if u is None or est == 0:
                    continue
                # (dept, team), never team alone: "Night Shift" exists in both
                # Development and Business Services, and keying on the name merged
                # them, then double-counted the hours into each department.
                a = per[((roster[u]["dept"], roster[u]["team"]), name)]
                bucket = "added" if added else "orig"
                a[bucket] += est
                if is_done:
                    a[bucket + "_done"] += est
                elif bucket == "orig":
                    a["orig_spill"] += est
    return per


# ------------------------------------------------------------------ table 4 --
def table4(st):
    roster = st["roster"]
    burn = collections.defaultdict(float)
    for u, _t, day, h in st["ledger"]:
        wk = day.isocalendar()[1]
        if wk in WEEKS:
            burn[(wk, roster[u]["dept"])] += h
            burn[(wk, roster[u]["dept"], roster[u]["team"])] += h

    cap = collections.defaultdict(float)
    for u, rec in roster.items():
        weekly = rec["capacity"] * 5 / WEEKDAYS_IN_MONTH
        for wk in WEEKS:
            cap[(wk, rec["dept"])] += weekly
            cap[(wk, rec["dept"], rec["team"])] += weekly

    depts = sorted({r["dept"] for r in roster.values()})
    rows = []
    for wk in WEEKS:
        mon = datetime.date.fromisocalendar(2026, wk, 1)
        sun = datetime.date.fromisocalendar(2026, wk, 7)
        for d in depts:
            teams = {r["team"] for r in roster.values() if r["dept"] == d}
            over = sum(1 for t in teams
                       if cap[(wk, d, t)] and burn[(wk, d, t)] > cap[(wk, d, t)])
            rows.append({
                "week": span(mon, sun),
                "wk": wk, "dept": d,
                "cap": cap[(wk, d)], "burn": burn[(wk, d)],
                "avail": cap[(wk, d)] - burn[(wk, d)],
                "over": over, "teams": len(teams),
            })
    return rows


if __name__ == "__main__":
    st = B.main()
    st["resolve"] = B.resolver(st["roster"])

    print("=" * 96)
    print("TABLE 2 - Department / Team rollup, August 2026 (Aug 1-24)")
    print("=" * 96)
    hdr = (f"{'Department / Team':<30}{'Ppl':>4}{'NetCap':>8}{'Burned':>8}"
           f"{'ToDate':>7}{'Month':>7}"
           f"{'Commit':>8}{'InFlt':>7}{'ClsdCm':>7}{'ClsdDn':>7}{'Rely':>6}"
           f"{'Blockd':>7}{'Stalld':>7}{'Sprnt%':>7}")
    print(hdr)
    print("  ToDate = vs capacity elapsed (matches the portal). Month = vs full-month "
          "capacity.")
    print("  Rely = completed/committed on CLOSED sprints only.")
    print("-" * 116)
    for kind, label, a in table2(st):
        name = label if kind != "team" else "  - " + label
        line = (f"{name:<30}{int(a['ppl']):>4}{fmt(a['cap']):>8}{fmt(a['burn']):>8}"
                f"{pct(a['burn'], a['exp']):>7}{pct(a['burn'], a['cap']):>7}"
                f"{fmt(a['commit']):>8}"
                f"{fmt(a['inflight']):>7}{fmt(a['commit_closed']):>7}"
                f"{fmt(a['done_closed']):>7}"
                f"{pct(a['done_closed'], a['commit_closed']):>6}"
                f"{fmt(a['blocked']):>7}{fmt(a['stalled']):>7}"
                f"{pct(a['sprinted'], a['burn']):>7}")
        if kind != "team":
            print("-" * 116)
        print(line)

    print()
    print("=" * 96)
    print("TABLE 1 - Sprint scorecard by team, August 2026 sprints")
    print("=" * 96)
    per = table1(st)
    by_team = collections.defaultdict(list)
    for (team, sprint), a in per.items():
        by_team[team].append((sprint, a))
    for team in sorted(by_team, key=lambda t: -sum(x["orig"] + x["added"]
                                                   for _s, x in by_team[t])):
        sprints = sorted(by_team[team], key=lambda kv: st["sprint_win"][kv[0]][0])
        print(f"\n{team}   ({len(sprints)} sprint(s) wholly inside August)")
        for s, a in sprints:
            ds, de = st["sprint_win"][s]
            status = st["sprint_status"].get(s, "?")
            orig, added = a["orig"], a["added"]
            flag = "" if status == "Closed" else "   << UNFINISHED - completion not yet meaningful"
            print(f"   {s[:44]:<44} {span(ds, de):<14} [{status}]{flag}")
            print(f"      original committed {orig:>7.0f}h   completed {a['orig_done']:>7.0f}h"
                  f"   spillover {a['orig_spill']:>7.0f}h   reliability {pct(a['orig_done'], orig):>5}")
            print(f"      added after start  {added:>7.0f}h   completed {a['added_done']:>7.0f}h"
                  f"   unplanned rate {pct(added, orig + added):>5}")

    print()
    print("=" * 96)
    print("TABLE 4 - Trailing weekly load by department (complete weeks only)")
    print("=" * 96)
    print(f"{'Week':<14}{'Department':<20}{'EffCap':>8}{'Burned':>8}{'Avail':>8}{'Util':>6}{'TeamsOver':>11}")
    print("-" * 96)
    last = None
    for r in table4(st):
        if last is not None and r["wk"] != last:
            print("-" * 96)
        last = r["wk"]
        print(f"{r['week']:<14}{r['dept']:<20}{fmt(r['cap']):>8}{fmt(r['burn']):>8}"
              f"{fmt(r['avail']):>8}{pct(r['burn'], r['cap']):>6}"
              f"{str(r['over']) + ' of ' + str(r['teams']):>11}")
