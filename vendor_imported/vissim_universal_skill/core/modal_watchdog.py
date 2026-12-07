# -*- coding: utf-8 -*-
"""
core.modal_watchdog — 通用后台模态弹窗看门狗（与具体软件无关）。

在后台守护线程中周期性枚举指定 Win32 窗口类名，并按策略关闭（WM_CLOSE）或点击其取消/确认按钮，
用于解决全屏模态窗口堵死 Ribbon 点击、或残留弹窗阻塞下一轮批处理的问题。

适配层只需传入本软件的窗口类名列表即可复用，例如：
    ModalWatchdog(window_classes=["TfrmSimErrorMemoWnd"], interval=0.5).start()
"""
import threading
import time
from typing import Any, Dict, List, Optional, Sequence

from core import win32_core


class ModalWatchdog:
    """后台模态窗口看门狗基类（纯标准库 threading + ctypes，无第三方依赖）。"""

    def __init__(
        self,
        window_classes: Sequence[str],
        interval: float = 0.5,
        dry_run: bool = False,
        button_hints: Optional[Sequence[str]] = None,
    ) -> None:
        self.window_classes = list(window_classes)
        self.interval = float(interval)
        self.dry_run = dry_run or (not win32_core.IS_WINDOWS)
        self.button_hints = list(button_hints or [])
        self.closed_count = 0
        self._stop = False
        self._thread = None  # type: Optional[threading.Thread]

    def _handle_window(self, hwnd: int) -> None:
        """默认策略：若配置了按钮关键词则优先异步点击，否则直接 WM_CLOSE。"""
        if self.button_hints:
            btns = win32_core.find_child_controls(
                hwnd, class_hints=["Button", "TButton"], text_hints=self.button_hints, visible_only=True
            )
            if btns:
                win32_core.user32.PostMessageW(int(btns[0]["hwnd"]), win32_core.BM_CLICK, 0, 0)
                self.closed_count += 1
                return
        win32_core.close_window(hwnd)
        self.closed_count += 1

    def _loop(self) -> None:
        while not self._stop:
            if not self.dry_run:
                for cls in self.window_classes:
                    for w in win32_core.find_windows(class_substr=cls, visible_only=True):
                        self._handle_window(int(w["hwnd"]))
            time.sleep(self.interval)

    def start(self) -> "ModalWatchdog":
        self._stop = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> int:
        """停止守护线程并返回累计关闭的模态窗口数量。"""
        self._stop = True
        if self._thread is not None:
            self._thread.join(timeout=1.5)
        return self.closed_count

    def status(self) -> Dict[str, Any]:
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "closed_count": int(self.closed_count),
            "window_classes": list(self.window_classes),
            "interval": self.interval,
        }
