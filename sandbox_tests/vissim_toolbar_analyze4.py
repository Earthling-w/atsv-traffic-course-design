# -*- coding: utf-8 -*-
"""Comprehensive analysis of VISSIM 2026 toolbar strip.

Analyzes the full toolbar strip (y=93-126 in screenshot, which maps to
screen y=101-134) to find vertical separator lines that span the full
toolbar height. These separators define button boundaries.
"""

from pathlib import Path
from PIL import Image

IMG = Path(__file__).resolve().parent.parent / "sandbox_tests" / "vissim_diag_toolbar.png"

img = Image.open(IMG).convert("RGB")
w, h = img.size
gray = img.convert("L")
gpx = gray.load()

# The toolbar strip is at screen y=93-118, which is screenshot y=101-126
# (screenshot starts at screen y=-8)
# Analyze the full toolbar strip: y=101 to y=126
strip_top = 101
strip_bottom = 127

# For each column in the toolbar area (x=278 to 2560), compute:
# 1. Average brightness across the strip
# 2. Variance across the strip
# Separators are darker columns with low variance (uniform dark color)

col_stats = []
for x in range(278, 2570):
    vals = [gpx[x, y] for y in range(strip_top, strip_bottom)]
    avg = sum(vals) / len(vals)
    var = sum((v - avg) ** 2 for v in vals) / len(vals)
    col_stats.append((x, avg, var))

# The toolbar background is bright (~219). Separators are darker.
# Find the background brightness (most common brightness)
from collections import Counter
avg_vals = [int(c[1]) for c in col_stats]
counter = Counter(avg_vals)
bg_brightness = counter.most_common(1)[0][0]
print(f"[analyze] toolbar background brightness: {bg_brightness}")

# Separator threshold: columns significantly darker than background
sep_threshold = bg_brightness - 25

separators = []
for x, avg, var in col_stats:
    if avg < sep_threshold:
        separators.append(x)

# Group consecutive separators (within 3px)
sep_groups = []
if separators:
    start = separators[0]
    for i in range(1, len(separators)):
        if separators[i] - separators[i-1] > 3:
            sep_groups.append((start, separators[i-1]))
            start = separators[i]
    sep_groups.append((start, separators[-1]))

print(f"[analyze] separator threshold: avg < {sep_threshold}")
print(f"[analyze] found {len(sep_groups)} separator groups:")
for i, (s, e) in enumerate(sep_groups):
    print(f"  [{i}] x={s}-{e} (width={e-s+1})")

# Button regions between separators
buttons = []
left_edge = 278
for (s_start, s_end) in sep_groups:
    if s_start - left_edge > 8:
        cx = (left_edge + s_start) // 2
        buttons.append({"x": cx, "y": (strip_top + strip_bottom) // 2,
                        "left": left_edge, "right": s_start,
                        "width": s_start - left_edge})
    left_edge = s_end

if 2560 - left_edge > 8:
    cx = (left_edge + 2560) // 2
    buttons.append({"x": cx, "y": (strip_top + strip_bottom) // 2,
                    "left": left_edge, "right": 2560,
                    "width": 2560 - left_edge})

print(f"\n[analyze] found {len(buttons)} button regions in main toolbar:")
for i, b in enumerate(buttons):
    print(f"  [{i:2d}] x={b['x']:4d} y={b['y']:3d}  left={b['left']:4d} right={b['right']:4d} width={b['width']:4d}")

# Show detailed profile of the toolbar area (every 5px)
print("\n[analyze] Detailed column profile (x=278-800, every 5px):")
for x in range(278, 800, 5):
    idx = x - 278
    if idx < len(col_stats):
        avg = col_stats[idx][1]
        var = col_stats[idx][2]
        sep_mark = " <== SEP" if avg < sep_threshold else ""
        print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f}{sep_mark}")

print("\n[analyze] Detailed column profile (x=800-1500, every 10px):")
for x in range(800, 1500, 10):
    idx = x - 278
    if idx < len(col_stats):
        avg = col_stats[idx][1]
        var = col_stats[idx][2]
        sep_mark = " <== SEP" if avg < sep_threshold else ""
        print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f}{sep_mark}")

# Also analyze the left sidebar buttons (x=0-265)
print("\n\n=== LEFT SIDEBAR ANALYSIS (x=0-265) ===")
sidebar_col_stats = []
for x in range(0, 266):
    vals = [gpx[x, y] for y in range(95, 110)]
    avg = sum(vals) / len(vals)
    var = sum((v - avg) ** 2 for v in vals) / len(vals)
    sidebar_col_stats.append((x, avg, var))

sidebar_avgs = [int(c[1]) for c in sidebar_col_stats]
sidebar_counter = Counter(sidebar_avgs)
sidebar_bg = sidebar_counter.most_common(1)[0][0]
print(f"[analyze] sidebar background brightness: {sidebar_bg}")

sidebar_sep_threshold = sidebar_bg - 25
sidebar_separators = []
for x, avg, var in sidebar_col_stats:
    if avg < sidebar_sep_threshold:
        sidebar_separators.append(x)

sidebar_sep_groups = []
if sidebar_separators:
    start = sidebar_separators[0]
    for i in range(1, len(sidebar_separators)):
        if sidebar_separators[i] - sidebar_separators[i-1] > 3:
            sidebar_sep_groups.append((start, sidebar_separators[i-1]))
            start = sidebar_separators[i]
    sidebar_sep_groups.append((start, sidebar_separators[-1]))

print(f"[analyze] sidebar separator groups: {sidebar_sep_groups}")

sidebar_buttons = []
left_edge = 0
for (s_start, s_end) in sidebar_sep_groups:
    if s_start - left_edge > 8:
        cx = (left_edge + s_start) // 2
        sidebar_buttons.append({"x": cx, "y": 102,
                                 "left": left_edge, "right": s_start,
                                 "width": s_start - left_edge})
    left_edge = s_end

if 265 - left_edge > 8:
    cx = (left_edge + 265) // 2
    sidebar_buttons.append({"x": cx, "y": 102,
                             "left": left_edge, "right": 265,
                             "width": 265 - left_edge})

print(f"\n[analyze] found {len(sidebar_buttons)} sidebar button regions:")
for i, b in enumerate(sidebar_buttons):
    print(f"  [{i:2d}] x={b['x']:4d} y={b['y']:3d}  left={b['left']:4d} right={b['right']:4d} width={b['width']:4d}")

print("\n[analyze] sidebar detailed profile (every 2px):")
for x in range(0, 266, 2):
    avg = sidebar_col_stats[x][1]
    var = sidebar_col_stats[x][2]
    sep_mark = " <== SEP" if avg < sidebar_sep_threshold else ""
    print(f"  x={x:4d}: avg={avg:6.1f} var={var:5.1f}{sep_mark}")
