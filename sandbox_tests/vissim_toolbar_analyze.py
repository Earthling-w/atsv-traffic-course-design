"""Analyze VISSIM toolbar screenshot to find exact button x-coordinates.

Strategy: The toolbar strip is ~25px tall. Buttons are separated by thin
vertical dividers (darker columns). We detect these divider columns by
looking for columns with significantly lower average brightness, then
compute button centers between consecutive dividers.
"""

import sys
from pathlib import Path
from PIL import Image

IMG = Path(__file__).resolve().parent.parent / "sandbox_tests" / "vissim_diag_toolbar.png"

img = Image.open(IMG).convert("RGB")
w, h = img.size
print(f"[analyze] image size: {w}x{h}")

# The toolbar strip is roughly y=0..h (the screenshot is already cropped
# to the toolbar region). Analyze column brightness profile.
px = img.load()

# Compute average brightness per column
col_bright = []
for x in range(w):
    total = 0
    for y in range(h):
        r, g, b = px[x, y]
        total += (r + g + b) // 3
    col_bright.append(total / h)

# Find divider columns: columns significantly darker than average
avg_all = sum(col_bright) / w
threshold = avg_all * 0.72  # dividers are darker

dividers = []
for x in range(w):
    if col_bright[x] < threshold:
        dividers.append(x)

# Group consecutive divider columns into divider regions
divider_regions = []
if dividers:
    start = dividers[0]
    for i in range(1, len(dividers)):
        if dividers[i] - dividers[i-1] > 2:
            divider_regions.append((start, dividers[i-1]))
            start = dividers[i]
    divider_regions.append((start, dividers[-1]))

print(f"[analyze] avg brightness={avg_all:.1f}, threshold={threshold:.1f}")
print(f"[analyze] divider regions (x ranges): {divider_regions}")

# Compute button regions: between divider regions
buttons = []
left_edge = 0
for (d_start, d_end) in divider_regions:
    if d_start - left_edge > 8:  # min button width
        cx = (left_edge + d_start) // 2
        width = d_start - left_edge
        buttons.append({"x": cx, "y": h // 2, "width": width,
                        "left": left_edge, "right": d_start})
    left_edge = d_end

# Last button: from last divider to right edge
if w - left_edge > 8:
    cx = (left_edge + w) // 2
    width = w - left_edge
    buttons.append({"x": cx, "y": h // 2, "width": width,
                    "left": left_edge, "right": w})

print(f"[analyze] found {len(buttons)} button candidates:")
for i, b in enumerate(buttons):
    print(f"  [{i:2d}] x={b['x']:4d} y={b['y']:3d}  left={b['left']:4d} right={b['right']:4d} width={b['width']:4d}")

# Also print a simplified brightness profile for manual inspection
print("\n[analyze] brightness profile (every 20px):")
for x in range(0, w, 20):
    bar = "#" * int(col_bright[x] / 5)
    print(f"  x={x:4d}: {col_bright[x]:6.1f} {bar}")
