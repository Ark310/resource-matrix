"""Fetch a report's SQL into a local file, without printing it.

The SQL is ~20k characters. Sending it through stdout would flood the console
for no benefit; the file is what the next step needs.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LIVE = ROOT / "live"

JS = """(async () => {
  const sleep = ms => new Promise(r=>setTimeout(r,ms));
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim();
  const cancel = Array.from(document.querySelectorAll('button'))
    .find(b=>/^(cancel|close)$/i.test((b.innerText||'').trim()));
  if (cancel) { cancel.click(); await sleep(1200); }
  const box = Array.from(document.querySelectorAll('input'))
    .find(i => /search/i.test(i.placeholder||''));
  if (!box) return {error: 'no search box, so the list is unfiltered'};
  const set = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype, 'value').set;
  set.call(box, NAME);
  box.dispatchEvent(new Event('input', {bubbles:true}));
  await sleep(2500);

  // Count the rows and read the name BEFORE clicking. This is the path that
  // wrote sql/original.sql - the baseline the corrected SQL was diffed
  // against - so a wrong grab does not announce itself, it poisons every
  // comparison made afterwards.
  const rows = Array.from(document.querySelectorAll('tbody tr'));
  if (!rows.length) return {error: 'no report matched ' + JSON.stringify(NAME)};
  if (rows.length > 1) {
    return {error: rows.length + ' reports matched ' + JSON.stringify(NAME)};
  }
  const rowText = norm(rows[0].innerText).slice(0, 200);
  if (!rowText.toLowerCase().includes(norm(NAME).toLowerCase())) {
    return {error: 'the one row does not name ' + JSON.stringify(NAME)
                   + '; it reads ' + JSON.stringify(rowText.slice(0, 80))};
  }
  const edit = rows[0].querySelector('button[title="Edit"]');
  if (!edit) return {error: 'no Edit control on the row'};
  edit.click();
  await sleep(4000);

  // Pick the SQL box by its caption, and say which box was read. Sorting all
  // textareas by length - hidden ones included - works only while the SQL box
  // is by far the longest; a hidden template or help textarea competes, and
  // the saved file carried nothing that could say which box it came from.
  const captionOf = (el) => {
    if (el.id) {
      const tag = document.querySelector('label[for="' + el.id + '"]');
      if (tag) return norm(tag.innerText);
    }
    let node = el.parentElement;
    for (let d = 0; node && d < 3; d++, node = node.parentElement) {
      const tag = node.querySelector('label, .form-label, legend');
      if (tag) return norm(tag.innerText);
    }
    return '';
  };
  const areas = Array.from(document.querySelectorAll('textarea'))
    .filter(a => a.offsetParent !== null);
  if (!areas.length) return {error: 'no visible textarea on the edit form'};
  const describe = a => ({caption: captionOf(a),
    control: a.getAttribute('formcontrolname') || '', id: a.id || '',
    rows: Number(a.getAttribute('rows') || 0), length: (a.value || '').length});
  const labelled = areas.filter(a => [captionOf(a),
    a.getAttribute('formcontrolname'), a.getAttribute('name'), a.id]
    .some(v => (v || '').toLowerCase().includes('sql')));
  if (labelled.length !== 1 && areas.length !== 1) {
    return {error: 'cannot tell which textarea holds the SQL',
            textareas: areas.map(describe)};
  }
  const sqlBox = labelled.length === 1 ? labelled[0] : areas[0];
  return {sql: sqlBox.value || sqlBox.innerText || '',
          readFrom: describe(sqlBox),
          textareas: areas.map(describe)};
})()"""


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "Current Month team wise"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "sql" / "original.sql"

    cmd = LIVE / "cmd.json"
    res = LIVE / "out.json"
    try:
        last = json.loads(cmd.read_text(encoding="utf-8")).get("id", 0)
    except Exception:
        last = 0
    cmd.write_text(json.dumps({
        "id": last + 1, "action": "eval",
        "js": JS.replace("NAME", json.dumps(name))}), encoding="utf-8")

    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            answer = json.loads(res.read_text(encoding="utf-8"))
        except Exception:
            time.sleep(0.3)
            continue
        if answer.get("id") == last + 1:
            break
        time.sleep(0.3)
    else:
        print("no answer from the session")
        return 1

    if not answer.get("ok"):
        print("error:", answer.get("error"))
        return 1
    payload = answer.get("result") or {}
    if payload.get("error"):
        print("error:", payload["error"])
        return 1

    sql = payload.get("sql", "")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(sql, encoding="utf-8")
    print(f"saved {len(sql):,} chars -> {out}")
    # Which box this came from, printed and written beside the file. A local
    # baseline that cannot be traced back to a box is a baseline that can be
    # quietly wrong for as long as nobody re-reads it.
    print(f"read from: {payload.get('readFrom')}")
    print(f"textareas on the form: {payload.get('textareas')}")
    out.with_suffix(".source.txt").write_text(
        f"requested: {name}\nread from: {payload.get('readFrom')}\n",
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
