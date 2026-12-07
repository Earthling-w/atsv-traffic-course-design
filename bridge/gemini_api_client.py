# -*- coding: utf-8 -*-
"""P0 Zero-dependency Python 3.8 Gemini REST API Client (Q1/Q2/Q4/Q6 rulings locked)."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

KIT_ROOT = Path(__file__).resolve().parent.parent
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from bridge.gemini_exit_codes import (
    EXIT_INPUT,
    EXIT_NET,
    EXIT_OK,
    EXIT_QUOTA,
    EXIT_REFUSED,
    EXIT_SEND_OR_AUTH,
    EXIT_TIMEOUT_OR_EMPTY,
    EXIT_TRUNCATED,
    classify_reply,
)

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _map_http_code_to_exit(http_code: int) -> int:
    if http_code in (400, 404):
        return EXIT_INPUT
    if http_code in (401, 403):
        return EXIT_SEND_OR_AUTH
    if http_code == 429:
        return EXIT_QUOTA
    return EXIT_NET


def _classify_auth_subreason(http_code: int, err_body: str) -> str:
    """Q2 ruling: distinguish 403 API-not-enabled vs invalid/forbidden key in metadata."""
    low = (err_body or "").lower()
    if http_code == 403 and ("not enabled" in low or "service_disabled" in low or "has not been used" in low):
        return "api_not_enabled"
    if http_code in (401, 403):
        return "invalid_or_forbidden_key"
    return ""


def ask_gemini_rest(
    prompt_text: str,
    out_path: Path,
    model: str = "gemini-2.5-flash",
    api_key: Optional[str] = None,
    max_retries: int = 3,
    timeout_sec: int = 180,
    run_id: Optional[str] = None,
    opener: Optional[Callable[..., Any]] = None,
) -> Tuple[int, Dict[str, Any]]:
    key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")).strip()
    if not key:
        return EXIT_SEND_OR_AUTH, {
            "channel": "rest",
            "status": "missing_api_key",
            "auth_subreason": "missing_api_key",
            "exit_code": EXIT_SEND_OR_AUTH,
            "attempt_elapsed_sec": 0.0,
            "total_elapsed_sec": 0.0,
            "attempt_history": [],
        }

    rid = run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    doc_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
    url = "%s/%s:generateContent" % (API_BASE, model)
    payload = json.dumps({"contents": [{"parts": [{"text": prompt_text}]}]}).encode("utf-8")
    http_open = opener or urllib.request.urlopen

    t_total_start = time.time()
    attempt_history: List[Dict[str, Any]] = []
    last_err = ""
    last_exit = EXIT_NET
    last_auth_subreason = ""
    last_attempt_elapsed = 0.0

    for attempt in range(1, max_retries + 1):
        t_attempt_start = time.time()
        req = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json", "X-goog-api-key": key},
        )
        try:
            with http_open(req, timeout=timeout_sec) as resp:
                raw_body = resp.read().decode("utf-8", errors="replace")
            last_attempt_elapsed = round(time.time() - t_attempt_start, 3)
            total_elapsed = round(time.time() - t_total_start, 3)
            attempt_history.append({"attempt": attempt, "http_code": 200, "elapsed_sec": last_attempt_elapsed})
            body = json.loads(raw_body)
            candidates = body.get("candidates") or []
            if not candidates:
                prompt_fb = body.get("promptFeedback") or {}
                block_reason = str(prompt_fb.get("blockReason", ""))
                code = EXIT_REFUSED if block_reason else EXIT_TIMEOUT_OR_EMPTY
                meta_empty = {
                    "channel": "rest",
                    "run_id": rid,
                    "model": model,
                    "status": "blocked" if block_reason else "empty_candidates",
                    "block_reason": block_reason,
                    "attempt_elapsed_sec": last_attempt_elapsed,
                    "total_elapsed_sec": total_elapsed,
                    "attempt_history": attempt_history,
                    "attempts": attempt,
                    "exit_code": code,
                }
                Path(out_path).parent.mkdir(parents=True, exist_ok=True)
                Path(out_path).with_suffix(".meta.json").write_text(json.dumps(meta_empty, indent=2, ensure_ascii=False), encoding="utf-8")
                return code, meta_empty

            cand = candidates[0]
            finish_reason = str(cand.get("finishReason", ""))
            parts = (cand.get("content") or {}).get("parts") or []
            reply = "".join(str(p.get("text", "")) for p in parts)
            verdict = classify_reply(reply, still_busy=False, finish_reason=finish_reason, strict_truncation_exit=True)

            meta: Dict[str, Any] = {
                "channel": "rest",
                "run_id": rid,
                "model": model,
                "doc_sha256": doc_sha,
                "prompt_chars": len(prompt_text),
                "reply_chars": len(reply),
                "finish_reason": finish_reason,
                "verdict": verdict["verdict"],
                "advisory": verdict["advisory"],
                "truncation_priority": verdict["truncation_priority"],
                "attempt_elapsed_sec": last_attempt_elapsed,
                "total_elapsed_sec": total_elapsed,
                "attempt_history": attempt_history,
                "attempts": attempt,
                "exit_code": verdict["exit_code"],
            }
            out_path = Path(out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            if verdict["exit_code"] in (EXIT_OK, EXIT_TRUNCATED):
                out_path.write_text(reply, encoding="utf-8")
            out_path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
            return int(verdict["exit_code"]), meta

        except urllib.error.HTTPError as exc:
            last_attempt_elapsed = round(time.time() - t_attempt_start, 3)
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            last_err = "HTTP %d: %s" % (exc.code, err_body)
            last_exit = _map_http_code_to_exit(exc.code)
            last_auth_subreason = _classify_auth_subreason(exc.code, err_body)
            attempt_history.append({"attempt": attempt, "http_code": exc.code, "elapsed_sec": last_attempt_elapsed})
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(min(2.0 ** attempt, 16.0))
                continue
            break
        except (socket.timeout, TimeoutError) as exc:
            last_attempt_elapsed = round(time.time() - t_attempt_start, 3)
            last_err = "Timeout: %s" % exc
            last_exit = EXIT_TIMEOUT_OR_EMPTY
            attempt_history.append({"attempt": attempt, "http_code": None, "error": "timeout", "elapsed_sec": last_attempt_elapsed})
            if attempt < max_retries:
                time.sleep(min(2.0 ** attempt, 16.0))
                continue
            break
        except Exception as exc:
            last_attempt_elapsed = round(time.time() - t_attempt_start, 3)
            last_err = str(exc)
            last_exit = EXIT_NET
            attempt_history.append({"attempt": attempt, "http_code": None, "error": last_err[:120], "elapsed_sec": last_attempt_elapsed})
            if attempt < max_retries:
                time.sleep(min(2.0 ** attempt, 16.0))
                continue
            break

    meta_fail = {
        "channel": "rest",
        "run_id": rid,
        "model": model,
        "doc_sha256": doc_sha,
        "error": last_err,
        "auth_subreason": last_auth_subreason,
        "attempt_elapsed_sec": last_attempt_elapsed,
        "total_elapsed_sec": round(time.time() - t_total_start, 3),
        "attempt_history": attempt_history,
        "exit_code": last_exit,
    }
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).with_suffix(".meta.json").write_text(json.dumps(meta_fail, indent=2, ensure_ascii=False), encoding="utf-8")
    return last_exit, meta_fail
