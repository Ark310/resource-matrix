"""Push sql/corrected.sql onto the report that already exists on the portal.

The ORIGINAL report is never touched. This edits only our own copy,

    Team wise report - copy (corrected, rolling year)

which is the report the app reads. Creating another copy instead of editing
this one would leave the app reading the old SQL while a correct report sat
beside it under a name nothing looks for, so this refuses to create anything.

It probes before it clicks. Every control is looked up by its EXACT label
inside the edit form, never by a substring over the whole page, and two
matches stop the run instead of the first one winning. That rule is not
theory: this script once asked for the validation button with
'validate|check|test', matched 'Test Coverage' in the global navigation, never
validated anything, and then saved 26,349 characters of unchecked SQL over the
report the desktop app depends on. See rmx/portal/forms.py.

Validation now gates the save. The SAVE prompt is not offered at all unless
the real 'Validate SQL' button was found, clicked, and the form's own alert
area then said the SQL is valid. The operator still types SAVE for the write
itself — that guard stays — but they can no longer be asked to approve a save
that nothing has checked.

Credentials come from the Windows Credential Manager. The authenticator code
is asked for in a dialog, because launched without a real terminal input()
sees end-of-input and the run dies before it starts. The session-survival
behaviour lives in scripts/portal_session.py.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rmx.portal import forms                                       # noqa: E402
# The session-survival helpers now live in scripts/portal_session.py so
# scripts/verify_pushed_report.py cannot be written without them. The failure
# constants and decide/after_failure are re-exported here rather than merely
# imported: they were part of this module's surface before the move, and
# tests/test_session_survival.py reads them from it.
from scripts.portal_session import (BUTTON_LEAVE_OPEN,             # noqa: E402,F401
                                    BUTTON_RETRY, BUTTON_STOP,
                                    LEAVE_OPEN, RETRY, STOP,
                                    after_failure, decide, drive,
                                    guard_names, open_session, say, tell,
                                    use_line_buffering)

use_line_buffering()

NAME = "Team wise report - copy (corrected, rolling year)"
SQL_FILE = ROOT / "sql" / "corrected.sql"
REPORTS_PATH = "/reports/custom"

# The portal's own wording, whole and exact. These are the strings the page
# writes; a pattern that merely contains them is how 'Test Coverage' was
# clicked instead of 'Validate SQL'.
VALIDATE_LABEL = "Validate SQL"
SAVE_LABEL = "Update"
EDIT_LABEL = "Edit"

FIND_ROW = r"""(name) => {
  const box = Array.from(document.querySelectorAll('input'))
    .find(i => /search/i.test(i.placeholder || ''));
  if (!box) return {error: 'no search box'};
  const set = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype, 'value').set;
  set.call(box, name);
  box.dispatchEvent(new Event('input', {bubbles: true}));
  return {searched: name};
}"""

DESCRIBE_ROW = r"""() => {
  const rows = Array.from(document.querySelectorAll('tbody tr'));
  return {
    rowCount: rows.length,
    firstRowText: rows.length ? (rows[0].innerText || '').slice(0, 200) : null,
    buttons: rows.length ? Array.from(rows[0].querySelectorAll('button')).map(b => ({
      title: b.getAttribute('title'),
      aria: b.getAttribute('aria-label'),
      text: (b.innerText || '').trim().slice(0, 30),
    })) : [],
  };
}"""

# The row carries View Data / Edit / Delete. The old pattern /edit|update|
# modify/i happened to hit the right one, but only because none of the other
# two contains those letters - the same luck that ran out on the page's
# buttons. Compared whole, and two matches refuse rather than take the first.
CLICK_EDIT = r"""(wanted) => {
  const row = document.querySelector('tbody tr');
  if (!row) return {error: 'no row'};
  const norm = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const target = norm(wanted);
  const controls = Array.from(row.querySelectorAll('button, [role=button]'));
  const matches = controls.filter(b =>
    [norm(b.getAttribute('title')), norm(b.getAttribute('aria-label')),
     norm(b.innerText)].filter(Boolean).includes(target));
  const named = controls.map(b =>
    (b.getAttribute('title') || b.getAttribute('aria-label')
     || (b.innerText || '').trim() || '(no label)'));
  if (!matches.length) {
    return {error: 'no control on the row is called ' + JSON.stringify(wanted)
                   + '; the row offers ' + JSON.stringify(named)};
  }
  if (matches.length > 1) {
    return {error: matches.length + ' controls on the row are called '
                   + JSON.stringify(wanted) + ', so which one was meant is a '
                   + 'guess; the row offers ' + JSON.stringify(named)};
  }
  const button = matches[0];
  // Read the label BEFORE the click, or a control that renames itself on
  // press describes the new state instead of the target.
  const label = button.getAttribute('title')
             || button.getAttribute('aria-label')
             || (button.innerText || '').trim();
  button.click();
  return {clicked: label};
}"""


def portal_requirements() -> list:
    """Every name this script is about to use on somebody else's object.

    Written by reading the classes, not by memory. The entry that matters most
    is PortalBrowser.base: it is a STRING attribute, and the line that crashed
    called it as `browser.url(path)`. Listing it here as an attribute is what
    makes that class of mistake fail in the first second.
    """
    from playwright.sync_api import Page

    from rmx.portal.browser import PortalBrowser
    from rmx.portal.login import sign_in
    from rmx.portal.preflight import Needs
    from rmx.store import creds

    return [
        # An INSTANCE, not the class: base, timeout_ms and keep_open_on_error
        # are assigned in __init__, so the class alone cannot answer for them.
        # Constructing one is free - PortalBrowser.__init__ stores settings and
        # nothing else; Chrome does not start until open().
        Needs(label="PortalBrowser", target=PortalBrowser(),
              attributes=("base", "timeout_ms", "keep_open_on_error"),
              methods={"open": (), "new_page": (), "close": (),
                       "is_open": ()}),
        Needs(label="rmx.portal.login", target=sys.modules[sign_in.__module__],
              methods={"sign_in": ("browser", "username", "password",
                                   "code_provider")}),
        Needs(label="rmx.store.creds", target=creds,
              methods={"load_username": (), "load_password": ()}),
        # The control lookup is the part that was wrong, so it is name-checked
        # like everything else. A rename here would otherwise be discovered
        # with the edit form already open and a code already spent.
        Needs(label="rmx.portal.forms", target=forms,
              attributes=("FILL_TEXTAREA", "SURVEY_TEXTAREAS",
                          "SURVEY_CONTROLS", "CLICK_CONTROL", "READ_VERDICT"),
              methods={"survey_textareas": ("page",),
                       "choose_textarea": ("boxes", "wanted"),
                       "click_control": ("page", "scope", "wanted"),
                       "read_verdict": ("page", "scope"),
                       "may_save": ("verdict",)}),
        # The page does not exist yet, so the class stands in for it. These are
        # the six calls the edit sequence makes; a Playwright upgrade that
        # renamed one of them would otherwise be discovered after sign-in.
        Needs(label="Playwright Page", target=Page,
              methods={"goto": ("url", "wait_until"), "evaluate": (),
                       "wait_for_timeout": (), "close": (), "is_closed": ()}),
    ]


def row_is_the_report(first_row_text: str | None, name: str) -> bool:
    """Is the one row that matched actually the report we came to edit?

    Nothing used to check this. The row's text was printed for a human who was
    reading a redirected log file, and then Update was pressed on whatever the
    single row happened to be. One row is not the same fact as the RIGHT row:
    a search that silently failed to filter can leave a list showing one
    report, and that report belongs to somebody else.
    """
    return name.strip().casefold() in (first_row_text or "").casefold()


def save_blocked_because(clicked, verdict) -> str:
    """Why the SAVE prompt must not be offered, or '' when it may be.

    This is the gate the bad run did not have. The SQL was never validated —
    a navigation item was clicked instead — and the operator was still asked
    to type SAVE, with the console showing 'Rows:' and 'Validate SQL' as
    though the portal had answered. Anything short of the form plainly saying
    the SQL is valid stops here, UNCLEAR included: a verdict nobody can read
    is not permission to overwrite a report that is known to work.
    """
    if not clicked.ok:
        return (f"The {VALIDATE_LABEL!r} button could not be identified, so "
                f"the SQL was NOT validated. {clicked.error}")
    if clicked.label.strip().casefold() != VALIDATE_LABEL.casefold():
        return (f"The click landed on {clicked.label!r}, not "
                f"{VALIDATE_LABEL!r}. That is exactly the mistake that saved "
                f"unvalidated SQL last time, so nothing was saved.")
    if verdict.state == forms.FAILED:
        return f"The portal rejected the SQL: {verdict.text}"
    if not forms.may_save(verdict):
        return (f"The portal gave no readable verdict after "
                f"{VALIDATE_LABEL!r}, so the SQL is unvalidated and the save "
                f"prompt was not offered. What the form's alert area said: "
                f"{verdict.text or '(nothing)'}. If the portal words a pass "
                f"differently, add that wording to SUCCESS_WORDS in "
                f"rmx/portal/forms.py rather than removing this check.")
    return ""


def save_outcome(verdict, form_closed: bool) -> str:
    """Why the save cannot be called done, or '' when it is confirmed.

    The old code said "The corrected SQL was written to the report" whatever
    happened, because it never read anything after the click. A closed edit
    form is the portal's own confirmation — on the bad run the SQL editor's
    help text was gone from the page immediately afterwards — but with the
    form still open and nothing said, the only honest answer is that nobody
    knows whether the server took it.
    """
    if verdict.state == forms.FAILED:
        return f"The portal refused the save: {verdict.text}"
    if verdict.passed or form_closed:
        return ""
    return (f"The save could not be confirmed: the edit form is still open "
            f"and the portal said {verdict.text or '(nothing)'}. Check the "
            f"report in Chrome before trusting it.")


def run_steps(browser, page, sql: str) -> str | None:
    """The edit itself. Returns None when saved, or the reason it stopped.

    Every safety stop is unchanged and two are new: the single row must BE the
    report by name, and validation must have plainly succeeded before the save
    prompt is offered at all. A stop RETURNS its reason rather than ending the
    process, so the caller still holds the signed-in session.
    """
    from PySide6.QtWidgets import QInputDialog, QLineEdit

    # f"{browser.base}{path}" is the idiom the whole codebase uses
    # (rmx/portal/login.py, rmx/portal/scrape.py). PortalBrowser has no url()
    # helper - calling one is what ended an earlier run after two-factor.
    page.goto(f"{browser.base}{REPORTS_PATH}", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)

    say(f"\n[2] Finding {NAME!r} ...")
    # The answer used to be printed and thrown away. A portal that has renamed
    # its search box leaves the list UNFILTERED, and an unfiltered list that
    # happens to show one row walks straight past the rowCount guard below.
    searched = page.evaluate(FIND_ROW, NAME)
    say(f"    {searched}")
    if searched.get("error"):
        return (f"The report list could not be searched ({searched['error']}), "
                f"so the list on screen is unfiltered and no row on it can be "
                f"trusted to be the right report. Nothing was changed.")
    page.wait_for_timeout(2500)
    found = page.evaluate(DESCRIBE_ROW)
    say(f"    rows matching : {found['rowCount']}")
    say(f"    first row     : {found['firstRowText']}")
    say(f"    controls      : {found['buttons']}")

    if found["rowCount"] != 1:
        return (f"The search matched {found['rowCount']} reports, not one, so "
                f"there is no safe row to edit. Nothing was changed.")

    if not row_is_the_report(found.get("firstRowText"), NAME):
        return (f"The one row that matched does not name {NAME!r} - it reads "
                f"{found.get('firstRowText')!r}. This is the last check before "
                f"a destructive Update on somebody else's report, so nothing "
                f"was changed.")

    say("\n[3] Opening it for editing ...")
    clicked = page.evaluate(CLICK_EDIT, EDIT_LABEL)
    say(f"    {clicked}")
    if clicked.get("error"):
        return (f"The edit control on the row could not be identified "
                f"({clicked['error']}). Nothing was changed.")
    page.wait_for_timeout(4000)

    say("\n[4] Finding the SQL box ...")
    boxes = forms.survey_textareas(page)
    for box in boxes:
        say(f"    {box.describe()}")
    chosen = forms.choose_textarea(boxes, "sql")
    if not chosen.ok:
        return (f"The SQL box on the edit form could not be identified, so "
                f"nothing was typed anywhere. {chosen.error}")
    say(f"    using {chosen.label!r} at index {chosen.index}")

    # The form around the SQL box is the scope every later lookup uses. It is
    # what keeps Incident, Time Ledger, Test Coverage, Administration and Open
    # main menu - present on every page, ahead of all page content - out of
    # the running for 'Validate SQL' and 'Update'.
    scope = {"within": "textareaForm", "index": chosen.index}

    say("    replacing the SQL ...")
    filled = page.evaluate(forms.FILL_TEXTAREA,
                           {"index": chosen.index, "text": sql})
    say(f"    {filled}")
    if filled.get("error"):
        return f"The SQL box did not take the text ({filled['error']})."
    if filled.get("index") != chosen.index:
        return (f"The text went into box {filled.get('index')}, not the box "
                f"that was chosen ({chosen.index}). Nothing was saved.")
    if filled.get("after") != len(sql):
        return (f"The SQL box holds {filled.get('after')} characters against "
                f"{len(sql)} that were sent. Nothing was saved.")

    say(f"\n[5] Validating - looking for exactly one {VALIDATE_LABEL!r} "
        f"inside the edit form ...")
    pressed = forms.click_control(page, scope, VALIDATE_LABEL)
    say(f"    clicked: {pressed.label!r}" if pressed.ok
        else f"    {pressed.error}")
    page.wait_for_timeout(6000)
    verdict = (forms.read_verdict(page, scope) if pressed.ok
               else forms.verdict_from([]))
    say(f"    the form says [{verdict.state}]: {verdict.text}")

    blocked = save_blocked_because(pressed, verdict)
    if blocked:
        return blocked

    typed, said_ok = QInputDialog.getText(
        None, "Save the report?",
        f"The portal validated the SQL: {verdict.text}\n\n"
        f"Type SAVE to write it to the report, or Cancel to stop.",
        QLineEdit.EchoMode.Normal)
    if not said_ok or typed.strip().upper() != "SAVE":
        return "SAVE was not typed, so nothing was written to the portal."

    say(f"\n[6] Saving - looking for exactly one {SAVE_LABEL!r} ...")
    saved = forms.click_control(page, scope, SAVE_LABEL)
    if not saved.ok:
        return (f"The {SAVE_LABEL!r} button could not be identified, so "
                f"nothing was written. {saved.error}")
    say(f"    clicked: {saved.label!r}")
    page.wait_for_timeout(6000)

    # The form going away IS the portal's confirmation, so it is read as
    # evidence rather than assumed. Either way this no longer announces a save
    # it has not seen.
    after = forms.read_verdict(page, scope)
    form_closed = not any(b.index == chosen.index
                          for b in forms.survey_textareas(page))
    say(f"    the form says [{after.state}]: {after.text}")
    say(f"    the edit form closed: {form_closed}")
    return save_outcome(after, form_closed) or None


def main() -> int:
    from PySide6.QtWidgets import QApplication

    QApplication(sys.argv)

    sql = SQL_FILE.read_text(encoding="utf-8")
    say("=" * 70)
    say("  PUSH THE CORRECTED SQL TO THE PORTAL")
    say("=" * 70)
    say(f"  report : {NAME}")
    say(f"  sql    : {SQL_FILE.name}, {len(sql):,} characters")

    say("\n[0] Checking the portal code before anything opens ...")
    if not guard_names(portal_requirements):
        return 1

    browser, page = open_session(
        f"the session is now open and will not be closed by a failure; "
        f"{len(sql):,} characters of SQL are ready")
    if browser is None:
        return 1

    return drive(browser, page, lambda b, p: run_steps(b, p, sql),
                 "Report updated",
                 "The corrected SQL was validated and written to the report.",
                 "Run scripts/verify_pushed_report.py to re-export and check "
                 "that FIX 5 and FIX 6 actually landed.")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        tell("The run failed",
             "Something went wrong before the portal work could finish.",
             traceback.format_exc(), warn=True)
        raise SystemExit(1)
