"""Build the month-scoped resource matrix as HTML and PDF.

Two tables only. Every column is one of the metrics in the brief, labelled with the
name asked for, and defined in the appendix with its formula and source.
"""
from __future__ import annotations

import datetime
import pathlib

import build_tables as B
import month_metrics as MM

OUT_HTML = "docs/_month_print.html"
OUT_PDF = "docs/Resource Matrix - August 2026.pdf"
OUT_WEB = "docs/resource-matrix-aug-2026.html"

CSS = """
@page { size: A4 landscape; margin: 12mm 11mm 14mm; }
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:#fff;color:#1A1A1A;font-family:"Segoe UI",system-ui,sans-serif;
  font-size:9.6pt;line-height:1.45;-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1{font-family:Georgia,serif;font-weight:700;font-size:22pt;margin:0;letter-spacing:-.01em}
h2{font-family:Georgia,serif;font-weight:700;font-size:14pt;margin:0 0 1.5mm}
.tag{font-size:7.4pt;letter-spacing:.14em;text-transform:uppercase;color:#005B8F;
     font-weight:700;margin:0 0 1mm}
.num{font-size:7.4pt;letter-spacing:.14em;text-transform:uppercase;color:#005B8F;
     font-weight:700;margin:0 0 1mm}
.sub{font-size:10pt;color:#4A4A4A;margin:1.5mm 0 0}
.rule{border-bottom:1.2pt solid #1A1A1A;margin:3mm 0 4mm}

.key{display:grid;grid-template-columns:repeat(5,1fr);gap:.5pt;background:#C8C8C8;
  border:.5pt solid #C8C8C8;margin:0 0 4mm}
.key div{background:#fff;padding:2.4mm 3mm}
.key .k{display:block;font-size:6.6pt;letter-spacing:.09em;text-transform:uppercase;
        color:#5A5A5A;font-weight:700;line-height:1.3}
.key .v{display:block;font-size:15pt;font-weight:700;letter-spacing:-.02em;
        font-variant-numeric:tabular-nums;line-height:1.2;margin-top:.5mm}
.key .n{display:block;font-size:7pt;color:#5A5A5A}

.note{border-left:2.2pt solid #0072B2;background:#F4F8FB;padding:2.8mm 3.6mm;margin:0 0 4mm}
.note ol{margin:0;padding-left:4.8mm}
.note li{margin-bottom:1.3mm;color:#3A3A3A}
.note li:last-child{margin-bottom:0}
.note b{color:#1A1A1A}

section{margin:0 0 5mm;break-inside:avoid}
section.brk{break-before:page}
.cap{font-size:8.6pt;color:#4A4A4A;margin:0 0 2.2mm}
.cap b{color:#1A1A1A}

table{border-collapse:collapse;width:100%;font-size:8.4pt}
thead{display:table-header-group}
tr{break-inside:avoid}
thead th{background:#ECEFF1;text-align:right;padding:1.8mm 1.7mm;font-size:6.8pt;
  letter-spacing:.05em;text-transform:uppercase;color:#2A2A2A;font-weight:700;
  border-bottom:.8pt solid #1A1A1A;vertical-align:bottom}
thead th:first-child{text-align:left}
tbody td{padding:1.6mm 1.7mm;text-align:right;border-bottom:.35pt solid #E4E7E9;
  font-variant-numeric:tabular-nums;color:#3A3A3A;white-space:nowrap}
tbody td:first-child{text-align:left;color:#1A1A1A;white-space:normal}
tbody tr.dept td{background:#F2F4F6;font-weight:700;color:#1A1A1A}
tbody tr.team td:first-child{padding-left:5mm}
tbody tr.tot td{background:#1A1A1A;color:#fff;font-weight:700}
.mut{color:#9A9A9A}
.neg{color:#8A3800}

.st{display:inline-block;padding:.3mm 1.6mm;font-size:7pt;font-weight:700;
    letter-spacing:.03em;white-space:nowrap;border:.4pt solid}
.s-over{background:#FBE3D6;color:#8A3800;border-color:#D55E00}
.s-tight{background:#FDF2DC;color:#6E4A00;border-color:#E69F00}
.s-ok{background:#E4EEF6;color:#00507D;border-color:#0072B2}

.sum{background:#F7F9FA;border-left:2.2pt solid #0072B2;padding:2.4mm 3.4mm;margin-top:2.2mm;
     break-inside:avoid}
.sum p{margin:0;font-size:8.6pt;color:#3A3A3A}
.sum p b{color:#1A1A1A}

table.defs td{white-space:normal;vertical-align:top;text-align:left;font-size:8pt}
table.defs td:first-child{font-weight:700;width:46mm;color:#1A1A1A}
table.defs td:nth-child(2){font-family:"Consolas","Courier New",monospace;
  font-size:7.6pt;width:62mm}
table.defs td:nth-child(3){color:#5A5A5A}
footer{border-top:.5pt solid #C8C8C8;padding-top:2.4mm;margin-top:3mm;font-size:7.6pt;
  color:#6A6A6A}
footer p{margin:0 0 1.6mm}
footer b{color:#2A2A2A}
"""


