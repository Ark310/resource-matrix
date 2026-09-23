"""Read the portal's plain HTML tables, and turn their rows into records.

The holidays, leaves and users pages are ordinary `<table>` markup with a page
size control offering 100 — unlike the Resource Sheet, which renders no table at
all. That makes them cheap to read and cheap to trust.

These parsers filter nothing and fix nothing. Location and leave type are
preserved exactly as the portal writes them, and the engine decides what they
mean. An adapter that quietly drops a row it does not recognise is an adapter
that silently changes somebody's capacity; anything unusable is returned as a
problem string instead, so it can be shown rather than lost.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from rmx.core.absence import CalendarEntry, LeaveRecord

PAGE_SIZE_TARGET = "100"
SETTLE_MS = 1200

# The portal writes M/D/YYYY on these pages.
DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y")


@dataclass(frozen=True)
class PortalUser:
    """One row of the Administration user list."""

    username: str
    display_name: str
    organisation: str


class HeaderIndex(dict):
    """Column name to position, case-insensitive on LOOKUP as well as build.

    Folding only when the index is built leaves every caller having to guess
    the portal's capitalisation — which is exactly what breaks when a header is
    relabelled from "Type" to "type" and every value silently shifts a column.
    """

    def _find(self, key) -> int | None:
        if dict.__contains__(self, key):
            return dict.__getitem__(self, key)
        folded = (key or "").strip().casefold()
        if dict.__contains__(self, folded):
            return dict.__getitem__(self, folded)
        return None

    def __missing__(self, key):
        found = self._find(key)
        if found is None:
            raise KeyError(key)
        return found

    def get(self, key, default=None):
        found = self._find(key)
        return default if found is None else found

    def __contains__(self, key) -> bool:
        return self._find(key) is not None


def header_index(headers: Sequence[str]) -> HeaderIndex:
    """Column name to position, whatever case the portal used."""
    index = HeaderIndex()
    for position, header in enumerate(headers):
        cleaned = (header or "").strip()
        dict.__setitem__(index, cleaned, position)
        if cleaned.casefold() not in index:
            dict.__setitem__(index, cleaned.casefold(), position)
    return index


def cell(row: Sequence[str], index: Mapping[str, int], name: str,
         default: str = "") -> str:
    position = index.get(name, -1)
    if position < 0 or position >= len(row):
        return default
    return (row[position] or "").strip()


def parse_portal_date(text: str):
    """Parse the portal's date. Raises ValueError on anything unrecognised."""
    cleaned = (text or "").strip()
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date {text!r}")


def parse_holiday_rows(rows: Sequence[Sequence[str]],
                       headers: Sequence[str]) -> tuple[list, list[str]]:
    """Rows of /timeledger/holidays into CalendarEntries."""
    index = header_index(headers)
    entries, problems = [], []
    for row in rows:
        entry_id = cell(row, index, "Id", default="?")
        name = cell(row, index, "Name")
        try:
            day = parse_portal_date(cell(row, index, "Date"))
        except ValueError as problem:
            problems.append(f"holiday {entry_id} {name!r}: {problem}; skipped")
            continue
        entries.append(CalendarEntry(
            day=day, name=name,
            entry_type=cell(row, index, "Type"),
            location=cell(row, index, "Location")))
    return entries, problems


def parse_leave_rows(rows: Sequence[Sequence[str]],
                     headers: Sequence[str]) -> tuple[list, list[str]]:
    """Rows of /timeledger/user-holidays into LeaveRecords."""
    index = header_index(headers)
    records, problems = [], []
    for row in rows:
        record_id = cell(row, index, "ID", default="?")
        user = cell(row, index, "User")
        if not user:
            problems.append(
                f"leave {record_id}: no user on the row; skipped")
            continue
        try:
            start = parse_portal_date(cell(row, index, "From Date"))
            end = parse_portal_date(cell(row, index, "To Date"))
        except ValueError as problem:
            problems.append(f"leave {record_id} for {user}: {problem}; skipped")
            continue
        records.append(LeaveRecord(
            user=user, leave_type=cell(row, index, "Type"),
            from_date=start, to_date=end))
    return records, problems


def parse_user_rows(rows: Sequence[Sequence[str]], headers: Sequence[str],
                    organisation: str) -> tuple[list[PortalUser], list[str]]:
    """Rows of the Administration user list, kept to one organisation.

    A display name shared by two people (Rowan Casey) is NOT a problem: every
    join is on username, and the name is only a label. It used to be reported
    because the Resource Sheet picker selects by name, but that sheet is no
    longer read (see rmx/portal/scrape.py), so the warning fired on every
    refresh about something the app does not do.
    """
    index = header_index(headers)
    users, problems = [], []

    for row in rows:
        username = cell(row, index, "Username")
        if not username:
            continue
        org = cell(row, index, "Organization")
        if org.casefold() != organisation.casefold():
            continue
        name = cell(row, index, "Name") or username
        users.append(PortalUser(username=username, display_name=name,
                                organisation=org))
    return users, problems


