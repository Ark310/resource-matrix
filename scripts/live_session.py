"""A live browser session Claude can drive while you watch.

    python scripts/live_session.py

Chrome opens. You log in and navigate to whatever screen matters. Meanwhile
this process sits in a loop watching live/cmd.json, runs whatever it finds
there against the page you are looking at, and writes the answer to
live/out.json.

That turns exploration into a conversation with the real page instead of a
guessing game: rather than shipping a scraper, waiting for a run, reading a
capture and shipping a fix, the DOM can be questioned directly and the answer
comes back in seconds.

It runs until you close Chrome, or until a 'quit' command arrives.

Nothing is typed in this terminal and no credentials pass through this script.
Results are capped and long strings truncated, so a stray query cannot dump the
portal's contents into a log.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

BASE = "https://portal.contoso.example"
LIVE = Path(__file__).resolve().parents[1] / "live"
CMD = LIVE / "cmd.json"
OUT = LIVE / "out.json"

POLL_SECONDS = 0.35
MAX_RESULT_CHARS = 60_000


def _cap(value: str) -> str:
    if len(value) <= MAX_RESULT_CHARS:
        return value
    return value[:MAX_RESULT_CHARS] + f"\n...<truncated, {len(value)} chars>"


def _write_out(payload: dict) -> None:
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=str), encoding="utf-8")


def _active_page(context, index=None):
    """The page the operator is most likely looking at.

    The last opened page wins by default, because a drill-down that opens a
    new tab is exactly the thing worth inspecting. That default is also a trap:
    a report that opens a data view in a new tab makes every later command act
    on that tab rather than the form, so `page` names one explicitly and every
    reply below carries the URL it actually used.
    """
    live = [p for p in context.pages if not p.is_closed()]
    if not live:
        return None
    if index is None:
        return live[-1]
    try:
        return live[int(index)]
    except (ValueError, TypeError, IndexError):
        return None


def run_command(context, command: dict) -> dict:
    action = command.get("action", "eval")
    page = _active_page(context, command.get("page"))
    if page is None:
        return {"ok": False, "error": "no open page at that index"}

    # Every reply says which tab it ran on and how many are open, so a command
    # that silently landed on the wrong tab is visible in its own answer.
    def answer(**extra) -> dict:
        return {"ok": True, "url": page.url,
                "tabs": len([p for p in context.pages if not p.is_closed()]),
                **extra}

    if action == "eval":
        return answer(result=page.evaluate(command["js"]))

    if action == "url":
        return answer(title=page.title(),
                      pages=[p.url for p in context.pages if not p.is_closed()])

    if action == "html":
        selector = command.get("selector")
        if selector:
            # How many matched, beside the html. query_selector returns the
            # first of any number, and a silent first-of-forty reads exactly
            # like a unique hit.
            matched = page.locator(selector).count()
            found = page.query_selector(selector)
            if found is None:
                return {"ok": False, "error": f"no match for {selector}"}
            return answer(matched=matched, html=_cap(found.inner_html()))
        return answer(html=_cap(page.content()))

    if action == "click":
        # strict, so a selector matching several elements is an error rather
        # than a click on whichever came first.
        page.click(command["selector"], strict=True,
                   timeout=command.get("timeout", 8000))
        page.wait_for_timeout(command.get("settle", 1200))
        return answer()

    if action == "fill":
        page.fill(command["selector"], command["value"], strict=True,
                  timeout=command.get("timeout", 8000))
        page.wait_for_timeout(command.get("settle", 800))
        return answer()

    if action == "hover":
        # The day cells reveal their ticket breakdown on hover, so the tooltip
        # only exists while the pointer is over the cell. Read it in the same
        # command rather than a second round trip, or it is gone before the
        # next one arrives.
        #
        # nth stays, because hovering cell 12 of 30 is the point here — but
        # the count comes back with it, so the operator can tell a unique
        # target from the first of forty.
        located = page.locator(command["selector"])
        matched = located.count()
        target = located.nth(command.get("nth", 0))
        target.scroll_into_view_if_needed()
        target.hover(timeout=command.get("timeout", 8000))
        page.wait_for_timeout(command.get("settle", 900))
        probe = command.get("probe")
        if probe:
            return answer(matched=matched, result=page.evaluate(probe))
        return answer(matched=matched, text=target.inner_text()[:600])

    if action == "screenshot":
        target = LIVE / command.get("path", "shot.png")
        page.screenshot(path=str(target),
                        full_page=bool(command.get("full_page")))
        return answer(path=str(target))

    if action == "wait":
        page.wait_for_timeout(int(command.get("ms", 1000)))
        return answer()

    return {"ok": False, "error": f"unknown action {action!r}"}


def main() -> int:
    from playwright.sync_api import sync_playwright

    LIVE.mkdir(exist_ok=True)
    for stale in (CMD, OUT):
        stale.unlink(missing_ok=True)

    print("\n" + "=" * 66)
    print("  LIVE SESSION - Resource Matrix")
    print("=" * 66)
    print("  Chrome is opening. Log in and go to the resource sheet.")
    print("  Leave this running; Claude will inspect the page from here.")
    print("  Close Chrome when you are done.")
    print("=" * 66 + "\n", flush=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False, channel="chrome",
                                     args=["--start-maximized"])
        context = browser.new_context(no_viewport=True, accept_downloads=True)
        page = context.new_page()
        page.goto(f"{BASE}/login", wait_until="domcontentloaded")

        _write_out({"ready": True,
                    "at": datetime.now().isoformat(timespec="seconds")})
        print("  ready - waiting for commands", flush=True)

        done_id = 0
        while True:
            if not [p for p in context.pages if not p.is_closed()]:
                print("  browser closed", flush=True)
                break

            try:
                command = json.loads(CMD.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                time.sleep(POLL_SECONDS)
                continue

            if command.get("id", 0) <= done_id:
                time.sleep(POLL_SECONDS)
                continue

            done_id = command["id"]
            label = command.get("action", "eval")
            print(f"  #{done_id} {label}", flush=True)

            if label == "quit":
                _write_out({"id": done_id, "ok": True, "quit": True})
                break

            try:
                answer = run_command(context, command)
            except Exception as problem:
                answer = {"ok": False, "error": str(problem)[:600],
                          "trace": traceback.format_exc()[-900:]}
            answer["id"] = done_id
            _write_out(answer)

        try:
            context.close()
            browser.close()
        except Exception:
            pass

    print("\n  session ended\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
