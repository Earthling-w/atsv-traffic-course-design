# -*- coding: utf-8 -*-
"""
core/transcad_com_watchdog.py  (Python 3.8+, v1.02.1)

把前两周实机摸索出的 TransCAD 6.0 COM 约束固化成代码，避免每次重踩：

  1. ProgID 只用 `TransCAD.AutomationServer`；`TransCAD.Application` 在注册表里不存在。
  2. `Dispatch` 起的是**无窗口**自动化实例，要 GUI 截图必须另行
     `subprocess.Popen([tcw.exe, map])` 起可见窗口（见 launch_visible_transcad_for_capture）。
  3. 宏内报错会弹标题为 `Note` 的 `#32770` 对话框并**静默挂死**，必须带看门狗。
  4. `SetMatrixValue` 只接受**字符串**行/列 ID，传数字必报 `Parameter 2 wrong type`。
  5. 每次编译宏都要用**全新** BMP_SVR 库副本，就地重编会损坏宏注册。
  6. `TCB Init` 之前必须先 `SetDefaultOutputPath(work_dir + "\\")`。

与 Gemini 反馈版的差异（均为实测会出事的点，不是风格偏好）：
  - 弹窗看门狗按**进程归属**过滤：只关 tcw.exe 自己的 #32770，不再盲目关闭
    任何标题含 "Note" 的对话框（否则会误关记事本、Office 的提示框）。
  - 超时不假装干净：worker 线程仍在跑，会显式 warning 并写进异常上下文，
    调用方知道"COM 那一侧可能还活着"，不会误以为可以立刻重试。
  - 异常继承 atsv_errors 的 AtsvAutomation*，保留错误码契约（ATSV-60xx），
    pipeline 的 manifest 与 CLI 退出码映射才不会漏。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

try:  # 包内导入
    from .atsv_errors import (
        AtsvAutomationError, AtsvAutomationModalError, AtsvAutomationTimeoutError,
    )
except ImportError:  # 直接执行
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from core.atsv_errors import (
        AtsvAutomationError, AtsvAutomationModalError, AtsvAutomationTimeoutError,
    )

DEFAULT_PROGID = "TransCAD.AutomationServer"
DIALOG_CLASS = "#32770"
DIALOG_TITLE = "Note"
_ACCEPT_BUTTON_TEXT = ("ok", "确定", "是", "yes")


def _tcw_pids():
    """快照当前 tcw.exe 的 PID 集合；拿不到就返回空集（调用方降级为标题匹配 + 警告）。"""
    if not sys.platform.startswith("win"):
        return set()
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq tcw.exe", "/FO", "CSV", "/NH"],
            capture_output=True, timeout=10)
        text = (out.stdout or b"").decode("utf-8", "ignore")
    except (OSError, subprocess.SubprocessError):
        return set()
    pids = set()
    for line in text.splitlines():
        parts = [p.strip().strip('"') for p in line.split('","')]
        for p in parts:
            if p.isdigit():
                pids.add(int(p))
    return pids


class _ModalWatch(object):
    """后台轮询 #32770；命中即取消息文本并关闭，把信息留在 info 里。"""

    def __init__(self, target_pids=None, class_name=DIALOG_CLASS, title=DIALOG_TITLE):
        self.target_pids = set(target_pids or ())
        self.class_name = class_name
        self.title = title
        self.info = {"detected": False, "title": "", "message": "", "filter": ""}
        self._stop = threading.Event()
        self._thr = None

    def start(self):
        if not sys.platform.startswith("win"):
            return self
        self._thr = threading.Thread(target=self._loop, daemon=True)
        self._thr.start()
        return self

    def stop(self):
        self._stop.set()
        if self._thr is not None:
            self._thr.join(timeout=1.5)

    def _loop(self):
        import win32con
        import win32gui
        import win32process

        while not self._stop.is_set():
            hits = []

            def _cb(hwnd, _):
                try:
                    if not win32gui.IsWindowVisible(hwnd):
                        return
                    if win32gui.GetClassName(hwnd) != self.class_name:
                        return
                    if self.title.lower() not in win32gui.GetWindowText(hwnd).lower():
                        return
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    if self.target_pids and pid not in self.target_pids:
                        return
                    hits.append((hwnd, win32gui.GetWindowText(hwnd), pid))
                except Exception:
                    pass

            try:
                win32gui.EnumWindows(_cb, None)
            except Exception:
                pass

            if hits:
                hwnd, title, pid = hits[0]
                texts = []

                def _child(chwnd, _):
                    try:
                        t = win32gui.GetWindowText(chwnd).strip()
                        if t and t.lower() not in _ACCEPT_BUTTON_TEXT and t.lower() not in ("cancel", "取消"):
                            texts.append(t)
                    except Exception:
                        pass

                try:
                    win32gui.EnumChildWindows(hwnd, _child, None)
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                except Exception:
                    pass

                self.info.update({
                    "detected": True,
                    "title": title,
                    "message": " | ".join(texts) or "(No dialog text captured)",
                    "filter": "pid:%s" % pid if self.target_pids else "title-only(no pid filter)",
                })
                return
            self._stop.wait(0.35)