# ----------------------------------------------------------------- browser

# Two tables within this many rows of each other are not distinguishable by
# size, and "the biggest table" stops being an identification. The report view
# already carries more than one table - docs/portal-reference.md records its
# data table as the LAST on the page, not the biggest.
AMBIGUOUS_ROW_GAP = 2


def describe_chosen_table(chosen: Mapping) -> str:
    """Why this table was picked, in a line a caller can print or report.

    The choice used to be silent. A page whose second table grows past the
    first would swap which one is read, and every column index would shift
    without a word - dates parsed out of a Type column become skipped-row
    problem strings at best, and mis-assigned capacity at worst.
    """
    if not chosen or not chosen.get("count"):
        return "no table on the page"
    where = chosen.get("id") or chosen.get("cls") or "(unnamed)"
    return (f"table {chosen.get('picked', 0) + 1} of {chosen['count']}, "
            f"{where!r}, {chosen.get('rows', 0)} rows; "
            f"all tables: {chosen.get('sizes', [])}")


def read_table(page) -> tuple[list[str], list[list[str]]]:
    """Headers and body rows of the largest table on the page.

    Two changes over the obvious version, both of which have already bitten
    somewhere in this codebase:

      * headers come from `thead tr:last-child`, not from every <th> in the
        table. A second header row - or a row-header cell in the body -
        concatenates into one headers array and shifts every column index
        silently. scripts/portal_recon.py:96 already reads it this way on
        purpose; this is the same rule.
      * the chosen table is described rather than assumed. read_table_chosen()
        returns that description for a caller that wants to check it.
    """
    headers, rows, _chosen = read_table_chosen(page)
    return headers, rows


def read_table_chosen(page) -> tuple[list[str], list[list[str]], dict]:
    """read_table, plus which table it picked and how close the runner-up was."""
    headers, rows, chosen = page.evaluate("""() => {
      const tables = Array.from(document.querySelectorAll('table'));
      if (!tables.length) return [[], [], {count: 0}];
      const sized = tables.map((t, i) => ({
        table: t, at: i, rows: t.querySelectorAll('tbody tr').length}));
      const ranked = sized.slice().sort((a, b) => b.rows - a.rows);
      const best = ranked[0];
      const t = best.table;
      // The LAST header row is the real one. A grouped header ("Period" over
      // "Start"/"End") otherwise contributes both rows to one flat list.
      const head = t.querySelector('thead tr:last-child');
      const headers = head
        ? Array.from(head.querySelectorAll('th,td')).map(c => c.innerText.trim())
        : Array.from(t.querySelectorAll('th')).map(h => h.innerText.trim());
      const rows = Array.from(t.querySelectorAll('tbody tr'))
        .map(r => Array.from(r.querySelectorAll('td')).map(c => c.innerText.trim()));
      return [headers, rows, {
        count: tables.length,
        picked: best.at,
        rows: best.rows,
        runnerUp: ranked.length > 1 ? ranked[1].rows : -1,
        id: t.id || '',
        cls: (t.className || '').slice(0, 60),
        sizes: sized.map(s => s.rows),
      }];
    }""")
    if chosen.get("count", 0) > 1:
        gap = chosen["rows"] - chosen.get("runnerUp", -1)
        chosen["problem"] = (
            f"two tables are within {gap} row(s) of each other "
            f"({chosen['sizes']}), so 'the biggest table' did not identify one"
        ) if 0 <= gap <= AMBIGUOUS_ROW_GAP else ""
    return headers, rows, chosen


