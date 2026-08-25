"""Build the four-table resource matrix report page."""
from __future__ import annotations

import gen_matrix as M
import gen_matrix_page as P

n0, pc = M.n0, M.pc


def main():
    st = M.load_state()
    rows = M.rollup(st)
    tot = [a for k, _l, a in rows if k == "total"][0]
    cap, dem, burn, names = M.weekly_team(st)
    api = M.api_dev_sprints(st)
    ppl = len(st["roster"])
    nsprints = len(st["sprint_rows"])
    unpl = tot["burn"] - tot["spr"]

    t1 = P.t_sprint(api)
    t2 = P.t_rollup(rows)
    t3 = P.t_weekly_team(cap, dem, burn, names)
    t4 = P.t_weekly_dept(cap, dem, burn)

    body = f"""<div class="wrap">

  <header class="mast">
    <div class="eyebrow">Contoso &middot; Capacity &amp; Delivery</div>
    <h1>Resource Matrix, August 2026</h1>
    <p class="dek">The four requested tables, populated from the portal exports.
      Every total ties to the department rollup already circulated. Cells marked
      <span class="ns">no source</span> have no data behind them and are left empty
      rather than estimated.</p>
    <div class="meta">
      <span>Period <b>1&ndash;24 Aug 2026</b></span>
      <span>As of <b>Mon 24 Aug</b></span>
      <span>Roster <b>{ppl} people</b></span>
      <span>Departments <b>5</b></span>
      <span>Teams <b>16</b></span>
      <span>Sprints concluded <b>{nsprints}</b></span>
    </div>
  </header>

  <div class="alert">
    <h2>Three things that shape every table</h2>
    <ol>
      <li><b>The mockup's departments do not exist in the data.</b> There is no
        Engineering, Quality and Release, Client Operations, TradeDesk Client/Server,
        Integration API, WebUX Angular or Support. The real structure is five
        departments over sixteen teams, and that is what the team already has, so the
        mockup's <i>columns</i> are used with the <i>real</i> hierarchy.</li>
      <li><b>Original vs added work cannot be separated.</b> Nothing records when a
        ticket entered a sprint. The available proxy classified 257 of 257 hours in one
        API DEV sprint as "added", which is an artefact of month-long sprints, not a
        reading. Those rows are marked no source.</li>
      <li><b>Probable demand and forecast load are not forecastable.</b> 95% of
        unsprinted demand carries estimate dates already in the past. These tables
        therefore report <b>actual</b> load for completed weeks, not a forward forecast.</li>
    </ol>
  </div>

  <div class="stats">
    <div class="stat"><span class="k">Net capacity</span><span class="v">{n0(tot['cap'])}</span><span class="n">hours, {ppl} people</span></div>
    <div class="stat"><span class="k">Committed</span><span class="v">{n0(tot['commit'])}</span><span class="n">{n0(tot['inf'])} still open</span></div>
    <div class="stat"><span class="k">Completed</span><span class="v">{n0(tot['dc'])}</span><span class="n">of {n0(tot['cc'])} closed</span></div>
    <div class="stat"><span class="k">Reliability</span><span class="v">{pc(tot['dc'], tot['cc'])}</span><span class="n">closed sprints</span></div>
    <div class="stat"><span class="k">Unplanned</span><span class="v">{n0(unpl)}</span><span class="n">{pc(unpl, tot['burn'])} of logged</span></div>
    <div class="stat"><span class="k">Blocked</span><span class="v">{n0(tot['blk'])}</span><span class="n">hrs, open tickets</span></div>
  </div>

  <section>
    <div class="head">
      <div class="num">Table 1</div>
      <h2 class="t">API Development sprint scorecard</h2>
      <p class="cap">The team's own sprints. <b>Current</b> is
        <i>API DEV &middot; 17&ndash;31 Aug</i>, still open and 6 of 11 working days
        through as at 24 August. <b>Previous</b> is <i>API DEV &middot; 15 Jul&ndash;15
        Aug</i>, closed.</p>
    </div>
    <div class="scroll">
      <table class="metric">
        <thead><tr><th>Metric</th><th>API Development (current)</th>
        <th>Previous sprint</th><th>Six-sprint average</th></tr></thead>
        <tbody>
{t1}
        </tbody>
      </table>
    </div>
    <div class="sum"><p><b>What it says.</b> The previous sprint closed at
      <b>94% reliability</b> &mdash; 241 of 257 committed hours delivered, 16 spilling
      over. The current sprint carries 90 committed hours against 264 of capacity and
      has 10 completed so far, which is what you would expect just over halfway
      through. <b>Six-sprint average is unavailable</b> because capacity exists for
      August only; it will populate itself once monthly exports accumulate. The
      previous sprint's capacity covers only its August half for the same reason.</p></div>
  </section>

  <section>
    <div class="head">
      <div class="num">Table 2</div>
      <h2 class="t">Department and team rollup</h2>
      <p class="cap"><b>Net capacity</b> is working days minus public holidays and
        personal leave, times seven hours &mdash; exact against the portal for all
        {ppl} people. <b>Commitment</b> counts sprints that concluded in August;
        <b>load</b> is commitment over capacity. <b>Completed</b>, <b>spillover</b> and
        <b>reliability</b> are computed on closed sprints only, so the arithmetic holds:
        closed commitment minus completed equals spillover. <b>Unplanned</b> is hours
        logged on tickets in no sprint. <b>Blocked</b> is open tickets waiting on an
        external dependency.</p>
    </div>
    <div class="scroll">
      <table>
        <thead><tr>
          <th>Department / Team</th><th>People</th><th>Net capacity</th>
          <th>Commitment</th><th>Load</th><th>Still open</th><th>Closed commitment</th>
          <th>Completed</th><th>Spillover</th><th>Reliability</th>
          <th>Unplanned</th><th>Blocked</th>
        </tr></thead>
        <tbody>
{t2}
        </tbody>
      </table>
    </div>
    <div class="sum"><p><b>What it says.</b> Company load is
      <b>{pc(tot['commit'], tot['cap'])}</b> &mdash; 4,266 committed hours against
      5,992 of capacity. Of the 2,678 hours in sprints that actually closed, 1,966 were
      completed, giving <b>73% reliability</b>. Reliability varies sharply by team:
      Deployment 98%, Business Services 97%, API DEV 93%, against TradeDesk DEV 43% and DL
      DEV 0%. Two teams &mdash; API DEV at 176% load and DL/TradeDesk SQA at 164% &mdash;
      are committed well beyond one month of capacity, because they carry work from
      several concurrent sprints. <b>2,703 hours, 62% of everything logged, sits
      outside any sprint.</b></p></div>
  </section>

  <section>
    <div class="head">
      <div class="num">Table 3</div>
      <h2 class="t">Team view, normalised by calendar week</h2>
      <p class="cap">Every team on common weekly periods regardless of sprint length.
        <b>Effective capacity</b> is monthly capacity prorated by working days.
        <b>Demand</b> is sprint commitment active that week, spread across the weeks the
        sprint spans. <b>Logged</b> is actual hours. Status is Green under 100%, Amber to
        110%, Red above. Week 35 is excluded &mdash; 24 August is a Monday, so it holds
        one day.</p>
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th>Week</th><th>Department</th><th>Team</th><th>Sprints</th>
        <th>Effective capacity</th><th>Demand</th><th>Logged</th><th>Available</th>
        <th>Load</th><th>Status</th></tr></thead>
        <tbody>
{t3}
        </tbody>
      </table>
    </div>
    <div class="sum"><p><b>What it says.</b> Week of <b>3&ndash;9 August was the
      overload</b> &mdash; 13 of 18 teams ran over capacity, several far over: TradeDesk
      Deployment 158%, WEB Deployment 155%, TradeDesk DEV 139%. The following week settled
      almost everywhere, then 17&ndash;23 August tightened again for TradeDesk DEV (139%),
      TradeDesk SQA (123%) and BM (123%). The persistent pattern is <b>Deployment: over
      capacity in all three weeks</b> on only four people. At the other end, SF DEV and
      SF SQA never exceed 32% in any week.</p></div>
  </section>

  <section>
    <div class="head">
      <div class="num">Table 4</div>
      <h2 class="t">Department summary by week</h2>
      <p class="cap">Table 3 aggregated to department, with a count of how many of each
        department's teams ran over capacity that week.</p>
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th>Week</th><th>Department</th><th>Effective capacity</th>
        <th>Demand</th><th>Logged</th><th>Available</th><th>Load</th><th>Status</th>
        <th>Teams over capacity</th></tr></thead>
        <tbody>
{t4}
        </tbody>
      </table>
    </div>
    <div class="sum"><p><b>What it says.</b> At department level the picture is far
      calmer than at team level, and that gap is the point: departments average out to
      79&ndash;115% while individual teams inside them hit 158%. <b>Deployment is the
      only department over capacity in every week</b> (148%, 115%, 105%), with all three
      of its teams over in the first two. Development peaked at 115% in the first week
      then recovered to 85% and 97%. Reading only the department view would hide every
      team-level overload in Table 3.</p></div>
  </section>

  <footer>
    <p><b>Method.</b> Hours come exclusively from the time ledger, joined to tickets and
      dates. Sprint estimate columns are ticket-lifetime values repeated on every sprint
      row, so they are never summed &mdash; 4,233 tickets appear in more than one sprint,
      one of them in eleven, and summing would have inflated that ticket alone from
      1,347 to 14,819 hours. A sprint counts toward August if it concluded in August, so
      each is counted once and never split across months. Work is attributed to the team
      of the person it was assigned to, not to the team the sprint is named after.</p>
    <p><b>Reconciliation.</b> Ledger hours checked against the portal's own monthly
      report: 39 of 57 people match exactly, and every difference traces to the two
      exports being pulled at different moments on 24 August. Net capacity matches the
      portal for all {ppl} people with no exceptions. No assignee name failed to resolve.
      All totals here are identical to the rollup already circulated: capacity 5,992,
      logged 4,392, committed 4,266, closed 2,678, completed 1,966, reliability 73%,
      blocked 615.</p>
    <p><b>Left empty on purpose.</b> Original-versus-added commitment, probable demand,
      forecast load and the six-sprint average. Each needs data the portal does not
      currently keep &mdash; a record of when a ticket entered a sprint, maintained
      forward-looking estimate dates, and capacity history. Nothing here is
      extrapolated.</p>
  </footer>

</div>
"""
    with open(M.OUT, "w", encoding="utf-8") as fh:
        fh.write(M.CHROME + body)
    return M.OUT, tot, nsprints


if __name__ == "__main__":
    path, tot, n = main()
    print(f"wrote {path}")
    print(f"  capacity {tot['cap']:.0f} | committed {tot['commit']:.0f} | "
          f"closed {tot['cc']:.0f} | completed {tot['dc']:.0f} | "
          f"reliability {100*tot['dc']/tot['cc']:.0f}% | blocked {tot['blk']:.0f}")
