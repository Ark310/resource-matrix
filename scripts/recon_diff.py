"""Compare an exact-range capture against its padded twin.

The portal needs a date range padded by three days either side to report
accurately. Why it needs that decides the whole scraper design:

  * if padding only restores rows the exact range dropped, we pad the request
    and filter rows back to the true month afterwards — invisible to the user;
  * if padding also moves the column totals, it cannot be undone, because a
    total covering 37 days cannot be reduced to its 31-day month after the
    fact. Those columns would have to be rebuilt from row data we filter
    ourselves.

This prints the evidence rather than guessing.

    python scripts/recon_diff.py
"""
from __future__ import annotations

import json
from pathlib import Path

RECON = Path(__file__).resolve().parents[1] / "recon"

# These slugs must match what scripts/portal_recon.py actually writes, which
# is 01-login, 02-resource-current, 03-resource-exact, 04-resource-padded and
# 05-calendar-breakdown. They did not: four slugs were named that the recon
# has never produced, so load() returned None for every one, describe() said
# "MISSING" and main() still returned 0. It reported success having compared
# nothing, which is the one outcome a recon must never produce.
PAIRS = [
    ("03-resource-exact", "04-resource-padded", "RESOURCE SHEET"),
]

TOLERANCE = 0.005


def load(slug: str) -> dict | None:
    path = RECON / f"{slug}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def main_table(capture: dict) -> dict | None:
    """The biggest rendered table on the page — the report itself."""
    tables = (capture.get("dom") or {}).get("tables") or []
    return max(tables, key=lambda t: t.get("row_count", 0), default=None)


def describe(slug: str, capture: dict | None) -> None:
    if capture is None:
        print(f"    {slug}: MISSING — re-run the recon")
        return
    table = main_table(capture)
    if table is None:
        dom = capture.get("dom") or {}
        error = dom.get("error")
        grids = len(dom.get("grids") or [])
        print(f"    {slug}: no HTML <table> captured"
              + (f" ({error})" if error else "")
              + (f"; {grids} div grid(s) were" if grids else ""))
        return
    print(f"    {slug}: {table['row_count']} rows, "
          f"{len(table['headers'])} columns")


def compare(exact: dict, padded: dict) -> tuple[list[str], bool, bool]:
    a, b = main_table(exact), main_table(padded)
    if a is None or b is None:
        return (["    could not compare — a table is missing"], False, False)

    notes: list[str] = []
    rows_moved = sums_moved = False

    if a["headers"] != b["headers"]:
        notes.append("    columns differ between the two pulls:")
        notes.append(f"      exact : {a['headers']}")
        notes.append(f"      padded: {b['headers']}")

    if a["row_count"] != b["row_count"]:
        rows_moved = True
        notes.append(f"    ROWS   {a['row_count']} -> {b['row_count']} "
                     f"({b['row_count'] - a['row_count']:+d})")
    else:
        notes.append(f"    ROWS   {a['row_count']} (unchanged)")

    for column in sorted(set(a["numeric_sums"]) | set(b["numeric_sums"])):
        x = a["numeric_sums"].get(column, 0.0)
        y = b["numeric_sums"].get(column, 0.0)
        if abs(x - y) > TOLERANCE:
            sums_moved = True
            notes.append(f"    TOTAL  {column}: {x:,.2f} -> {y:,.2f} "
                         f"({y - x:+,.2f})")

    if not sums_moved:
        notes.append("    TOTALS unchanged across every numeric column")
    return notes, rows_moved, sums_moved


def verdict(rows_moved: bool, sums_moved: bool) -> str:
    if sums_moved:
        return ("TOTALS MOVE. Padding cannot be undone, because a total for a "
                "37-day window cannot be reduced to its month. Any column we "
                "take straight from this screen must come from an exact-range "
                "pull, or be rebuilt by summing rows we filter ourselves.")
    if rows_moved:
        return ("Rows change, totals do not. Padding restores dropped rows, so "
                "we pad every request and filter rows back to the true month. "
                "Safe, and invisible to the user.")
    return ("No difference at all. Padding changes nothing on this screen, so "
            "the exact range can be used directly.")


def main() -> int:
    if not RECON.exists():
        print(f"No {RECON.name}/ folder yet. Run scripts/portal_recon.py first.")
        return 1

    compared = missing = 0
    for exact_slug, padded_slug, title in PAIRS:
        exact, padded = load(exact_slug), load(padded_slug)
        print("\n" + "=" * 70)
        print(f"  {title}")
        print("=" * 70)
        describe(exact_slug, exact)
        describe(padded_slug, padded)

        if exact is None or padded is None:
            missing += 1
            continue
        if main_table(exact) is None or main_table(padded) is None:
            print("\n    Cannot compare without both tables.")
            continue

        print()
        notes, rows_moved, sums_moved = compare(exact, padded)
        for note in notes:
            print(note)
        print(f"\n  VERDICT: {verdict(rows_moved, sums_moved)}")
        compared += 1

    print()
    if not compared:
        # Exiting 0 here once let a run that compared nothing read as a run
        # that found no differences - the answer the whole scraper design
        # hangs on, delivered by a script that never opened a capture.
        print("Nothing was compared.")
        if missing:
            print("  Captures are missing - run scripts/portal_recon.py first.")
        else:
            # Do NOT send anyone back to the recon here. Re-running it costs a
            # portal session and an authenticator code and would produce the
            # same captures: this screen renders its rows as divs, not a
            # <table>, which is the same reason rmx/portal/scrape.py refuses to
            # read the Resource Sheet's calendar at all.
            print("  The captures are there, but the screen renders no HTML")
            print("  <table> - only div grids, which this diff cannot read.")
            print("  Re-running the recon will not change that.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