def set_page_size(page, size: str = PAGE_SIZE_TARGET) -> bool:
    """Ask the TABLE's own page-size control for the biggest page it offers.

    Scoped to the table's container rather than the document. Every page of
    the portal carries two chrome <select> elements ahead of the table's own
    (recon/01-login.json records them, values '1: 12' and '0: null'), and
    resizing one of those would change what the page shows while returning
    true - a successful dispatch on the wrong element reads exactly like
    success.

    Assigning `.value` alone does not reach Angular's binding, so a change
    event is dispatched too, and the result is checked afterwards rather than
    inferred from the dispatch.
    """
    changed = page.evaluate("""(size) => {
      const table = Array.from(document.querySelectorAll('table')).sort((a,b) =>
        b.querySelectorAll('tbody tr').length
        - a.querySelectorAll('tbody tr').length)[0];
      // The pagination control sits beside the table, not inside it, so the
      // scope is the table's surrounding block - still far narrower than the
      // document, which is what lets the page chrome compete.
      const scope = table
        ? (table.closest('.card, .panel, .table-responsive, section, form')
           || table.parentElement || document)
        : document;
      const offers = x => Array.from(x.options)
        .some(o => o.value === size || o.text.trim() === size);
      const near = Array.from(scope.querySelectorAll('select')).filter(offers);
      const all = Array.from(document.querySelectorAll('select')).filter(offers);
      const s = near[0] || (all.length === 1 ? all[0] : null);
      if (!s) return {ok: false, why: near.length ? '' : (all.length
        ? all.length + ' page-size controls on the page and none beside the table'
        : 'no control offering ' + size)};
      const before = document.querySelectorAll('tbody tr').length;
      s.value = size;
      s.dispatchEvent(new Event('change', {bubbles: true}));
      s.dispatchEvent(new Event('input', {bubbles: true}));
      return {ok: true, before: before, value: s.value};
    }""", size)
    if not changed.get("ok"):
        return False
    page.wait_for_timeout(SETTLE_MS)
    # Proof, not hope: either the control now reads 100 or the table grew.
    # Dispatching an event at an unrelated dropdown succeeds just as quietly.
    return bool(page.evaluate("""(asked) => {
      const now = document.querySelectorAll('tbody tr').length;
      return now >= asked.before
        && Array.from(document.querySelectorAll('select'))
             .some(s => s.value === asked.size);
    }""", {"before": changed.get("before", 0), "size": size}))


# The portal's "Showing 1 to 100 of 1028 results" line. The last number is
# the only statement of how many rows exist, so it is what completeness is
# checked against. Read from the whole page: the leave page wraps it in
# .pagination-wrapper, the users page does not.
READ_TOTAL = r"""() => {
  const m = (document.body.innerText || '')
    .match(/Showing\s+[\d,]+\s+to\s+[\d,]+\s+of\s+([\d,]+)\s+results/i);
  return m ? parseInt(m[1].replace(/,/g, ''), 10) : null;
}"""

# Two pager styles exist on the portal. The leave and holiday pages use icon
# buttons titled "Next page" with no numbered buttons; the users page uses text
# buttons "1 2 3" plus an icon titled "Next". The old reader clicked a button labelled "2", which
# the first style does not have, so leave silently stopped after its first 100
# rows - 100 of 1028, only the current month - and whole months of leave never
# reached Available Capacity.
CLICK_NEXT_PAGE = """() => {
  // Leave and holidays: title="Next page". Users: title="Next".
  const names = ['Next page', 'Next'];
  const b = Array.from(document.querySelectorAll('button, a')).find(x =>
    [x.title, x.getAttribute('aria-label'), x.innerText]
      .some(v => names.includes((v || '').trim())));
  // Not the class name: the leave page's live button always carries Tailwind
  // classes like "disabled:opacity-40", which would read as disabled.
  if (!b || b.disabled || b.getAttribute('aria-disabled') === 'true')
    return false;
  b.click();
  return true;
}"""


def read_all_pages(page, max_pages: int = 100,
                   problems: list[str] | None = None,
                   label: str = "table") -> tuple[list[str], list[list[str]]]:
    """Every row across every page, de-duplicated on the whole row.

    Paging stops when the portal's own total is reached, when "Next page" is
    disabled, or when a page brings nothing new. De-duplication covers two
    real behaviours: a click that does not advance, and the portal's habit of
    rendering EVERY remaining row after the first "Next page" (rows 101 to
    1028 on one page) rather than the next hundred.

    A read that ends short of the portal's total is appended to `problems`
    rather than returned as if it were everything.
    """
    set_page_size(page)
    total = page.evaluate(READ_TOTAL)
    headers, rows = read_table(page)
    seen = {tuple(r) for r in rows}
    collected = list(rows)

    for _ in range(max_pages):
        if total is not None and len(collected) >= total:
            break
        if not page.evaluate(CLICK_NEXT_PAGE):
            break
        page.wait_for_timeout(SETTLE_MS)
        _, more = read_table(page)
        fresh = [r for r in more if tuple(r) not in seen]
        if not fresh:
            break
        seen.update(tuple(r) for r in fresh)
        collected.extend(fresh)

    if problems is not None and total is not None and len(collected) < total:
        problems.append(
            f"{label}: read {len(collected)} of the {total} rows the portal "
            f"reports; the rest are missing from this refresh")
    return headers, collected
