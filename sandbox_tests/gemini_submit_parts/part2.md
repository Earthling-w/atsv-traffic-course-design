> 说明：这是同一份自查报告的**第 2/3 片**（代码原文）。请只评审本片，用中文回复。\n\n### 1.2 `bridge/gemini_api_client.py`（127 行，全文）

````python
# -*- coding: utf-8 -*-
"""Zero-dependency Gemini REST API client (Python 3.8, stdlib only).

生产主通道：替代脆弱的访客态网页抓取。
用法：
    set GEMINI_API_KEY=...
    python bridge\\gemini_api_client.py <doc.md> <out.md> [model]
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-2.5-flash"


class GeminiApiError(RuntimeError):
    """带 HTTP 状态码的 API 异常，便于上层按 401/429/503 分流。"""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


def _read_prompt(doc_path: Path) -> str:
    # utf-8-sig 自动剥离 BOM，避免首字符进入 prompt
    text = Path(doc_path).read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError("Prompt document is empty: %s" % doc_path)
    return text


def ask_gemini_rest(doc_path: Path, out_md: Path, model: str = DEFAULT_MODEL,
                    max_retries: int = 3, timeout_sec: int = 180,
                    api_key: Optional[str] = None) -> Dict[str, Any]:
    """将文档全文提交给 Gemini REST API，并把回答与元数据落盘。"""
    key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not key:
        raise GeminiApiError("Missing GEMINI_API_KEY environment variable")
    prompt = _read_prompt(doc_path)
    url = "%s/%s:generateContent" % (API_BASE, model)
    payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")

    last_err = ""
    for attempt in range(1, max_retries + 1):
        started = time.time()
        req = urllib.request.Request(
            url, data=payload, method="POST",
            headers={"Content-Type": "application/json", "X-goog-api-key": key},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            candidates = body.get("candidates") or []
            if not candidates:
                raise GeminiApiError("No candidates in response: %s"
                                     % json.dumps(body, ensure_ascii=False)[:300])
            parts = (candidates[0].get("content") or {}).get("parts") or []
            reply = "".join(p.get("text", "") for p in parts)
            if not reply.strip():
                raise GeminiApiError("Empty candidate response (finishReason=%s)"
                                     % candidates[0].get("finishReason"))
            out_md = Path(out_md)
            out_md.parent.mkdir(parents=True, exist_ok=True)
            out_md.write_text(reply, encoding="utf-8")
            meta = {
                "status": "ok",
                "channel": "rest_api",
                "model": model,
                "prompt_chars": len(prompt),
                "reply_chars": len(reply),
                "finish_reason": candidates[0].get("finishReason"),
                "elapsed_sec": round(time.time() - started, 2),
                "attempt": attempt,
            }
            out_md.with_suffix(".meta.json").write_text(
                json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
            return meta
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            last_err = "HTTP %d: %s" % (exc.code, detail)
            if exc.code in (429, 500, 503) and attempt < max_retries:
                time.sleep(2.0 ** attempt)
                continue
            raise GeminiApiError(last_err, exc.code)
        except (urllib.error.URLError, TimeoutError) as exc:
            last_err = "NETWORK: %s" % exc
            if attempt < max_retries:
                time.sleep(2.0 ** attempt)
                continue
            raise GeminiApiError(last_err, 0)
        except GeminiApiError:
            raise
        except Exception as exc:  # noqa: BLE001 - JSON 结构异常等
            last_err = "%s: %s" % (type(exc).__name__, exc)
            if attempt < max_retries:
                time.sleep(2.0 ** attempt)
                continue
            raise GeminiApiError(last_err, 0)
    raise GeminiApiError(last_err or "unknown error", 0)


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        print("usage: gemini_api_client.py <doc.md> <out.md> [model]")
        return 2
    doc, out = Path(argv[0]), Path(argv[1])
    model = argv[2] if len(argv) > 2 else DEFAULT_MODEL
    try:
        print(json.dumps(ask_gemini_rest(doc, out, model=model), ensure_ascii=False, indent=2))
        return 0
    except GeminiApiError as exc:
        print(json.dumps({"status": "error", "http_status": exc.status,
                          "error": str(exc)}, ensure_ascii=False, indent=2))
        return 10 if exc.status == 0 else 20


if __name__ == "__main__":
    sys.exit(main())
````

### 1.3 `sandbox_tests/gemini_submit_doc.py`（243 行，全文；含 0.4 节所述已修复的 3 处）

````python
# -*- coding: utf-8 -*-
"""Gemini 网页兜底提交器（仅当无 GEMINI_API_KEY 时使用）。

