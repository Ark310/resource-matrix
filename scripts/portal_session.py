"""One authenticator code, one session, and a failure that does not spend it.

Lifted out of scripts/update_report.py so a second script cannot be written
without this behaviour. It was learned from a real run: sign-in succeeded, the
next line called a method that does not exist, the process died into a
redirected log, and the operator lost their code to a typo that never needed a
browser to find.

The four habits that came out of that, all of them here:

  * every name a script means to call is checked BEFORE Chrome opens, in the
    second before anything costs anything (rmx/portal/preflight.py does the
    checking; `guard_names` is the wrapper that stops the run);
  * everything after sign-in runs inside a guard, and a failure offers Try
    again / Leave Chrome open / Stop on the SAME signed-in browser;
  * failures are said in a dialog, not only on stdout — these scripts are
    launched with output redirected to a file, so a message printed to a
    console nobody is looking at is a message nobody receives;
  * stdout is line-buffered, or the log stays empty on screen for the whole
    run and then arrives all at once at the crash.

Nothing here ever touches the password. Summaries and details are built from
exception text and tracebacks only.
"""
from __future__ import annotations

import sys
import traceback
from collections.abc import Callable

# What the operator may choose once something has gone wrong. Kept as values
# rather than booleans because "leave it open" is not the negation of "retry",
# and a two-state answer would eventually collapse the two.
RETRY = "retry"
LEAVE_OPEN = "leave-open"
STOP = "stop"

BUTTON_RETRY = "Try again"
BUTTON_LEAVE_OPEN = "Leave Chrome open"
BUTTON_STOP = "Stop and close"


