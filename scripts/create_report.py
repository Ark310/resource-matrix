"""Create the corrected report on the portal as a NEW report.

Nothing existing is touched. The original stays exactly as it is, so the two
can be run side by side and compared before anybody relies on the new one.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / "live"
# Must match the report's name on the portal and the name the app
# searches for (rmx/gui/refresh.py). A mismatch creates a SECOND
# report that nothing ever reads.
NAME = "Team wise report - copy (corrected, rolling year)"

JS = r"""(async (payload) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const set = (el, v) => {
    const proto = el.tagName === 'TEXTAREA'
      ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
  };

  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  // Whole-label, not a substring. 'new report' as a substring competes with
  // every other button on the page, and the page's five navigation buttons
  // come first in DOM order - that is how 'Test Coverage' once got clicked
  // in place of 'Validate SQL' in scripts/update_report.py.
  const newButtons = Array.from(document.querySelectorAll('button'))
    .filter(b => b.offsetParent !== null
                 && norm(b.innerText).toLowerCase() === 'new report');
  if (!newButtons.length) return {error: 'no button labelled "New Report"'};
  if (newButtons.length > 1) {
    return {error: newButtons.length + ' buttons are labelled "New Report"'};
  }
  newButtons[0].click();
  await sleep(3000);

  // The caption a field sits under, walked out to the form group. The portal
  // renders captions as siblings rather than label[for] on these forms.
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
  const named = (el, word) => [captionOf(el), el.getAttribute('formcontrolname'),
    el.getAttribute('name'), el.id, el.getAttribute('placeholder')]
    .some(v => (v || '').toLowerCase().includes(word));

  // VISIBLE textareas only - the old sort had no offsetParent filter at all,
  // so a hidden template or help textarea with a bigger rows attribute
  // outranked the SQL box - and picked by label rather than by rows, because
  // on a blank form there is no value or size to tell them apart.
  const areas = Array.from(document.querySelectorAll('textarea'))
    .filter(a => a.offsetParent !== null);
  if (!areas.length) return {error: 'no visible textarea on the new-report form'};
  const sqlBoxes = areas.filter(a => named(a, 'sql'));
  if (sqlBoxes.length !== 1 && areas.length !== 1) {
    return {error: 'cannot tell which textarea is the SQL box; captions are '
                   + JSON.stringify(areas.map(captionOf))};
  }
  const sqlBox = sqlBoxes.length === 1 ? sqlBoxes[0] : areas[0];
  set(sqlBox, payload.sql);

  // The report name, by its own caption. Choosing it by elimination knew
  // about the page search box but not about the site-wide 'Ticket ID' box
  // (input[name=gotoTicketId], in recon/01-login.json and on every capture) -
  // type=text, visible, no /search/ placeholder, and ahead of the form in DOM
  // order. The name would have landed in the header widget while
  // nameFieldsFound still reported a plausible number.
  const inputs = Array.from(document.querySelectorAll('input'))
    .filter(i => i.type === 'text' && i.offsetParent !== null);
  const nameBoxes = inputs.filter(i => named(i, 'name'));
  if (nameBoxes.length !== 1) {
    return {error: nameBoxes.length + ' inputs are captioned "name"; the '
                   + 'visible text inputs are '
                   + JSON.stringify(inputs.map(captionOf)),
            filledSql: sqlBox.value.length};
  }
  set(nameBoxes[0], payload.name);

  return {
    filledSql: sqlBox.value.length,
    sqlBoxCaption: captionOf(sqlBox),
    nameBoxCaption: captionOf(nameBoxes[0]),
    nameSet: nameBoxes[0].value,
    saveButtons: Array.from(document.querySelectorAll('button'))
      .filter(b => b.offsetParent !== null)
      .map(b => norm(b.innerText)).filter(Boolean).slice(0, 14)
  };
})"""


def send(action: dict, timeout: int = 90) -> dict:
    cmd, res = LIVE / "cmd.json", LIVE / "out.json"
    try:
        last = json.loads(cmd.read_text(encoding="utf-8")).get("id", 0)
    except Exception:
        last = 0
    action["id"] = last + 1
    cmd.write_text(json.dumps(action), encoding="utf-8")
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            answer = json.loads(res.read_text(encoding="utf-8"))
        except Exception:
            time.sleep(0.3)
            continue
        if answer.get("id") == action["id"]:
            return answer
        time.sleep(0.3)
    return {"ok": False, "error": f"no answer in {timeout}s"}


def main() -> int:
    # Optional: create_report.py <sql file> <report name>. With no arguments
    # it creates copy 1 from sql/corrected.sql, exactly as before.
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sql" / "corrected.sql"
    name = sys.argv[2] if len(sys.argv) > 2 else NAME
    sql = source.read_text(encoding="utf-8")
    print(f"SQL from {source.name}: {len(sql):,} chars")
    print(f"creating report: {name!r}\n")

    answer = send({"action": "eval",
                   "js": f"({JS})({json.dumps({'sql': sql, 'name': name})})"})
    if not answer.get("ok"):
        print("FAILED:", answer.get("error"))
        return 1
    result = answer.get("result") or {}
    if result.get("error"):
        print("FAILED:", result["error"])
        return 1

    # The captions are printed because they are the only evidence that the
    # text went where it was meant to. A length alone only ever proved that
    # the box it chose took the text, whichever box that was.
    print(f"  SQL pasted        : {result.get('filledSql'):,} chars")
    print(f"  into the box under: {result.get('sqlBoxCaption')!r}")
    print(f"  name box          : {result.get('nameBoxCaption')!r}")
    print(f"  name set to       : {result.get('nameSet')!r}")
    print(f"  buttons on form   : {result.get('saveButtons')}")
    print("\nForm is filled but NOT saved. Review it in Chrome, then press Save.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
