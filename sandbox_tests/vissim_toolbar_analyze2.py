# -*- coding: utf-8 -*-
"""Precisely analyze VISSIM 2026 toolbar strip to find button x-coordinates.

The toolbar strip is at y=93-118 in window coordinates. Buttons are painted
directly on the toolbar (no child window handles). We detect vertical
separators by looking for columns with darker pixels and lower variance.
"""

from pathlib import Path
from PIL import Image

IMG = Path(__file__).resolve().parent.parent / "sandbox_tests" / "vissim_diag_toolbar.png"

img = Image.open(IMG).convert("RGB")
w, h = img.size
print(f"[analyze] image size: {w}x{h}")

px = img.load()

# The toolbar strip is at y=90-120 in the screenshot (window coords 93-118
# + window top offset of 0 in this crop)
# Let's first find the exact toolbar strip by looking for the row with
# the most uniform background
gray = img.convert("L")
gpx = gray.load()

# Analyze rows y=80 to y=130 to find the toolbar strip
row_stats = []
for y in range(80, min(130, h)):
    row_vals = [gpx[x, y] for x in range(270, min(800, w), 5)]
    avg = sum(row_vals) / len(row_vals)
    var = sum((v - avg) ** 2 for v in row_vals) / len(row_vals)
    row_stats.append((y, avg, var))

print("\n[analyze] Row stats y=80-130 (sampled x=270-800):")
for y, avg, var in row_stats:
    marker = ""
    if var < 15:
        marker = " <-- toolbar strip"
    elif var < 40:
        marker = " <-- possible"
    print(f"  y={y:3d}  avg={avg:6.1f}  var={var:6.1f}  {marker}")

# Find the toolbar strip (lowest variance band)
best_y = 101
best_var = 999
for y, avg, var in row_stats:
    if var < best_var:
        best_var = var
        best_y = y
print(f"\n[analyze] Best toolbar strip row: y={best_y}, var={best_var:.1f}")

# Now analyze the toolbar strip more broadly - use y=best_y-5 to best_y+5
strip_top = max(0, best_y - 5)
strip_bottom = min(h, best_y + 6)

# For each column, compute:
# 1. Average brightness across the strip
# 2. Variance across the strip (separators have low variance)
col_stats = []
for x in range(260, min(2570, w)):
    vals = [gpx[x, y] for y in range(strip_top, strip_bottom)]
    avg = sum(vals) / len(vals)
    var = sum((v - avg) ** 2 for v in vals) / len(vals)
    col_stats.append((x, avg, var))

# Find separator columns: darker and low variance
# Separators are typically 1-2px wide, darker than button background
all_avgs = [c[1] for c in col_stats]
global_avg = sum(all_avgs) / len(all_avgs)

separators = []
for x, avg, var in col_stats:
    if avg < global_avg - 15 and var < 20:
        separators.append(x)

# Group consecutive separators
sep_groups = []
if separators:
    start = separators[0]
    for i in range(1, len(separators)):
        if separators[i] - separators[i-1] > 2:
            sep_groups.append((start, separators[i-1]))
            start = separators[i]
    sep_groups.append((start, separators[-1]))

print(f"\n[analyze] global avg brightness: {global_avg:.1f}")
print(f"[analyze] separator groups: {sep_groups}")

# Button regions are between separators
buttons = []
left_edge = 270  # start of toolbar
for (s_start, s_end) in sep_groups:
    if s_start - left_edge > 10:
        cx = (left_edge + s_start) // 2
        buttons.append({"x": cx, "y": best_y, "left": left_edge,
                        "right": s_start, "width": s_start - left_edge})
    left_edge = s_end

# Last button
if 2560 - left_edge > 10:
    cx = (left_edge + 2560) // 2
    buttons.append({"x": cx, "y": best_y, "left": left_edge,
                    "right": 2560, "width": 2560 - left_edge})

print(f"\n[analyze] found {len(buttons)} button regions:")
for i, b in enumerate(buttons):
    print(f"  [{i:2d}] x={b['x']:4d} y={b['y']:3d}  left={b['left']:4d} right={b['right']:4d} width={b['width']:4d}")

# Detailed brightness profile of the button area (x=270 to 900)
print("\n[analyze] Detailed brightness profile x=270-900 (every 5px):")
for x in range(270, min(900, w), 5):
    idx = x - 260
    if idx < len(col_stats):
        avg = col_stats[idx][1]
        var = col_stats[idx][2]
        bar = "#" * int(avg / 3)
        sep_mark = " <== SEP" if avg < global_avg - 15 and var < 20 else ""
        print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f} {bar}{sep_mark}")

# Also show x=900-1200 to see if there are more buttons
print("\n[analyze] Detailed brightness profile x=900-1300 (every 10px):")
for x in range(900, min(1300, w), 10):
    idx = x - 260
    if idx < len(col_stats):
        avg = col_stats[idx][1]
        var = col_stats[idx][2]
        bar = "#" * int(avg / 3)
        sep_mark = " <== SEP" if avg < global_avg - 15 and var < 20 else ""
        print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f} {bar}{sep_mark}")
