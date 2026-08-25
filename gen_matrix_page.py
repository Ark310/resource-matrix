"""Render the four requested tables into the report page."""
from __future__ import annotations

import datetime

import gen_matrix as M

n0, pc, e, NONE = M.n0, M.pc, M.e, M.NONE

WK = ' class="wk"'


def meter(v, denom):
    # A team with no sprint commitment has no load to report. Rendering 0% in the
    # low-value amber band read as a problem when the truth is "nothing committed".
    if not denom or not v:
        return '<td class="mut">&mdash;</td>'
    r = 100 * v / denom
    hot = " hot" if r > 100 else ""
    fig = f"{r:.0f}%"
    if r > 110:
        fig = f'<span class="pill p-over">{fig}</span>'
    elif r < 30:
        fig = f'<span class="pill p-warn">{fig}</span>'
    return (f'<td><span class="u"><span class="bar{hot}">'
            f'<i style="width:{max(2, min(100, r)):.0f}%"></i></span>{fig}</span></td>')


def rely(dc, cc, any_commit):
    if not cc:
        return ('<td><span class="pill p-flat">open sprints only</span></td>'
                if any_commit else '<td class="mut">&mdash;</td>')
    r = 100 * dc / cc
    cls = "p-ok" if r >= 85 else ("p-over" if r < 50 else "p-warn")
    return f'<td><span class="pill {cls}">{r:.0f}%</span></td>'


# ---------------------------------------------------------------- table 1 ----
def t_sprint(a):
    cur, prev = a["cur"], a["prev"]
    cc = cur["orig"] + cur["added"]
    cd = cur["orig_done"] + cur["added_done"]
    pv = prev["orig"] + prev["added"]
    pd = prev["orig_done"] + prev["added_done"]
    rows = [
        ("Net capacity", f"{a['cur_cap']:.0f} hrs",
         f"{a['prev_cap_aug']:.0f} hrs <span class=\"ns\">Aug part only</span>", NONE),
        ("Committed effort", f"{cc:.0f} hrs", f"{pv:.0f} hrs", NONE),
        ("&mdash; original vs added after start", NONE, NONE, NONE, "sub"),
        ("Completed", f"{cd:.0f} hrs", f"{pd:.0f} hrs", NONE),
        ("Spillover / outstanding", f"{cc - cd:.0f} hrs", f"{pv - pd:.0f} hrs", NONE),
        ("Commitment reliability",
         '<span class="pill p-flat">sprint open</span>',
         f'<span class="pill p-ok">{100 * pd / pv:.0f}%</span>', NONE),
        ("Load vs capacity", f"{100 * cc / a['cur_cap']:.0f}%",
         f"{100 * pv / a['prev_cap_aug']:.0f}%", NONE),
        ("Unsprinted share of team's logged time (month)",
         f"{100 * a['unspr']:.0f}%", f"{100 * a['unspr']:.0f}%", NONE, "sub"),
    ]
    out = []
    for r in rows:
        cls = ' class="sub"' if len(r) > 4 else ""
        out.append(f"<tr{cls}><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td>"
                   f"<td>{r[3]}</td></tr>")
    return "\n".join(out)


