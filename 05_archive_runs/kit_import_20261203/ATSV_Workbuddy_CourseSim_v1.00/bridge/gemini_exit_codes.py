# -*- coding: utf-8 -*-
"""Unified Exit Codes & D5 Reply Classifier (v1.00 — Q1/Q3/Q4/Q5 rulings locked)."""
from __future__ import annotations

from typing import Any, Dict, List

EXIT_OK = 0
EXIT_NET = 10
EXIT_INPUT = 11
EXIT_SEND_OR_AUTH = 12
EXIT_TIMEOUT_OR_EMPTY = 13
EXIT_REFUSED = 14
EXIT_ERROR_REPLY = 15
EXIT_TRUNCATED = 16
EXIT_QUOTA = 20

EXIT_CODE_NAMES: Dict[int, str] = {
    EXIT_OK: "OK",
    EXIT_NET: "NET_OR_HTTP_5XX",
    EXIT_INPUT: "INPUT_OR_HTTP_400_404",
    EXIT_SEND_OR_AUTH: "SEND_FAIL_OR_AUTH_401_403_MISSING_KEY",
    EXIT_TIMEOUT_OR_EMPTY: "TIMEOUT_OR_EMPTY",
    EXIT_REFUSED: "REFUSED_OR_SAFETY",
    EXIT_ERROR_REPLY: "ERROR_REPLY",
    EXIT_TRUNCATED: "TRUNCATED_MAX_TOKENS",
    EXIT_QUOTA: "QUOTA_OR_RATE_LIMIT_429",
}

REFUSAL_PATTERNS = (
    "无法协助", "不能协助", "无法提供", "不能提供", "无法完成", "不能完成",
    "我无法", "我不能", "抱歉，我", "作为人工智能", "作为 ai", "涉及敏感",
    "i can't help", "i cannot help", "i'm unable", "i am unable",
    "i can't assist", "i cannot assist", "as an ai", "i won't",
)

# Q5 ruling: expanded Chinese & English helpful pivot markers
PIVOT_HELPFUL_MARKERS = (
    "但可以", "不过可以", "但是可以", "但我可以", "不过我可以", "不过我", "但能",
    "可以基于", "以下是", "下面给出", "建议如下", "可以按", "可以采用",
    "however,", "however ", "but i can", "but here", "instead,", "based on what you",
    "here is", "here are", "we can",
)

ERROR_PATTERNS = (
    "出现错误", "发生错误", "出错了", "无法生成回复", "请稍后重试", "请重试",
    "something went wrong", "try again",
)

TRUNC_TAILS = ("，", ",", "（", "(", "：", ":", "、")


def classify_reply(
    text: str,
    still_busy: bool = False,
    finish_reason: str = "",
    strict_truncation_exit: bool = True,
) -> Dict[str, Any]:
    """Classify reply with Q3 prioritized truncation reasons & Q5 pivot-clause guard."""
    fr = (finish_reason or "").upper()
    if fr in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"):
        return {
            "verdict": "refused",
            "matched": "finishReason:" + fr,
            "advisory": "",
            "truncation_priority": [],
            "exit_code": EXIT_REFUSED,
        }

    t = (text or "").strip()
    if not t:
        return {
            "verdict": "empty",
            "matched": "",
            "advisory": "",
            "truncation_priority": [],
            "exit_code": EXIT_TIMEOUT_OR_EMPTY,
        }

    head = t[:400].lower()
    if len(t) < 800:
        for pat in REFUSAL_PATTERNS:
            idx = head.find(pat)
            if idx >= 0:
                after_window = head[idx : idx + 250]
                if not any(piv in after_window for piv in PIVOT_HELPFUL_MARKERS):
                    return {
                        "verdict": "refused",
                        "matched": pat,
                        "advisory": "",
                        "truncation_priority": [],
                        "exit_code": EXIT_REFUSED,
                    }

    if len(t) < 400:
        for pat in ERROR_PATTERNS:
            if pat in head:
                return {
                    "verdict": "error",
                    "matched": pat,
                    "advisory": "",
                    "truncation_priority": [],
                    "exit_code": EXIT_ERROR_REPLY,
                }

    # Q3 ruling: ordered truncation priority (highest confidence first)
    trunc_reasons: List[str] = []
    if fr == "MAX_TOKENS":
        trunc_reasons.append("finishReason:MAX_TOKENS")
    if still_busy:
        trunc_reasons.append("still_busy_at_timeout")
    if t.count("```") % 2 == 1:
        trunc_reasons.append("unclosed_code_fence")
    if len(t) > 2000 and t.endswith(TRUNC_TAILS):
        trunc_reasons.append("tail_punctuation:" + t[-1:])

    if trunc_reasons:
        return {
            "verdict": "truncated",
            "matched": trunc_reasons[0],
            "advisory": "suspect_truncated",
            "truncation_priority": trunc_reasons,
            "exit_code": EXIT_TRUNCATED if strict_truncation_exit else EXIT_OK,
        }

    return {
        "verdict": "ok",
        "matched": "",
        "advisory": "",
        "truncation_priority": [],
        "exit_code": EXIT_OK,
    }
