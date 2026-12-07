# -*- coding: utf-8 -*-
"""
adaptive_locator.py — 3-Tier Resolution-, DPI-, and Window-Size-Independent UI Locator.

Tier 1: Win32 Native Child Control Tree (immune to resolution/DPI/window size)
Tier 2: Dynamic Window-Relative OCR via Pillow 3x upscale + Tesseract TSV (adapts to ANY window size)
Tier 3: Normalized Client-Area Ratio Fallback (with auto-calibration cache keyed by window signature)
"""
import json
import os
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from core import win32_core

try:
    from PIL import Image, ImageGrab
except Exception:
    Image = None
    ImageGrab = None


def make_window_signature(client_rect: Tuple[int, int, int, int], dpi_scale: float) -> str:
    """Create a normalized cache key for a given client window size + DPI scaling."""
    l, t, r, b = client_rect
    w = max(1, r - l)
    h = max(1, b - t)
    # Bucket to nearest 16px so tiny border jitter reuses calibration
    wb = int(round(w / 16.0) * 16)
    hb = int(round(h / 16.0) * 16)
    return "{}x{}@dpi{:.2f}".format(wb, hb, float(dpi_scale))


def compute_normalized_point(
    client_rect: Tuple[int, int, int, int],
    dpi_scale: float,
    target_spec: Dict[str, Any],
    cached_entry: Optional[Dict[str, float]] = None,
    allow_center_fallback: bool = False,
) -> Tuple[int, int]:
    """
    Pure mathematical coordinate projection from normalized ratios + DPI awareness to physical screen pixels.
    Works for ANY window position, ANY window size, and ANY DPI scale (1.0, 1.25, 1.5, 2.0).

    Fail-closed (E-05): when the atlas spec has no calibrated ratio and
    ``allow_center_fallback`` is False, raise LookupError instead of silently
    clicking the window center (0.5, 0.5).
    """
    cl, ct, cr, cb = client_rect
    cw = max(1, cr - cl)
    ch = max(1, cb - ct)

    if cached_entry and "rx" in cached_entry and "ry" in cached_entry:
        rx = float(cached_entry["rx"])
        ry = float(cached_entry["ry"])
        return (cl + int(round(rx * cw)), ct + int(round(ry * ch)))

    has_spec_ratio = "fallback_rx" in target_spec and "fallback_ry" in target_spec
    if not has_spec_ratio and not allow_center_fallback:
        raise LookupError(
            "Missing calibrated UI atlas ratios (fallback_rx/fallback_ry); "
            "center fallback is disabled."
        )

    rx = float(target_spec.get("fallback_rx", 0.5))
    ry = float(target_spec.get("fallback_ry", 0.5))
    x = cl + int(round(rx * cw))

    # For Ribbon top bars, Windows Ribbon height scales primarily with DPI rather than full window height
    if "fallback_abs_y" in target_spec:
        scaled_y = int(round(float(target_spec["fallback_abs_y"]) * float(dpi_scale)))
        # Clamp within upper 22% of window client area
        y = ct + min(max(12, scaled_y), max(24, int(ch * 0.22)))
    else:
        y = ct + int(round(ry * ch))

    x_off_ratio = float(target_spec.get("x_offset_ratio", 0.0))
    if x_off_ratio != 0.0:
        x += int(round(x_off_ratio * cw))

    # Clamp inside client rect
    x = min(max(cl + 2, x), cr - 2)
    y = min(max(ct + 2, y), cb - 2)
    return (x, y)


def resolve_tesseract_exe(configured_path: str = "") -> Optional[str]:
    """Locate tesseract.exe on Windows or Linux without hardcoding."""
    if configured_path and os.path.isfile(configured_path):
        return configured_path
    found = shutil.which("tesseract")
    if found:
        return found
    candidates = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