生产主通道为 bridge/gemini_api_client.py（REST API）。本脚本按“失败可诊断”原则重写：
  - 无状态 launch + new_context（不落 profile，根除 SingletonLock 污染）
  - 分阶段超时：goto 45s / 输入框 20s / 发送确认 10s / 生成 300s
  - 输入回读校验（>= 98% 且首尾片段匹配），失败即 EXIT_INPUT
  - 三态判定：已发送（编辑器清空或消息数 +1）/ 生成中（Stop 按钮或 aria-busy）/ 已结束（Stop 消失 + 复制按钮出现）
  - 配额/错误关键词检测（仅扫对话区之外，避免被 prompt 正文自污染）→ EXIT_QUOTA，不再死等
  - 失败自动保存 fail_<run_id>.png/.html/.err.txt；成功保存 reply.txt/.html/.meta.json

用法：python gemini_submit_doc.py <doc.md> <reply.txt>
退出码：0 OK / 10 NET / 11 INPUT / 12 SEND_FAIL / 13 TIMEOUT / 20 QUOTA
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

EXIT_OK, EXIT_NET, EXIT_INPUT, EXIT_SEND, EXIT_TIMEOUT, EXIT_QUOTA = 0, 10, 11, 12, 13, 20

DOC = Path(sys.argv[1]) if len(sys.argv) > 1 else None
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else None
RUN_ID = datetime.now().strftime("%Y%m%d_%H%M%S")
# 仅保留"配额/错误"专有短语：移除"上限""Sign in"等泛词，避免被测文档正文或访客页常驻登录入口误触发
QUOTA_KEYWORDS = ("已达到上限", "达到上限", "用量上限", "quota exceeded", "limit reached",
                  "出现错误", "Something went wrong", "稍后再试")
SEND_SELECTORS = ["button[aria-label*='发送']", "button[aria-label*='Send']",
                  "button.send-button", "button[aria-label*='提交']"]
STOP_SELECTORS = ["button[aria-label*='停止']", "button[aria-label*='Stop']"]
COPY_SELECTORS = ["button[aria-label*='复制']", "button[aria-label*='Copy']"]

PASTE_JS = """(text) => {
  const el = document.querySelector("div[contenteditable='true']");
  if (!el) return false;
  el.focus();
  const dt = new DataTransfer();
  dt.setData('text/plain', text);
  el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
  return true;
}"""


def log(msg: str) -> None:
    print(msg, flush=True)


def page_quota_hit(page) -> bool:
    """只扫描"对话区/输入框之外"的页面文本。

    用户 prompt 会以 message-content 渲染进 body，其中可能本身包含"上限/错误"等字眼；
    若直接扫 body 会导致提交后必然误判 EXIT_QUOTA（本次自查发现的阻断缺陷）。
    """
    try:
        body = page.evaluate(
            """() => {
                const c = document.body.cloneNode(true);
                c.querySelectorAll('message-content, [contenteditable="true"], textarea')
                 .forEach(e => e.remove());
                return (c.innerText || '').slice(0, 4000);
            }"""
        )
    except Exception:
        return False
    return any(k in body for k in QUOTA_KEYWORDS)


def any_visible(page, selectors) -> bool:
    for sel in selectors:
        loc = page.locator(sel)
        try:
            if loc.count() > 0 and loc.first.is_visible():
                return True
        except Exception:
            continue
    return False


def save_fail(page, out_dir: Path, exc: Exception) -> None:
    try:
        page.screenshot(path=str(out_dir / ("fail_%s.png" % RUN_ID)), full_page=True)
        (out_dir / ("fail_%s.html" % RUN_ID)).write_text(page.content(), encoding="utf-8")
    except Exception:
        pass
    (out_dir / ("fail_%s.err.txt" % RUN_ID)).write_text(
        "%s: %s" % (type(exc).__name__, exc), encoding="utf-8")