def n0(x):
    return f"{x:,.0f}"


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else None


def load_cell(sched, avail):
    if not avail or not sched:
        return '<td class="mut">&mdash;</td>'
    r = 100 * sched / avail
    if r > 110:
        return f'<td><span class="st s-over">{r:.0f}%</span></td>'
    if r >= 100:
        return f'<td><span class="st s-tight">{r:.0f}%</span></td>'
    return f"<td>{r:.0f}%</td>"


def var_cell(actual, est):
    if not est and not actual:
        return '<td class="mut">&mdash;</td>'
    v = actual - est
    cls = ' class="neg"' if v < 0 else ""
    return f'<td{cls}>{v:+,.0f}</td>'


DEFS = [
    ("Available Capacity for the Month",
     "(working days &minus; absences) &times; 7 h",
     "Per person, summed. This is the same <i>expected hours</i> the Weekly Time Report "
     "computes (days reported &times; standard hours). Verified against the portal's own "
     "monthly capacity column with no exceptions."),
    ("Hours Logged",
     "&Sigma; DURATION for the month",
     "Time Ledger, every entry dated inside the month. The only source of actual hours."),
    ("Actual Capacity",
     "available capacity &divide; hours logged",
     "Above 100% means fewer hours were logged than the month's capacity allowed. Note "
     "this is the inverse of a utilisation percentage."),
    ("Capacity as per Sprints",
     "&Sigma; declared sprint effort",
     "The dev and QA effort declared on each sprint that concluded in the month, shared "
     "across teams by their share of that sprint's estimates. All 19 sprints carry a "
     "declared figure."),
    ("Scheduled Hours",
     "&Sigma; ticket estimates in those sprints",
     "Dev estimate attributed to the dev assignee's team, QA estimate to the QA "
     "assignee's, so the hours add up cleanly across teams."),
    ("Load",
     "scheduled hours &divide; available capacity",
     "Can exceed 100% where a team carries work from several concurrent sprints against "
     "one month of capacity."),
    ("Throughput",
     "tickets reaching Releasing or Completed",
     "Counted distinctly at every level. A ticket with a dev assignee in one team and a "
     "QA assignee in another counts once for each, so team rows do not sum to the "
     "department or company figure."),
    ("Estimated Hours",
     "= scheduled hours",
     "The estimate recorded on the ticket itself."),
    ("Actual Hours",
     "&Sigma; ledger hours on those tickets",
     "Over each ticket's whole life to date, not just this month, so it is comparable "
     "with an estimate that also covers the whole ticket. Ledger starts 1 Jan 2026."),
    ("Variance",
     "actual &minus; estimated",
     "Negative means less time was spent than estimated."),
    ("Spillover",
     "tickets not finished when the sprint ended",
     "Counted as tickets and as their estimated hours. These carry into the next sprint. "
     "Explicit re-assignment to a September sprint is not yet visible &mdash; only 25 "
     "ticket rows exist in sprints starting after 31 August."),
    ("Unplanned Work",
     "hours logged on tickets in no sprint",
     "Work that was never scheduled into a sprint &mdash; analysis, testing, coding, "
     "deployment. Taken from the resource sheet's sprinted / non-sprinted split."),
]