# ---------------------------------------------------------------- table 2 ----
def t_rollup(rows):
    out = []
    for kind, label, a in rows:
        load = pc(a["commit"], a["cap"]) or "&mdash;"
        unpl = a["burn"] - a["spr"]
        if kind == "total":
            out.append(
                f'<tr class="tot"><td>{e(label)}</td><td>{int(a["ppl"])}</td>'
                f'<td>{n0(a["cap"])}</td><td>{n0(a["commit"])}</td><td>{load}</td>'
                f'<td>{n0(a["inf"])}</td><td>{n0(a["cc"])}</td><td>{n0(a["dc"])}</td>'
                f'<td>{n0(a["cc"] - a["dc"])}</td>'
                f'<td>{pc(a["dc"], a["cc"]) or "&mdash;"}</td>'
                f'<td>{n0(unpl)}</td><td>{n0(a["blk"])}</td></tr>')
            continue
        out.append(
            f'<tr class="{kind}"><td>{e(label)}</td><td>{int(a["ppl"])}</td>'
            f'<td>{n0(a["cap"])}</td><td>{n0(a["commit"])}</td>'
            + meter(a["commit"], a["cap"])
            + f'<td>{n0(a["inf"])}</td><td>{n0(a["cc"])}</td><td>{n0(a["dc"])}</td>'
              f'<td>{n0(a["cc"] - a["dc"])}</td>'
            + rely(a["dc"], a["cc"], a["commit"] > 0)
            + f'<td>{n0(unpl)}</td><td>{n0(a["blk"])}</td></tr>')
    return "\n".join(out)


# ---------------------------------------------------------------- table 3 ----
def t_weekly_team(cap, dem, burn, names):
    out = []
    for w in M.WEEKS:
        mon = datetime.date.fromisocalendar(2026, w, 1)
        sun = datetime.date.fromisocalendar(2026, w, 7)
        first = True
        for dep, tm in sorted({(d, t) for _w, d, t in cap}):
            c = cap.get((w, dep, tm), 0.0)
            if not c:
                continue
            b = burn.get((w, dep, tm), 0.0)
            d = dem.get((w, dep, tm), 0.0)
            ns = len(names.get((w, dep, tm), ()))
            load = 100 * b / c
            lab, cls = M.statusof(load) if b else ("No activity", "p-flat")
            av = (f'&minus;{n0(abs(c - b))}' if c - b < 0 else n0(c - b))
            out.append(
                f'<tr{WK if first else ""}>'
                f'<td>{_span(mon, sun)}</td>'
                f'<td>{e(dep)}</td><td>{e(tm)}</td>'
                f'<td>{ns if ns else "&mdash;"}</td><td>{n0(c)}</td><td>{n0(d)}</td>'
                f'<td>{n0(b)}</td><td>{av}</td><td>{load:.0f}%</td>'
                f'<td><span class="pill {cls}">{lab}</span></td></tr>')
            first = False
    return "\n".join(out)


def _span(a, b):
    return (f"{a:%b} {a.day}&ndash;{b.day}" if a.month == b.month
            else f"{a:%b} {a.day}&ndash;{b:%b} {b.day}")


# ---------------------------------------------------------------- table 4 ----
def t_weekly_dept(cap, dem, burn):
    out = []
    allteams = sorted({(d, t) for _w, d, t in cap})
    depts = sorted({d for d, _t in allteams})
    for w in M.WEEKS:
        mon = datetime.date.fromisocalendar(2026, w, 1)
        sun = datetime.date.fromisocalendar(2026, w, 7)
        first = True
        for dep in depts:
            teams = [x for x in allteams if x[0] == dep]
            c = sum(cap.get((w,) + k, 0.0) for k in teams)
            b = sum(burn.get((w,) + k, 0.0) for k in teams)
            d = sum(dem.get((w,) + k, 0.0) for k in teams)
            over = sum(1 for k in teams
                       if cap.get((w,) + k, 0.0)
                       and burn.get((w,) + k, 0.0) > cap.get((w,) + k, 0.0))
            load = 100 * b / c if c else 0
            lab, cls = M.statusof(load) if b else ("No activity", "p-flat")
            av = (f'&minus;{n0(abs(c - b))}' if c - b < 0 else n0(c - b))
            out.append(
                f'<tr{WK if first else ""}><td>{_span(mon, sun)}</td>'
                f'<td>{e(dep)}</td><td>{n0(c)}</td><td>{n0(d)}</td><td>{n0(b)}</td>'
                f'<td>{av}</td><td>{load:.0f}%</td>'
                f'<td><span class="pill {cls}">{lab}</span></td>'
                f'<td>{over} of {len(teams)}</td></tr>')
            first = False
    return "\n".join(out)
