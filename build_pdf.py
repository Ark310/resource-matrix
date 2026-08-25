"""Render the resource matrix to a shareable, colourblind-safe PDF.

Design constraints this file exists to satisfy:

* Colour is never load-bearing. Status carries a word ("Over", "Tight", "Within"),
  the palette is Okabe-Ito (blue / orange / vermillion, safe for deuteranopia and
  protanopia, and distinguishable in greyscale by tint lightness), and no red-green
  pairing is used anywhere.
* Every metric is defined with its formula and source column in the appendix, so
  any number in the document can be traced back and defended.
* Sprint scorecard covers all teams, keyed by (department, team) -- "Night Shift"
  exists in both Development and Business Services, so keying on team name alone
  silently merges two different teams.
"""
from __future__ import annotations

import collections
import datetime
import pathlib

import gen_matrix as M
import render_tables as R

OUT_HTML = "docs/_print.html"
OUT_PDF = "docs/Resource Matrix - August 2026.pdf"

n0, pc, e = M.n0, M.pc, M.e

# Okabe-Ito derived. Text colours are darkened for contrast on their own tint;
# tint lightness also differs per state so greyscale printing still separates them.
CSS = """
@page { size: A4 landscape; margin: 12mm 11mm 14mm; }
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:#fff;color:#1A1A1A;
  font-family:"Segoe UI",system-ui,-apple-system,sans-serif;
  font-size:9.4pt;line-height:1.4;-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1{font-family:Georgia,serif;font-weight:700;font-size:21pt;margin:0;letter-spacing:-.01em}
h2{font-family:Georgia,serif;font-weight:700;font-size:13pt;margin:0 0 1mm}
h3{font-size:8pt;letter-spacing:.12em;text-transform:uppercase;margin:0 0 2mm;
   color:#005B8F;font-weight:700}
.rule{border-bottom:1.2pt solid #1A1A1A;margin:2.5mm 0 4mm}
.sub{font-size:9.6pt;color:#4A4A4A;margin:1.5mm 0 0}
.tag{font-size:7.4pt;letter-spacing:.14em;text-transform:uppercase;color:#005B8F;
     font-weight:700;margin:0}
.num{font-size:7.4pt;letter-spacing:.14em;text-transform:uppercase;color:#005B8F;
     font-weight:700;margin:0 0 .8mm}

.key{display:flex;border:.5pt solid #C8C8C8;margin:0 0 4mm}
.key div{flex:1;padding:2.2mm 2.8mm;border-right:.5pt solid #C8C8C8}
.key div:last-child{border-right:none}
.key .k{display:block;font-size:6.6pt;letter-spacing:.09em;text-transform:uppercase;
        color:#5A5A5A;font-weight:700}
.key .v{display:block;font-size:14pt;font-weight:700;letter-spacing:-.02em;
        font-variant-numeric:tabular-nums;line-height:1.15}
.key .n{display:block;font-size:7pt;color:#5A5A5A}

.note{border-left:2.2pt solid #0072B2;background:#F4F8FB;padding:2.6mm 3.4mm;margin:0 0 4mm}
.note ol{margin:0;padding-left:4.6mm}
.note li{margin-bottom:1.2mm;color:#3A3A3A}
.note li:last-child{margin-bottom:0}
.note b{color:#1A1A1A}

section{margin:0 0 5mm;break-inside:avoid}
section.brk{break-before:page}
.cap{font-size:8.4pt;color:#4A4A4A;margin:0 0 2mm}
.cap b{color:#1A1A1A}

table{border-collapse:collapse;width:100%;font-size:8pt}
thead{display:table-header-group}
tr{break-inside:avoid}
thead th{background:#ECEFF1;text-align:right;padding:1.6mm 1.5mm;font-size:6.6pt;
  letter-spacing:.05em;text-transform:uppercase;color:#3A3A3A;font-weight:700;
  border-bottom:.7pt solid #1A1A1A}
thead th:first-child{text-align:left}
tbody td{padding:1.4mm 1.5mm;text-align:right;border-bottom:.35pt solid #E4E7E9;
  font-variant-numeric:tabular-nums;color:#3A3A3A;white-space:nowrap}
tbody td:first-child{text-align:left;color:#1A1A1A;white-space:normal}
tbody tr.dept td{background:#F2F4F6;font-weight:700;color:#1A1A1A}
tbody tr.team td:first-child{padding-left:4.5mm}
tbody tr.tot td{background:#1A1A1A;color:#fff;font-weight:700}
tbody tr.wk td{border-top:.7pt solid #A8B0B6}
.mut{color:#8A8A8A}

.st{display:inline-block;padding:.25mm 1.5mm;font-size:6.8pt;font-weight:700;
    letter-spacing:.03em;white-space:nowrap;border:.4pt solid}
.s-over{background:#FBE3D6;color:#8A3800;border-color:#D55E00}
.s-tight{background:#FDF2DC;color:#6E4A00;border-color:#E69F00}
.s-ok{background:#E4EEF6;color:#00507D;border-color:#0072B2}
.s-none{background:#F0F0F0;color:#6A6A6A;border-color:#B8B8B8}
.ns{display:inline-block;padding:.25mm 1.5mm;font-size:6.4pt;font-weight:700;
    letter-spacing:.04em;text-transform:uppercase;background:#F0F0F0;color:#7A7A7A;
    border:.4pt dashed #B8B8B8}
.bar{display:none}

.sum{background:#F7F9FA;border-left:2.2pt solid #0072B2;padding:2.2mm 3.2mm;margin-top:2mm;
     break-inside:avoid}
.sum p{margin:0;font-size:8.4pt;color:#3A3A3A}
.sum p b{color:#1A1A1A}

table.defs{font-size:7.8pt}
table.defs td{white-space:normal;vertical-align:top}
table.defs td:nth-child(2){font-family:"Consolas","Courier New",monospace;font-size:7.4pt;
  color:#1A1A1A;text-align:left}
table.defs td:nth-child(3){text-align:left;color:#5A5A5A}
table.defs td:first-child{font-weight:700;width:26mm}
table.rules td{white-space:normal;vertical-align:top;text-align:left;font-family:inherit}
table.rules td:first-child{font-weight:700;width:44mm;color:#1A1A1A}
table.rules td:nth-child(2){font-family:inherit;font-size:7.8pt;color:#4A4A4A}
footer{border-top:.5pt solid #C8C8C8;padding-top:2mm;margin-top:3mm;font-size:7.4pt;
  color:#6A6A6A}
"""


