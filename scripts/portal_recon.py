"""Guided recon of the portal's Resource Sheet.

    python scripts/portal_recon.py

Scope is the RESOURCE SHEET only. It already carries everything the matrix
needs — capacity, allocated hours with their tickets, burned hours with their
tickets, and the sprinted/non-sprinted split — so the sprint screen is not
worth a second set of selectors.

Two findings from the first pass shape this script.

First, the API cannot be used. Every response is AES-GCM encrypted inside a
{"payload": "<ciphertext>"} envelope — 62 of 62 calls, none in the clear.
Reading it would mean reimplementing the portal's client-side crypto: fragile
against any key rotation, and a deliberate circumvention of a control the
vendor built. So the rendered table is the source, exactly as the Weekly Time
Reports app already reads this same portal.

Second, the panel used to hang on "Saving...". The binding handler called
page.evaluate() on the page that was itself blocked awaiting that binding's
return value — the page waited for Python and Python waited for the page. The
extractor therefore runs in JavaScript BEFORE the call, and its result is
passed in as an argument. Nothing re-enters the page from inside a binding.

Credentials never touch this script. You type them into Chrome. Nothing here
reads the password field, and the recorder refuses to inspect any auth-looking
URL, strips Authorization and Cookie headers, and truncates free text — enough
to recognise a format, never enough to be a copy of the content.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

# Windows consoles default to cp1252 and cannot encode these instructions,
# which killed an earlier version on its very first print.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

BASE = "https://portal.contoso.example"
OUT = Path(__file__).resolve().parents[1] / "recon"

AUTH_HINTS = ("login", "auth", "token", "signin", "password", "session")
SECRET_HEADERS = ("authorization", "cookie", "set-cookie", "x-auth-token",
                  "x-api-key", "proxy-authorization")

EXACT_RANGE = "1 Jun 2026 to 30 Jun 2026"
PADDED_RANGE = "29 May 2026 to 3 Jul 2026"

# Steps 3 and 4 are the same month pulled twice, exact then padded by three
# days either side. Diffing them decides the design: if padding only restores
# dropped rows we can pad and filter back silently, but if it also moves the
# column totals it cannot be undone, because a total covering 37 days cannot
# be reduced to its 31-day month afterwards.
STEPS = [
    ("01-login",
     "Log in to the portal."),
    ("02-resource-current",
     "Open the RESOURCE SHEET and let it load the current month."),
    ("03-resource-exact",
     f"Set the range to EXACTLY {EXACT_RANGE}. Wait for the table to reload."),
    ("04-resource-padded",
     f"Now set {PADDED_RANGE} (padded 3 days each side). Wait for reload."),
    ("05-calendar-breakdown",
     "Click a person to open the CALENDAR breakdown on this screen - the "
     "per-day allocated and burned hours with ticket numbers. Then capture."),
]

# The extractor. Runs in the page and hands its result to Python as an
# argument, which is what keeps the binding from deadlocking.
EXTRACT_JS = r"""
window.__reconExtract = () => {
  const CELL_LIMIT = 220;   // long enough to show a pipe-separated detail cell
  const TEXT_LIMIT = 60;    // everything else
  const clip = (s, n) => {
    s = (s || '').replace(/\s+/g, ' ').trim();
    return s.length > n ? s.slice(0, n) + '…' : s;
  };
  // Only a cell that is ENTIRELY a number counts. Grabbing the first number
  // out of any cell summed ticket IDs from the burned-tickets column into a
  // 228,839 "total" - which in the padded-vs-exact diff would read as the
  // totals having moved, and send the whole design down the wrong path.
  const num = s => {
    s = (s || '').replace(/[,\s]/g, '');
    return /^-?\d+(\.\d+)?(h|hrs|%)?$/i.test(s) ? parseFloat(s) : null;
  };

  const readTable = (table) => {
    const all = Array.from(table.querySelectorAll('tr'));
    if (all.length < 2) return null;
    const head = table.querySelector('thead tr:last-child') || all[0];
    const headers = Array.from(head.querySelectorAll('th,td'))
      .map(c => clip(c.innerText, TEXT_LIMIT));
    const body = Array.from((table.querySelector('tbody') || table)
      .querySelectorAll('tr')).filter(r => r.querySelectorAll('td').length);

    const sums = {}, counts = {};
    body.forEach(r => Array.from(r.querySelectorAll('td')).forEach((c, i) => {
      const v = num(c.innerText);
      if (v === null) return;
      const key = headers[i] || ('col' + i);
      sums[key] = Math.round(((sums[key] || 0) + v) * 10000) / 10000;
      counts[key] = (counts[key] || 0) + 1;
    }));

    return {
      headers: headers,
      row_count: body.length,
      numeric_sums: sums,
      numeric_counts: counts,
      sample_rows: body.slice(0, 3).map(r =>
        Array.from(r.querySelectorAll('td'))
             .map(c => clip(c.innerText, CELL_LIMIT))),
      table_class: clip(table.className, TEXT_LIMIT),
      table_id: clip(table.id, TEXT_LIMIT)
    };
  };

  // Sorted biggest-first, and each keeps the position it had in the document.
  // docs/portal-reference.md records the report view's data table as the LAST
  // on its page, which is not necessarily the biggest - and this capture is
  // what the SQL rewrite was reasoned from, so which table is which has to be
  // readable from the JSON rather than inferred from the order.
  const tables = Array.from(document.querySelectorAll('table'))
    .map((t, i) => { const read = readTable(t); if (read) read.at = i; return read; })
    .filter(Boolean).sort((a, b) => b.row_count - a.row_count);

  const controls = Array.from(document.querySelectorAll('input,select'))
    .slice(0, 50).map(el => ({
      tag: el.tagName.toLowerCase(),
      type: el.getAttribute('type') || '',
      name: clip(el.getAttribute('name'), TEXT_LIMIT),
      id: clip(el.id, TEXT_LIMIT),
      placeholder: clip(el.getAttribute('placeholder'), TEXT_LIMIT),
      aria: clip(el.getAttribute('aria-label'), TEXT_LIMIT),
      cls: clip(el.className, TEXT_LIMIT),
      value: clip(el.value, TEXT_LIMIT)
    })).filter(c => c.name || c.id || c.placeholder || c.aria || c.value);

  // Paging tells us whether what is on screen is the whole dataset.
  const paging = Array.from(document.querySelectorAll(
    '.mat-paginator, .paginator, .pagination, [class*=paginat], [class*=pager]'))
    .slice(0, 4).map(el => clip(el.innerText, CELL_LIMIT));

  // This screen renders NO <table> element - the first DOM pass found zero on
  // every step. So find the grid structurally instead of guessing at a
  // framework: any element whose children are mostly repeats of one shape is a
  // row container, whatever library drew it. That catches Angular Material,
  // ag-Grid, PrimeNG and hand-rolled divs with the same code.
  const sig = el => el.tagName.toLowerCase() + '.' +
    ((el.className || '').toString().trim().split(/\s+/)[0] || '');

  const grids = [];
  document.querySelectorAll('*').forEach(el => {
    const kids = Array.from(el.children);
    if (kids.length < 4) return;
    const shapes = kids.map(sig);
    const tally = {};
    shapes.forEach(x => { tally[x] = (tally[x] || 0) + 1; });
    let best = '', count = 0;
    for (const k in tally) { if (tally[k] > count) { best = k; count = tally[k]; } }
    if (count < 4 || count / kids.length < 0.6) return;

    const rows = kids.filter(k => sig(k) === best);
    const text = clip(rows[0].innerText, 40);
    if (!text) return;

    grids.push({
      container: sig(el),
      container_role: el.getAttribute('role') || '',
      row_shape: best,
      row_count: rows.length,
      cells_per_row: rows[0].children.length,
      rows: rows.slice(0, 4).map(r => {
        const cells = Array.from(r.children);
        return cells.length
          ? cells.map(c => clip(c.innerText, 200))
          : [clip(r.innerText, CELL_LIMIT)];
      })
    });
  });

  // Deepest-first: an outer wrapper also looks repetitive, but the innermost
  // match is the real row container.
  // Rank by TOTAL cells, not row count. A 30-day calendar has more rows
  // than a 12-column data grid has people, and sorting by rows alone put
  // the calendar first - the wrong answer for 'which one is the report'.
  grids.sort((a, b) => (b.row_count * Math.max(b.cells_per_row, 1))
                     - (a.row_count * Math.max(a.cells_per_row, 1)));

  // Custom elements and ARIA roles, as a cross-check on what drew this page.
  const customTags = {};
  document.querySelectorAll('*').forEach(el => {
    const t = el.tagName.toLowerCase();
    if (t.includes('-')) customTags[t] = (customTags[t] || 0) + 1;
  });
  const roles = {};
  document.querySelectorAll('[role]').forEach(el => {
    const r = el.getAttribute('role');
    roles[r] = (roles[r] || 0) + 1;
  });

  // The per-person breakdown is a CALENDAR on this same screen: day cells
  // carrying allocated and burned hours against ticket numbers. That is more
  // useful than a table - daily granularity means a month total can be built
  // by summing only the days inside the month, which sidesteps the portal's
  // date-offset problem instead of working around it.
  //
  // A calendar is recognised by its shape rather than its class names: a
  // container whose children mostly begin with a 1-2 digit day number.
  // No regex here. Escaping a pattern through Python, a heredoc and a JS
  // string literal turned a word-boundary escape into a literal backspace byte (0x08) inside
  // the character class, which silently matched nothing. Plain character
  // tests cannot be mangled that way.
  const dayish = (el) => {
    const t = (el.innerText || '').trim();
    let i = 0;
    while (i < t.length && t[i] >= '0' && t[i] <= '9') i++;
    if (i === 0 || i > 2) return false;
    const n = parseInt(t.slice(0, i), 10);
    return n >= 1 && n <= 31;
  };
  const calendars = [];
  document.querySelectorAll('*').forEach(el => {
    const kids = Array.from(el.children);
    if (kids.length < 7 || kids.length > 60) return;
    const days = kids.filter(dayish);
    if (days.length < 7 || days.length / kids.length < 0.5) return;
    const withContent = days.filter(d => (d.innerText || '').trim().length > 3);
    calendars.push({
      container: sig(el),
      cell_count: kids.length,
      day_cells: days.length,
      cells_with_content: withContent.length,
      cell_shape: days[0] ? sig(days[0]) : '',
      samples: withContent.slice(0, 6).map(d => clip(d.innerText, 260))
    });
  });
  calendars.sort((a, b) => b.cells_with_content - a.cells_with_content);

  // Anything that looks like a ticket reference with hours beside it, wherever
  // it sits. A safety net for a layout none of the detectors above match.
  const ticketish = [];
  document.querySelectorAll('div,span,td,li').forEach(el => {
    if (el.children.length) return;
    const t = (el.innerText || '').trim();
    if (t.length > 3 && t.length < 200 && /\d{4,6}/.test(t) && /\d+(\.\d+)?\s*h/i.test(t)) {
      ticketish.push(clip(t, 200));
    }
  });

  return {url: location.href, table_count: tables.length,
          tables: tables.slice(0, 4), controls: controls, paging: paging,
          grids: grids.slice(0, 6), calendars: calendars.slice(0, 3),
          ticket_like_text: ticketish.slice(0, 12),
          custom_tags: customTags, roles: roles,
          iframes: document.querySelectorAll('iframe').length,
          body_chars: (document.body ? document.body.innerText.length : 0)};
};
"""

PANEL_JS = r"""
(() => {
  // No "already ran" guard: the JS context outlives the panel when Angular
  // re-renders, and a guard here would stop it ever coming back. make() checks
  // for the element itself, which is the condition that actually matters.
  const make = () => {
    if (!document.body || document.getElementById('recon-panel')) return;
    const box = document.createElement('div');
    box.id = 'recon-panel';
    box.style.cssText = [
      'position:fixed','right:16px','bottom:16px','z-index:2147483647',
      'width:340px','background:#0f4c81','color:#fff','border-radius:8px',
      'box-shadow:0 8px 28px rgba(0,0,0,.35)','padding:14px 16px',
      'font:13px/1.45 "Segoe UI",system-ui,sans-serif'
    ].join(';');
    box.innerHTML = '' +
      '<div style="font-size:11px;letter-spacing:.06em;opacity:.75">' +
      'RESOURCE MATRIX &middot; RECON</div>' +
      '<div id="recon-step" style="font-weight:600;margin:4px 0 2px">&hellip;</div>' +
      '<div id="recon-text" style="opacity:.95;margin-bottom:10px">loading</div>' +
      '<button id="recon-next" style="background:#fff;color:#0f4c81;border:0;' +
      'border-radius:5px;padding:8px 14px;font-weight:600;cursor:pointer;' +
      'width:100%">Capture this step &rarr;</button>' +
      '<div id="recon-log" style="font-size:11px;opacity:.8;margin-top:8px"></div>';
    document.body.appendChild(box);

    const btn = box.querySelector('#recon-next');
    const setText = (h, t) => {
      const a = document.getElementById('recon-step');
      const b = document.getElementById('recon-text');
      if (a) a.textContent = h;
      if (b) b.textContent = t;
    };
    const say = (m) => {
      const l = document.getElementById('recon-log');
      if (l) l.textContent = m;
    };

    btn.addEventListener('click', async () => {
      btn.disabled = true;
      btn.textContent = 'Reading the table…';
      try {
        // Extract HERE, then hand the result over. Calling back into the page
        // from inside the binding is what used to deadlock this panel.
        const dom = window.__reconExtract();
        const reply = await window.reconMark(dom);
        setText(reply.heading, reply.instruction);
        say(reply.log);
        if (reply.finished) {
          btn.textContent = 'Done — close Chrome';
          return;
        }
      } catch (e) {
        say('error: ' + e);
      }
      btn.disabled = false;
      btn.textContent = 'Capture this step →';
    });

    window.reconRefresh().then(function (reply) {
      if (!reply) return;
      setText(reply.heading, reply.instruction);
      if (reply.finished) {
        btn.textContent = 'Done — close Chrome';
        btn.disabled = true;
      }
    }).catch(function () {});
  };

  const start = () => {
    make();
    // Guarded: document.documentElement is null while init scripts run, and
    // an unguarded observe() throws there, killing the self-healing it gives.
    if (document.documentElement && !window.__reconObserver) {
      window.__reconObserver = new MutationObserver(make);
      window.__reconObserver.observe(document.documentElement,
                                     {childList: true, subtree: true});
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else { start(); }
  if (!window.__reconTimer) window.__reconTimer = setInterval(start, 1500);
})();
"""


def _clean_headers(headers: dict) -> dict:
    return {k: ("<redacted>" if k.lower() in SECRET_HEADERS else v)
            for k, v in headers.items()}


def _is_auth(url: str) -> bool:
    lowered = url.lower()
    return any(hint in lowered for hint in AUTH_HINTS)


class Recorder:
    """A light record of API traffic, purely to confirm nothing has changed.

    The bodies are encrypted, so this is evidence rather than a data source.
    """

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def attach(self, page) -> None:
        page.on("response", self._on_response)

    def _on_response(self, response) -> None:
        request = response.request
        if request.resource_type not in ("xhr", "fetch"):
            return
        entry = {
            "method": request.method,
            "url": response.url.split("?")[0],
            "status": response.status,
            "encrypted": False,
        }
        if _is_auth(response.url):
            entry["note"] = "auth endpoint - not inspected"
        else:
            try:
                body = response.json()
                entry["encrypted"] = (isinstance(body, dict)
                                      and list(body.keys()) == ["payload"])
                if not entry["encrypted"]:
                    entry["keys"] = (list(body)[:12] if isinstance(body, dict)
                                     else f"<{type(body).__name__}>")
            except Exception:
                entry["note"] = "no JSON body"
        self.calls.append(entry)

    def drain(self) -> list[dict]:
        taken, self.calls = self.calls, []
        return taken


def _write(slug: str, dom: dict, calls: list[dict]) -> Path:
    OUT.mkdir(exist_ok=True)
    target = OUT / f"{slug}.json"
    target.write_text(json.dumps({
        "step": slug,
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "page_url": (dom or {}).get("url", ""),
        "dom": dom or {},
        "api_calls": calls,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def _summarise(slug: str, dom: dict) -> str:
    """One line per page. It describes the BIGGEST table, and says so.

    tables[0] is whichever sorted first by row count, not "the" table on the
    page. Read as a one-line summary without that qualifier, a page carrying
    three tables looks like a page carrying one — and the report view's data
    table is the LAST on its page, not the biggest.
    """
    tables = (dom or {}).get("tables") or []
    if not tables:
        return f"  {slug:<22} no table found on the page"
    main = tables[0]
    shown = ", ".join(main["headers"][:4])
    more = " ..." if len(main["headers"]) > 4 else ""
    named = main.get("table_id") or main.get("table_class") or "unnamed"
    which = (f"largest of {len(tables)}, #{main.get('at', 0) + 1} in the page, "
             f"{named}" if len(tables) > 1 else named)
    return (f"  {slug:<22} {main['row_count']:>4} rows x "
            f"{len(main['headers']):>2} cols   {shown}{more}\n"
            f"  {'':<22} ({which})")


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(exist_ok=True)
    recorder = Recorder()
    state = {"index": 0}
    captured: list[tuple[str, dict]] = []

    print("\n" + "=" * 68)
    print("  RESOURCE MATRIX - portal recon (resource sheet only)")
    print("=" * 68)
    print("  Chrome is opening. Drive it yourself, and use the blue panel")
    print("  at the bottom-right of the page. Nothing is typed in here.")
    print(f"  Output: {OUT}")
    print("=" * 68)
    for number, (_, instruction) in enumerate(STEPS, start=1):
        print(f"   {number}. {instruction}")
    print("\n  Progress:")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False, channel="chrome",
                                     args=["--start-maximized"])
        context = browser.new_context(no_viewport=True, accept_downloads=True)

        def current() -> dict:
            if state["index"] >= len(STEPS):
                return {"heading": "Finished",
                        "instruction": "All steps captured. Close Chrome.",
                        "log": "", "finished": True}
            return {"heading": f"Step {state['index'] + 1} of {len(STEPS)}",
                    "instruction": STEPS[state["index"]][1],
                    "log": "", "finished": False}

        def on_mark(source, dom=None) -> dict:
            """Receives the already-extracted DOM. Never calls back into it."""
            if state["index"] >= len(STEPS):
                return current()
            slug = STEPS[state["index"]][0]
            dom = dom or {}
            _write(slug, dom, recorder.drain())
            captured.append((slug, dom))
            print(_summarise(slug, dom))
            state["index"] += 1
            reply = current()
            tables = dom.get("tables") or []
            reply["log"] = (f"{slug}: {tables[0]['row_count']} rows captured"
                            if tables else f"{slug}: saved, no table seen")
            return reply

        context.expose_binding("reconMark", on_mark)
        context.expose_binding("reconRefresh", lambda source: current())
        context.add_init_script(EXTRACT_JS)
        context.add_init_script(PANEL_JS)

        page = context.new_page()
        recorder.attach(page)
        context.on("page", recorder.attach)
        page.goto(f"{BASE}/login", wait_until="domcontentloaded")

        while context.pages:
            try:
                context.pages[0].wait_for_timeout(700)
            except Exception:
                break

        try:
            context.close()
            browser.close()
        except Exception:
            pass

    print("\n" + "=" * 68)
    print("  CAPTURED")
    print("=" * 68)
    if not captured:
        print("  Nothing - the panel button was never clicked.")
    for slug, dom in captured:
        print(_summarise(slug, dom))
    print(f"\n  Files in {OUT.name}/. Next: python scripts/recon_diff.py\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