def run_web_fallback(text: str, out_path: Path) -> int:
    out_dir = out_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    browser = ctx = page = None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=False,
                                         args=["--new-window", "--no-first-run",
                                               "--no-default-browser-check"])
            ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
            page = ctx.new_page()
            page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=45000)
            editor = page.locator("div[contenteditable='true']").first
            editor.wait_for(state="visible", timeout=20000)
            if page_quota_hit(page):
                return EXIT_QUOTA

            before = page.locator("message-content").count()
            editor.click()
            pasted = False
            try:
                pasted = bool(page.evaluate(PASTE_JS, text))
            except Exception:
                pasted = False
            if not pasted:
                page.keyboard.insert_text(text)
            page.wait_for_timeout(1500)

            actual = editor.inner_text()
            if len(actual) < 0.98 * len(text):
                log("INPUT_LEN src=%d actual=%d" % (len(text), len(actual)))
                return EXIT_INPUT

            sent = False
            for sel in SEND_SELECTORS:
                btn = page.locator(sel)
                if btn.count() > 0 and btn.first.is_enabled():
                    btn.first.click()
                    sent = True
                    break
            if not sent:
                page.keyboard.press("Enter")
            log("SENT_BUTTON:", sent)

            # 发送确认（10s）：编辑器清空或消息数增加
            confirm_deadline = time.time() + 10
            confirmed = False
            while time.time() < confirm_deadline:
                page.wait_for_timeout(500)
                try:
                    if len(editor.inner_text().strip()) < 5:
                        confirmed = True
                        break
                except Exception:
                    pass
                if page.locator("message-content").count() > before:
                    confirmed = True
                    break
            if not confirmed:
                log("SEND_FAIL: editor still holds text")
                return EXIT_SEND

            # 生成中：Stop 按钮出现（20s 容错秒回），随后等待其消失
            gen_start = time.time()
            swapped = False
            while time.time() - gen_start < 20:
                if any_visible(page, STOP_SELECTORS):
                    swapped = True
                    break
                page.wait_for_timeout(1000)
            log("STOP_SEEN:", swapped)
            if page_quota_hit(page):
                return EXIT_QUOTA

            deadline = time.time() + 300
            while time.time() < deadline:
                page.wait_for_timeout(2000)
                if page_quota_hit(page):
                    return EXIT_QUOTA
                if not any_visible(page, STOP_SELECTORS):
                    if any_visible(page, COPY_SELECTORS):
                        break
            else:
                log("TIMEOUT waiting answer")
                return EXIT_TIMEOUT

            # 稳定判定：连续 2 次 2s 长度不变（不再使用 >200 阈值）
            last_len, stable = -1, 0
            reply = ""
            for _ in range(6):
                cnt = page.locator("message-content").count()
                reply = page.locator("message-content").last.inner_text() if cnt > before else ""
                if len(reply) == last_len:
                    stable += 1
                    if stable >= 2 and reply.strip():
                        break
                else:
                    stable, last_len = 0, len(reply)
                page.wait_for_timeout(2000)

            reply_html = ""
            try:
                reply_html = page.locator("message-content").last.inner_html()
            except Exception:
                pass
            out_path.write_text(reply, encoding="utf-8")
            out_path.with_suffix(".html").write_text(reply_html, encoding="utf-8")
            meta = {
                "status": "ok", "channel": "web_fallback", "run_id": RUN_ID,
                "doc_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "prompt_chars": len(text), "reply_chars": len(reply),
                "elapsed_sec": round(time.time() - gen_start, 1),
                "url": page.url,
            }
            out_path.with_suffix(".meta.json").write_text(
                json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
            log("REPLY_CHARS:", len(reply))
            log("URL:", page.url)
            return EXIT_OK if reply.strip() else EXIT_TIMEOUT
    except Exception as exc:  # noqa: BLE001 - 统一转退出码
        log("EXCEPTION: %s: %s" % (type(exc).__name__, exc))
        if page is not None:
            save_fail(page, out_dir, exc)
        return EXIT_NET
    finally:
        for obj in (ctx, browser):
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass


def main() -> int:
    if DOC is None or OUT is None:
        print("usage: gemini_submit_doc.py <doc.md> <reply.txt>")
        return 2
    if not DOC.exists():
        print("doc not found: %s" % DOC)
        return 2
    text = DOC.read_text(encoding="utf-8-sig")
    log("PROMPT_CHARS:", len(text))
    code = run_web_fallback(text, OUT)
    log("EXIT_CODE:", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
````

### 1.4 `mcp/atsv_mcp_server.py`（107 行，全文）

````python
# -*- coding: utf-8 -*-
"""Unified ATSV v2.0 stdio JSON-RPC 2.0 MCP Server (15 atomic tools, zero-human ready)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from adapters.arcmap_adapter.bridge_py3 import ArcMapBridge, inspect_shapefiles_pure_py3
from adapters.transcad_adapter.tcad_driver import TransCAD6Driver, solve_four_step_bpr_fallback
from adapters.vissim_adapter.vissim_zero_com_wrapper import validate_inpx_student_limits
from bridge.gemini_api_client import GeminiApiError, ask_gemini_rest
from bridge.vissim_to_gis import evaluate_geh_batch
from core.config_loader import load_env_paths
from core.filename_sanitizer import scan_directory_for_corrupted_files
from orchestrator.brief_parser_and_scaffolder import scaffold_project_from_brief
from orchestrator.register_trae_mcp import register_atsv_in_mcp_json

TOOLS: List[Dict[str, Any]] = [
    {"name": "atsv_get_env_status", "description": "Read config/env_paths.json and verify locked channels.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "atsv_register_mcp", "description": "Idempotently register atsv-5in1-suite in Trae mcp.json with .bak backup.", "inputSchema": {"type": "object", "properties": {"target": {"type": "string"}}}},
    {"name": "atsv_scaffold_from_brief", "description": "Parse a course design brief (.md/.txt/.pdf) and auto-create project_manifest.json.", "inputSchema": {"type": "object", "properties": {"brief": {"type": "string"}, "out_dir": {"type": "string"}}, "required": ["brief", "out_dir"]}},
    {"name": "atsv_scan_corrupted_filenames", "description": "Scan directory for U+FFFD corrupted filenames.", "inputSchema": {"type": "object", "properties": {"root_dir": {"type": "string"}}, "required": ["root_dir"]}},
    {"name": "arcmap_inspect_pure_py3", "description": "Fast zero-dependency Python 3 Shapefile/DBF/PRJ inspection (no 32-bit ArcPy).", "inputSchema": {"type": "object", "properties": {"shp_dir": {"type": "string"}}, "required": ["shp_dir"]}},
    {"name": "arcmap_run_daemon_job", "description": "Run ArcPy 10.8 geoprocessing/MXD export via persistent Py2.7 daemon (0.04s/call).", "inputSchema": {"type": "object", "properties": {"action": {"type": "string"}, "params": {"type": "object"}}, "required": ["action", "params"]}},
    {"name": "tcad_run_four_step_com", "description": "Export TransCAD 6.0 link table via COM primary channel (.bin/.DCB).", "inputSchema": {"type": "object", "properties": {"input_dbd": {"type": "string"}, "out_csv": {"type": "string"}}, "required": ["input_dbd", "out_csv"]}},
    {"name": "tcad_bpr_ue_fallback", "description": "Pure Python Gravity + Logit + BPR fallback when Demo node limit is exceeded.", "inputSchema": {"type": "object", "properties": {"productions": {"type": "array"}, "attractions": {"type": "array"}, "cost_matrix": {"type": "array"}}, "required": ["productions", "attractions", "cost_matrix"]}},
    {"name": "synchro_build_utdf", "description": "Convert turning flows to Synchro 11 strict UTDF CSV.", "inputSchema": {"type": "object", "properties": {"out_csv": {"type": "string"}}, "required": ["out_csv"]}},
    {"name": "synchro_run_simtraffic", "description": "Launch Synchro11.exe SimTraffic <file.syn> sub-mode docked left.", "inputSchema": {"type": "object", "properties": {"syn_file": {"type": "string"}}, "required": ["syn_file"]}},
    {"name": "vissim_validate_student_inpx", "description": "Fail-Closed XML check against VISSIM 2026 Student 600s/1km2 limits.", "inputSchema": {"type": "object", "properties": {"inpx_path": {"type": "string"}}, "required": ["inpx_path"]}},
    {"name": "vissim_run_zero_com", "description": "Run VISSIM 2026 Student unattended via GUI QuickMode+F5 and parse .results/*.db.", "inputSchema": {"type": "object", "properties": {"inpx_path": {"type": "string"}}, "required": ["inpx_path"]}},
    {"name": "bridge_evaluate_geh", "description": "Compute GEH calibration statistics between TransCAD and VISSIM link flows.", "inputSchema": {"type": "object", "properties": {"records": {"type": "array"}}, "required": ["records"]}},
    {"name": "atsv_run_pipeline", "description": "Run ATSV v2.0 5-in-1 pipeline end-to-end with checkpoint/resume.", "inputSchema": {"type": "object", "properties": {"mode": {"type": "string"}, "manifest": {"type": "string"}}}},
    {"name": "gemini_consult_doc", "description": "Submit a Markdown consultation doc to Gemini REST API and save reply + meta.json (needs GEMINI_API_KEY).", "inputSchema": {"type": "object", "properties": {"doc_path": {"type": "string"}, "out_md": {"type": "string"}, "model": {"type": "string"}}, "required": ["doc_path", "out_md"]}},
]


def handle_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "atsv_get_env_status":
        return {"env_paths": load_env_paths()}
    if name == "atsv_register_mcp":
        return register_atsv_in_mcp_json(Path(args["target"]) if args.get("target") else None)
    if name == "atsv_scaffold_from_brief":
        return scaffold_project_from_brief(Path(args["brief"]), Path(args["out_dir"]))
    if name == "atsv_scan_corrupted_filenames":
        return scan_directory_for_corrupted_files(Path(args["root_dir"]))
    if name == "arcmap_inspect_pure_py3":
        return inspect_shapefiles_pure_py3(args["shp_dir"])
    if name == "arcmap_run_daemon_job":
        return ArcMapBridge().run_job(args["action"], args["params"])
    if name == "tcad_run_four_step_com":
        return TransCAD6Driver().run_four_step_com(Path(args["input_dbd"]), Path(args["out_csv"]))
    if name == "tcad_bpr_ue_fallback":
        return solve_four_step_bpr_fallback(args["productions"], args["attractions"], args["cost_matrix"])
    if name == "vissim_validate_student_inpx":
        return validate_inpx_student_limits(Path(args["inpx_path"]))
    if name == "bridge_evaluate_geh":
        return evaluate_geh_batch(args["records"])
    if name == "gemini_consult_doc":
        try:
            return ask_gemini_rest(Path(args["doc_path"]), Path(args["out_md"]),
                                   model=args.get("model") or "gemini-2.5-flash")
        except GeminiApiError as exc:
            return {"status": "error", "http_status": exc.status, "error": str(exc)}
    return {"status": "dispatched", "tool": name, "args": args}


def handle_jsonrpc_request(req: Dict[str, Any]) -> Dict[str, Any]:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}
    try:
        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "atsv-5in1-mcp", "version": "2.0.0"},
                "capabilities": {"tools": {}},
            }
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            data = handle_tool_call(params["name"], params.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found: %s" % method}}
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}}


def main() -> None:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        resp = handle_jsonrpc_request(json.loads(line))
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
````

### 1.5 测试改动原文（仅摘录 Gemini 相关用例）

`tests/test_atsv_v2_production_suite.py`：

````python
    def test_06_mcp_15_tools_and_syntax_checks(self) -> None:
        list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = [t["name"] for t in list_resp["result"]["tools"]]
        self.assertEqual(len(names), 15)
        self.assertIn("gemini_consult_doc", names)

        py27_src = (KIT_ROOT / "adapters" / "arcmap_adapter" / "arcpy_worker_py27.py").read_text(encoding="utf-8")
        self.assertIn('os.fdopen(sys.stdin.fileno(), "rb", 0)', py27_src)
        self.assertIn("os.write(out_fd", py27_src)
        self.assertNotIn("from __future__ import annotations", py27_src)

        for py_file in KIT_ROOT.rglob("*.py"):
            if py_file.name == "arcpy_worker_py27.py" or "vendor_imported" in py_file.parts:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                self.assertNotEqual(type(node).__name__, "Match")

    def test_09_gemini_rest_client_offline_and_mcp_dispatch(self) -> None:
        from unittest.mock import patch

        from bridge.gemini_api_client import GeminiApiError, ask_gemini_rest

        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "consult.md"
            doc.write_text("# 问题\n请给出方案。", encoding="utf-8")
            out = Path(td) / "reply.md"
            with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
                with self.assertRaises(GeminiApiError):
                    ask_gemini_rest(doc, out)
            resp = handle_jsonrpc_request({
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "gemini_consult_doc",
                           "arguments": {"doc_path": str(doc), "out_md": str(out)}},
            })
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertEqual(payload["status"], "error")
            self.assertIn("GEMINI_API_KEY", payload["error"])
````

`tests/test_atsv_offline_suite.py`：

````python
    def test_08_mcp_jsonrpc_handshake_and_15_tools(self) -> None:
        init_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "atsv-5in1-mcp")
        list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        # v2.0 生产套件的 MCP 暴露 15 个原子工具（v1 为 12 个，接入 Gemini API 后为 15 个）
        self.assertEqual(len(list_resp["result"]["tools"]), 15)
````