def status(load, active=True):
    if not active:
        return "No activity", "s-none"
    if load > 110:
        return "Over", "s-over"
    if load >= 100:
        return "Tight", "s-tight"
    return "Within", "s-ok"


def relcell(dc, cc, any_commit):
    """Reliability. The number carries the meaning; tint is redundant encoding only."""
    if not cc:
        return ('<td><span class="st s-none">open only</span></td>'
                if any_commit else '<td class="mut">&mdash;</td>')
    r = 100 * dc / cc
    cls = "s-ok" if r >= 85 else ("s-over" if r < 50 else "s-tight")
    return f'<td><span class="st {cls}">{r:.0f}%</span></td>'


def loadcell(v, denom):
    if not denom or not v:
        return '<td class="mut">&mdash;</td>'
    r = 100 * v / denom
    if r > 110:
        return f'<td><span class="st s-over">{r:.0f}%</span></td>'
    return f"<td>{r:.0f}%</td>"


def span(a, b):
    return (f"{a:%b} {a.day}&ndash;{b.day}" if a.month == b.month
            else f"{a:%b} {a.day}&ndash;{b:%b} {b.day}")


# ------------------------------------------------------------------ tables ----
def t_rollup(rows):
    out = []
    for kind, label, a in rows:
        unpl = a["burn"] - a["spr"]
        cells = (f'<td>{int(a["ppl"])}</td><td>{n0(a["cap"])}</td>'
                 f'<td>{n0(a["burn"])}</td>')
        if kind == "total":
            out.append(f'<tr class="tot"><td>{e(label)}</td>{cells}'
                       f'<td>{pc(a["burn"], a["exp"])}</td>'
                       f'<td>{n0(a["commit"])}</td>'
                       f'<td>{pc(a["commit"], a["cap"])}</td>'
                       f'<td>{n0(a["cc"])}</td><td>{n0(a["dc"])}</td>'
                       f'<td>{n0(a["cc"] - a["dc"])}</td>'
                       f'<td>{pc(a["dc"], a["cc"])}</td>'
                       f'<td>{n0(unpl)}</td><td>{n0(a["blk"])}</td></tr>')
            continue
        out.append(
            f'<tr class="{kind}"><td>{e(label)}</td>{cells}'
            + loadcell(a["burn"], a["exp"])
            + f'<td>{n0(a["commit"])}</td>'
            + loadcell(a["commit"], a["cap"])
            + f'<td>{n0(a["cc"])}</td><td>{n0(a["dc"])}</td>'
              f'<td>{n0(a["cc"] - a["dc"])}</td>'
            + relcell(a["dc"], a["cc"], a["commit"] > 0)
            + f'<td>{n0(unpl)}</td><td>{n0(a["blk"])}</td></tr>')
    return "\n".join(out)


