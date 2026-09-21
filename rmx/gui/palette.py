"""Colours. One place, so the window, the splash and the grid agree.

The governing rule for a 57-row, 10-column numeric grid: **colour marks the
exception, never the norm.** An earlier version used a red/amber/green traffic
light over alternating row stripes with a grey fill on department rows. Three
background systems produced six near-white backgrounds, the department fill
painted over the very bands it sat on, and roughly 60% of cells carried colour —
at which point colour stops being a signal.

So there is no "on track" colour. A value inside the expected range is left in
plain ink, and the eye goes straight to the few that are not. Colour appears in
the TEXT, never as a cell fill, because fills across ten columns make a plaid.
"""
from __future__ import annotations

# Brand
BRAND = "#0f4c81"
BRAND_DEEP = "#0b3a63"

# Surfaces. The grid is paper; nothing competes with the numbers.
PAPER = "#ffffff"
PANEL = "#f7f8fa"
ROW_ALT = "#fafbfc"      # barely there: helps the eye track one row across ten
LINE = "#e5e8ed"

# Text
INK = "#1b2430"          # every numeral, by default
MUTED = "#6b7280"        # labels, units, and the reason a value is missing

# Exceptions only. Both are dark enough to pass contrast on white, so the
# meaning survives greyscale printing and colour-blind readers alike — the
# colour is a second signal, never the only one.
BEHIND = "#b3261e"       # below the expected range
OVER = "#a15c00"         # above the expected range

# The two columns that open a drill-down. Link blue, and used for nothing else,
# so a coloured numeral means exactly one thing in each column.
LINK = "#0f4c81"

# Department rows are marked by weight and this left edge, not by a fill.
EDGE = "#0f4c81"

# Notice blocks — the banner above the grid and the footer under a drill-down.
# A tint is right here and wrong in the grid: these are single full-width bands
# of prose, not cells competing with nine neighbours, and the fill is what makes
# them read as a message rather than as more data.
CALM_BG = "#f1f5f9"
CALM_FG = "#33415c"
WARN_BG = "#fdf4e7"
WARN_FG = "#8a5200"
