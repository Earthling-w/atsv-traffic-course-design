# -*- coding: utf-8 -*-
"""
core.state_machine — 通用断点续跑状态机（与具体软件无关）。

把“哪些场景已完成”持久化到 JSON 检查点，支持中断后从已完成步骤继续，避免整批重跑。
"""
import json
import os
import time
from typing import Any, Dict, List, Optional


class CheckpointState:
    """基于 JSON 文件的断点续跑状态机。"""

    def __init__(self, state_path: str, resume: bool = True) -> None:
        self.state_path = os.path.abspath(state_path)
        self.state: Dict[str, Any] = self._load() if resume else self._empty()
        self.state.setdefault("started_at", time.strftime("%Y-%m-%d %H:%M:%S"))
        self.state["last_seen_at"] = time.strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _empty() -> Dict[str, Any]:
        return {"completed_steps": {}, "failed_steps": {}}

    def _load(self) -> Dict[str, Any]:
        if os.path.isfile(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data.setdefault("completed_steps", {})
                data.setdefault("failed_steps", {})
                return data
            except Exception:
                return self._empty()
        return self._empty()

    def save(self) -> None:
        parent = os.path.dirname(self.state_path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        self.state["last_saved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2, ensure_ascii=False)

    def is_done(self, step_id: str) -> bool:
        return self.state["completed_steps"].get(step_id) == "done"

    def mark_done(self, step_id: str, detail: Optional[Dict[str, Any]] = None) -> None:
        self.state["completed_steps"][step_id] = "done"
        if detail:
            self.state.setdefault("details", {})[step_id] = detail
        self.save()

    def mark_failed(self, step_id: str, reason: str) -> None:
        self.state["failed_steps"][step_id] = {"reason": str(reason), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.save()

    def summary(self) -> Dict[str, Any]:
        return {
            "completed": len(self.state["completed_steps"]),
            "failed": len(self.state["failed_steps"]),
            "state_path": self.state_path,
        }


def load_state(state_path: str) -> Dict[str, Any]:
    """兼容旧调用：直接读取 JSON 状态字典。"""
    if os.path.isfile(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return CheckpointState._empty()
    return CheckpointState._empty()


def save_state(state_path: str, state: Dict[str, Any]) -> None:
    parent = os.path.dirname(state_path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
