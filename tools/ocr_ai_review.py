#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""人工队列 AI 复核：用智谱 GLM-5.3-Flash（视觉 + 高思考）对 Paddle 仲裁后仍转人工的项做判定。

用法（必须用带 PIL 的 .venv-dots 运行）：
  .venv-dots/Scripts/python.exe tools/ocr_ai_review.py --work ocr/work/660_gs --stage run
  .venv-dots/Scripts/python.exe tools/ocr_ai_review.py --work ocr/work/660_gs --stage run --limit 12 --item-id ...
  .venv-dots/Scripts/python.exe tools/ocr_ai_review.py --work ocr/work/660_gs --stage report

输入：<work>/qa/arb/result.json（ocr_arb.py judge 产物）
默认审「人工队列」= verdict ∉ {orig, crop, same}；--include-all 可重审全部。
输出：<work>/qa/ai_review/{items.jsonl, report.md}（jsonl 追加式，可续跑；已审 item_id 跳过；--force 重审）。

密钥（⚠️ 严禁把真实密钥、服务器地址写进代码或提交到 Git）：
  1) 环境变量 ZHIPU_KEY / ZHIPU_API_KEY（推荐）；
  2) 可选：设置 ASTRBOT_SSH_HOST + ASTRBOT_CMD_CONFIG 后，运行时经 ssh 读取远端
     AstrBot cmd_config.json 的 zhipu provider（不落盘、不打印）。