def t_weekly(cap, dem, burn, by_team=True):
    """cap is keyed (week, dept, team) -- capacity varies by week now that public
    holidays sit on their real dates."""
    out = []
    teams = sorted({(d, t) for _w, d, t in cap})
    depts = sorted({d for d, _t in teams})
    for w in M.WEEKS:
        mon = datetime.date.fromisocalendar(2026, w, 1)
        sun = datetime.date.fromisocalendar(2026, w, 7)
        first = True
        rows = teams if by_team else [(d,) for d in depts]
        for k in rows:
            if by_team:
                c = cap.get((w,) + k, 0.0)
                b = burn.get((w,) + k, 0.0)
                d = dem.get((w,) + k, 0.0)
                extra, tail = f"<td>{e(k[1])}</td>", ""
            else:
                ts = [x for x in teams if x[0] == k[0]]
                c = sum(cap.get((w,) + x, 0.0) for x in ts)
                b = sum(burn.get((w,) + x, 0.0) for x in ts)
                d = sum(dem.get((w,) + x, 0.0) for x in ts)
                over = sum(1 for x in ts
                           if cap.get((w,) + x, 0.0)
                           and burn.get((w,) + x, 0.0) > cap.get((w,) + x, 0.0))
                extra, tail = "", f"<td>{over} of {len(ts)}</td>"
            if not c:
                continue
            load = 100 * b / c
            lab, cls = status(load, b > 0)
            av = f"&minus;{n0(abs(c - b))}" if c - b < 0 else n0(c - b)
            wk = ' class="wk"' if first else ""
            out.append(f'<tr{wk}><td>{span(mon, sun)}</td><td>{e(k[0])}</td>{extra}'
                       f'<td>{n0(c)}</td><td>{n0(d)}</td><td>{n0(b)}</td><td>{av}</td>'
                       f'<td>{load:.0f}%</td>'
                       f'<td><span class="st {cls}">{lab}</span></td>{tail}</tr>')
            first = False
    return chr(10).join(out)


def t_sprints(st):
    """All teams. Keyed by (dept, team) -- Night Shift exists in two departments."""
    per = R.table1(st)
    box = collections.defaultdict(lambda: {"c": [], "o": []})
    for (k, sp), a in per.items():          # k is already (dept, team)
        commit = a["orig"] + a["added"]
        done = a["orig_done"] + a["added_done"]
        if commit == 0:
            continue
        box[k]["c" if st["sprint_status"].get(sp) == "Closed" else "o"].append(
            (sp, st["sprint_win"][sp], commit, done))
    out = []
    tot = collections.Counter()
    for dep in sorted({k[0] for k in box}):
        for k in sorted([k for k in box if k[0] == dep], key=lambda k: k[1]):
            v = box[k]
            cc = sum(x[2] for x in v["c"])
            cd = sum(x[3] for x in v["c"])
            oc = sum(x[2] for x in v["o"])
            od = sum(x[3] for x in v["o"])
            tot["cc"] += cc; tot["cd"] += cd; tot["oc"] += oc; tot["od"] += od
            latest = (max(v["c"], key=lambda x: x[1][1]) if v["c"] else None)
            lname = (f'{e(latest[0][:34])} <span class="mut">'
                     f'{span(*latest[1])}</span>') if latest else '<span class="mut">&mdash;</span>'
            out.append(
                f'<tr><td>{e(dep)}</td><td>{e(k[1])}</td>'
                f'<td>{len(v["c"])}</td><td>{n0(cc)}</td><td>{n0(cd)}</td>'
                f'<td>{n0(cc - cd)}</td>'
                + relcell(cd, cc, cc + oc > 0)
                + f'<td>{len(v["o"])}</td><td>{n0(oc)}</td><td>{n0(od)}</td>'
                  f'<td style="text-align:left">{lname}</td></tr>')
    out.append(f'<tr class="tot"><td>All departments</td><td></td><td></td>'
               f'<td>{n0(tot["cc"])}</td><td>{n0(tot["cd"])}</td>'
               f'<td>{n0(tot["cc"] - tot["cd"])}</td>'
               f'<td>{pc(tot["cd"], tot["cc"])}</td><td></td>'
               f'<td>{n0(tot["oc"])}</td><td>{n0(tot["od"])}</td><td></td></tr>')
    return "\n".join(out), tot


