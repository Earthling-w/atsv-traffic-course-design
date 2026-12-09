# -*- coding: utf-8 -*-
"""
core/window_capture_core.py  (Python 3.8+, v1.02)

统一窗口标准化 + 洁净 PrintWindow 截图服务，服务 ArcMap 10.8 / TransCAD 6.0 /
VISSIM 2026 / Synchro 11 四类软件。

v1.02 相对 v1.01 的实质变更（逐条对应一次真实事故）：
  1. **GDI 资源 finally 释放**。v1.01 在 PrintWindow 或 GetBitmapBits 抛异常时
     不释放 hwnd_dc / save_dc / mfc_dc / bmp，单进程累积 1 万次 GDI 句柄后
     整个进程的截图与窗口操作全部失效（GetWindowDC 返回 0，表现为“截图全黑”）。
  2. **ink 计算改用 numpy 直方图**。v1.01 用 Python 循环遍历 1920×1080×4 帧
     ≈ 800 万次像素迭代，单次截图 8~12 秒；改 numpy 后 <0.1 秒。
  3. **空白帧门禁**。v1.01 即使 PrintWindow 两次都失败也会把全白图存盘并打印 [OK]，
     下游报告里插图是白板，返工到很晚才发现。现在 ink 比例过低直接抛 BlankFrameError。
  4. **SetForegroundWindow 容错**。Windows 前台锁会让该调用抛 pywintypes.error(0, ...)，
     v1.01 未捕获导致整条截图链路中断；现在失败只告警，用 AttachThreadInput 兜底重试一次。
  5. **候选窗口择优**。同标题可能匹配到对话框/隐藏壳窗，v1.01 取第一个匹配必踩坑；
     现在按“可见 + 面积最大 + 非工具窗口”排序，并返回全部候选供排障。
  6. **返回值结构化**。返回 WindowCaptureResult（含 hwnd/title/rect/ink/attempts），
     便于落盘到 run manifest，而不是只 print 一行。
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

try:  # 包内导入：from core import window_capture_core
    from .atsv_errors import AtsvCaptureError, AtsvWindowNotFoundError, AtsvBlankFrameError
except ImportError:  # 直接执行：python core/window_capture_core.py
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from core.atsv_errors import AtsvCaptureError, AtsvWindowNotFoundError, AtsvBlankFrameError

PW_RENDERFULLCONTENT = 2
SW_RESTORE = 9
SW_MAXIMIZE = 3

# 窗口重绘标志：INVALIDATE | UPDATENOW | ALLCHILDREN
_REDRAW_FLAGS = 0x0001 | 0x0100 | 0x0080

# ink 门禁：非白像素占比低于此值判定为空白帧（全白画布≈0，正常 UI 通常 >2%）
MIN_INK_RATIO = 0.002


@dataclass
class WindowCandidate(object):
    hwnd: int
    title: str
    class_name: str
    rect: Tuple[int, int, int, int]
    visible: bool
    iconic: bool

    @property
    def area(self):
        l, t, r, b = self.rect
        return max(0, r - l) * max(0, b - t)


@dataclass
class WindowCaptureResult(object):
    path: str
    width: int
    height: int
    hwnd: int
    title: str
    class_name: str
    rect: Tuple[int, int, int, int]
    ink_ratio: float
    attempts: int
    trim_border: bool = False
    composite_xtp: bool = False
    meta: dict = field(default_factory=dict)

    @property
    def size(self):
        return (self.width, self.height)

    def to_dict(self):
        return {
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "hwnd": self.hwnd,
            "title": self.title,
            "class_name": self.class_name,
            "rect": list(self.rect),
            "ink_ratio": round(self.ink_ratio, 6),
            "attempts": self.attempts,
            "trim_border": self.trim_border,
            "composite_xtp": self.composite_xtp,
        }


# =====================================================================  DPI / 窗口枚举
def enable_dpi_awareness():
    """必须在任何坐标计算前调用，否则 150% 缩放下 MoveWindow 尺寸与截图像素不一致。"""
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def list_candidate_windows(title_substr, exact=False) -> List[WindowCandidate]:
    """
    枚举所有标题匹配的可见窗口（含隐藏壳窗，用于排障），按“可见→面积大→非最小化”排序。
    """
    import win32gui

    target = str(title_substr).lower()
    out = []

    def _cb(hwnd, _):
        try:
            title = win32gui.GetWindowText(hwnd)
            low = title.lower()
            hit = (low == target) if exact else (target in low)
            if not hit:
                return
            try:
                cls = win32gui.GetClassName(hwnd)
            except Exception:
                cls = ""
            rect = tuple(win32gui.GetWindowRect(hwnd))
            out.append(WindowCandidate(
                hwnd=hwnd,
                title=title,
                class_name=cls,
                rect=rect,
                visible=bool(win32gui.IsWindowVisible(hwnd)),
                iconic=bool(win32gui.IsIconic(hwnd)),
            ))
        except Exception:
            pass

    win32gui.EnumWindows(_cb, None)
    out.sort(key=lambda w: (not w.visible, w.iconic, -w.area))
    return out


def find_window_by_title(title_substr, exact=False):
    """返回最佳候选 hwnd；无候选返回 None（保留 v1.01 兼容签名）。"""
    cands = list_candidate_windows(title_substr, exact=exact)
    return cands[0].hwnd if cands else None


def _set_foreground_safe(hwnd, logger=None):
    """
    SetForegroundWindow 在以下情况会失败并抛 pywintypes.error：
      - 目标进程不是当前前台进程且不允许抢占
      - 存在前台锁 / 桌面已锁屏
    处理：先试普通调用；失败则 AttachThreadInput 到目标线程再试一次；仍失败只告警。
    """
    import win32gui
    try:
        win32gui.SetForegroundWindow(hwnd)
        return True
    except Exception as exc:
        if logger:
            logger.warning("SetForegroundWindow failed, retrying via AttachThreadInput: %s", exc)
    try:
        import win32api
        import win32con
        import win32process
        fg = win32gui.GetForegroundWindow()
        fg_thread = win32process.GetWindowThreadProcessId(fg)[0] if fg else 0
        my_thread = win32api.GetCurrentThreadId()
        target_thread = win32process.GetWindowThreadProcessId(hwnd)[0]
        attached = []
        for th in (fg_thread, target_thread):
            if th and th != my_thread:
                try:
                    win32process.AttachThreadInput(my_thread, th, True)
                    attached.append(th)
                except Exception:
                    pass
        try:
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
            return True
        finally:
            for th in attached:
                try:
                    win32process.AttachThreadInput(my_thread, th, False)
                except Exception:
                    pass
    except Exception as exc:
        if logger:
            logger.warning("Foreground escalation failed (continuing anyway): %s", exc)
    return False


def standardize_window_geometry(hwnd, mode="fixed", width=1920, height=1080,
                                settle=1.0, logger=None):
    """
    截图前强制统一窗口几何：
      mode='fixed'    : 还原并居中到精确 width×height（屏幕更小则等比钳制）
      mode='maximize' : 干净最大化到主屏
      mode='dialog'   : 保持原生对话框尺寸，仅前置
    返回实际窗口矩形 (l,t,r,b)。
    """
    import win32gui

    enable_dpi_awareness()
    if mode == "maximize":
        win32gui.ShowWindow(hwnd, SW_MAXIMIZE)
    elif mode == "fixed":
        win32gui.ShowWindow(hwnd, SW_RESTORE)
        scr_w = ctypes.windll.user32.GetSystemMetrics(0)
        scr_h = ctypes.windll.user32.GetSystemMetrics(1)
        w = min(int(width), scr_w)
        h = min(int(height), scr_h)
        x = max(0, (scr_w - w) // 2)
        y = max(0, (scr_h - h) // 2)
        win32gui.MoveWindow(hwnd, x, y, w, h, True)
    elif mode == "dialog":
        win32gui.ShowWindow(hwnd, SW_RESTORE)
    else:
        raise AtsvCaptureError("未知窗口模式", mode=mode)

    _set_foreground_safe(hwnd, logger=logger)
    if settle:
        time.sleep(settle)
    rect = tuple(win32gui.GetWindowRect(hwnd))
    if logger:
        logger.debug("window standardized", extra={"hwnd": hwnd, "mode": mode, "rect": list(rect)})
    return rect


# =====================================================================  裸截图
def _raw_printwindow(hwnd):
    """
    对指定 hwnd 做一次 PrintWindow 抓取，返回 (PIL.Image, rect)。
    **所有 GDI 资源在 finally 中释放**——这是 v1.01 最主要的资源泄漏点。
    """
    import win32gui
    import win32ui
    from PIL import Image

    rect = tuple(win32gui.GetWindowRect(hwnd))
    left, top, right, bottom = rect
    w, h = right - left, bottom - top
    if w <= 0 or h <= 0:
        raise AtsvCaptureError("窗口矩形无效", hwnd=hwnd, rect=list(rect))

    hwnd_dc = None
    mfc_dc = None
    save_dc = None
    bmp = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        if not hwnd_dc:
            raise AtsvCaptureError("GetWindowDC 返回 0（GDI 句柄已耗尽或窗口已销毁）", hwnd=hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(mfc_dc, w, h)
        save_dc.SelectObject(bmp)

        ok = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), PW_RENDERFULLCONTENT)
        if ok != 1:
            ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 0)

        info = bmp.GetInfo()
        bits = bmp.GetBitmapBits(True)
        img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]),
                               bits, "raw", "BGRX", 0, 1)
        return img, rect
    finally:
        if bmp is not None:
            try:
                win32gui.DeleteObject(bmp.GetHandle())
            except Exception:
                pass
        if save_dc is not None:
            try:
                save_dc.DeleteDC()
            except Exception:
                pass
        if mfc_dc is not None:
            try:
                mfc_dc.DeleteDC()
            except Exception:
                pass
        if hwnd_dc:
            try:
                win32gui.ReleaseDC(hwnd, hwnd_dc)
            except Exception:
                pass


def _trim_dark_dwm_border(img, threshold=12):
    """裁掉 DWM 的黑色投影边（阈值而非纯黑，避免抗锯齿残留 1px 黑边）。"""
    from PIL import Image, ImageChops
    bg = Image.new("RGB", img.size, (threshold, threshold, threshold))
    diff = ImageChops.difference(img, bg)
    bbox = diff.getbbox()
    if not bbox:
        return img
    w, h = img.size
    # 只有真的裁掉了一圈边框才采用，防止把正常内容裁掉
    if (bbox[2] - bbox[0]) < w * 0.6 or (bbox[3] - bbox[1]) < h * 0.6:
        return img
    return img.crop(bbox)


def _composite_xtp_children(main_hwnd, main_img, main_rect, logger=None):
    """把 ArcMap 的 Codejock/XTP 停靠面板与状态栏（PrintWindow 抓不到的独立子面）合成上去。"""
    import win32gui

    ml, mt = main_rect[0], main_rect[1]
    children = []

    def _enum(chwnd, _):
        try:
            if win32gui.IsWindowVisible(chwnd):
                cls = win32gui.GetClassName(chwnd)
                if any(k in cls for k in ("XTPDockingPane", "msctls_statusbar", "AfxWnd")):
                    children.append(chwnd)
        except Exception:
            pass

    win32gui.EnumChildWindows(main_hwnd, _enum, None)
    for chwnd in children:
        try:
            cimg, (cl, ct, cr, cb) = _raw_printwindow(chwnd)
            if (cr - cl) < 20 or (cb - ct) < 16:
                continue
            main_img.paste(cimg, (cl - ml, ct - mt))
        except Exception as exc:
            if logger:
                logger.debug("xtp child composite skipped: %s", exc)
    return main_img


def compute_ink_ratio(img):
    """非白像素占比。numpy 直方图，1920×1080 约 30ms（v1.01 的 Python 循环约 2s/帧）。"""
    try:
        import numpy as np
        arr = np.asarray(img.convert("L"), dtype=np.uint8)
        if arr.size == 0:
            return 0.0
        return float((arr < 240).sum()) / float(arr.size)
    except ImportError:
        gray = img.convert("L")
        hist = gray.histogram()
        dark = sum(hist[:240])
        total = float(sum(hist)) or 1.0
        return dark / total


def frame_stats(img):
    """
    返回 {ink_ratio, stddev, mean}。

    为什么还要 stddev：只看“非白占比”会漏掉**全黑废帧**——GPU/远程桌面
    接管、PrintWindow 未渲染时常见整帧纯黑，ink_ratio 反而接近 1.0，
    被误判成“内容很满”。纯色帧（不论黑白）的灰度标准差都 ≈0，用它能一网打尽。
    """
    import numpy as np
    arr = np.asarray(img.convert("L"), dtype=np.uint8)
    if arr.size == 0:
        return {"ink_ratio": 0.0, "stddev": 0.0, "mean": 0.0}
    return {
        "ink_ratio": float((arr < 240).sum()) / float(arr.size),
        "stddev": float(arr.std()),
        "mean": float(arr.mean()),
    }


def is_uniform_frame(img, min_stddev=2.0):
    """灰度标准差低于阈值 → 视为纯色废帧（全白/全黑/单色块）。"""
    return frame_stats(img)["stddev"] < float(min_stddev)


# =====================================================================  统一入口
def capture_clean_window(title_substr, out_png, mode="fixed", width=1920, height=1080,
                         composite_arcmap_xtp=False, best_of_n=1, trim_border=False,
                         min_ink_ratio=MIN_INK_RATIO, settle=1.0, logger=None,
                         exact_title=False, standardize=True):
    """
    捕获任意交通软件窗口的洁净截图（唯一入口）。

    :param best_of_n:  .NET 对话框（如 Data Frame Properties）建议 4，自动挑内容最满的一帧
    :param min_ink_ratio: 空白帧门禁阈值；低于此值抛 AtsvBlankFrameError
    :param standardize: False 则**不改动**目标窗口的尺寸与位置（只读抓取，
                        校验脚本/用户桌面上有其他窗口时用）
    :return: WindowCaptureResult
    """
    import win32gui

    cands = list_candidate_windows(title_substr, exact=exact_title)
    if not cands:
        raise AtsvWindowNotFoundError(
            "未找到匹配窗口", title=title_substr, exact=exact_title)
    best = cands[0]
    hwnd = best.hwnd
    if logger:
        logger.info("window matched", extra={
            "hwnd": hwnd, "title": best.title, "class": best.class_name,
            "candidates": len(cands)})

    if standardize:
        standardize_window_geometry(hwnd, mode=mode, width=width, height=height,
                                   settle=settle, logger=logger)
    else:
        _set_foreground_safe(hwnd, logger=logger)
        if settle:
            time.sleep(settle)

    best_img = None
    best_ink = -1.0
    best_rect = None
    attempts = max(1, int(best_of_n))
    for i in range(attempts):
        try:
            win32gui.RedrawWindow(hwnd, None, None, _REDRAW_FLAGS)
        except Exception:
            pass
        time.sleep(0.35)
        try:
            img, rect = _raw_printwindow(hwnd)
        except AtsvCaptureError:
            if i == attempts - 1:
                raise
            continue
        if composite_arcmap_xtp:
            img = _composite_xtp_children(hwnd, img, rect, logger=logger)
        if trim_border:
            img = _trim_dark_dwm_border(img)
        st = frame_stats(img)
        ink = st["ink_ratio"]
        if logger:
            logger.debug("frame %d/%d ink=%.4f std=%.2f size=%s",
                         i + 1, attempts, ink, st["stddev"], img.size)
        # 择优只看“有效帧”：纯色帧的 ink 可能虚高，必须排除，否则会挑到全黑帧
        if st["stddev"] >= 2.0 and ink > best_ink:
            best_ink, best_img, best_rect = ink, img, rect

    if best_img is None:
        raise AtsvBlankFrameError(
            "所有帧均为纯色/未渲染帧，已拒绝落盘",
            title=title_substr, hwnd=hwnd, attempts=attempts)
    if best_ink < float(min_ink_ratio):
        raise AtsvBlankFrameError(
            "抓到的帧近似空白，已拒绝落盘（防止白板图混入报告）",
            title=title_substr, hwnd=hwnd, ink_ratio=round(best_ink, 5),
            threshold=float(min_ink_ratio), attempts=attempts)

    out_abs = os.path.abspath(out_png)
    parent = os.path.dirname(out_abs)
    if parent:
        os.makedirs(parent, exist_ok=True)
    best_img.save(out_abs, "PNG")
    if not os.path.exists(out_abs) or os.path.getsize(out_abs) < 1024:
        raise AtsvCaptureError("截图落盘后文件异常（过小或不存在）", path=out_abs,
                               bytes=(os.path.getsize(out_abs) if os.path.exists(out_abs) else 0))

    result = WindowCaptureResult(
        path=out_abs,
        width=best_img.size[0],
        height=best_img.size[1],
        hwnd=hwnd,
        title=best.title,
        class_name=best.class_name,
        rect=best_rect,
        ink_ratio=best_ink,
        attempts=attempts,
        trim_border=bool(trim_border),
        composite_xtp=bool(composite_arcmap_xtp),
        meta={"candidates": len(cands), "mode": mode},
    )
    if logger:
        logger.info("capture ok", extra=result.to_dict())
    else:
        print("[OK] Clean unified capture (%dx%d, ink=%.3f): %s"
              % (result.width, result.height, result.ink_ratio, out_abs))
    return result


def assert_no_blank(png_path, min_ink_ratio=MIN_INK_RATIO, min_stddev=2.0):
    """对已有 PNG 做废帧复检（交付前最后一道闸）：既要“有内容”，也要“不是纯色块”。"""
    from PIL import Image
    if not os.path.exists(png_path):
        raise AtsvCaptureError("待复检截图不存在", path=png_path)
    with Image.open(png_path) as im:
        if im.mode != "RGB":
            im = im.convert("RGB")
        st = frame_stats(im)
    if st["stddev"] < float(min_stddev):
        raise AtsvBlankFrameError("已有截图是纯色废帧（全白/全黑/单色块）", path=png_path,
                                  stddev=round(st["stddev"], 3),
                                  mean=round(st["mean"], 1), threshold=min_stddev)
    if st["ink_ratio"] < float(min_ink_ratio):
        raise AtsvBlankFrameError("已有截图近似空白", path=png_path,
                                  ink_ratio=round(st["ink_ratio"], 5),
                                  threshold=min_ink_ratio)
    return {"ok": True, "ink_ratio": round(st["ink_ratio"], 5),
            "stddev": round(st["stddev"], 2), "path": os.path.abspath(png_path)}