def build():
    st = B.main()
    st["resolve"] = B.resolver(st["roster"])
    per, company, sprints, scopes = MM.compute(st)
    rows = MM.rows(per, scopes)
    tot = [a for k, _l, a in rows if k == "total"][0]
    ppl = int(tot["ppl"])

    t1, t2 = [], []
    for kind, label, a in rows:
        cls = {"dept": "dept", "team": "team", "total": "tot"}[kind]
        t1.append(
            f'<tr class="{cls}"><td>{label}</td>'
            f'<td>{int(a["ppl"])}</td><td>{n0(a["avail"])}</td><td>{n0(a["logged"])}</td>'
            f'<td>{pct(a["avail"], a["logged"]) or "&mdash;"}</td>'
            f'<td>{n0(a["sprint_cap"])}</td><td>{n0(a["scheduled"])}</td>'
            + load_cell(a["scheduled"], a["avail"]) + "</tr>")
        t2.append(
            f'<tr class="{cls}"><td>{label}</td>'
            f'<td>{int(a["throughput"])}</td><td>{n0(a["scheduled"])}</td>'
            f'<td>{n0(a["actual"])}</td>' + var_cell(a["actual"], a["scheduled"])
            + f'<td>{int(a["spill_tickets"])}</td><td>{n0(a["spill_hours"])}</td>'
              f'<td>{n0(a["unplanned"])}</td></tr>')
    t1 = "\n".join(t1)
    t2 = "\n".join(t2)

    defs = "\n".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in DEFS)

    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Resource Matrix - August 2026</title><style>{CSS}</style></head><body>

<p class="tag">Contoso &middot; Capacity &amp; Delivery</p>
<h1>Resource Matrix &mdash; August 2026</h1>
<p class="sub">Whole month &middot; {ppl} people &middot; 5 departments &middot;
  16 teams &middot; {company['sprints']} sprints concluded</p>
<div class="rule"></div>

<div class="key">
  <div><span class="k">Available Capacity<br>for the Month</span><span class="v">{n0(tot['avail'])}</span><span class="n">hours</span></div>
  <div><span class="k">Hours Logged</span><span class="v">{n0(tot['logged'])}</span><span class="n">time ledger</span></div>
  <div><span class="k">Actual Capacity</span><span class="v">{pct(tot['avail'], tot['logged'])}</span><span class="n">capacity &divide; logged</span></div>
  <div><span class="k">Capacity as<br>per Sprints</span><span class="v">{n0(tot['sprint_cap'])}</span><span class="n">declared effort</span></div>
  <div><span class="k">Scheduled Hours</span><span class="v">{n0(tot['scheduled'])}</span><span class="n">ticket estimates</span></div>
  <div><span class="k">Load</span><span class="v">{pct(tot['scheduled'], tot['avail'])}</span><span class="n">scheduled &divide; capacity</span></div>
  <div><span class="k">Throughput</span><span class="v">{int(tot['throughput'])}</span><span class="n">tickets completed</span></div>
  <div><span class="k">Spillover</span><span class="v">{int(tot['spill_tickets'])}</span><span class="n">tickets, {n0(tot['spill_hours'])} h</span></div>
  <div><span class="k">Unplanned Work</span><span class="v">{n0(tot['unplanned'])}</span><span class="n">{pct(tot['unplanned'], tot['logged'])} of logged</span></div>