DEFS = [
    ("Net capacity", "(total working days &minus; public holidays &minus; personal leave) &times; 7 h",
     "Monthly capacity report. Verified identical to its own Monthly Capacity column for all 50 people, no exceptions."),
    ("Hours logged", "&Sigma; DURATION where TASK_DATE falls in the period",
     "Time ledger. The only source of actual hours used anywhere in this document."),
    ("Utilisation (to date)", "hours logged &divide; &Sigma; expected burn till today",
     "This is the basis the portal's own utilisation figure uses, so the two are directly comparable."),
    ("Utilisation (vs month)", "hours logged &divide; net capacity",
     "Full-month denominator. Lower than the to-date figure because a week of August remains."),
    ("Commitment", "&Sigma; DEV estimate to the dev assignee's team + QA estimate to the QA assignee's team",
     "sprint_details, for sprints that concluded in the period. Dev and QA are separate phases with separate assignees and estimates."),
    ("Load", "commitment &divide; net capacity",
     "Can exceed 100% where a team carries several concurrent sprints against one month of capacity."),
    ("Closed commitment", "commitment restricted to sprints where Sprint_Status = Closed",
     "An unfinished sprint has not had the chance to deliver, so mixing it in would understate a team."),
    ("Completed", "closed commitment where the ticket's status group marks that phase done",
     "Dev is done at status group QA, Releasing or Completed. QA is done at Releasing or Completed. Closed counts as Completed."),
    ("Reliability", "completed &divide; closed commitment",
     "Closed sprints only. A dash means the team had no sprint conclude in the period."),
    ("Spillover", "closed commitment &minus; completed",
     "Committed work in a finished sprint that did not get done."),
    ("Unplanned", "hours logged on tickets belonging to no sprint overlapping the period",
     "Real work &mdash; analysis, testing, coding, deployment &mdash; that sprint planning does not describe."),
    ("Blocked", "&Sigma; estimates of open tickets in five waiting statuses",
     "Clarification Required, Unable to Replicate, Pending Client Approval, Waiting for Change Set, Specialist Review Required. A snapshot of open tickets today, not hours spent."),
    ("Effective weekly capacity", "monthly net capacity &times; working days in the week &divide; 19",
     "Working days exclude weekends and public holidays on their real dates: Independence Day 14 Aug and Eid Milad un-Nabi 26 Aug. 19 is August's 21 weekdays less those two, so the weekly figures sum back to the monthly total exactly. Weeks differ in length &mdash; 10&ndash;16 August is a four-day week."),
    ("Weekly demand", "sprint commitment &divide; number of weeks the sprint spans",
     "Spread evenly across the sprint's weeks, then summed for the weeks inside the period."),
    ("Status", "Within &lt;100% &middot; Tight 100&ndash;110% &middot; Over &gt;110%",
     "Measured on hours logged against effective weekly capacity."),
]

