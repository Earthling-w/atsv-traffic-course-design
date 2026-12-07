# -*- coding: utf-8 -*-
"""半自动发牌器：逐个打开 .inpx，人工点“快速模式 + 播放”，关闭 Vissim 后自动开下一个。

用法：
    python scripts/run_dispatcher.py experiments/Exp1/models
    python scripts/run_dispatcher.py experiments/Exp1/models --reset     # 清空 done.txt 重新排队

说明：
    * Vissim 2026 学生版无 COM 接口，本脚本只负责“开门 + 等你关门”，不驱动仿真；
    * 每完成一个模型写入 <目标目录>/done.txt，支持断点续跑；
    * 仅监控进程名中含 "vissim" 的进程，不会误伤其它程序。
"""

from __future__ import print_function

import argparse
import os
import subprocess
import sys
import time

POLL_SECONDS = 2.0
APPEAR_TIMEOUT = 180.0
EXIT_TIMEOUT = 6 * 3600.0

DONE_FILE = "done.txt"


def log(msg):
    print(msg, flush=True)


def vissim_processes():
    """返回当前进程名中含 vissim 的进程名列表。"""
    try:
        proc = subprocess.Popen(
            ["tasklist", "/FO", "CSV", "/NH"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        out, _ = proc.communicate()
    except Exception:
        return []
    text = out.decode("mbcs", "ignore")
    names = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        name = line.split('","')[0].strip().strip('"')
        if "vissim" in name.lower():
            names.append(name)
    return names


def wait_until(predicate, timeout, interval, message):
    """轮询等待 predicate() 为真，超时返回 False。"""
    deadline = time.time() + timeout
    announced = False
    while time.time() < deadline:
        if predicate():
            return True
        if not announced:
            log(message)
            announced = True
        time.sleep(interval)
    return False


def load_done(done_path):
    if not os.path.isfile(done_path):
        return set()
    with open(done_path, "r", encoding="utf-8") as fh:
        return set(line.strip() for line in fh if line.strip())


def mark_done(done_path, name):
    with open(done_path, "a", encoding="utf-8") as fh:
        fh.write(name + "\n")


def collect_models(folder, include, exclude):
    models = []
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(".inpx"):
            continue
        if include and not any(key in name for key in include):
            continue
        if exclude and any(key in name for key in exclude):
            continue
        models.append(name)
    return models


def main():
    parser = argparse.ArgumentParser(description="Vissim 半自动发牌器")
    parser.add_argument("folder", help="待运行 .inpx 所在目录，例如 experiments/Exp1/models")
    parser.add_argument("--reset", action="store_true", help="清空 done.txt 后重新排队")
    parser.add_argument("--include", nargs="*", default=None, help="只运行文件名包含这些关键字的模型")
    parser.add_argument("--exclude", nargs="*", default=None, help="跳过文件名包含这些关键字的模型")
    args = parser.parse_args()

    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        log("目录不存在：%s" % folder)
        return 2

    done_path = os.path.join(folder, DONE_FILE)
    if args.reset and os.path.isfile(done_path):
        os.remove(done_path)
        log("已清空 %s" % done_path)

    done = load_done(done_path)
    models = collect_models(folder, args.include, args.exclude)
    if not models:
        log("目录中没有可运行的 .inpx：%s" % folder)
        return 1

    pending = [m for m in models if m not in done]
    log("目录：%s" % folder)
    log("模型 %d 个，已完成 %d 个，待运行 %d 个。" % (len(models), len(models) - len(pending), len(pending)))
    if not pending:
        log("全部模型已完成，无需继续。")
        return 0

    running = vissim_processes()
    if running:
        log("检测到 Vissim 已在运行（%s），请先手动关闭后再启动发牌器。" % ", ".join(sorted(set(running))))
        return 3

    index = 0
    while index < len(pending):
        name = pending[index]
        path = os.path.join(folder, name)
        log("")
        log("[%d/%d] 打开模型：%s" % (index + 1, len(pending), name))
        os.startfile(path)

        if not wait_until(lambda: bool(vissim_processes()), APPEAR_TIMEOUT, POLL_SECONDS,
                          "等待 Vissim 启动……"):
            log("Vissim 未在 %.0f s 内启动，脚本退出。可修复后重新运行本脚本断点续跑。" % APPEAR_TIMEOUT)
            return 4

        log("请在 Vissim 中点击【快速模式 + 播放】，等待 600 s 仿真跑完并点击保存/关闭 Vissim 窗口。")
        log("（脚本会在 Vissim 进程退出后自动打开下一个模型）")

        if not wait_until(lambda: not vissim_processes(), EXIT_TIMEOUT, POLL_SECONDS,
                          "Vissim 已启动，等待仿真结束并关闭窗口……"):
            log("等待 Vissim 退出超时（%.0f s），脚本中止。已完成的模型记录在 done.txt 中。" % EXIT_TIMEOUT)
            return 5

        mark_done(done_path, name)
        log("已完成：%s" % name)
        index += 1
        if index < len(pending):
            time.sleep(2.0)

    log("")
    log("全部 %d 个模型已排队完成。" % len(pending))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("\n用户中断，已完成的模型已写入 done.txt。")
        sys.exit(130)