"""
import argparse
import base64
import io
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    from PIL import Image
except Exception as e:  # pragma: no cover
    print("[ai] 需要 PIL，请用 .venv-dots/Scripts/python.exe 运行：%r" % (e,))
    sys.exit(2)

API_URL = "https://open.bigmodel.cn/api/coding/paas/v4/chat/completions"
MODEL = "glm-5.3-flash"
AUTO_VERDICTS = {"orig", "crop", "same"}
VERDICT_ZH = {
    "orig": "整页读数对", "crop": "裁剪读数对", "paddle": "Paddle读数对", "other": "都不对(新读数)",
    "unclear": "看不清", "parse_fail": "解析失败", "api_error": "API失败",
}


# ---------------------------------------------------------------- 取 key
def get_key(cli_key=None):
    if cli_key:
        # ⚠️ --key 只适合临时调试，会留在 shell 历史/进程列表里；优先用环境变量。
        return cli_key
    env = (os.environ.get("ZHIPU_KEY") or os.environ.get("ZHIPU_API_KEY") or "").strip()
    if env:
        return env
    # 可选远端读取：主机别名与配置路径必须由环境变量传入，
    # 禁止在此写死个人服务器地址、用户名、路径或密钥。
    ssh_host = (os.environ.get("ASTRBOT_SSH_HOST") or "").strip()
    remote_cfg = (os.environ.get("ASTRBOT_CMD_CONFIG") or "").strip()
    if not ssh_host or not remote_cfg:
        print("[ai] 未设置 ZHIPU_KEY/ZHIPU_API_KEY，且未配置 ASTRBOT_SSH_HOST/ASTRBOT_CMD_CONFIG")
        return ""
    remote = (
        "import json;d=json.load(open(%r,encoding='utf-8-sig'));" % remote_cfg +
        "ok=[s['key'][0] for s in d.get('provider_sources',[]) if any('zhipu' in str(s.get(k,'')).lower() or 'bigmodel' in str(s.get(k,'')).lower() for k in ('id','provider','api_base')) and s.get('key')];"
        "print(ok[0] if ok else '')"
    )
    try:
        r = subprocess.run(["ssh", "-o", "ConnectTimeout=8", ssh_host, "python3 -c \"%s\"" % remote.replace('"', '\\"')],
                           capture_output=True, text=True, timeout=25)
        key = (r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else ""
        if key:
            return key
        print("[ai] 从家服取 key 失败:", (r.stderr or "")[:200])
    except Exception as e:
        print("[ai] 从家服取 key 异常:", repr(e)[:200])
    return ""


# ---------------------------------------------------------------- 图片
def prep_image(path, scale=2.0, max_side=2000):
    """裁剪图 → 2x LANCZOS 放大 + 限长边 → PNG bytes。"""
    im = Image.open(path)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    w, h = im.size
    nw, nh = int(w * scale), int(h * scale)
    m = max(nw, nh)
    if m > max_side:
        k = max_side / float(m)
        nw, nh = int(nw * k), int(nh * k)
    if (nw, nh) != (w, h):
        im = im.resize((nw, nh), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue(), (w, h), (nw, nh)


# ---------------------------------------------------------------- prompt
def _clip(s, n):
    s = s or ""
    return s if len(s) <= n else s[:n] + "\n…（截断）"


def build_prompt(item):
    kind = item.get("kind")
    kind_zh = "独立公式块（display）" if kind == "display" else "行内公式/行内片段（inline）"
    a = item.get("orig") or ""
    b = item.get("crop_text") or ""
    c = item.get("paddle_f") or item.get("paddle_t") or ""
    if item.get("paddle_f") and item.get("paddle_t"):
        c = item["paddle_f"]
    lines = [
        "你是考研数学/计算机教辅的 OCR 校对专家。下面是一张书籍页面的公式裁剪图，以及同一处的 OCR 读数：",
        "- A = dots.ocr 整页识别结果",
        "- B = dots.ocr 对裁剪放大图的识别结果",
        "- C = PaddleOCR 备选读数（可能为空或有明显错误）",
        "三版可能都对（仅写法/归一化差异）、可能只有一版对、也可能都错。",
        "",
        "裁剪类型：%s" % kind_zh,
        "",
        "【A 整页读数】",
        _clip(a, 1600),
        "",
        "【B 裁剪读数】",
        _clip(b, 1600),
        "",
        "【C Paddle 读数】",
        _clip(c, 1200) if c else "（空）",
        "",
        "请按步骤完成：",
        "1. 只看图片，逐字转录图中内容为 LaTeX（保留中文与标点；行内用 $...$，独立公式用 $$...$$）。",
        "2. 逐字符核对容易认错的细节：上/下标、根号次数、分式分子分母、正负号、导数撇号、点乘/省略号、括号层级、希腊字母、选项标签、数字与字母。",
        "3. 把转录结果与 A、B、C 分别比较（\\left(\\right) 与 ()、\\dfrac 与 \\frac、\\cdots 与 \\dots、空格与花括号收放视为等价）。判断哪一版与图片一致；若都不一致，给定正确 LaTeX。",
        "4. 结合数学上下文做自检：公式/等式左右是否一致、指数与次数是否合理、定义域/分母非零/量纲等是否成立；指出哪个读数在数学上明显不成立。",
        "5. 如果图片确实模糊或残缺到无法确定，verdict 填 \"unclear\"。",
        "",
        "严格只输出一个 JSON 对象（不要 markdown 代码块、不要多余文字）：",
        '{"observed_latex":"...","verdict":"orig|crop|paddle|other|unclear","correct_latex":"...","confidence":0.0到1.0,"math_check":"...","reason":"..."}',
        "verdict 含义：orig=A对；crop=B对；paddle=C对；other=都不对（correct_latex 给正确答案）；unclear=看不清。",
        "correct_latex 写你认为的图中正确 LaTeX（若 A/B/C 某版正确，可照抄该版；若只有小笔误，给修正版）。",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- 调用
def call_glm(key, prompt, img_b64):
    payload = {
        "model": MODEL,
        "thinking": {"type": "enabled"},
        "temperature": 0.2,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img_b64}},
            ],
        }],
    }
    req = urllib.request.Request(
        API_URL, data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=240) as r:
        d = json.load(r)
    sec = round(time.time() - t, 1)
    msg = (d.get("choices") or [{}])[0].get("message", {})
    content = msg.get("content") or ""
    usage = d.get("usage") or {}
    return content, usage, sec


def parse_json_reply(content):
    s = (content or "").strip()
    s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
    s = re.sub(r"\s*```$", "", s).strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    i, j = s.find("{"), s.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(s[i:j + 1])
        except Exception:
            pass
    return None


def review_one(key, item, work):
    png = os.path.join(work, item["crop_png"])
    if not os.path.exists(png):
        return {"ok": False, "error": "crop_missing:" + item["crop_png"], "verdict": "api_error"}
    raw, (w0, h0), (w1, h1) = prep_image(png)
    prompt = build_prompt(item)
    img_b64 = base64.b64encode(raw).decode()
    last_err = ""
    for attempt in (1, 2, 3, 4):
        try:
            content, usage, sec = call_glm(key, prompt if attempt == 1 else
                                           prompt + "\n\n上一次输出无法解析为 JSON，请只输出一个合法的 JSON 对象。", img_b64)
            obj = parse_json_reply(content)
            if isinstance(obj, dict) and obj.get("verdict"):
                return {"ok": True, "verdict": str(obj.get("verdict")).strip().lower(),
                        "observed_latex": obj.get("observed_latex", ""),
                        "correct_latex": obj.get("correct_latex", ""),
                        "confidence": obj.get("confidence"),
                        "math_check": obj.get("math_check", ""),
                        "reason": obj.get("reason", ""),
                        "seconds": sec, "usage": usage, "img": [w0, h0, w1, h1],
                        "raw": (content or "")[:4000]}
            last_err = "parse_fail:" + (content or "")[:200]
        except Exception as e:
            last_err = "api_err:" + repr(e)[:200]
            code = getattr(e, "code", None)
            if code == 429:
                time.sleep(3 + 3 * attempt + random.random() * 2)   # 限流退避
                continue
            time.sleep(1.5 * attempt)
    return {"ok": False, "error": last_err, "verdict": "api_error"}


# ---------------------------------------------------------------- 汇总
def load_items(work, include_all=False, only=None):
    res_path = os.path.join(work, "qa", "arb", "result.json")
    res = json.load(open(res_path, encoding="utf-8"))
    items = res if include_all else [x for x in res if x.get("verdict") not in AUTO_VERDICTS]
    if only:
        s = set(only)
        items = [x for x in items if x["item_id"] in s]
    return items


def read_done(path):
    done = {}
    if os.path.exists(path):
        for ln in open(path, encoding="utf-8"):
            ln = ln.strip()
            if not ln:
                continue
            try:
                d = json.loads(ln)
                if d.get("ok"):
                    done[d["item_id"]] = d
            except Exception:
                continue
    return done


def stage_run(work, key, include_all, limit, only, force, concurrency):
    out_dir = os.path.join(work, "qa", "ai_review")
    os.makedirs(out_dir, exist_ok=True)
    items_path = os.path.join(out_dir, "items.jsonl")
    todo = load_items(work, include_all, only)
    done = {} if force else read_done(items_path)
    pending = [x for x in todo if x["item_id"] not in done]
    if limit:
        pending = pending[:limit]
    print("[ai] todo=%d done=%d pending=%d concurrency=%d model=%s" % (
        len(todo), len(done), len(pending), concurrency, MODEL), flush=True)
    if not pending:
        return
    if not key:
        print("[ai] 没有可用 key，退出", flush=True)
        sys.exit(3)
    if force and os.path.exists(items_path):
        bak = items_path + ".bak%d" % int(time.time())
        os.replace(items_path, bak)
    lock = threading.Lock()
    f = open(items_path, "a", encoding="utf-8")
    t0 = time.time()

    def job(it):
        r = review_one(key, it, work)
        rec = {"item_id": it["item_id"], "tag": it.get("tag"), "kind": it.get("kind"), "idx": it.get("idx"),
               "arb_verdict": it.get("verdict"), "arb_votes": it.get("votes"),
               "crop_png": it.get("crop_png"), "orig": _clip(it.get("orig"), 1200),
               "crop_text": _clip(it.get("crop_text"), 1200),
               "paddle_f": _clip(it.get("paddle_f"), 800)}
        rec.update(r)
        return rec

    n = 0
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futs = {ex.submit(job, it): it for it in pending}
        for fut in as_completed(futs):
            it = futs[fut]
            try:
                rec = fut.result()
            except Exception as e:
                rec = {"item_id": it["item_id"], "ok": False, "error": repr(e)[:200], "verdict": "api_error"}
            with lock:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                n += 1
            print("[ai] %d/%d %-30s %s conf=%s %.1fs %s" % (
                n, len(pending), rec.get("item_id"), rec.get("verdict"),
                rec.get("confidence"), rec.get("seconds") or 0, (rec.get("reason") or rec.get("error") or "")[:70]),
                flush=True)
    f.close()
    print("[ai] run done %d items in %.1fs" % (n, time.time() - t0), flush=True)


def stage_report(work):
    out_dir = os.path.join(work, "qa", "ai_review")
    items_path = os.path.join(out_dir, "items.jsonl")
    res = json.load(open(os.path.join(work, "qa", "arb", "result.json"), encoding="utf-8"))
    arb = {x["item_id"]: x for x in res}
    rows = []
    if os.path.exists(items_path):
        for ln in open(items_path, encoding="utf-8"):
            ln = ln.strip()
            if ln:
                try:
                    rows.append(json.loads(ln))
                except Exception:
                    pass
    # 以 item_id 去重取最后一条
    last = {}
    for r in rows:
        last[r["item_id"]] = r
    rows = list(last.values())
    ok = [r for r in rows if r.get("ok")]
    from collections import Counter
    cn = Counter(r.get("verdict") for r in ok)
    ce = Counter(r.get("verdict") for r in rows if not r.get("ok"))
    confs = [float(r["confidence"]) for r in ok if isinstance(r.get("confidence"), (int, float))]
    lines = ["# AI 复核报告（GLM-5.3-Flash 高思考）· " + os.path.basename(os.path.normpath(work)), "",
             "- 模型: %s；带图 2x 放大；输入 A/B/C 三版读数；输出 JSON（observed_latex/verdict/correct_latex/confidence/math_check/reason）" % MODEL,
             "- 已审: %d 项（成功 %d / 失败 %d）；人口队列总数: %d" % (len(rows), len(ok), len(rows) - len(ok), len([x for x in res if x.get('verdict') not in AUTO_VERDICTS])),
             "- 裁决分布: " + ", ".join("%s=%d" % (k, v) for k, v in cn.most_common()),
             "- 失败分布: " + (", ".join("%s=%d" % (k, v) for k, v in ce.most_common()) or "无"),
             ]
    if confs:
        lines.append("- 置信度: 均值 %.2f / 中位 %.2f / <0.7 的 %d 项" % (
            sum(confs) / len(confs), sorted(confs)[len(confs) // 2], sum(1 for c in confs if c < 0.7)))
    # 交叉表：arb 原裁决 × AI 裁决
    keys = sorted({r.get("arb_verdict") for r in ok})
    aivs = [k for k in ["orig", "crop", "paddle", "other", "unclear"] if cn.get(k)]
    lines += ["", "## 原仲裁裁决 × AI 复核", "", "| 原裁决(转人工类型) | 项数 | " + " | ".join(aivs) + " |", "|---|" + "---|" * (1 + len(aivs))]
    for k in keys:
        sub = [r for r in ok if r.get("arb_verdict") == k]
        cc = Counter(r.get("verdict") for r in sub)
        lines.append("| %s | %d | %s |" % (k, len(sub), " | ".join(str(cc.get(a, 0)) for a in aivs)))
    lines += ["", "## 低置信/看不清/失败（需人工）", ""]
    hard = [r for r in rows if (not r.get("ok")) or r.get("verdict") in ("unclear", "api_error") or
            (isinstance(r.get("confidence"), (int, float)) and float(r["confidence"]) < 0.7)]
    for r in hard[:200]:
        lines.append("- %s arb=%s → ai=%s conf=%s %s" % (r["item_id"], r.get("arb_verdict"), r.get("verdict"),
                                                       r.get("confidence"), (r.get("reason") or r.get("error") or "")[:80]))
    lines += ["", "## 明细", "",
              "| item_id | kind | 原裁决 | AI | conf | observed_latex / 摘要 |", "|---|---|---|---|---|---|"]
    for r in rows:
        s = (r.get("correct_latex") or r.get("observed_latex") or r.get("orig") or "").replace("\n", " ").replace("|", "\\|")[:110]
        lines.append("| %s | %s | %s | %s | %s | `%s` |" % (
            r["item_id"], r.get("kind", ""), r.get("arb_verdict", ""), r.get("verdict", ""),
            r.get("confidence", ""), s))
    md = os.path.join(out_dir, "report.md")
    open(md, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    # 机器可读 summary
    summ = {"rows": len(rows), "ok": len(ok), "verdicts": dict(cn), "errors": dict(ce),
            "mean_conf": round(sum(confs) / len(confs), 3) if confs else None}
    json.dump(summ, open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[ai] report -> %s  %s" % (md, json.dumps(summ, ensure_ascii=False)), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--stage", default="run", choices=["run", "report"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="", help="逗号分隔 item_id 白名单（调试）")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--include-all", action="store_true")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--model", default="")
    ap.add_argument("--key", default="")
    a = ap.parse_args()
    global MODEL
    if a.model:
        MODEL = a.model
    work = a.work
    if a.stage == "run":
        key = get_key(a.key)
        only = [s.strip() for s in a.only.split(",") if s.strip()] if a.only else None
        stage_run(work, key, a.include_all, a.limit, only, a.force, a.concurrency)
    stage_report(work)


if __name__ == "__main__":
    main()
