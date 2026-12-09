# -*- coding: utf-8 -*-
"""
core/atsv_config.py  (Python 3.8+)

machine_env_profile.json 的**唯一**加载入口：加载 → schema 校验 → 语义校验 → 路径探测 → 派生常量。

设计要点（对应第 1 周踩过的坑）：
  1. 拒绝“静默缺省”。任何必需字段缺失都抛 AtsvProfileSchemaError 并指出 JSON 路径，
     不允许 get(key, 默认值) 把配置错误掩盖成运行期怪现象。
  2. 语义校验不只看类型，还看自洽性：bbox 必须 min<max；声明面积不得大于 bbox 面积；
     BPR 参数必须为正；窗口固定尺寸必须为正整数。
  3. 路径探测与加载分离。加载永远成功（配置是真相源），探测结果单独返回，
     由 preflight 决定是否致命——因为 Chrome/TransCAD 不在本机时报告链路仍应可用。
  4. 与旧 config/env_paths.json 的冲突显式告警，不静默合并。
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple

from .atsv_errors import AtsvConfigError, AtsvProfileSchemaError

PROFILE_VERSION_SUPPORTED = ("1.01", "1.02")

_REQUIRED_TOP = ("student", "machine_paths", "spatial_standards", "window_capture_policy", "report_format_policy")
_REQUIRED_STUDENT = ("name_en", "name_cn", "student_id", "class_id", "file_prefix", "university_en")
_REQUIRED_PATHS = ("arcgis_exe", "transcad_exe", "vissim_exe")
_REQUIRED_SPATIAL = ("crs_name", "epsg", "hxl_area_m2", "hxl_bbox_utm49n", "road_standards", "bpr_defaults")


def _dotted(d, path, default=None):
    cur = d
    for seg in path.split("."):
        if not isinstance(cur, dict) or seg not in cur:
            return default
        cur = cur[seg]
    return cur


def _which(cmd):
    try:
        from shutil import which
        return which(cmd)
    except Exception:
        return None


def _default_legacy_path():
    return os.path.normpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), os.pardir, "config", "env_paths.json"))


def _load_legacy_paths(legacy_path=None) -> Dict[str, Any]:
    """读取旧 env_paths.json（扁平结构）；不存在或损坏则返回空字典，绝不抛异常。"""
    path = os.path.normpath(os.path.abspath(legacy_path or _default_legacy_path()))
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


class AtsvProfile(object):
    """machine_env_profile.json 的只读视图 + 派生常量。"""

    def __init__(self, data, source_path=None):
        self.data = data
        self.source_path = source_path
        self._validate()

    # ------------------------------------------------------------ 校验
    def _validate(self):
        d = self.data

        if not isinstance(d, dict):
            raise AtsvProfileSchemaError("profile 根节点必须是 JSON 对象", source=self.source_path)

        missing = [k for k in _REQUIRED_TOP if k not in d]
        if missing:
            raise AtsvProfileSchemaError(
                "缺少顶层必需节点", missing=missing, source=self.source_path)

        ver = d.get("profile_version")
        if ver is not None and str(ver) not in PROFILE_VERSION_SUPPORTED:
            raise AtsvProfileSchemaError(
                "profile_version 不受支持", found=ver, supported=list(PROFILE_VERSION_SUPPORTED))

        self._validate_student()
        self._validate_paths()
        self._validate_spatial()
        self._validate_window()
        self._validate_report()

    def _validate_student(self):
        stu = self.data["student"]
        if not isinstance(stu, dict):
            raise AtsvProfileSchemaError("student 必须是对象")
        missing = [k for k in _REQUIRED_STUDENT if not str(stu.get(k, "")).strip()]
        if missing:
            raise AtsvProfileSchemaError("student 缺少必需字段或为空", missing=missing)
        sid = str(stu["student_id"]).strip()
        if not sid.isdigit() or len(sid) < 6:
            raise AtsvProfileSchemaError("student_id 必须是至少 6 位纯数字", found=sid)
        # file_prefix 必须能反推出 id 后两位，防止模板/文件名与学号错配
        tail = str(stu.get("id_tail_2digit", sid[-2:])).strip()
        if tail != sid[-2:]:
            raise AtsvProfileSchemaError(
                "id_tail_2digit 与 student_id 后两位不一致", tail=tail, student_id=sid)
        prefix = str(stu["file_prefix"]).strip()
        if tail not in prefix:
            raise AtsvProfileSchemaError(
                "file_prefix 未包含学号后两位，交付文件名将无法溯源", prefix=prefix, tail=tail)

    def _validate_paths(self):
        mp = self.data["machine_paths"]
        if not isinstance(mp, dict):
            raise AtsvProfileSchemaError("machine_paths 必须是对象")
        missing = [k for k in _REQUIRED_PATHS if not str(mp.get(k, "")).strip()]
        if missing:
            raise AtsvProfileSchemaError("machine_paths 缺少软件主程序路径", missing=missing)
        for k, v in mp.items():
            if not isinstance(v, str) or not v.strip():
                raise AtsvProfileSchemaError("machine_paths 的值必须是非空字符串", key=k, value=v)

    def _validate_spatial(self):
        sp = self.data["spatial_standards"]
        if not isinstance(sp, dict):
            raise AtsvProfileSchemaError("spatial_standards 必须是对象")
        missing = [k for k in _REQUIRED_SPATIAL if k not in sp]
        if missing:
            raise AtsvProfileSchemaError("spatial_standards 缺字段", missing=missing)

        epsg = sp["epsg"]
        if not isinstance(epsg, int) or epsg <= 0:
            raise AtsvProfileSchemaError("epsg 必须是正整数", found=epsg)

        bbox = sp["hxl_bbox_utm49n"]
        if not (isinstance(bbox, (list, tuple)) and len(bbox) == 4
                and all(isinstance(x, (int, float)) for x in bbox)):
            raise AtsvProfileSchemaError("hxl_bbox_utm49n 必须是 4 个数字 [minx,miny,maxx,maxy]", found=bbox)
        minx, miny, maxx, maxy = [float(x) for x in bbox]
        if not (minx < maxx and miny < maxy):
            raise AtsvProfileSchemaError(
                "hxl_bbox_utm49n 必须满足 minx<maxx 且 miny<maxy", bbox=list(bbox))

        area = float(sp["hxl_area_m2"])
        bbox_area = (maxx - minx) * (maxy - miny)
        if area <= 0:
            raise AtsvProfileSchemaError("hxl_area_m2 必须为正", found=area)
        if area > bbox_area * 1.001:
            raise AtsvProfileSchemaError(
                "hxl_area_m2 大于 bbox 外包面积，坐标与面积不自洽",
                area=area, bbox_area=round(bbox_area, 2))

        rs = sp["road_standards"]
        if not isinstance(rs, dict) or not rs:
            raise AtsvProfileSchemaError("road_standards 必须是非空对象")
        for name, spec in rs.items():
            if not isinstance(spec, dict):
                raise AtsvProfileSchemaError("road_standards 项必须是对象", road_class=name)
            cap = spec.get("cap_per_lane")
            spd = spec.get("speed_kmh")
            if not isinstance(cap, (int, float)) or cap <= 0:
                raise AtsvProfileSchemaError("cap_per_lane 必须为正数", road_class=name, found=cap)
            if not isinstance(spd, (int, float)) or spd <= 0:
                raise AtsvProfileSchemaError("speed_kmh 必须为正数", road_class=name, found=spd)

        bpr = sp["bpr_defaults"]
        alpha, beta = bpr.get("alpha"), bpr.get("beta")
        if not isinstance(alpha, (int, float)) or alpha <= 0:
            raise AtsvProfileSchemaError("bpr alpha 必须为正数", found=alpha)
        if not isinstance(beta, (int, float)) or beta <= 0:
            raise AtsvProfileSchemaError("bpr beta 必须为正数", found=beta)

    def _validate_window(self):
        w = self.data["window_capture_policy"]
        if not isinstance(w, dict):
            raise AtsvProfileSchemaError("window_capture_policy 必须是对象")
        for k in ("fixed_width", "fixed_height"):
            v = w.get(k)
            if not isinstance(v, int) or v <= 0:
                raise AtsvProfileSchemaError("窗口尺寸必须是正整数", key=k, found=v)
        mode = w.get("mode", "")
        if "maximized" not in str(mode) and "fixed" not in str(mode):
            raise AtsvProfileSchemaError(
                "窗口模式必须是 fixed / maximized 的统一规范", found=mode)

    def _validate_report(self):
        r = self.data["report_format_policy"]
        if not isinstance(r, dict):
            raise AtsvProfileSchemaError("report_format_policy 必须是对象")
        for k in ("font_family", "page_size", "table_style"):
            if not str(r.get(k, "")).strip():
                raise AtsvProfileSchemaError("report_format_policy 缺字段", key=k)
        if r.get("page_size") != "A4":
            raise AtsvProfileSchemaError("母版页型必须为 A4", found=r.get("page_size"))
        pt = r.get("body_pt")
        if not isinstance(pt, (int, float)) or not (6 <= pt <= 24):
            raise AtsvProfileSchemaError("body_pt 超出合理区间 6-24", found=pt)
        ls = r.get("line_spacing")
        if not isinstance(ls, (int, float)) or not (1.0 <= ls <= 3.0):
            raise AtsvProfileSchemaError("line_spacing 超出合理区间 1.0-3.0", found=ls)
        if not isinstance(r.get("margin_inches"), (int, float)):
            raise AtsvProfileSchemaError("margin_inches 必须是数字", found=r.get("margin_inches"))

    # ------------------------------------------------------------ 派生视图
    @property
    def student(self):
        return self.data["student"]

    @property
    def file_prefix(self):
        return self.student["file_prefix"]

    @property
    def name_en(self):
        return self.student["name_en"]

    @property
    def student_id(self):
        return self.student["student_id"]

    @property
    def machine_paths(self):
        return self.data["machine_paths"]

    @property
    def spatial(self):
        return self.data["spatial_standards"]

    @property
    def epsg(self):
        return int(self.spatial["epsg"])

    @property
    def bbox(self):
        return [float(x) for x in self.spatial["hxl_bbox_utm49n"]]

    @property
    def area_m2(self):
        return float(self.spatial["hxl_area_m2"])

    @property
    def window_policy(self):
        return self.data["window_capture_policy"]

    @property
    def report_policy(self):
        return self.data["report_format_policy"]

    @property
    def capture_api(self):
        return str(self.window_policy.get("capture_api", "PrintWindow_PW_RENDERFULLCONTENT"))

    @property
    def best_of_n(self):
        return int(self.window_policy.get("best_of_n", 4))

    @property
    def max_docx_mb(self):
        return float(self.report_policy.get("max_docx_mb", 4.4))

    # ---- 软件自动化参数（v1.02 新增，固化 TransCAD COM 实机约束）
    @property
    def software_automation(self) -> Dict[str, Any]:
        """软件自动化参数块；老 profile 没有该块时返回空 dict（不致命）。"""
        val = self.data.get("software_automation")
        return val if isinstance(val, dict) else {}

    @property
    def transcad_com_progid(self) -> str:
        # 实机核实：TransCAD.Application 不存在，真实 ProgID 是 AutomationServer。
        return str(self.software_automation.get("transcad_com_progid", "TransCAD.AutomationServer"))

    @property
    def transcad_com_timeout_s(self) -> int:
        return int(self.software_automation.get("transcad_com_timeout_s", 120))

    def table_note_prefixes(self):
        """表注前缀白名单；缺省用 report_delivery_core 的内置表。"""
        val = self.report_policy.get("table_note_prefixes")
        return tuple(val) if val else None

    def probe_paths(self) -> Dict[str, Dict[str, Any]]:
        """
        探测 machine_paths 中每个路径是否存在。
        返回 {key: {"path":…, "exists": bool, "kind": "file"/"dir"/"command"/"missing"/"invalid"}}。
        不抛异常——由 preflight 依据必需集合决定致命性。

        坑（第 1 周踩过）：早期实现用 "值里含空格且不存在 → 当成命令行"，
        结果 "C:\\Program Files\\TransCAD 6.0\\tcw.exe" 这种带空格的**真实路径**
        被误判为 command 且 exists=True，preflight 全绿却是假绿。
        现在显式区分：带路径分隔符或带可执行扩展名 → 必须按路径探测。
        """
        out = {}
        for k, v in self.machine_paths.items():
            if not isinstance(v, str) or not v.strip():
                out[k] = {"path": v, "exists": False, "kind": "invalid"}
                continue
            raw = v.strip()
            has_sep = ("\\" in raw) or ("/" in raw)
            ext = os.path.splitext(raw)[1].lower()
            pathish = has_sep or ext in (".exe", ".bat", ".cmd", ".com", ".py", ".dll")
            if not pathish:
                # 形如 "py -3.8" 的命令行：用 which 判断首个子命令是否可解析
                cmd = raw.split()[0]
                out[k] = {"path": raw, "exists": _which(cmd) is not None, "kind": "command"}
                continue
            exists = os.path.exists(raw)
            kind = "missing"
            if exists:
                kind = "dir" if os.path.isdir(raw) else "file"
            out[k] = {"path": raw, "exists": exists, "kind": kind}
        return out

    def missing_programs(self, keys=None) -> List[str]:
        probe = self.probe_paths()
        keys = keys or [k for k in probe if k.endswith("_exe")]
        return [k for k in keys if not probe.get(k, {}).get("exists")]

    def resolve_paths(self, legacy_path=None) -> Dict[str, Dict[str, Any]]:
        """
        解析每个软件的真实可用路径，带来源标记：
          provenance = "profile"        profile 声明路径直接存在
                     | "legacy_fallback" profile 不存在，但 config/env_paths.json 里有同名可执行文件且存在
                     | "missing"         两边都没有
        这样既不篡改用户交付的 profile，又不会让 preflight 假绿或假红。
        """
        probe = self.probe_paths()
        legacy = _load_legacy_paths(legacy_path)
        legacy_by_base = {}
        for lk, lv in legacy.items():
            if isinstance(lv, str) and lv.lower().endswith(".exe"):
                legacy_by_base.setdefault(os.path.basename(lv).lower(), (lk, lv))

        resolved = {}
        for key, info in probe.items():
            entry = dict(info)
            entry["provenance"] = "profile" if info["exists"] else "missing"
            if info["exists"]:
                resolved[key] = entry
                continue
            if not str(key).endswith("_exe"):
                resolved[key] = entry
                continue
            base = os.path.basename(str(info["path"]).replace("/", "\\")).lower()
            cand = legacy_by_base.get(base)
            if cand and os.path.exists(cand[1]):
                entry.update({
                    "path": cand[1],
                    "exists": True,
                    "kind": "file",
                    "provenance": "legacy_fallback",
                    "legacy_key": cand[0],
                })
            resolved[key] = entry
        return resolved

    def resolve_program(self, key, legacy_path=None):
        """返回单个软件的可用路径，找不到抛 AtsvPathProbeError。"""
        from .atsv_errors import AtsvPathProbeError
        entry = self.resolve_paths(legacy_path).get(key)
        if not entry or not entry.get("exists"):
            raise AtsvPathProbeError("软件路径无法解析", key=key,
                                     declared=(entry or {}).get("path"))
        return entry["path"]

    def check_env_paths_conflict(self, legacy_path=None) -> Optional[Dict[str, Any]]:
        """
        检测旧 config/env_paths.json 与新 profile 声明**同一个可执行文件**但目录不同。
        严格判定三条，避免误报（首版曾把 "transcad_preferred_channel": "com" 当成路径冲突）：
          1. legacy 值必须是字符串且以 .exe 结尾（真可执行文件）；
          2. 与 profile 值的 basename 完全相同（同一个程序）；
          3. 规范化后完整路径不同（Windows 大小写不敏感，用 normcase 比较）。
        返回冲突描述，无冲突返回 None。仅告警，不阻断。

        若 profile 已声明 `legacy_env_paths_deprecated: true`（v1.02 起把
        env_paths.json 降级为历史留档），则跳过比对：此时两套配置并存是**故意的**，
        再报冲突就是噪音，会把真正的告警淹掉。
        """
        if self.data.get("legacy_env_paths_deprecated") is True:
            return None
        legacy = _load_legacy_paths(legacy_path)
        if not legacy:
            return None

        conflicts = {}
        for key, val in self.machine_paths.items():
            if not str(key).endswith("_exe"):
                continue
            if not isinstance(val, str) or not val.lower().endswith(".exe"):
                continue
            base = os.path.basename(val.replace("/", "\\")).lower()
            for lk, lv in legacy.items():
                if not isinstance(lv, str) or not lv.lower().endswith(".exe"):
                    continue
                if os.path.basename(lv.replace("/", "\\")).lower() != base:
                    continue
                if os.path.normcase(os.path.abspath(lv)) != os.path.normcase(os.path.abspath(val)):
                    conflicts[key] = {
                        "profile": val,
                        "profile_exists": os.path.exists(val),
                        "legacy_key": lk,
                        "legacy": lv,
                        "legacy_exists": os.path.exists(lv),
                    }
                break
        return conflicts or None

    def describe(self) -> str:
        stu = self.student
        return "%s (%s) | EPSG:%s | %s | A4/%s %.1fpt/%.2fx | max %.1fMB" % (
            stu["name_en"], stu["student_id"], self.epsg,
            self.spatial["crs_name"],
            self.report_policy["font_family"], float(self.report_policy["body_pt"]),
            float(self.report_policy["line_spacing"]), self.max_docx_mb)


def load_profile(path=None):
    """加载并校验 profile。失败抛 AtsvProfileSchemaError / AtsvConfigError。"""
    if path is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            os.pardir, "config", "machine_env_profile.json")
    path = os.path.normpath(os.path.abspath(path))
    if not os.path.exists(path):
        raise AtsvConfigError("machine_env_profile.json 不存在", path=path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except ValueError as exc:
        raise AtsvConfigError("machine_env_profile.json 不是合法 JSON", path=path, detail=str(exc))
    except OSError as exc:
        raise AtsvConfigError("machine_env_profile.json 读取失败", path=path, detail=str(exc))
    return AtsvProfile(data, source_path=path)


def default_paths(root=None) -> Dict[str, str]:
    """项目内标准资源路径的派生集合，避免各脚本各自拼路径。"""
    root = os.path.normpath(os.path.abspath(root or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), os.pardir)))
    return {
        "root": root,
        "config": os.path.join(root, "config", "machine_env_profile.json"),
        "template": os.path.join(root, "templates", "CHD_Report_Master_Template.docx"),
        "knowledge_db": os.path.join(root, "knowledge", "known_pitfalls.json"),
        "knowledge_md": os.path.join(root, "knowledge", "KNOWN_PITFALLS.md"),
        "output": os.path.join(root, "output"),
        "logs": os.path.join(root, "logs"),
        "captures": os.path.join(root, "transcad_captures"),
    }


__all__ = ["AtsvProfile", "load_profile", "default_paths", "PROFILE_VERSION_SUPPORTED"]