class TransCADServerSession(object):
    """
    安全包裹 TransCAD.AutomationServer，提供看门狗与硬超时。

    用法：
        with TransCADServerSession(work_dir, timeout_s=120) as s:
            s.call("SetDefaultOutputPath", s.work_dir)      # 已被 __enter__ 做过
            s.run_ui_macro_guarded("Run_Week2_HXL_TransCAD60_Fixed", uibase, arg)
    """

    def __init__(self, work_dir, progid=DEFAULT_PROGID, timeout_s=120,
                 watch_dialogs=True, logger=None):
        self.work_dir = os.path.abspath(work_dir)
        if not self.work_dir.endswith("\\"):
            self.work_dir += "\\"
        self.progid = progid
        self.timeout_s = int(timeout_s)
        self.watch_dialogs = bool(watch_dialogs)
        self.logger = logger
        self.srv = None
        self._pids = set()

    # ---------------------------------------------------------------- 生命周期
    def __enter__(self):
        import win32com.client
        self._pids = _tcw_pids()
        try:
            self.srv = win32com.client.Dispatch(self.progid)
        except Exception as exc:
            raise AtsvAutomationError(
                "无法通过 COM 连接 TransCAD（ProgID=%s）；确认 TransCAD 已由人工启动并激活许可"
                % self.progid, progid=self.progid, error=str(exc))
        # 规则 6：TCB Init 之前必须先设默认输出路径
        try:
            self.srv.Function("SetDefaultOutputPath", self.work_dir)
        except Exception as exc:
            raise AtsvAutomationError(
                "SetDefaultOutputPath 失败；缺这一步后续 TCB 操作会报 "
                "GetDefaultOutputPath returned an error", work_dir=self.work_dir,
                error=str(exc))
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # 只丢引用，不强杀进程：TransCAD 是用户手工启的，杀进程会丢未保存数据
        self.srv = None
        return False

    # ---------------------------------------------------------------- 调用
    def call(self, func_name, *args):
        """调 GISDK 函数（短调用，不带看门狗）。"""
        if self.srv is None:
            raise AtsvAutomationError("session 未启动", func=func_name)
        return self.srv.Function(func_name, *args)

    def set_matrix_value(self, matrix_currency, row_id, col_id, value):
        """规则 4：行/列 ID 必须是字符串，否则 TransCAD 报 Parameter 2 wrong type。"""
        return self.call("SetMatrixValue", matrix_currency, str(row_id), str(col_id), float(value))

    def prepare_fresh_uibase(self, src_uibase_dir):
        """规则 5：编译前克隆一份全新 BMP_SVR 家族，避免就地重编损坏宏注册。"""
        src_uibase_dir = os.path.abspath(src_uibase_dir)
        if not os.path.isdir(src_uibase_dir):
            raise AtsvAutomationError("uibase 源目录不存在", path=src_uibase_dir)
        tmp_dir = tempfile.mkdtemp(prefix="tc_uibase_")
        dst = os.path.join(tmp_dir, os.path.basename(src_uibase_dir.rstrip("\\/")))
        shutil.copytree(src_uibase_dir, dst)
        if self.logger:
            self.logger.info("fresh uibase cloned -> %s", dst)
        return dst

    def run_ui_macro_guarded(self, macro_name, uibase_path, single_arg):
        """带弹窗看门狗 + 硬超时地跑 RunUIMacro（规则 3）。"""
        if self.srv is None:
            raise AtsvAutomationError("session 未启动", macro=macro_name)

        box = {"done": False, "ret": None, "err": None}
        watch = _ModalWatch(target_pids=self._pids) if self.watch_dialogs else None
        if watch is not None:
            if not self._pids and self.logger:
                self.logger.warning(
                    "未能取到 tcw.exe 的 PID，弹窗看门狗退化为按标题匹配（可能误关他人对话框）")
            watch.start()

        def _worker():
            try:
                box["ret"] = self.srv.RunUIMacro(macro_name, uibase_path, single_arg)
            except Exception as exc:
                box["err"] = exc
            finally:
                box["done"] = True

        wt = threading.Thread(target=_worker, daemon=True)
        wt.start()
        wt.join(timeout=self.timeout_s)

        if watch is not None:
            watch.stop()
            if watch.info["detected"]:
                raise AtsvAutomationModalError(
                    "TransCAD 弹出模态框阻塞了宏 '%s'：%s"
                    % (macro_name, watch.info["message"]),
                    macro=macro_name, dialog_title=watch.info["title"],
                    dialog_filter=watch.info["filter"])

        if not box["done"]:
            # 这里必须诚实：线程还在跑，COM 侧可能仍在执行，立刻重试会踩到同一状态
            if self.logger:
                self.logger.warning(
                    "macro '%s' 超时 %ss，后台线程仍在运行；请人工确认 TransCAD 状态后再重试",
                    macro_name, self.timeout_s)
            raise AtsvAutomationTimeoutError(
                "TransCAD 宏 '%s' 超过 %ss 未返回（后台线程仍在运行，不要立即重试）"
                % (macro_name, self.timeout_s),
                macro=macro_name, timeout_s=self.timeout_s)

        if box["err"] is not None:
            raise AtsvAutomationError(
                "TransCAD 宏 '%s' 抛异常" % macro_name, macro=macro_name,
                error=str(box["err"]))
        return box["ret"]


def launch_visible_transcad_for_capture(tcw_exe, map_path=None, wait_s=0.0):
    """
    规则 2：COM Dispatch 是无窗口实例，PrintWindow 截图抓不到东西，
    必须用 Popen 起一个可见窗口。返回 Popen，调用方负责后续关闭。
    """
    if not os.path.exists(tcw_exe):
        raise AtsvAutomationError("TransCAD 可执行文件不存在", exe=tcw_exe)
    args = [tcw_exe]
    if map_path:
        if not os.path.exists(map_path):
            raise AtsvAutomationError("地图文件不存在", path=map_path)
        args.append(os.path.abspath(map_path))
    proc = subprocess.Popen(args)
    if wait_s:
        time.sleep(float(wait_s))
    return proc


__all__ = [
    "DEFAULT_PROGID", "TransCADServerSession", "launch_visible_transcad_for_capture",
    "AtsvAutomationError", "AtsvAutomationModalError", "AtsvAutomationTimeoutError",
]