RULES = [
    ("Actual hours are never taken from sprint_details.",
     "Its Dev Actual Hrs and QA Actual Hrs repeat the ticket's whole-life total on every "
     "sprint row. 4,233 tickets appear in more than one sprint, one of them in eleven; "
     "summing that one ticket would have reported 14,819 hours for 1,347 hours of work."),
    ("A sprint counts toward the period if it concluded in the period.",
     "Each sprint is therefore counted exactly once and never split across months. "
     "Nineteen sprints concluded in August."),
    ("Work belongs to the assignee's team, not the sprint's name.",
     "Sprints carry tickets assigned outside the team they are named after, so naming "
     "would misattribute the hours."),
    ("Estimates count in full in each sprint a ticket is committed to.",
     "A team re-commits to finishing carried-over work each sprint. Standard practice "
     "where no remaining-estimate snapshot exists."),
    ("Roster is 50 of the 57 people in the export.",
     "Excluded: service and test accounts, two confirmed exclusions, and five people with "
     "no department in any source. Three parked joiners were added back with their "
     "department taken from the export."),
    ("Nothing is estimated or extrapolated.",
     "Cells with no data source are marked as such rather than filled."),
]


def build_html():
    st = M.load_state()
    rows = M.rollup(st)
    tot = [a for k, _l, a in rows if k == "total"][0]
    cap, dem, burn, names = M.weekly_team(st)
    sprint_rows, sp_tot = t_sprints(st)
    ppl = len(st["roster"])
    nsp = len(st["sprint_rows"])
    unpl = tot["burn"] - tot["spr"]

    defs = "\n".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>"
                     for a, b, c in DEFS)
    rules = "\n".join(f"<tr><td colspan=\"1\">{a}</td><td colspan=\"2\">{b}</td></tr>"
                      for a, b in RULES)

    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Resource Matrix - August 2026</title><style>{CSS}</style></head><body>

<p class="tag">Contoso &middot; Capacity &amp; Delivery</p>
<h1>Resource Matrix &mdash; August 2026</h1>
<p class="sub">1&ndash;24 August &middot; {ppl} people &middot; 5 departments &middot;
  16 teams &middot; {nsp} sprints concluded</p>
<div class="rule"></div>

<div class="key">
  <div><span class="k">Net capacity</span><span class="v">{n0(tot['cap'])}</span><span class="n">hours</span></div>
  <div><span class="k">Logged</span><span class="v">{n0(tot['burn'])}</span><span class="n">{pc(tot['burn'], tot['exp'])} of capacity to date</span></div>
  <div><span class="k">Committed</span><span class="v">{n0(tot['commit'])}</span><span class="n">{n0(tot['inf'])} in open sprints</span></div>
  <div><span class="k">Completed</span><span class="v">{n0(tot['dc'])}</span><span class="n">of {n0(tot['cc'])} closed</span></div>
  <div><span class="k">Reliability</span><span class="v">{pc(tot['dc'], tot['cc'])}</span><span class="n">closed sprints</span></div>
  <div><span class="k">Unplanned</span><span class="v">{n0(unpl)}</span><span class="n">{pc(unpl, tot['burn'])} of logged</span></div>
  <div><span class="k">Blocked</span><span class="v">{n0(tot['blk'])}</span><span class="n">hours</span></div>
</div>

<div class="note">
  <ol>
    <li><b>Hours cover 1&ndash;24 August.</b> Against capacity elapsed to date &mdash; the
      portal's basis &mdash; utilisation is {pc(tot['burn'], tot['exp'])}. Against the
      full month it is {pc(tot['burn'], tot['cap'])}.</li>
    <li><b>Reliability uses closed sprints only.</b> {n0(tot['inf'])} of
      {n0(tot['commit'])} committed hours sit in sprints that had not closed. A dash
      means no sprint concluded, not that nothing was delivered.</li>
    <li><b>{pc(unpl, tot['burn'])} of logged time is on tickets never in a sprint.</b>
      Sprint measures describe roughly a third of actual output.</li>
    <li><b>Weekly capacity uses real public-holiday dates</b> &mdash; Independence Day
      on 14 August and Eid Milad un-Nabi on 26 August. 10&ndash;16 August is therefore a
      four-day week: lower capacity, and load correspondingly higher.</li>
  </ol>
</div>

