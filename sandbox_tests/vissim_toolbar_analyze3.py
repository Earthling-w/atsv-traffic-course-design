# -*- coding: utf-8 -*-
"""Focused analysis of VISSIM 2026 toolbar button row.

The toolbar button row is at y=99-104 in the screenshot (bright background
avg~217 with icons creating variance). We analyze columns in this row to
find button separators (darker, low-variance columns) and button centers.
"""

from pathlib import Path
from PIL import Image

IMG = Path(__file__).resolve().parent.parent / "sandbox_tests" / "vissim_diag_toolbar.png"

img = Image.open(IMG).convert("RGB")
w, h = img.size
px = img.load()
gray = img.convert("L")
gpx = gray.load()

# The toolbar button row is at y=99-104 (bright, avg~217)
# Also check y=121-125 (second bright row)
# Use y=99-104 as the primary button row
btn_top = 99
btn_bottom = 105

# Analyze each column in the button row
col_stats = []
for x in range(0, w):
    vals = [gpx[x, y] for y in range(btn_top, btn_bottom)]
    avg = sum(vals) / len(vals)
    var = sum((v - avg) ** 2 for v in vals) / len(vals)
    col_stats.append((x, avg, var))

# Button background is bright (~217), separators are darker
# Find columns significantly darker than the button background
button_bg = 217
sep_threshold = button_bg - 30  # separators are at least 30 darker

separators = []
for x, avg, var in col_stats:
    if avg < sep_threshold:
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

print(f"[analyze] button row: y={btn_top}-{btn_bottom}")
print(f"[analyze] separator threshold: avg < {sep_threshold}")
print(f"[analyze] separator groups: {sep_groups}")

# Button regions between separators
buttons = []
left_edge = 0
for (s_start, s_end) in sep_groups:
    if s_start - left_edge > 8:
        cx = (left_edge + s_start) // 2
        buttons.append({"x": cx, "y": (btn_top + btn_bottom) // 2,
                        "left": left_edge, "right": s_start,
                        "width": s_start - left_edge})
    left_edge = s_end

if w - left_edge > 8:
    cx = (left_edge + w) // 2
    buttons.append({"x": cx, "y": (btn_top + btn_bottom) // 2,
                    "left": left_edge, "right": w,
                    "width": w - left_edge})

print(f"\n[analyze] found {len(buttons)} button regions:")
for i, b in enumerate(buttons):
    print(f"  [{i:2d}] x={b['x']:4d} y={b['y']:3d}  left={b['left']:4d} right={b['right']:4d} width={b['width']:4d}")

# Also show detailed profile of x=0-500 to see button structure
print("\n[analyze] Detailed column profile x=0-500 (every 2px):")
for x in range(0, min(500, w), 2):
    avg = col_stats[x][1]
    var = col_stats[x][2]
    sep_mark = " <== SEP" if avg < sep_threshold else ""
    print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f}{sep_mark}")

# Show x=500-1000
print("\n[analyze] Detailed column profile x=500-1000 (every 5px):")
for x in range(500, min(1000, w), 5):
    avg = col_stats[x][1]
    var = col_stats[x][2]
    sep_mark = " <== SEP" if avg < sep_threshold else ""
    print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f}{sep_mark}")

# Show x=1000-1600
print("\n[analyze] Detailed column profile x=1000-1600 (every 10px):")
for x in range(1000, min(1600, w), 10):
    avg = col_stats[x][1]
    var = col_stats[x][2]
    sep_mark = " <== SEP" if avg < sep_threshold else ""
    print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f}{sep_mark}")