</div>

<div class="note">
  <ol>
    <li><b>Everything here is for the whole of August.</b> Hours come from the Time
      Ledger; capacity uses the same expected-hours formula as the Weekly Time Report.</li>
    <li><b>The roster is now {ppl} people, down from 50 when this report was last
      circulated.</b> Five people were excluded from the shared roster on 31 August
      &mdash; both SF DEV members, SF SQA, and one each from DL/TradeDesk SQA and WEB/API SQA.
      Available capacity falls from 5,992 to {n0(tot['avail'])} hours as a result.</li>
    <li><b>Estimated and Actual hours cover each ticket's whole life</b>, not just
      August, so the two are comparable. Hours Logged in Table 1 is August only, which
      is why the two differ.</li>
    <li><b>Ticket counts do not add up across rows, by design.</b> A ticket with a dev
      assignee in one team and a QA assignee in another counts once for each. Every
      level is counted distinctly from its own set.</li>
  </ol>
</div>

<section>
  <p class="num">Table 1</p>
  <h2>Capacity and Load</h2>
  <p class="cap">Capacity available for the month against what was logged and what was
    scheduled into sprints.</p>
  <table>
    <thead><tr>
      <th>Department / Team</th><th>People</th>
      <th>Available Capacity<br>for the Month</th><th>Hours Logged</th>
      <th>Actual Capacity</th><th>Capacity as<br>per Sprints</th>
      <th>Scheduled Hours</th><th>Load</th>
    </tr></thead>
    <tbody>
{t1}
    </tbody>
  </table>
  <div class="sum"><p><b>Reading it.</b> {n0(tot['scheduled'])} hours were scheduled
    into sprints against {n0(tot['avail'])} hours of available capacity &mdash; a load
    of {pct(tot['scheduled'], tot['avail'])}. Sprints themselves declared
    {n0(tot['sprint_cap'])} hours of effort, close to what was scheduled.
    {n0(tot['logged'])} hours were actually logged, giving an Actual Capacity of
    {pct(tot['avail'], tot['logged'])}. Load varies widely by team: DL/TradeDesk SQA at 211%
    and API DEV at 176% carry work from several concurrent sprints, while WEB/API SQA
    (52%) and CSQA (24%) are scheduled well below their capacity.</p></div>
</section>

<section class="brk">
  <p class="num">Table 2</p>
  <h2>Delivery</h2>
  <p class="cap">What was completed, how estimates compared with actual effort, and what
    carried forward.</p>
  <table>
    <thead><tr>
      <th>Department / Team</th><th>Throughput<br>(tickets)</th>
      <th>Estimated Hours</th><th>Actual Hours</th><th>Variance</th>
      <th>Spillover<br>(tickets)</th><th>Spillover<br>(hours)</th>
      <th>Unplanned Work<br>(hours)</th>
    </tr></thead>
    <tbody>
{t2}
    </tbody>
  </table>
  <div class="sum"><p><b>Reading it.</b> {int(tot['throughput'])} tickets were completed
    across {company['sprints']} sprints, with {int(tot['spill_tickets'])} carrying forward
    &mdash; {n0(tot['spill_hours'])} hours of estimated work. Estimates held up well
    overall: {n0(tot['scheduled'])} hours estimated against {n0(tot['actual'])} actual,
    a variance of {tot['actual'] - tot['scheduled']:+,.0f} hours, or
    {pct(tot['actual'], tot['scheduled'])} of estimate. The largest single figure in the
    table is <b>Unplanned Work at {n0(tot['unplanned'])} hours</b> &mdash;
    {pct(tot['unplanned'], tot['logged'])} of everything logged went to tickets that were
    never scheduled into a sprint.</p></div>
</section>

<section class="brk">
  <p class="num">Appendix</p>
  <h2>How every figure is calculated</h2>
  <p class="cap">Each column with its formula and source.</p>
  <table class="defs">
    <thead><tr><th>Metric</th><th>Formula</th><th>Source and notes</th></tr></thead>
    <tbody>
{defs}
    </tbody>
  </table>
