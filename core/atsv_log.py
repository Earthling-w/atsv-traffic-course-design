# -*- coding: utf-8 -*-
"""
core/atsv_log.py  (Python 3.8+)

统一日志：控制台（人类可读）+ 文件（可机读 JSONL）+ run_id 贯穿全链路。

为什么不用裸 print：
  - 第 1 周实测中，print 输出在无人值守批处理里被缓冲吞掉，事后无法回溯到哪一步失败。
  - JSONL 落盘后可直接 grep 某个 run_id 复现整条链路。
"""
from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from datetime import datetime

_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)-22s | %(message)s"
_DATE_FORMAT = "%H:%M:%S"

_JSONL_HANDLER_TAG = "_atsv_jsonl"


def new_run_id(prefix="RUN"):
    """生成短 run_id：RUN-20261208-174512-a3f1。"""
    return "%s-%s-%s" % (
        prefix,
        datetime.now().strftime("%Y%m%d-%H%M%S"),
        uuid.uuid4().hex[:4],
    )


class _JsonlFormatter(logging.Formatter):
    _RESERVED = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys())

    def __init__(self, run_id):
        super(_JsonlFormatter, self).__init__()
        self.run_id = run_id

    def format(self, record):
        payload = {
            "ts": datetime.fromtimestamp(record.created).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3],
            "run_id": self.run_id,
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k, v in record.__dict__.items():
            if k not in self._RESERVED and not k.startswith("_"):
                try:
                    json.dumps(v)
                    payload[k] = v
                except (TypeError, ValueError):
                    payload[k] = repr(v)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name, run_id=None, log_dir=None, level=logging.INFO):
    """
    返回带统一格式的 logger。重复调用同名 logger 不会重复挂 handler。

    :param name:    logger 名，建议用模块短名（capture/report/pipeline）。
    :param run_id:  传入同一个 run_id 让整条链路可关联；缺省自动生成。
    :param log_dir: 传入则在 <log_dir>/run-<run_id>.jsonl 落盘。
    """
    logger = logging.getLogger(name)
    if getattr(logger, "_atsv_configured", False):
        return logger

    logger.setLevel(level)
    logger.propagate = False

    ch = logging.StreamHandler(stream=sys.stdout)
    ch.setFormatter(logging.Formatter(_LOG_FORMAT, _DATE_FORMAT))
    logger.addHandler(ch)

    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
        rid = run_id or new_run_id()
        path = os.path.join(log_dir, "run-%s.jsonl" % rid)
        fh = logging.FileHandler(path, encoding="utf-8")
        fh.setFormatter(_JsonlFormatter(rid))
        setattr(fh, _JSONL_HANDLER_TAG, path)
        logger.addHandler(fh)
        logger.run_id = rid
        logger.log_file = path

    logger._atsv_configured = True
    return logger


def close_logger(logger):
    """关闭并摘除文件 handler，避免 Windows 下文件句柄占用导致后续 rm 失败。"""
    for h in list(logger.handlers):
        if getattr(h, _JSONL_HANDLER_TAG, None):
            try:
                h.flush()
                h.close()
            finally:
                logger.removeHandler(h)


def stage_banner(logger, stage, **kv):
    """打一条阶段横幅，便于人眼在长日志里定位段落。"""
    if kv:
        tail = " ".join("%s=%s" % (k, v) for k, v in kv.items())
        logger.info("---- [STAGE] %s | %s", stage, tail)
    else:
        logger.info("---- [STAGE] %s", stage)


__all__ = ["new_run_id", "get_logger", "close_logger", "stage_banner"]
