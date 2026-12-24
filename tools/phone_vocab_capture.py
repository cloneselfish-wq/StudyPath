# -*- coding: utf-8 -*-
"""手机（鸿蒙/百词斩）单词列表自动截屏 + 滑动 + OCR 采集。

场景：百词斩「单词列表」不能导出，用 hdc 截屏 + PaddleOCR 把屏幕上的
英文单词和右侧状态（已熟识 / 已逾期N天 / 学习中 / 未学习）逐屏读出来。
会额外识别页头「共N词」，用于校验采集是否完整（--tag 区分不同的词书列表）。

用法（必须用 .venv-paddle 的 python 运行，里面装了 paddleocr）:
  # 1) 离线解析单张截图（不连手机，测试用）
  .venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py \
      --from-img .tmp/shot.jpg --out .tmp/bcz_words.json

  # 2) 真机自动滚动采集（先把手机解锁、打开百词斩「单词列表」页，保持亮屏）
  #    两遍采集（核心词汇 / 完整考纲词汇）请分别用 --tag core / --tag all，见 README：
  .venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py \
      --tag core --out .tmp/bcz_core.json --max-screens 400 --swipe-dist 1400 --wait 0.8
  .venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py \
      --tag all  --out .tmp/bcz_all.json  --max-screens 600 --swipe-dist 1400 --wait 0.8

参数:
  --hdc PATH         hdc.exe 路径（默认取 HDC 环境变量或 DevEco 自带路径）
  --remote-serial    多设备时指定 hdc -t <id>
  --swipe N          每屏向上滑动的像素（默认 700，约 3 行；留重叠防气泡遮挡）
  --wait F           滑动后等待秒数（默认 1.0）
  --max-screens N    最多截多少屏（默认 400）
  --no-swipe         只采当前屏，不滑动
  --vocab DB_PATH    用 SQLite words 表做校验/纠错（默认 data/studypath.db，存在才用）
  --device gpu|cpu   推理设备（默认先 gpu:0 失败回退 cpu）
  --tag NAME         本次采集的列表名（如 core=核心词汇 / all=完整考纲词汇），写入输出 JSON
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_HDC = r"Y:/DevEco/DevEco Studio/sdk/default/openharmony/toolchains/hdc.exe"
REMOTE_SNAP = "/data/local/tmp/bcz_cap.jpeg"

WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'\- ]{1,30}$")
COUNT_RE = re.compile(r"共\s*([0-9]{2,5})\s*词")
COUNT_RE2 = re.compile(r"^\s*([0-9]{2,5})\s*词\s*$")
UI_WORDS = {"abc", "ok", "wifi", "hd", "vol", "usb"}

STATUS_MAP = [
    ("已熟识", "known"),
    ("熟识", "known"),
    ("已斩", "known"),
    ("已掌握", "known"),
    ("学习中", "learning"),
    ("未学习", "new"),
    ("已新", "new"),
    ("逾期", "overdue"),
]

# 百词斩 2026-12 新版界面：学习中/已学词右侧显示「下次复习:N天后」（可能带尾随 >）
REVIEW_RE = re.compile(r"(?:下次|下|次)?\s*复\s*习?\s*[:：]?\s*(\d+)\s*天\s*后")


def norm_status(text):
    t = (text or "").strip()
    m = REVIEW_RE.search(t)
    if m:
        return "learning", t
    for kw, code in STATUS_MAP:
        if kw in t:
            return code, t
    return "", t


def hdc_run(hdc, serial, args, timeout=25):
    cmd = [hdc]
    if serial:
        cmd += ["-t", serial]
    cmd += args
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as e:
        return 1, str(e)


def hdc_targets(hdc):
    try:
        out = subprocess.run([hdc, "list", "targets"], capture_output=True, timeout=15).stdout.decode("utf-8", "replace")
    except Exception as e:
        return [], str(e)
    ids = [ln.strip() for ln in out.replace("\r", "").splitlines() if ln.strip() and "Empty" not in ln and not ln.strip().startswith("[")]
    return ids, out


def snapshot(hdc, serial, local_path, retries=3):
    for i in range(retries):
        if os.path.exists(local_path):
            os.remove(local_path)
        hdc_run(hdc, serial, ["shell", "rm -f %s" % REMOTE_SNAP])
        code, out = hdc_run(hdc, serial, ["shell", "snapshot_display -f %s" % REMOTE_SNAP])
        code2, out2 = hdc_run(hdc, serial, ["file", "recv", REMOTE_SNAP, local_path])
        if os.path.exists(local_path) and os.path.getsize(local_path) > 20000:
            return True
        time.sleep(1.0 + i)
    print("[cap] snapshot failed:", out.strip()[:120], out2.strip()[:120], flush=True)
    return False


def swipe_up(hdc, serial, x, y1, y2, speed=1200):
    # 优先 uinput 触摸拖拽（~1.4s）；uitest swipe 要 ~2.4s，长列表采集时慢一倍
    code, out = hdc_run(hdc, serial, ["shell", "uinput -T -g %d %d %d %d 500 1100" % (x, y1, x, y2)])
    if code == 0 and "invalid" not in out.lower() and "error" not in out.lower() and "fail" not in out.lower():
        return out
    # 备选：OpenHarmony uitest 手势（滑动速度单位 px/s）
    code, out = hdc_run(hdc, serial, ["shell", "uitest uiInput swipe %d %d %d %d %d" % (x, y1, x, y2, speed)])
    return out


def load_ocr(device="gpu"):
    from paddleocr import PaddleOCR
    kw = dict(lang="en", use_doc_orientation_classify=False, use_doc_unwarping=False,
              use_textline_orientation=False)
    if device != "cpu":
        try:
            return PaddleOCR(device="gpu:0", **kw)
        except Exception as e:
            print("[cap] gpu ocr init failed -> cpu:", str(e)[:120], flush=True)
    return PaddleOCR(device="cpu", **kw)


def ocr_dets(ocr, img_path):
    """返回 [(y_mid, x0, x1, h, score, text)] 按 y 排序。"""
    rows = []
    try:
        res = ocr.predict(img_path)
    except Exception as e:
        print("[cap] ocr error:", str(e)[:150], flush=True)
        return rows
    for r in res:
        d = r.json["res"] if hasattr(r, "json") else r
        if isinstance(d, dict) and "res" in d and isinstance(d["res"], dict):
            d = d["res"]
        texts = d.get("rec_texts", [])
        scores = d.get("rec_scores", [])
        polys = d.get("rec_polys", None)
        if polys is None:
            polys = d.get("dt_polys", [])
        for t, s, poly in zip(texts, scores, polys):
            try:
                xs = [float(pt[0]) for pt in poly]
                ys = [float(pt[1]) for pt in poly]
            except Exception:
                continue
            rows.append((int(sum(ys) / len(ys)), int(min(xs)), int(max(xs)), int(max(ys) - min(ys)), float(s), str(t).strip()))
    rows.sort(key=lambda r: r[0])
    return rows


def parse_screen(rows, W, H):
    """从一屏 OCR 结果中提取 (单词, 状态, 页头信息) 列表；过滤顶部导航/底部气泡/中文状态。"""
    words = []
    statuses = []
    meta = {"list_count": None}
    # 新版百词斩底部悬浮工具条（速听/速刷/单词选义/拼写/听写）是不透明气泡，
    # 落在该带的文字都是被遮住的残片（如 ig / th / in / 卜次复习:10天后），
    # 一律丢弃；同一行会在下一屏滑到上方后完整出现。
    tb_top, tb_bot = 0.86 * H, 0.95 * H
    for y, x0, x1, h, s, t in rows:
        if not t:
            continue
        # 页头「共N词」（例如 共5063词 / 共2259词），用于校验采集完整性
        if meta["list_count"] is None and y < 0.30 * H:
            m = COUNT_RE.search(t) or COUNT_RE2.match(t)
            if m:
                meta["list_count"] = int(m.group(1))
        if tb_top <= y <= tb_bot:
            continue
        # 右侧中文状态
        if x0 > 0.50 * W and y > 0.14 * H and s >= 0.5:
            code, raw = norm_status(t)
            if code:
                statuses.append({"y": y, "x0": x0, "code": code, "raw": raw})
                continue
        # 左侧英文单词
        if x0 >= 0.38 * W or y < 0.17 * H or y > 0.985 * H:
            continue
        if s < 0.55:
            continue
        tt = t.replace("’", "'").strip()
        if not WORD_RE.match(tt):
            continue
        if tt.lower() in UI_WORDS:
            continue
        if len(tt.replace(" ", "")) < 2:
            continue
        words.append({"word": tt, "y": y, "x0": x0, "h": h, "score": round(s, 3)})

    out = []
    for w in words:
        st = ""
        best = 10 ** 9
        for s0 in statuses:
            dy = abs(s0["y"] - w["y"])
            if dy < 95 and dy < best:
                best = dy
                st = s0["code"]
        out.append({"word": w["word"], "status": st, "y": w["y"], "score": w["score"]})
    out.sort(key=lambda d: d["y"])
    return out, statuses, meta


def load_vocab(db_path):
    if not db_path or not os.path.exists(db_path):
        return set()
    import sqlite3
    try:
        con = sqlite3.connect(db_path)
        return {r[0].strip().lower() for r in con.execute("SELECT word FROM words") if r and r[0]}
    except Exception as e:
        print("[cap] load vocab failed:", e, flush=True)
        return set()


def resolve_words(entries, vocab):
    """用 NETEM 底库做提示，不清洗/不改写识别结果。

    注意：NETEM 底库只有 5530 条，缺很多百词斩里的派生词/美式拼写
    （conventional / attendance / recognize ...），之前按编辑距离自动
    “纠正”会把 recognize→recognise、abort→about、tactics→tactic 改错；
    现在只在 unresolved 里列出不在底库的词供人工复核，单词原样保留。
    不自动丢弃短词：bun / arc 这类 3 字母真词会因有更长同前缀词（bunch /
    architect）被误删（2026-12-24 all 采集实测丢过 2 个真词），所以只提示不删除，
    多余碎片靠「总数 vs 页头共N词」对账后人工剔除。

    entries: [{"word","status",...}] 按采集顺序
    返回: (clean, unresolved, notes)
    """
    clean, unresolved, notes = [], [], []
    for e in entries:
        w = e["word"]
        wl = w.lower()
        if not vocab or wl in vocab:
            clean.append(e)
            continue
        unresolved.append({"word": w, "status": e.get("status", ""), "suggest": []})
        clean.append(e)
    return clean, unresolved, notes


def edit1(a, b):
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        return len(diff) == 1
    if la > lb:
        a, b = b, a
    i = j = 0
    skipped = False
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
        elif skipped:
            return False
        else:
            skipped = True
            j += 1
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hdc", default=os.environ.get("HDC") or DEFAULT_HDC)
    ap.add_argument("--serial", default="")
    ap.add_argument("--from-img", default="")
    ap.add_argument("--tag", default="", help="列表标签，如 core / all")
    ap.add_argument("--out", default=os.path.join(ROOT, ".tmp", "bcz_words.json"))
    ap.add_argument("--work-dir", default="", help="截屏缓存目录（默认 .tmp/phone_cap/<tag>）")
    ap.add_argument("--swipe-dist", type=int, default=700)
    ap.add_argument("--wait", type=float, default=1.0)
    ap.add_argument("--max-screens", type=int, default=400)
    ap.add_argument("--no-swipe", action="store_true")
    ap.add_argument("--vocab", default=os.path.join(ROOT, "data", "studypath.db"))
    ap.add_argument("--device", default="gpu", choices=["gpu", "cpu"])
    args = ap.parse_args()

    hdc = args.hdc if os.path.exists(args.hdc) else (shutil.which("hdc") or args.hdc)
    if not args.work_dir:
        args.work_dir = os.path.join(ROOT, ".tmp", "phone_cap", args.tag or "run")
    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    vocab = load_vocab(args.vocab)
    ocr = load_ocr(args.device)
    print("[cap] ocr ready, vocab=%d" % len(vocab), flush=True)

    screens = []  # [{"idx":k,"t":..,"parsed":[...],"secs":..}]

    if args.from_img:
        from PIL import Image
        W, H = Image.open(args.from_img).size
        dets = ocr_dets(ocr, args.from_img)
        parsed, statuses, meta = parse_screen(dets, W, H)
        screens.append({"idx": 0, "t": time.strftime("%H:%M:%S"), "parsed": parsed,
                        "n_dets": len(dets), "list_count": meta["list_count"]})
        print("[cap] from-img words=%d list_count=%s" % (len(parsed), meta["list_count"]), flush=True)
        for p in parsed:
            print("   %-22s %s" % (p["word"], p["status"]), flush=True)
    else:
        if not os.path.exists(hdc):
            raise SystemExit("hdc not found: %s" % hdc)
        ids, _raw = hdc_targets(hdc)
        serial = args.serial or (ids[0] if ids else "")
        if not ids and not serial:
            raise SystemExit("hdc list targets 为空：请确认手机已插线并打开 USB 调试")
        print("[cap] device:", serial or ids, flush=True)
        hdc_run(hdc, serial, ["shell", "power-shell wakeup"])
        hdc_run(hdc, serial, ["shell", "power-shell timeout -o 3600000"])

        seen = set()
        list_count = None
        dry_screens = 0
        extra_after_last = 0
        last_count = -1
        for idx in range(args.max_screens):
            img = os.path.join(args.work_dir, "s%03d.jpg" % idx)
            if not snapshot(hdc, serial, img):
                print("[cap] screen %d snapshot failed, retry once" % idx, flush=True)
                time.sleep(2.0)
                if not snapshot(hdc, serial, img):
                    break
            from PIL import Image
            W, H = Image.open(img).size
            t0 = time.time()
            dets = ocr_dets(ocr, img)
            parsed, _statuses, meta = parse_screen(dets, W, H)
            new_words = [p["word"] for p in parsed if p["word"].lower() not in seen]
            for p in parsed:
                seen.add(p["word"].lower())
            if meta["list_count"]:
                list_count = meta["list_count"]
            screens.append({"idx": idx, "t": time.strftime("%H:%M:%S"), "parsed": parsed,
                            "n_dets": len(dets), "list_count": meta["list_count"]})
            print("[cap] #%03d %dx%d words=%d new=%d total=%d/%s ocr=%.1fs" % (
                idx, W, H, len(parsed), len(new_words), len(seen),
                list_count if list_count else "?", time.time() - t0), flush=True)

            if args.no_swipe:
                break
            if len(new_words) == 0:
                dry_screens += 1
                extra_after_last += 1
                if dry_screens >= 3:
                    print("[cap] 连续 3 屏无新词，结束", flush=True)
                    break
                time.sleep(0.6)
                # 仍滑一次（可能刚好卡在页面底部）
            else:
                dry_screens = 0
                extra_after_last = 0
            x = W // 2
            y1 = int(H * 0.74)
            y2 = y1 - args.swipe_dist
            swipe_up(hdc, serial, x, y1, y2)
            time.sleep(args.wait)

    # 合并按采集顺序去重（先出现的为准；后续出现补空状态）
    merged = {}
    order = []
    for sc in screens:
        for p in sc["parsed"]:
            k = p["word"].lower()
            if k not in merged:
                merged[k] = {"word": p["word"], "status": p["status"], "first_screen": sc["idx"], "screens": [sc["idx"]]}
                order.append(k)
            else:
                e = merged[k]
                if p["status"] and not e["status"]:
                    e["status"] = p["status"]
                if sc["idx"] not in e["screens"]:
                    e["screens"].append(sc["idx"])
    entries = [merged[k] for k in order]
    clean, unresolved, notes = resolve_words(entries, vocab)

    list_count = None
    for sc in screens:
        if sc.get("list_count"):
            list_count = sc["list_count"]
            break
    out = {
        "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tag": args.tag,
        "list_count": list_count,
        "screens": len(screens),
        "raw_count": len(entries),
        "count": len(clean),
        "words": [{"word": e["word"], "status": e.get("status", ""), "first_screen": e.get("first_screen")} for e in clean],
        "unresolved": unresolved,
        "notes": notes,
        "screens_detail": screens,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("[cap] saved %s tag=%s words=%d/%s raw=%d unresolved=%d notes=%d screens=%d" % (
        args.out, args.tag or "-", out["count"], list_count or "?", out["raw_count"],
        len(unresolved), len(notes), len(screens)), flush=True)
    from collections import Counter
    print("[cap] status:", dict(Counter(w["status"] or "?" for w in out["words"])), flush=True)
    if list_count and abs(out["count"] - list_count) > max(3, int(list_count * 0.02)):
        print("[cap] ⚠️ 采集数(%d)与页头「共%d词」不一致，可能有漏词/重复或列表未到底，请检查后重跑本遍"
              % (out["count"], list_count), flush=True)
    if unresolved:
        print("[cap] unresolved:", unresolved[:10], flush=True)


if __name__ == "__main__":
    main()
