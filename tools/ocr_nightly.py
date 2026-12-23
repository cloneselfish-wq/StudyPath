# -*- coding: utf-8 -*-
"""OCR 全量夜间调度器（纯标准库，用默认 python 运行）。

按书顺序调 tools/ocr_worker.py（.venv-dots 解释器），支持：
  - 断点续跑：每页 meta/<tag>.json 落盘，重启自动跳过终态页
  - 每日避让窗口：05:45–09:31 不跑（06:00 起有游戏定时任务占 GPU，留 15 分钟缓冲）
      * 05:45 起不再开新页：worker 收到 --stop-at 后做完当前页 + Paddle 兜底即退出
      * 05:58 仍未退出则强制结束子进程（最多损失当前 1 页，下次重跑）
  - 空闲/等待窗口内不占 GPU
  - worker 异常退出自动重试；连续无进展则停下并写日志等人工处理

用法：
  python -u tools/ocr_nightly.py                 # 全队列开跑
  python -u tools/ocr_nightly.py --books 660_gs  # 只跑指定书
  python -u tools/ocr_nightly.py --dry-run       # 只打印计划
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOTS_PY = os.path.join(ROOT, ".venv-dots", "Scripts", "python.exe")
WORK = os.path.join(ROOT, "ocr", "work")
MANI = os.path.join(WORK, "manifests")

# 队列顺序：数学 660 三本 → 408 王道四本
BOOKS = [
    ("660_gs", "基础过关660·高数"),
    ("660_xd", "基础过关660·线代"),
    ("660_gl", "基础过关660·概率"),
    ("408_ds", "王道·数据结构"),
    ("408_os", "王道·操作系统"),
    ("408_co", "王道·计算机组成原理"),
    ("408_cn", "王道·计算机网络"),
]

STOP_AT = dt.time(5, 45)    # 起不再开新页
HARD_KILL = dt.time(5, 58)  # 强杀兜底（距 06:00 留 2 分钟）
RESUME_AT = dt.time(9, 31)  # 游戏定时任务结束（09:30）后恢复
TERMINAL = {"ok", "paddle_fallback", "failed", "render_failed", "blank"}
POLL = 5.0

LOG_PATH = os.path.join(WORK, "nightly.log")


def log(msg):
    line = "%s %s" % (dt.datetime.now().strftime("%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    os.makedirs(WORK, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def sleep_until(target):
    while True:
        now = dt.datetime.now()
        left = (target - now).total_seconds()
        if left <= 0:
            return
        time.sleep(min(30.0, left))


def blocked_until(now):
    """若处于避让窗口内，返回窗口结束时刻；否则 None。"""
    t = now.time()
    if STOP_AT <= t < RESUME_AT:
        return now.replace(hour=RESUME_AT.hour, minute=RESUME_AT.minute, second=0, microsecond=0)
    return None


def next_boundaries(now):
    """返回本次运行的 (stop_dt, hard_dt)。"""
    stop_dt = now.replace(hour=STOP_AT.hour, minute=STOP_AT.minute, second=0, microsecond=0)
    if stop_dt <= now:
        stop_dt += dt.timedelta(days=1)
    hard_dt = now.replace(hour=HARD_KILL.hour, minute=HARD_KILL.minute, second=0, microsecond=0)
    if hard_dt <= stop_dt:
        hard_dt += dt.timedelta(days=1)
    return stop_dt, hard_dt


def stats(name):
    """统计一本书的终态与状态分布。"""
    rows = json.load(open(os.path.join(MANI, name + ".json"), encoding="utf-8"))
    out = os.path.join(WORK, name)
    by_status = {}
    term = 0
    for r in rows:
        mp = os.path.join(out, "meta", r["tag"] + ".json")
        st = "pending"
        if os.path.exists(mp):
            try:
                st = json.load(open(mp, encoding="utf-8")).get("status") or "pending"
            except Exception:  # noqa: BLE001
                st = "pending"
        by_status[st] = by_status.get(st, 0) + 1
        if st in TERMINAL:
            term += 1
    return len(rows), term, by_status


def fmt_stats(total, term, by_status):
    order = ["ok", "paddle_fallback", "failed", "render_failed", "dots_failed", "running", "pending"]
    parts = ["%s=%d" % (k, by_status.get(k, 0)) for k in order if by_status.get(k)]
    other = {k: v for k, v in by_status.items() if k not in order}
    parts += ["%s=%d" % (k, v) for k, v in sorted(other.items())]
    return "%d/%d 终态 (%s)" % (term, total, ", ".join(parts) if parts else "-")


def run_worker(name, stop_dt, hard_dt):
    manifest = os.path.join(MANI, name + ".json")
    out = os.path.join(WORK, name)
    cmd = [
        DOTS_PY, "-u", os.path.join(HERE, "ocr_worker.py"),
        "--manifest", manifest, "--out", out,
        "--review", "display", "--inline-rate", "1.0",
        "--stop-at", str(stop_dt.timestamp()),
    ]
    env = os.environ.copy()
    env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUTF8", "1")
    stdout_path = os.path.join(WORK, name + ".stdout.log")
    log("[run] book=%s worker_start stop_at=%s hard_kill=%s" % (
        name, stop_dt.strftime("%m-%d %H:%M"), hard_dt.strftime("%m-%d %H:%M")))
    with open(stdout_path, "ab") as fo:
        fo.write(("\n===== %s start (stop_at=%s) =====\n" % (
            dt.datetime.now().strftime("%F %T"), stop_dt.strftime("%F %T"))).encode("utf-8"))
        fo.flush()
        p = subprocess.Popen(cmd, cwd=ROOT, stdout=fo, stderr=subprocess.STDOUT, env=env)
        killed = False
        while p.poll() is None:
            if dt.datetime.now() >= hard_dt:
                log("[run] book=%s HARD KILL pid=%d (past %s)" % (
                    name, p.pid, hard_dt.strftime("%m-%d %H:%M")))
                killed = True
                p.terminate()
                try:
                    p.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=10)
                break
            time.sleep(POLL)
        rc = p.returncode
    log("[run] book=%s worker_exit rc=%s killed=%s" % (name, rc, killed))
    fo = None
    return rc, killed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--books", default="", help="逗号分隔的书名（默认全队列）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    books = BOOKS if not args.books else [b for b in BOOKS if b[0] in set(x.strip() for x in args.books.split(","))]
    if not books:
        log("[sched] no matching books")
        return 2
    log("[sched] start pid=%d books=%s" % (os.getpid(), ",".join(b[0] for b in books)))
    if args.dry_run:
        for name, title in books:
            total, term, by = stats(name)
            log("[sched] dry-run %s %s: %s" % (name, title, fmt_stats(total, term, by)))
        return 0

    stall = 0
    fail = 0
    while True:
        pending_books = []
        for name, title in books:
            total, term, by = stats(name)
            if term < total:
                pending_books.append(name)
        if not pending_books:
            log("[sched] ALL DONE")
            return 0
        name = pending_books[0]
        title = dict(books)[name]
        now = dt.datetime.now()
        bu = blocked_until(now)
        if bu is not None:
            log("[sched] pause window: %s -> %s 睡到 %s" % (
                STOP_AT.strftime("%H:%M"), RESUME_AT.strftime("%H:%M"), bu.strftime("%m-%d %H:%M")))
            sleep_until(bu)
            continue

        before = stats(name)[1]
        stop_dt, hard_dt = next_boundaries(now)
        rc, killed = run_worker(name, stop_dt, hard_dt)
        total, after, by = stats(name)
        log("[sched] book=%s %s" % (name, fmt_stats(total, after, by)))

        if after > before:
            stall = 0
            fail = 0
        else:
            if rc not in (0, None) and not killed:
                fail += 1
                log("[sched] no progress & rc=%s (fail %d/5)，60s 后重试" % (rc, fail))
                if fail >= 5:
                    log("[sched] STOP: book=%s 连续 5 次异常无进展，等人工处理" % name)
                    return 1
                time.sleep(60)
                continue
            # rc=0 且无进展：要么是 stop-at 正常退出，要么所有页已终态（由循环顶部判断）
            now = dt.datetime.now()
            bu = blocked_until(now)
            if bu is not None:
                continue
            if after >= total:
                stall = 0
                continue
            stall += 1
            log("[sched] WARN book=%s 无进展且不在避让窗口（rc=%s, stall %d/3），5min 后重试" % (name, rc, stall))
            if stall >= 3:
                log("[sched] STOP: book=%s 连续 3 轮无进展，等人工处理" % name)
                return 1
            time.sleep(300)


if __name__ == "__main__":
    sys.exit(main())
