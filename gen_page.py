"""Assemble the manager-facing report page from gen_html.build()."""
from __future__ import annotations

import gen_html as G

CHROME = G.CHROME
n0, p = G.n0, G.p


def emit():
    st, t1, t2, t3, tot, nsprints = G.build()
    ppl = len(st["roster"])
    depts = len({r["dept"] for r in st["roster"].values()})
    teams = len({(r["dept"], r["team"]) for r in st["roster"].values()})
    rely = 100 * tot["done_closed"] / tot["commit_closed"]
    util_td = p(tot["burn"], tot["exp"])
    util_mo = p(tot["burn"], tot["cap"])
    sprnt = p(tot["sprinted"], tot["burn"])

    body = f"""<div class="wrap">

  <header class="mast">
    <div class="eyebrow">Contoso &middot; Capacity &amp; Delivery</div>
    <h1>Resource Matrix, August 2026</h1>
    <p class="dek">First build from portal exports. Capacity and hours are exact and
      reconciled against the portal; sprint figures cover the {nsprints} sprints that
      concluded this month. Read the three notes below before the numbers.</p>
    <div class="meta">
      <span>Period <b>1&ndash;24 Aug 2026</b></span>
      <span>As of <b>Mon 24 Aug</b></span>
      <span>Roster <b>{ppl} people</b></span>
      <span>Departments <b>{depts}</b></span>
      <span>Teams <b>{teams}</b></span>
      <span>Sprints concluded <b>{nsprints}</b></span>
    </div>
  </header>

  <div class="alert">
    <h2>Read this first</h2>
    <ol>
      <li><b>Two utilisation figures, and both are right.</b> Hours cover 1&ndash;24
        August. <b>To date</b> divides by the capacity elapsed so far &mdash; the same
        basis the portal uses, reading {util_td}. <b>Month</b> divides by full-month
        capacity and reads {util_mo}, because a week is still to come. Compare the
        to-date column against the portal; use the month column to see where the month
        is heading.</li>
      <li><b>A third of commitment is still in flight.</b> Of {n0(tot['commit'])}
        committed hours, <b>{n0(tot['inflight'])} sit in sprints that have not
        closed</b> &mdash; the Development and SQA sprints starting 17 August run to
        month end. Reliability is shown <b>on closed sprints only</b>
        ({n0(tot['commit_closed'])} hours). A blank means no finished sprint this
        month, not that a team delivered nothing.</li>
      <li><b>Only {sprnt} of logged time is on sprinted tickets.</b> The rest is real
        engineering work &mdash; analysis, testing, coding, deployment &mdash; on
        tickets never in a sprint. Sprint-based metrics describe roughly a third of
        what the company actually does.</li>
    </ol>
  </div>

  <div class="stats">
    <div class="stat"><span class="k">Net capacity</span><span class="v">{n0(tot['cap'])}</span><span class="n">hours, {ppl} people</span></div>
    <div class="stat"><span class="k">Hours logged</span><span class="v">{n0(tot['burn'])}</span><span class="n">1&ndash;24 Aug</span></div>
    <div class="stat"><span class="k">Utilisation to date</span><span class="v">{util_td}</span><span class="n">portal basis</span></div>
    <div class="stat"><span class="k">Committed</span><span class="v">{n0(tot['commit'])}</span><span class="n">{n0(tot['inflight'])} still in flight</span></div>
    <div class="stat"><span class="k">Closed reliability</span><span class="v">{rely:.0f}%</span><span class="n">{n0(tot['done_closed'])} of {n0(tot['commit_closed'])} hrs</span></div>
    <div class="stat"><span class="k">Stalled work</span><span class="v">{n0(tot['stalled'])}</span><span class="n">hrs idle 21d+</span></div>
  </div>

  <section>
    <div class="head">
      <div class="num">Table 1</div>
      <h2 class="t">Department and team rollup</h2>
      <p class="cap"><b>Net capacity</b> is working days minus public holidays and
        personal leave, times seven hours &mdash; verified exact against the portal for
        all {ppl} people. <b>To date</b> and <b>month</b> are the two utilisation bases
        explained above. <b>Committed</b> counts sprints that concluded in August, split
        into in-flight and closed; <b>reliability</b> is completed over committed on
        closed sprints only. <b>Blocked</b> is work waiting on an external dependency,
        <b>stalled</b> is anything untouched for 21 days or more &mdash; both count open
        tickets as they stand today, not hours spent in the period.</p>
    </div>
    <div class="scroll">
      <table>
        <thead><tr>
          <th>Department / Team</th><th>People</th><th>Net cap</th><th>Logged</th>
          <th>Util to date</th><th>Util vs month</th>
          <th>Committed</th><th>In flight</th><th>Closed</th><th>Reliability</th>
          <th>Blocked</th><th>Stalled</th><th>Sprinted</th>
        </tr></thead>
        <tbody>
{t1}
        </tbody>
      </table>
    </div>
  </section>

  <section>
    <div class="head">
      <div class="num">Table 2</div>
      <h2 class="t">Weekly load by department</h2>
      <p class="cap">Three complete weeks. Week 35 is excluded because 24 August is a
        Monday &mdash; including a single day would report a false 10% week.
        <b>Effective capacity</b> is the monthly figure prorated by working days, so
        holidays spread evenly rather than landing on their real dates. Hours are from
        the time ledger and are exact.</p>
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th>Week</th><th>Department</th><th>Effective capacity</th>
        <th>Logged</th><th>Available</th><th>Utilisation</th>
        <th>Teams over capacity</th></tr></thead>
        <tbody>
{t2}
        </tbody>
      </table>
    </div>
  </section>

  <section>
    <div class="head">
      <div class="num">Table 3</div>
      <h2 class="t">Sprint scorecard</h2>
      <p class="cap">Sprints that concluded in August, by the team the work was assigned
        to. Rows on a tinted background are <b>still open</b> &mdash; their completion
        figures are not yet meaningful. Showing team&ndash;sprint pairings carrying 60
        hours or more, closed sprints first.</p>
    </div>
    <div class="sprints">
{t3}
    </div>
  </section>

  <section>
    <div class="head">
      <div class="num">Findings</div>
      <h2 class="t">What the data says</h2>
      <p class="cap">All real readings, not calculation errors. Each needs a person to
        confirm or correct it at source.</p>
    </div>
    <div class="finds">
      <div class="find crit"><div class="fh"><span class="fig">485h</span>
        <h3>One ticket, open since May</h3></div>
        <p>A single ticket in the <i>Dev - Web - Bank Matching</i> sprint carries 485
          committed hours &mdash; 285 against API DEV, 200 against WEB/API SQA. Its
          window closed on 14 August but it is still marked in progress, and nothing has
          been completed against it. It is the largest single commitment in this
          report.</p></div>

      <div class="find crit"><div class="fh"><span class="fig">62%</span>
        <h3>Work happens outside sprints</h3></div>
        <p>Of all logged time, 62% is on tickets never in any sprint &mdash; analysis,
          testing, coding, deployment. Sprint planning currently describes about a third
          of the company's actual output.</p></div>

      <div class="find crit"><div class="fh"><span class="fig">{n0(tot['stalled'])}h</span>
        <h3>Stalled work sits in Deployment</h3></div>
        <p>Open tickets untouched for 21 days or more. Deployment alone carries 1,031
          hours of it against a 504-hour monthly capacity &mdash; more than two months
          of backlog for four people.</p></div>

      <div class="find note"><div class="fh"><span class="fig">0%</span>
        <h3>DL DEV closed a sprint with nothing done</h3></div>
        <p>150 committed hours in a sprint that ran 20 July to 21 August, closed with
          zero completed. Worth checking whether the work moved elsewhere or the sprint
          was closed administratively.</p></div>

      <div class="find note"><div class="fh"><span class="fig">11%</span>
        <h3>SF DEV and SF SQA are near-idle</h3></div>
        <p>SF DEV logged 29 hours against 252 of capacity; SF SQA 23 against 126. Three
          people, roughly 330 unused hours, and no sprint commitment at all. Either they
          are working somewhere the ledger cannot see, or the capacity is genuinely
          free.</p></div>

      <div class="find note"><div class="fh"><span class="fig">45%</span>
        <h3>Nearly half of hours are internal</h3></div>
        <p>44.6% of August time is booked to Contoso itself rather than to a client.
          Worth confirming that split is intended before it is read as billable
          capacity.</p></div>
    </div>
  </section>

  <section>
    <div class="head">
      <div class="num">Open questions</div>
      <h2 class="t">What we need from you</h2>
    </div>
    <div class="asks">
      <div class="ask"><span class="qn">01</span><div><p><b>One of the four original
        mockups was a duplicate.</b> Two are the same image, so only three distinct
        tables exist &mdash; the three above. Candidates the data supports for a fourth:
        a split by client, by activity type, or by project.</p></div></div>
      <div class="ask"><span class="qn">02</span><div><p><b>Should unfinished sprints
        appear at all?</b> They are shown and clearly marked pending. The alternative is
        to hide them until they close, at the cost of understating what teams are
        currently carrying.</p></div></div>
      <div class="ask"><span class="qn">03</span><div><p><b>Is the near-idle capacity
        real?</b> SF DEV, SF SQA and one CSQA member account for roughly 460 unused
        hours. If that work exists but is logged elsewhere, the ledger is missing
        it.</p></div></div>
      <div class="ask"><span class="qn">04</span><div><p><b>Keep a monthly capacity
        export from now on.</b> Only August exists today, which is why there is no
        month-on-month comparison. One export per month makes the trend columns fill in
        by themselves.</p></div></div>
    </div>
  </section>

  <footer>
    <p><b>Method.</b> Hours come exclusively from the time ledger, joined to tickets and
      dates. Sprint estimate columns are ticket-lifetime values repeated on every sprint
      row, so they are never summed &mdash; 4,233 tickets appear in more than one
      sprint, one of them in eleven, and summing would have inflated that ticket alone
      from 1,347 to 14,819 hours. A sprint counts toward August if it <i>concluded</i>
      in August, so each is counted once and never split across months.</p>
    <p><b>Reconciliation.</b> Ledger hours were checked against the portal's own monthly
      report: 39 of 57 people match exactly, and every difference traces to the two
      exports being pulled at different moments on 24 August. Net capacity matches the
      portal for all {ppl} people with no exceptions. No assignee name failed to
      resolve.</p>
    <p><b>Not included.</b> Anything before 1 August, and the "work added after sprint
      start" measure &mdash; it flagged 62&ndash;100% of work as unplanned across every
      team, an artefact of the proxy rather than a real reading. Separating original
      commitment from work added mid-sprint needs a record of when a ticket entered a
      sprint, which the portal does not currently keep.</p>
  </footer>

</div>
"""
    page = CHROME + body
    with open(G.OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    return G.OUT, len(page), tot, nsprints


if __name__ == "__main__":
    path, size, tot, n = emit()
    print(f"wrote {path}  ({size:,} bytes, {n} sprints)")