def use_line_buffering() -> None:
    """Make a redirected log readable WHILE the run happens.

    Block-buffered, the output file sat empty on screen the whole time Chrome
    was open, then arrived all at once at the crash — so the operator watching
    a browser had no idea which step it was on.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace",
                               line_buffering=True)
        except (AttributeError, ValueError):
            pass


def say(text: str = "") -> None:
    """Print and flush. See use_line_buffering — same reason."""
    print(text, flush=True)


def tell(title: str, text: str, detail: str = "", warn: bool = False) -> None:
    """Say it on stdout AND on screen.

    stdout alone is how a failure went unseen: the run is launched with its
    output redirected, so the console the messages went to did not exist.
    """
    say(text)
    if detail:
        say(detail)
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        if QApplication.instance() is None:
            return
        box = QMessageBox()
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Icon.Warning if warn
                    else QMessageBox.Icon.Information)
        box.setText(text)
        if detail:
            box.setDetailedText(detail)
        box.exec()
    except Exception:
        # A dialog that cannot be shown must not become the failure. The text
        # has already been printed by this point.
        pass


def decide(answer: str) -> str:
    """Turn the button the operator pressed into what the run does next.

    Anything unrecognised — the dialog closed with the X, a Qt build that
    hands back something unexpected — keeps Chrome open. The session cost an
    authenticator code, so an answer we did not understand must never be read
    as permission to throw it away.
    """
    if answer == BUTTON_RETRY:
        return RETRY
    if answer == BUTTON_STOP:
        return STOP
    return LEAVE_OPEN


def _ask_qt(summary: str, detail: str) -> str:
    """The three-button failure box. Returns the button's text."""
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox()
    box.setWindowTitle("The portal step did not finish")
    box.setIcon(QMessageBox.Icon.Critical)
    box.setText(summary)
    box.setInformativeText(
        "You are still signed in and Chrome is still open, so trying again "
        "costs nothing — no new authenticator code.\n\n"
        f"{BUTTON_RETRY} — run the same steps again on this session.\n"
        f"{BUTTON_LEAVE_OPEN} — leave Chrome open and finish by hand.\n"
        f"{BUTTON_STOP} — close Chrome and end the run.")
    if detail:
        box.setDetailedText(detail)
    retry = box.addButton(BUTTON_RETRY, QMessageBox.ButtonRole.AcceptRole)
    box.addButton(BUTTON_LEAVE_OPEN, QMessageBox.ButtonRole.ActionRole)
    box.addButton(BUTTON_STOP, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(retry)
    box.exec()
    pressed = box.clickedButton()
    return pressed.text() if pressed is not None else ""


def after_failure(summary: str, detail: str = "", ask=None) -> str:
    """Show the failure and return RETRY, LEAVE_OPEN or STOP.

    `ask` is injected so the decision can be tested without a Qt event loop;
    the default is the real dialog. Nothing in `summary` or `detail` may carry
    the password — they are built from exception text and tracebacks only, and
    the credential never reaches either.
    """
    return decide((ask or _ask_qt)(summary, detail))


def guard_names(requirements: Callable[[], list]) -> bool:
    """Check every name the run is about to use. True when it may proceed.

    An import that fails here is also a finding: no Playwright means no
    Chrome, and hearing that now is worth more than hearing it after a code.
    """
    from rmx.portal.preflight import problems_with

    try:
        needs = requirements()
    except Exception as problem:
        problems = [f"The portal code could not be loaded: "
                    f"{type(problem).__name__}: {problem}"]
    else:
        problems = problems_with(needs)

    if not problems:
        say("    every method and attribute this run needs exists")
        return True

    tell("Stopping before Chrome opens",
         "This script calls something that does not exist, so it would fail "
         "after you had already entered your authenticator code.",
         "\n".join(problems)
         + "\n\nNo browser was opened and no code was asked for.", warn=True)
    return False


def ask_for_code(attempt: int, reason: str = "") -> str | None:
    """The authenticator prompt, as a dialog rather than input().

    Launched without a real terminal, input() sees end-of-input and the run
    dies before it starts.
    """
    from PySide6.QtWidgets import QInputDialog, QLineEdit

    prompt = ("Enter the 6-digit code from your authenticator app."
              if attempt == 1 else
              f"That code was not accepted (attempt {attempt}): {reason}.\n"
              f"Codes expire after 30 seconds - enter the newest one.")
    code, ok = QInputDialog.getText(
        None, "Two-factor verification", prompt, QLineEdit.EchoMode.Normal)
    return code.strip() if ok else None


def open_session(note: str = ""):
    """Chrome, sign-in, and a page — the part that costs a code.

    Returns (browser, page), or (None, None) when nothing was bought. The
    browser is kept open on error on purpose: from here on, a fault in our
    code must cost a retry, not a code.
    """
    from rmx.portal.browser import PortalBrowser
    from rmx.portal.login import sign_in
    from rmx.store import creds

    username = creds.load_username()
    password = creds.load_password(username)
    if not username or not password:
        tell("No saved sign-in",
             "There is no saved sign-in on this computer.",
             "Open the app, press Refresh from portal and tick 'Remember "
             "this sign-in', then run this again.", warn=True)
        return None, None

    # slow_mo_ms stays: 80ms per action is what lets the operator watch a
    # form-bearing page being edited, and the sign-in leg spends it on a
    # handful of actions - well under a second of a 30 second code. The real
    # threat to the code window was the 30s default timeout on the code field,
    # which is bounded in rmx/portal/login.py instead.
    browser = PortalBrowser(headless=False, slow_mo_ms=80,
                            keep_open_on_error=True).open()
    say("\n[1] Signing in ...")
    try:
        sign_in(browser, username, password, code_provider=ask_for_code)
    except Exception as problem:
        # Nothing was bought here, so there is nothing to protect: close it
        # rather than leave an unauthenticated Chrome on their desktop. The
        # message carries the exception text only - never the password.
        browser.close()
        tell("Sign-in failed",
             f"{type(problem).__name__}: {problem}",
             "Chrome has been closed. No change was made to any report.",
             warn=True)
        return None, None
    say("    signed in")
    if note:
        say(f"    {note}")
    return browser, browser.new_page()


def drive(browser, page, steps, done_title: str, done_text: str,
          done_detail: str = "") -> int:
    """Run `steps` on the session, offering a retry for as long as it fails.

    `steps(browser, page)` returns None when it finished, or the reason it
    stopped. A stop RETURNS rather than ends the process, so the caller still
    holds the signed-in session: a careful stop used to cost the operator
    their authenticator code just as surely as a crash did.
    """
    leave_open = False
    try:
        while True:
            reason = detail = None
            try:
                reason = steps(browser, page)
            except Exception as problem:
                reason = f"{type(problem).__name__}: {problem}"
                detail = traceback.format_exc()

            if reason is None:
                tell(done_title, done_text, done_detail)
                return 0

            say(f"\n  STOPPED: {reason}")
            try:
                answer = after_failure(reason, detail or "")
            except Exception as problem:
                # A dialog that will not open must not be the thing that
                # spends the session. Keep Chrome, say why on stdout, stop.
                say(f"  The failure dialog could not be shown: {problem}")
                answer = LEAVE_OPEN
            if answer == STOP:
                say("  Closing Chrome. Nothing further was changed.")
                return 1
            if answer == LEAVE_OPEN:
                leave_open = True
                say("  Leaving Chrome open, still signed in.")
                tell("Chrome is still yours",
                     "Chrome stays open and signed in, so you can finish by "
                     "hand. Close the window when you are done.")
                return 1

            say("\n  Trying again on the SAME session - no new code needed.")
            if page.is_closed():
                # A step that closes the page needs a fresh one on retry, and
                # the cookie lives in the context, not the page.
                page = browser.new_page()
    finally:
        # Reached only after success or after the operator has chosen. A
        # failure on its own never gets here with leave_open unset, which is
        # the whole point: the session outlives the fault.
        if not leave_open and browser.is_open():
            browser.close()