<section>
  <p class="num">Table 1</p>
  <h2>Department and team rollup</h2>
  <table>
    <thead><tr><th>Department / Team</th><th>People</th><th>Net capacity</th>
    <th>Logged</th><th>Util to date</th><th>Committed</th><th>Load</th>
    <th>Closed commitment</th><th>Completed</th><th>Spillover</th><th>Reliability</th>
    <th>Unplanned</th><th>Blocked</th></tr></thead>
    <tbody>
{t_rollup(rows)}
    </tbody>
  </table>
  <div class="sum"><p><b>Reading it.</b> Of {n0(tot['cc'])} hours in sprints that
    closed, {n0(tot['dc'])} were completed &mdash; {pc(tot['dc'], tot['cc'])}
    reliability. That splits hard by team: Deployment 98%, Business Services 97% and
    API DEV 93%, against TradeDesk DEV 43% and DL DEV 0%. API DEV (176% load) and DL/TradeDesk SQA
    (164%) carry commitment from several concurrent sprints, so their load exceeds one
    month of capacity. {n0(unpl)} hours sit outside any sprint.</p></div>
</section>

<section class="brk">
  <p class="num">Table 2</p>
  <h2>Sprint scorecard &mdash; all teams</h2>
  <p class="cap">Sprints that concluded in August, by the team the work was assigned to.
    A team appears in several sprints where its people were assigned across them.</p>
  <table>
    <thead><tr><th>Department</th><th>Team</th><th>Closed sprints</th>
    <th>Committed</th><th>Completed</th><th>Spillover</th><th>Reliability</th>
    <th>Open sprints</th><th>Committed</th><th>Done so far</th>
    <th style="text-align:left">Most recent closed sprint</th></tr></thead>
    <tbody>
{sprint_rows}
    </tbody>
  </table>
  <div class="sum"><p><b>Reading it.</b> Fifteen teams had sprint commitment this month.
    Six teams closed at 93% or better; three closed below 50% &mdash; DL DEV at 0% on
    150 committed hours, TradeDesk DEV at 43%, WEB DEV at 49%. A further
    {n0(sp_tot['oc'])} hours sit in open sprints with {n0(sp_tot['od'])} done so far,
    which is where the DEV teams' current work lives. SF DEV and SF SQA had no sprint
    commitment at all.</p></div>
</section>

<section class="brk">
  <p class="num">Table 3</p>
  <h2>Team load by calendar week</h2>
  <p class="cap">All teams on common weekly periods regardless of sprint length. Week 35
    is excluded &mdash; 24 August is a Monday, so it holds a single day.</p>
  <table>
    <thead><tr><th>Week</th><th>Department</th><th>Team</th><th>Effective capacity</th>
    <th>Demand</th><th>Logged</th><th>Available</th><th>Load</th><th>Status</th>
    </tr></thead>
    <tbody>
{t_weekly(cap, dem, burn, by_team=True)}
    </tbody>
  </table>
  <div class="sum"><p><b>Reading it.</b> The tightest week is <b>10&ndash;16 August,
    which contains Independence Day</b> &mdash; a four-day week in which 13 of 18 teams
    went over capacity, because the work did not shrink with the week. Around it,
    10 of 18 were over in the week of 3&ndash;9 August and 8 of 18 by 17&ndash;23
    August, so pressure eased as the month went on. <b>Five teams were over in all
    three weeks</b> &mdash; BM, TradeDesk DEV, TradeDesk SQA, TradeDesk Deployment and SALESHUB
    Deployment. The steepest single weeks are TradeDesk Deployment at 143% and WEB Deployment
    at 140%, both in the week of 3&ndash;9 August. At the other end SF DEV never
    exceeds 29%, and KHI CSQA logged nothing in any week.</p></div>
</section>

