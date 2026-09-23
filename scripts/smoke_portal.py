"""End-to-end check of the real portal path, with the operator in the loop.

    python scripts/smoke_portal.py

Runs exactly what the app's "Refresh from portal" button runs — same browser,
same login, same scrapers, same export — then VERIFIES the downloaded file
rather than trusting that a file arriving means the data is right. A short
export, or one missing people, is worse than one that failed outright: it looks
like success.

The authenticator code is asked for in a dialog rather than the terminal.
Launched from anywhere without a real terminal, input() sees end-of-input and
the run dies before it starts.

Credentials come from the Windows Credential Manager, the same store the app
uses. Nothing is typed here and nothing is saved by this script.
"""
from __future__ import annotations

import sys
import traceback
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

for _s in (sys.stdout, sys.stderr):
    try:
        # line_buffering so a redirected log can be read WHILE the run happens.
        # Block-buffered, the file stays empty until the process exits, which
        # is how a failure after sign-in reached nobody.
        _s.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    except (AttributeError, ValueError):
        pass

OUT = ROOT / "smoke_out"
# The app's own list, not a copy of it: a copy kept testing the old report
# after the app had moved on.
from rmx.gui.refresh import REPORTS  # noqa: E402


def step(number, text):
    print(f"\n[{number}] {text}", flush=True)


def tell(title: str, text: str, detail: str = "") -> None:
    """Say it on screen as well as on stdout.

    This run is normally launched with its output redirected, so a verdict
    printed to a console nobody has is a verdict nobody receives.
    """
    print(f"\n{title}: {text}", flush=True)
    if detail:
        print(detail, flush=True)
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        if QApplication.instance() is None:
            return
        box = QMessageBox()
        box.setWindowTitle(title)
        box.setText(text)
        if detail:
            box.setDetailedText(detail)
        box.exec()
    except Exception:
        # A dialog that will not open must not become the failure; the text
        # has already been printed.
        pass


def attempt(label: str, call, failures: list):
    """Run one portal read; a failure costs that read, nothing else.

    Steps 2 to 4 used to be unguarded while the export loop below was already
    written this way, so a single timeout on the holidays page ended the run —
    and with it the signed-in session — before the exports it could still have
    verified were even tried. Returns None when the step failed.
    """
    try:
        return call()
    except Exception as problem:
        failures.append(f"{label}: {type(problem).__name__}: {problem}")
        print(f"    FAILED: {problem}", flush=True)
        return None


def main() -> int:
    from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit

    from rmx.core.absence import holidays_in, leave_days_in
    from rmx.portal.browser import PortalBrowser
    from rmx.portal.login import sign_in
    from rmx.portal.scrape import (ScrapeResult, export_reports,
                                   fetch_holidays, fetch_leave, fetch_users)
    from rmx.store import creds

    app = QApplication(sys.argv)
    # Exists before sign-in, so the verify step below can run whatever fails.
    result = ScrapeResult()

    print("=" * 68)
    print("  RESOURCE MATRIX - end-to-end portal smoke test")
    print("=" * 68)

    username = creds.load_username()
    password = creds.load_password(username)
    if not username or not password:
        print("  No saved sign-in. Open the app, press Refresh from portal, and")
        print("  tick 'Remember this sign-in', then run this again.")
        return 1
    print(f"  signing in as {username} (password from the Windows vault)")

    def ask_code(attempt: int, reason: str = ""):
        prompt = ("Enter the 6-digit code from your authenticator app."
                  if attempt == 1 else
                  f"That code was not accepted (attempt {attempt}): {reason}.\n"
                  f"Codes expire after 30 seconds - enter the newest one.")
        code, ok = QInputDialog.getText(
            None, "Two-factor verification", prompt, QLineEdit.EchoMode.Normal)
        return code.strip() if ok else None

    OUT.mkdir(exist_ok=True)
    failures = []

    # keep_open_on_error, so a timeout mid-scrape leaves a signed-in Chrome to
    # carry on in rather than demanding a fresh authenticator code.
    browser = PortalBrowser(headless=False, slow_mo_ms=80,
                            keep_open_on_error=True).open()
    try:
        step(1, "Signing in (Chrome opens; a dialog will ask for your code) ...")
        try:
            sign_in(browser, username, password, code_provider=ask_code)
        except Exception as problem:
            # No session was bought, so there is nothing to keep open.
            browser.close()
            tell("Sign-in failed", f"{type(problem).__name__}: {problem}")
            return 1
        print("    signed in OK", flush=True)

        step(2, "Reading the holiday calendar ...")
        read = attempt("holidays", lambda: fetch_holidays(browser), failures)
        if read is not None:
            holidays, problems = read
            aug = holidays_in(holidays, date(2026, 8, 1), date(2026, 8, 31))
            print(f"    {len(holidays)} entries; Offshore holidays in Aug 2026: "
                  f"{aug}   (the ORIGINAL report claimed 3 for everyone)",
                  flush=True)
            failures += problems

        step(3, "Reading leave records ...")
        read = attempt("leave", lambda: fetch_leave(browser), failures)
        if read is not None:
            leave, problems = read
            print(f"    {len(leave)} records", flush=True)
            underwood = leave_days_in(leave, "underwood", date(2026, 9, 1),
                                 date(2026, 9, 30))
            print(f"    underwood weighted leave in Sep 2026: {underwood}"
                  f"   (late twice = 0 days; the portal charged him 2)",
                  flush=True)
            failures += problems

        step(4, "Reading the user list ...")
        read = attempt("users", lambda: fetch_users(browser), failures)
        if read is not None:
            users, problems = read
            print(f"    {len(users)} Contoso users", flush=True)
            failures += problems

        # The app's own download path: both reports in parallel, with the
        # retry and the v2 -> v1 fallback. The one-at-a-time export_report
        # this used to call is not what the app runs.
        step(5, f"Exporting {REPORTS} the way the app does ...")
        import time as _time
        started = _time.time()
        result = ScrapeResult()
        export_reports(browser, REPORTS, OUT, result)
        print(f"    took {_time.time() - started:.0f}s", flush=True)
        for name, saved in result.exports.items():
            print(f"    saved {Path(saved).name}  from {name!r}  "
                  f"({Path(saved).stat().st_size:,} bytes)", flush=True)
        for problem in result.problems:
            print(f"    PROBLEM: {problem}", flush=True)
        failures += result.problems
    finally:
        browser.close()

    step(7, "Verifying the team-wise sheet downloaded in THIS run ...")
    fresh = [Path(p) for p in result.exports.values()
             if "team" in Path(p).name.lower()]
    failures += (verify_export(fresh[0]) if fresh
                 else ["no team-wise CSV was downloaded in this run, so there "
                       "is nothing to verify (an older file is NOT checked)"])

    print("\n" + "=" * 68)
    if failures:
        print(f"  FINISHED WITH {len(failures)} PROBLEM(S)")
        for f in failures:
            print(f"    - {f}")
    else:
        print("  ALL CHECKS PASSED")
    print(f"  Files in {OUT}")
    print("=" * 68, flush=True)

    # Success is stated, not implied - and the verdict is stated on screen,
    # because the exit code and a redirected log are not things an operator
    # watching Chrome ever sees.
    tell("Smoke test finished",
         f"{len(failures)} problem(s) found. Files are in {OUT}." if failures
         else f"All checks passed. Files are in {OUT}.",
         "\n".join(failures))
    return 1 if failures else 0


