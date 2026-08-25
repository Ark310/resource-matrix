"""Generate the manager-facing report from computed data.

The page is generated, never hand-transcribed: ~25 rows of figures typed by hand
is a transcription bug waiting to happen, and the numbers move every time the
period or a roster decision changes.
"""
from __future__ import annotations

import collections
import html

import build_tables as B
import render_tables as R

CHROME = open("docs/_chrome.html", encoding="utf-8").read()
OUT = "docs/resource-matrix-aug-2026.html"


def e(s):
    return html.escape(str(s))


def n0(x):
    return f"{x:,.0f}"


def p(a, b):
    return f"{100 * a / b:.0f}%" if b else None


def meter(v, denom):
    """Utilisation cell: bar + figure, tinted once it passes capacity."""
    if not denom:
        return '<td class="mut">&mdash;</td>'
    r = 100 * v / denom
    w = max(2, min(100, r))
    hot = " hot" if r > 100 else ""
    fig = f"{r:.0f}%"
    if r > 100:
        fig = f'<span class="pill p-over">{fig}</span>'
    elif r < 30:
        fig = f'<span class="pill p-warn">{fig}</span>'
    return (f'<td><span class="u"><span class="bar{hot}">'
            f'<i style="width:{w:.0f}%"></i></span>{fig}</span></td>')


def rely_cell(done, commit, has_any):
    if not commit:
        return ('<td><span class="pill p-flat">no closed sprint</span></td>'
                if has_any else '<td class="mut">&mdash;</td>')
    r = 100 * done / commit
    cls = "p-ok" if r >= 85 else ("p-over" if r < 50 else "p-warn")
    return f'<td><span class="pill {cls}">{r:.0f}%</span></td>'


def build():
    st = B.main()
    st["resolve"] = B.resolver(st["roster"])
    rows = R.table2(st)

    # ---------------- Table 1: rollup
    trs = []
    for kind, label, a in rows:
        cls = {"dept": "dept", "team": "team", "total": "tot"}[kind]
        if kind == "total":
            trs.append(
                f'<tr class="tot"><td>{e(label)}</td><td>{int(a["ppl"])}</td>'
                f'<td>{n0(a["cap"])}</td><td>{n0(a["burn"])}</td>'
                f'<td>{p(a["burn"], a["exp"]) or "&mdash;"}</td>'
                f'<td>{p(a["burn"], a["cap"]) or "&mdash;"}</td>'
                f'<td>{n0(a["commit"])}</td><td>{n0(a["inflight"])}</td>'
                f'<td>{n0(a["commit_closed"])}</td>'
                f'<td>{p(a["done_closed"], a["commit_closed"]) or "&mdash;"}</td>'
                f'<td>{n0(a["blocked"])}</td><td>{n0(a["stalled"])}</td>'
                f'<td>{p(a["sprinted"], a["burn"]) or "&mdash;"}</td></tr>')
            continue
        trs.append(
            f'<tr class="{cls}"><td>{e(label)}</td><td>{int(a["ppl"])}</td>'
            f'<td>{n0(a["cap"])}</td><td>{n0(a["burn"])}</td>'
            + meter(a["burn"], a["exp"]) + meter(a["burn"], a["cap"])
            + f'<td>{n0(a["commit"])}</td><td>{n0(a["inflight"])}</td>'
              f'<td>{n0(a["commit_closed"])}</td>'
            + rely_cell(a["done_closed"], a["commit_closed"], a["commit"] > 0)
            + f'<td>{n0(a["blocked"])}</td><td>{n0(a["stalled"])}</td>'
              f'<td>{p(a["sprinted"], a["burn"]) or "&mdash;"}</td></tr>')
    t1 = "\n".join(trs)

    # ---------------- Table 2: weekly
    wk = []
    last = None
    for r in R.table4(st):
        cls = ' class="wk"' if r["wk"] != last else ""
        last = r["wk"]
        u = 100 * r["burn"] / r["cap"] if r["cap"] else 0
        ucell = (f'<span class="pill p-over">{u:.0f}%</span>' if u > 100
                 else f"{u:.0f}%")
        av = f'&minus;{n0(abs(r["avail"]))}' if r["avail"] < 0 else n0(r["avail"])
        wk.append(f'<tr{cls}><td>{e(r["week"])}</td><td>{e(r["dept"])}</td>'
                  f'<td>{n0(r["cap"])}</td><td>{n0(r["burn"])}</td><td>{av}</td>'
                  f'<td>{ucell}</td><td>{r["over"]} of {r["teams"]}</td></tr>')
    t2 = "\n".join(wk)

    # ---------------- Table 3: sprint scorecard
    per = R.table1(st)
    items = []
    for (tk, sprint), a in per.items():
        team = f"{tk[1]}" if isinstance(tk, tuple) else tk
        c = a["orig"] + a["added"]
        d = a["orig_done"] + a["added_done"]
        if c < 60:
            continue
        items.append((team, sprint, st["sprint_status"].get(sprint, "?"),
                      st["sprint_win"][sprint], c, d))
    items.sort(key=lambda x: (x[2] != "Closed", -x[4]))
    cards = []
    for team, sprint, status, (ds, de), c, d in items[:14]:
        closed = status == "Closed"
        r = 100 * d / c if c else 0
        cls = "p-ok" if r >= 85 else ("p-over" if r < 50 else "p-warn")
        badge = (f'<span class="pill {cls}">{r:.0f}%</span>' if closed
                 else '<span class="pill p-flat">pending</span>')
        cards.append(
            f'<div class="sp{"" if closed else " inflight"}">'
            f'<div class="who"><span class="team">{e(team)}</span>'
            f'<span class="sn">{e(sprint[:38])} &middot; {e(R.span(ds, de))} &middot; '
            f'{"closed" if closed else "still open"}</span></div>'
            f'<div class="f"><span class="lab">Committed</span>'
            f'<span class="val">{c:.0f}h</span></div>'
            f'<div class="f"><span class="lab">Completed</span>'
            f'<span class="val">{d:.0f}h</span></div>'
            f'<div class="f"><span class="lab">'
            f'{"Spillover" if closed else "Outstanding"}</span>'
            f'<span class="val">{c - d:.0f}h</span></div>'
            f'<div class="f"><span class="lab">Reliability</span>'
            f'<span class="val">{badge}</span></div></div>')
    t3 = "\n".join(cards)

    tot = [a for k, _l, a in rows if k == "total"][0]
    return st, t1, t2, t3, tot, len(st["sprint_rows"])
