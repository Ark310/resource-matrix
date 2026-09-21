"""Send one command to a running live_session.py and print the answer.

    python scripts/live.py url
    python scripts/live.py eval "document.title"
    python scripts/live.py html ".resource-grid"
    python scripts/live.py click "button.export"
    python scripts/live.py fill "input[type=date]" "2026-06-01"
    python scripts/live.py shot
    python scripts/live.py quit

The pair exists so exploration is a conversation with the real page. Writing a
scraper, running it, reading a capture and shipping a fix is a slow loop with a
person waiting in the middle of it; asking the DOM a question directly is not.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

LIVE = Path(__file__).resolve().parents[1] / "live"
CMD = LIVE / "cmd.json"
OUT = LIVE / "out.json"

TIMEOUT_SECONDS = 45
POLL_SECONDS = 0.2


def next_id() -> int:
    try:
        return int(json.loads(CMD.read_text(encoding="utf-8")).get("id", 0)) + 1
    except (OSError, ValueError):
        return 1


def send(command: dict) -> dict:
    if not LIVE.exists():
        raise SystemExit("No live/ folder. Start scripts/live_session.py first.")

    command["id"] = next_id()
    CMD.write_text(json.dumps(command), encoding="utf-8")

    deadline = time.time() + TIMEOUT_SECONDS
    while time.time() < deadline:
        try:
            answer = json.loads(OUT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(POLL_SECONDS)
            continue
        if answer.get("id") == command["id"]:
            return answer
        time.sleep(POLL_SECONDS)

    raise SystemExit(f"No answer in {TIMEOUT_SECONDS}s - is the session alive?")


def build(argv: list[str]) -> dict:
    action = argv[0] if argv else "url"
    rest = argv[1:]

    if action == "eval":
        js = rest[0] if rest else "1"
        # A bare expression is the common case; wrapping it keeps callers from
        # having to remember whether Playwright wants a function or a value.
        return {"action": "eval", "js": f"(() => ({js}))()"
                if not js.strip().startswith("(") else js}
    if action == "js":
        return {"action": "eval", "js": rest[0]}
    if action == "html":
        return {"action": "html", "selector": rest[0] if rest else None}
    if action == "click":
        return {"action": "click", "selector": rest[0]}
    if action == "fill":
        return {"action": "fill", "selector": rest[0], "value": rest[1]}
    if action == "hover":
        return {"action": "hover", "selector": rest[0],
                "nth": int(rest[1]) if len(rest) > 1 else 0,
                "probe": rest[2] if len(rest) > 2 else None}
    if action == "shot":
        return {"action": "screenshot", "path": rest[0] if rest else "shot.png",
                "full_page": True}
    if action == "wait":
        return {"action": "wait", "ms": int(rest[0]) if rest else 1000}
    if action in ("url", "quit"):
        return {"action": action}
    raise SystemExit(f"unknown action {action!r}")


def main() -> int:
    answer = send(build(sys.argv[1:]))
    if not answer.get("ok", True):
        print("ERROR:", answer.get("error"))
        if answer.get("trace"):
            print(answer["trace"])
        return 1

    for key in ("url", "title", "path", "pages", "text"):
        if key in answer:
            print(f"{key}: {answer[key]}")
    if "html" in answer:
        print(answer["html"])
    if "result" in answer:
        result = answer["result"]
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str)
              if isinstance(result, (dict, list)) else result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