def verify_export(sheet: Path) -> list[str]:
    """Check the file itself. A download that arrives is not a download that
    is correct, and a short export looks exactly like a successful one.

    Row counts, month coverage and underwood's 154h are the FIX 1-4 checks. They
    pass just as happily on an export whose burned detail is frozen across all
    fifteen months and whose team lists repeat every name fifteen times, which
    is why the content checks from scripts/verify_pushed_report.py are run
    here too rather than living only in a script somebody has to remember."""
    import csv

    from scripts.verify_pushed_report import check_export

    rows = [r for r in csv.DictReader(open(sheet, encoding="utf-8-sig"))
            if (r.get("Row Type") or "").strip() == "Employee"]
    if not rows:
        return [f"{sheet.name} has no Employee rows"]

    months = Counter((r.get("Period Start") or "")[:7] for r in rows)
    users = {(r.get("Username") or "").strip() for r in rows}
    sizes = sorted(set(months.values()))

    print(f"    employee rows  : {len(rows)}")
    print(f"    distinct users : {len(users)}")
    print(f"    months covered : {len(months)}  "
          f"{sorted(months)[0]} .. {sorted(months)[-1]}")
    print(f"    rows per month : {sizes}"
          + ("   every month complete" if len(sizes) == 1 else "   UNEVEN"))

    problems = []
    if len(sizes) != 1:
        problems.append(f"months hold differing employee counts: {sizes}")
    if len(rows) != len(users) * len(months):
        problems.append(
            f"{len(rows)} rows != {len(users)} users x {len(months)} months")

    for who in ("underwood", "kai", "ivory", "cameron.monroe"):
        if who not in users:
            problems.append(f"{who} is missing from the export")
            continue
        row = next((r for r in rows
                    if (r.get("Username") or "").strip() == who
                    and (r.get("Period Start") or "").startswith("2026-09")), None)
        if row is None:
            problems.append(f"{who} has no September 2026 row")
            continue
        print(f"    {who:14} Sep 2026  capacity={row.get('Monthly Capacity (Hours)')}h"
              f"  leave={row.get('V: User Holidays')}"
              f"  pubHol={row.get('V: Public Holidays')}"
              f"  alloc={row.get('Allocated Hours')}")

    underwood = next((r for r in rows if (r.get("Username") or "").strip() == "underwood"
                 and (r.get("Period Start") or "").startswith("2026-09")), None)
    if underwood is not None:
        capacity = (underwood.get("Monthly Capacity (Hours)") or "").strip()
        if capacity not in ("154", "154.0"):
            problems.append(
                f"underwood Sep 2026 capacity is {capacity}h, expected 154h "
                f"(22 weekdays x 7h, no holidays, late twice costs nothing)")

    content = check_export(sheet.read_text(encoding="utf-8-sig"))
    for problem in content:
        print(f"    CONTENT: {problem}")
    return problems + content


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        tell("The smoke test failed",
             "It stopped before it could report a verdict.",
             traceback.format_exc())
        raise SystemExit(1)
