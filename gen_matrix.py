"""Populate the four requested mockup tables with real, verified values.

Every figure ties to the rollup already circulated to the team:
  capacity 5,992 | logged 4,392 | committed 4,266 | closed 2,678 | completed 1,966
  reliability 73% | blocked 615 | unplanned 2,703 (62%)

Cells with no data source are rendered as an explicit "no source" marker, never
filled with a plausible-looking number.
"""
from __future__ import annotations

import collections
import datetime
import html

import build_tables as B
import render_tables as R

OUT = "docs/resource-matrix-aug-2026.html"
CHROME = open("docs/_chrome.html", encoding="utf-8").read()
WEEKS = [32, 33, 34]
WD_MONTH = 21          # calendar weekdays in August 2026

# Public holidays by DATE, as confirmed by the business:
#   Independence Day    Fri 14 Aug 2026  -> ISO week 33
#   Eid Milad un-Nabi   Wed 26 Aug 2026  -> ISO week 35 (excluded, incomplete week)
# Weekly capacity used to prorate the month evenly, which understated any full week
# and overstated the holiday week. Dating them fixes both.
#
# The month's working days are derived from THIS calendar, not from the portal's
# holiday count. The portal deducts three August public holidays where the calendar
# confirms two, so its monthly capacity is one day lighter than the calendar implies.
# We take the portal's monthly capacity as given -- it is the figure already
# circulated and it reconciles exactly -- and spread it across the calendar's
# working days, so the weekly figures sum back to the monthly total precisely.
HOLIDAYS = frozenset({
    datetime.date(2026, 8, 14),
    datetime.date(2026, 8, 26),
})
NONE = '<span class="ns">no source</span>'


def e(s):
    return html.escape(str(s))


def n0(x):
    return f"{x:,.0f}"


def pc(a, b):
    return f"{100 * a / b:.0f}%" if b else None


def wkdays(a, b, lo=None):
    n, d = 0, a
    while d <= b:
        if d.weekday() < 5 and (lo is None or d >= lo):
            n += 1
        d += datetime.timedelta(days=1)
    return n


def month_working_days(year=2026, month=8):
    """Weekdays in the month that are not a public holiday."""
    d = datetime.date(year, month, 1)
    n = 0
    while d.month == month:
        if d.weekday() < 5 and d not in HOLIDAYS:
            n += 1
        d += datetime.timedelta(days=1)
    return n


def week_working_days(wk, year=2026, month=8):
    """Weekdays in an ISO week that fall in the month and are not a public holiday."""
    mon = datetime.date.fromisocalendar(year, wk, 1)
    return sum(1 for i in range(7)
               if (d := mon + datetime.timedelta(days=i)).weekday() < 5
               and d.month == month and d not in HOLIDAYS)


def statusof(p):
    return ("Green", "p-ok") if p < 100 else (
        ("Amber", "p-warn") if p <= 110 else ("Red", "p-over"))


def load_state():
    st = B.main()
    st["resolve"] = B.resolver(st["roster"])
    return st


def rollup(st):
    """Aggregate to dept and (dept, team) in the mockup's column set."""
    roster = st["roster"]

    def agg(keyfn):
        d = collections.defaultdict(collections.Counter)
        for u, rec in roster.items():
            a = d[keyfn(rec)]
            a["ppl"] += 1
            a["cap"] += rec["capacity"]
            a["exp"] += rec["expected"]
            a["burn"] += st["burned"].get(u, 0)
            a["spr"] += st["sprinted"].get(u, 0)
            a["commit"] += st["commit"].get(u, 0)
            a["inf"] += st["inflight"].get(u, 0)
            a["cc"] += st["commit_closed"].get(u, 0)
            a["dc"] += st["done_closed"].get(u, 0)
            a["blk"] += st["blocked"].get(u, 0)
        return d

    D = agg(lambda r: r["dept"])
    T = agg(lambda r: (r["dept"], r["team"]))
    rows, total = [], collections.Counter()
    for dep in sorted(D, key=lambda x: -D[x]["cap"]):
        rows.append(("dept", dep, D[dep]))
        total.update(D[dep])
        for k in sorted([k for k in T if k[0] == dep], key=lambda k: -T[k]["cap"]):
            rows.append(("team", k[1], T[k]))
    rows.append(("total", "Company Total", total))
    return rows


def weekly_team(st):
    """Per (week, dept, team): capacity, prorated committed demand, logged."""
    roster = st["roster"]
    resolve = st["resolve"]
    burn = collections.defaultdict(float)
    for u, _t, day, h in st["ledger"]:
        w = day.isocalendar()[1]
        if w in WEEKS:
            burn[(w, roster[u]["dept"], roster[u]["team"])] += h
    # Per-week, using real holiday dates. A person's monthly capacity already has
    # holidays and personal leave deducted, so it is spread across the month's
    # effective working days and each week takes its own share.
    cap = collections.defaultdict(float)
    for _u, rec in roster.items():
        cap[(rec["dept"], rec["team"])] += rec["capacity"]

    demand = collections.defaultdict(float)
    names = collections.defaultdict(set)
    for name, rs in st["sprint_rows"].items():
        ds, de = st["sprint_win"][name]
        allw = sorted({(ds + datetime.timedelta(days=i)).isocalendar()[1]
                       for i in range((de - ds).days + 1)})
        inw = [w for w in allw if w in WEEKS]
        if not inw:
            continue
        for r in rs:
            dd, _qd = B.phase_done(r["status"], st["groups"])
            if dd is None:
                continue
            for who, est in ((r["AssignedDev"], B.num(r["DEV Estimate Hrs"])),
                             (r["AssignedQA"], B.num(r["QA Estimate Hrs"]))):
                u = resolve(who)
                if u is None or est == 0:
                    continue
                k = (roster[u]["dept"], roster[u]["team"])
                share = est / max(1, len(allw))
                for w in inw:
                    demand[(w,) + k] += share
                    names[(w,) + k].add(name)
    # cap holds MONTHLY capacity per team; scale per week at read time
    weekly = collections.defaultdict(float)
    for k, c in cap.items():
        for w in WEEKS:
            weekly[(w,) + k] = c * week_working_days(w) / month_working_days()
    return weekly, demand, burn, names


def api_dev_sprints(st):
    """The API DEV team's own current and previous sprint."""
    per = R.table1(st)
    cur = per.get((("Development", "API DEV"), "API DEV - (17 AUG - 31 AUG 2026)"))
    prev = per.get((("Development", "API DEV"), "API DEV JUL - AUG 2026"))
    team = [u for u, r in st["roster"].items() if r["team"] == "API DEV"]
    capm = sum(st["roster"][u]["capacity"] for u in team)
    burn = sum(st["burned"].get(u, 0) for u in team)
    spr = sum(st["sprinted"].get(u, 0) for u in team)
    return {
        "capm": capm, "burn": burn,
        "unspr": (burn - spr) / burn if burn else 0,
        "cur": cur, "prev": prev,
        "cur_cap": capm * wkdays(datetime.date(2026, 8, 17),
                                 datetime.date(2026, 8, 31)) / WD_MONTH,
        "prev_cap_aug": capm * wkdays(datetime.date(2026, 7, 15),
                                      datetime.date(2026, 8, 15),
                                      datetime.date(2026, 8, 1)) / WD_MONTH,
    }