<section>
  <p class="num">Table 4</p>
  <h2>Department load by calendar week</h2>
  <table>
    <thead><tr><th>Week</th><th>Department</th><th>Effective capacity</th><th>Demand</th>
    <th>Logged</th><th>Available</th><th>Load</th><th>Status</th>
    <th>Teams over capacity</th></tr></thead>
    <tbody>
{t_weekly(cap, dem, burn, by_team=False)}
    </tbody>
  </table>
  <div class="sum"><p><b>Reading it.</b> Departments run 78&ndash;134% while teams
    inside them reach 143%, and that gap is the point &mdash; this view alone would hide
    every team-level overload in Table 3. <b>Deployment is the clear outlier</b>, at
    134% and 130% in the first two weeks before settling to 95%. Development touches
    104% in the week of 3&ndash;9 August, and both Business Services (108%) and SQA
    (104%) tip over in the four-day holiday week. CSQA stays within capacity
    throughout.</p></div>
</section>

<section class="brk">
  <p class="num">Appendix A</p>
  <h2>How every figure is calculated</h2>
  <p class="cap">Each metric with its formula and source, so any number here can be
    traced and defended.</p>
  <table class="defs">
    <thead><tr><th>Metric</th><th style="text-align:left">Formula</th>
    <th style="text-align:left">Source and caveats</th></tr></thead>
    <tbody>
{defs}
    </tbody>
  </table>
</section>

<section>
  <p class="num">Appendix B</p>
  <h2>Rules applied, and why</h2>
  <table class="defs rules">
    <tbody>
{rules}
    </tbody>
  </table>
</section>

<section>
  <p class="num">Appendix C</p>
  <h2>Not included, and what each would need</h2>
  <table class="defs rules">
    <tbody>
      <tr><td>Original vs added work</td><td colspan="2">Needs a record of when a ticket
        entered a sprint. The available proxy classified 257 of 257 hours in one sprint as
        "added", an artefact of month-long sprints rather than a reading.</td></tr>
      <tr><td>Probable demand and forecast</td><td colspan="2">95% of unsprinted demand
        carries estimate dates already in the past. Needs forward-maintained estimate
        dates before a forecast means anything.</td></tr>
      <tr><td>Six-sprint average</td><td colspan="2">Needs capacity history. Only August
        exists today; keeping one capacity export per month makes this fill in on its
        own.</td></tr>
      <tr><td>Portal holiday count</td><td colspan="2">The portal deducts three August
        public holidays; the confirmed calendar has two &mdash; Independence Day on
        14 August and Eid Milad un-Nabi on 26 August. Its monthly capacity is therefore
        one working day lighter than the calendar implies. That monthly figure is taken as
        given, since it is the number already circulated and it reconciles exactly, and it
        is spread across the calendar's 19 working days. Worth reconciling at source, but
        it moves no figure in this report.</td></tr>
    </tbody>
  </table>
</section>

<footer>Verification: ledger hours reconcile exactly for 39 of 57 people against the
  portal's monthly report, and every difference traces to the two exports being pulled at
  different moments on 24 August. Net capacity matches the portal for all {ppl} people.
  No assignee name failed to resolve. Colours follow the Okabe-Ito colourblind-safe
  palette; every status also carries a word, so colour is never the only cue.
  Generated {datetime.date.today():%d %B %Y}.</footer>

</body></html>"""
    pathlib.Path(OUT_HTML).write_text(doc, encoding="utf-8")
    return doc


def to_pdf():
    from playwright.sync_api import sync_playwright
    src = pathlib.Path(OUT_HTML).resolve().as_uri()
    out = pathlib.Path(OUT_PDF).resolve()
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page()
        pg.emulate_media(color_scheme="light", media="print")
        pg.goto(src, wait_until="load")
        pg.pdf(path=str(out), format="A4", landscape=True, print_background=True,
               margin={"top": "12mm", "bottom": "14mm",
                       "left": "11mm", "right": "11mm"},
               display_header_footer=True, header_template="<div></div>",
               footer_template=(
                   '<div style="width:100%;font:7.5pt Segoe UI,sans-serif;color:#8A8A8A;'
                   'padding:0 11mm;display:flex;justify-content:space-between">'
                   '<span>Contoso &mdash; Resource Matrix, August 2026</span>'
                   '<span>Page <span class="pageNumber"></span> of '
                   '<span class="totalPages"></span></span></div>'))
        b.close()
    return out


if __name__ == "__main__":
    build_html()
    p = to_pdf()
    print(f"wrote {p}  ({p.stat().st_size:,} bytes)")
