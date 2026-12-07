# -*- coding: utf-8 -*-
"""Capture the current desktop for GUI verification (no data generation)."""
from pathlib import Path
from PIL import ImageGrab
import sys

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "screen_diag.png"
ImageGrab.grab().save(str(out))
print(str(out))