</section>

<footer>
  <p><b>Sources.</b> Time Ledger (actual hours), sprint details (sprints, estimates,
    status), monthly capacity report (working days and absences), resource sheet
    (sprinted / non-sprinted split).</p>
  <p><b>Rules.</b> A sprint counts toward August if it concluded in August, so each is
    counted once. Work is attributed to the team of the person it was assigned to, not
    the team the sprint is named after. The sprint file's own actual-hours columns are
    never used: they repeat a ticket's whole-life total on every sprint row, and summing
    them would inflate one ticket from 1,347 to 14,819 hours.</p>
  <p><b>Coverage.</b> Figures in the tables cover work attributable to a team on the
    roster. Across all sprints concluding in the month there were {company['throughput']}
    completed and {company['spill_tickets']} spillover tickets;
    {company['unattributed_done']} and {company['unattributed_spill']} of those
    respectively have no resolvable assignee on the roster and so appear in no row. Of
    {n0(company['declared'])} hours of declared sprint effort, {n0(tot['sprint_cap'])} is
    allocated to teams on the same basis. Blocked has been removed at request.
    Generated {datetime.date.today():%d %B %Y}.</p>
</footer>

</body></html>"""
    pathlib.Path(OUT_HTML).write_text(doc, encoding="utf-8")
    return doc, tot, company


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
               margin={"top": "12mm", "bottom": "14mm", "left": "11mm", "right": "11mm"},
               display_header_footer=True, header_template="<div></div>",
               footer_template=(
                   '<div style="width:100%;font:7.5pt Segoe UI,sans-serif;color:#8A8A8A;'
                   'padding:0 11mm;display:flex;justify-content:space-between">'
                   '<span>Contoso &mdash; Resource Matrix, August 2026</span>'
                   '<span>Page <span class="pageNumber"></span> of '
                   '<span class="totalPages"></span></span></div>'))
        b.close()
    return out


def web_version(doc):
    """Artifact supplies its own <!doctype>/<head>/<body>, so emit content only.

    Also widen the print layout for screen: the PDF is sized in millimetres for A4
    landscape, which is far too narrow in a browser window.
    """
    head = doc[doc.index("<title>"):doc.index("</style>") + len("</style>")]
    body = doc[doc.index("</head><body>") + len("</head><body>"):doc.index("</body>")]
    screen = """
<style>
  body{font-size:15px;line-height:1.55;padding:28px 22px 80px;max-width:1240px;margin:0 auto}
  h1{font-size:2.6rem} h2{font-size:1.5rem}
  table{font-size:13px} thead th{font-size:10px;padding:8px 7px}
  tbody td{padding:7px} table.defs td{font-size:13px}
  table.defs td:first-child{width:180px} table.defs td:nth-child(2){width:230px}
  .key{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
  .key .v{font-size:1.7rem} .key .k{font-size:10px}
  .note,.sum,.key{margin-bottom:22px} section{margin-bottom:34px}
  .scrollx{overflow-x:auto}
</style>"""
    body = body.replace("<table>", '<div class="scrollx"><table>')                .replace("</table>", "</table></div>")
    return head + screen + body


if __name__ == "__main__":
    doc, tot, company = build()
    pathlib.Path(OUT_WEB).write_text(web_version(doc), encoding="utf-8")
    p = to_pdf()
    print(f"PDF  {p}  ({p.stat().st_size:,} bytes)")
    print(f"HTML {OUT_WEB}")
    print(f"  capacity {tot['avail']:,.0f} | logged {tot['logged']:,.0f} | "
          f"scheduled {tot['scheduled']:,.0f} | throughput {company['throughput']} | "
          f"spillover {company['spill_tickets']} | unplanned {tot['unplanned']:,.0f}")