class AdaptiveLocator:
    """3-tier adaptive UI element locator supporting arbitrary screen sizes, DPIs, and window geometries."""

    def __init__(
        self,
        atlas_path: str,
        cache_path: str,
        tesseract_exe: str = "",
        upscale: int = 3,
        psm: int = 6,
    ) -> None:
        with open(atlas_path, "r", encoding="utf-8") as f:
            self.atlas = json.load(f)
        self.cache_path = cache_path
        self.tesseract_exe = resolve_tesseract_exe(tesseract_exe)
        self.upscale = int(upscale)
        self.psm = int(psm)
        self.cache = self._load_cache()

    def _load_cache(self) -> Dict[str, Any]:
        if os.path.isfile(self.cache_path):
            try:
                with open(self.cache_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def save_cache(self) -> None:
        parent = os.path.dirname(self.cache_path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, indent=2, ensure_ascii=False)

    def _get_spec(self, group: str, key: str) -> Dict[str, Any]:
        if group in self.atlas and key in self.atlas[group]:
            return self.atlas[group][key]
        if "dialogs" in self.atlas and group in self.atlas["dialogs"] and key in self.atlas["dialogs"][group]:
            return self.atlas["dialogs"][group][key]
        raise LookupError(
            "Missing calibrated UI atlas key: {}/{} (fail-closed, no center fallback)".format(group, key)
        )

    def _ocr_find_in_roi(
        self,
        client_rect: Tuple[int, int, int, int],
        roi_ratios: List[float],
        keywords: List[str],
    ) -> Optional[Tuple[int, int, str]]:
        """Capture relative ROI inside client_rect, upscale 3x, run Tesseract TSV, return screen (cx, cy, matched)."""
        if not win32_core.IS_WINDOWS or ImageGrab is None or Image is None or not self.tesseract_exe:
            return None
        cl, ct, cr, cb = client_rect
        cw = max(1, cr - cl)
        ch = max(1, cb - ct)
        rx1, ry1, rx2, ry2 = [float(v) for v in roi_ratios]
        x1 = cl + int(round(rx1 * cw))
        y1 = ct + int(round(ry1 * ch))
        x2 = cl + int(round(rx2 * cw))
        y2 = ct + int(round(ry2 * ch))
        if x2 <= x1 + 4 or y2 <= y1 + 4:
            return None

        img = ImageGrab.grab(bbox=(x1, y1, x2, y2))
        up = img.resize((img.width * self.upscale, img.height * self.upscale), Image.LANCZOS)
        tmp_png = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                tmp_png = tf.name
            up.save(tmp_png)
            cmd = [self.tesseract_exe, tmp_png, "stdout", "--psm", str(self.psm), "tsv"]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=12)
            tsv = proc.stdout.decode("utf-8", errors="ignore")
        except Exception:
            return None
        finally:
            if tmp_png and os.path.isfile(tmp_png):
                try:
                    os.remove(tmp_png)
                except OSError:
                    pass

        words = []  # type: List[Dict[str, Any]]
        for line in tsv.splitlines()[1:]:
            parts = line.split("\t")
            if len(parts) < 12:
                continue
            txt = parts[11].strip()
            if not txt:
                continue
            try:
                bx, by, bw, bh = int(parts[6]), int(parts[7]), int(parts[8]), int(parts[9])
            except ValueError:
                continue
            words.append({
                "text": txt,
                "low": txt.lower(),
                "cx": x1 + int(round((bx + bw / 2.0) / self.upscale)),
                "cy": y1 + int(round((by + bh / 2.0) / self.upscale)),
            })

        # Try exact/substring single-word and adjacent-pair matching
        for kw in keywords:
            kw_low = kw.strip().lower()
            kw_parts = kw_low.split()
            if len(kw_parts) == 1:
                for w in words:
                    if kw_low == w["low"] or kw_low in w["low"]:
                        return (w["cx"], w["cy"], w["text"])
            else:
                for i in range(len(words) - len(kw_parts) + 1):
                    joined = " ".join(words[j]["low"] for j in range(i, i + len(kw_parts)))
                    if kw_low in joined:
                        cx = int(round(sum(words[j]["cx"] for j in range(i, i + len(kw_parts))) / float(len(kw_parts))))
                        cy = int(round(sum(words[j]["cy"] for j in range(i, i + len(kw_parts))) / float(len(kw_parts))))
                        return (cx, cy, joined)
        return None

    def locate(
        self,
        hwnd: int,
        group: str,
        key: str,
        allow_ocr: bool = True,
        force_refresh: bool = False,
        allow_center_fallback: bool = False,
    ) -> Dict[str, Any]:
        """
        Resolve target UI element using 3-tier adaptive strategy:
          1) Win32 native child control tree (if win32_text defined)
          2) Cached normalized ratio for current (window_size, dpi) signature (unless force_refresh)
          3) Dynamic window-relative OCR (caches normalized ratio upon hit)
          4) Normalized ratio fallback
        """
        spec = self._get_spec(group, key)
        client_rect = win32_core.get_client_screen_rect(hwnd)
        dpi_scale = win32_core.get_dpi_scale(hwnd)
        sig = make_window_signature(client_rect, dpi_scale)
        cache_key = "{}/{}".format(group, key)

        # Tier 1: Native Win32 Child Control Tree
        win32_hints = spec.get("win32_text")
        if win32_hints and win32_core.IS_WINDOWS and hwnd:
            ctrls = win32_core.find_child_controls(hwnd, text_hints=win32_hints, visible_only=True)
            if ctrls:
                cx, cy = ctrls[0]["center"]
                return {"x": cx, "y": cy, "tier": "win32_control", "signature": sig, "matched": ctrls[0]["text"]}

        # Check calibration cache for this exact window signature
        cached_entry = None
        if not force_refresh and sig in self.cache and cache_key in self.cache[sig]:
            cached_entry = self.cache[sig][cache_key]
            x, y = compute_normalized_point(client_rect, dpi_scale, spec, cached_entry=cached_entry)
            return {"x": x, "y": y, "tier": "calibrated_cache", "signature": sig, "matched": cache_key}
        # Tier 2: Dynamic Window-Relative OCR
        if allow_ocr and spec.get("ocr") and spec.get("roi"):
            hit = self._ocr_find_in_roi(client_rect, spec["roi"], spec["ocr"])
            if hit is not None:
                hx, hy, matched_txt = hit
                cl, ct, cr, cb = client_rect
                cw = max(1, cr - cl)
                ch = max(1, cb - ct)
                x_off_ratio = float(spec.get("x_offset_ratio", 0.0))
                if x_off_ratio != 0.0:
                    hx += int(round(x_off_ratio * cw))
                rx = round(float(hx - cl) / float(cw), 5)
                ry = round(float(hy - ct) / float(ch), 5)
                self.cache.setdefault(sig, {})[cache_key] = {"rx": rx, "ry": ry, "matched": matched_txt}
                self.save_cache()
                return {"x": hx, "y": hy, "tier": "ocr_dynamic", "signature": sig, "matched": matched_txt}

        # Tier 3: Normalized Ratio Fallback (fail-closed unless explicitly allowed)
        x, y = compute_normalized_point(
            client_rect, dpi_scale, spec, cached_entry=None, allow_center_fallback=allow_center_fallback
        )
        return {"x": x, "y": y, "tier": "normalized_ratio", "signature": sig, "matched": "fallback"}

    def click_target(
        self,
        hwnd: int,
        group: str,
        key: str,
        double: bool = False,
        settle: float = 0.25,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        loc = self.locate(hwnd, group, key, allow_ocr=True, force_refresh=force_refresh)
        win32_core.click(loc["x"], loc["y"], double=double, settle=settle)
        return loc
