# -*- coding: utf-8 -*-
"""Paddle 第三意见仲裁：对「整页 dots vs 裁剪重跑 dots」冲突项，用 PaddleOCR
单任务模型（公式: PP-FormulaNet_plus-L；文本行: PP-OCRv5_server_rec）读同一裁剪图，
再按「差异块投影投票」判 Paddle 支持哪一版。

思路（不依赖 Paddle 输出与 dots 完全同格式）：
  1. 两版归一化文本 a、b 做对齐，切成若干「分歧块」（a_i vs b_i）；
  2. 把 a 的对齐投影到 Paddle 文本 p 上，取出 p 在对应位置的读数 slot_i；
  3. slot_i == a_i → 投整页稿；slot_i == b_i → 投裁剪版；都不是 → none；
  4. 票多者胜；平票 / 全 none → 无法仲裁。

用法（系统 python 即可，无 PIL 依赖）：
  python tools/ocr_arb.py --work ocr/work/660_gs --stage all --n-display 12 --n-inline 12
  python tools/ocr_arb.py --work ocr/work/660_gs --stage judge      # 只重判，不重跑 Paddle
输出: <work>/qa/arb/{sample,jobs,paddle_out,result}.json + report.md
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from collections import Counter
from difflib import SequenceMatcher

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ocr_qa as qa  # noqa: E402

PADDLE_PY = os.path.join(ROOT, ".venv-paddle", "Scripts", "python.exe")
PADDLE_ARB = os.path.join(HERE, "paddle_arb.py")


# ---------------------------------------------------------------- 归一化（仲裁专用）
def full_frac(s):
    """把 \\frac{A}{B}（支持嵌套花括号）完整展开为 A/B；norm_tex 里的 _flat_frac 只跑 5 轮且不认嵌套。"""
    for _ in range(60):
        i = s.find("\\frac")
        if i < 0:
            break
        j = i + 5
        args = []
        ok = True
        for _k in range(2):
            while j < len(s) and s[j] == " ":
                j += 1
            if j >= len(s) or s[j] != "{":
                ok = False
                break
            d = 0
            st = j
            while j < len(s):
                if s[j] == "{":
                    d += 1
                elif s[j] == "}":
                    d -= 1
                    if d == 0:
                        break
                j += 1
            if j >= len(s):
                ok = False
                break
            args.append(s[st + 1:j])
            j += 1
        if not ok or len(args) != 2:
            break
        a, b = args
        pa = a if re.fullmatch(r"[A-Za-z0-9.]+", a) else "(%s)" % a
        pb = b if re.fullmatch(r"[A-Za-z0-9.]+", b) else "(%s)" % b
        s = s[:i] + pa + "/" + pb + s[j:]
    return s


def canon(s, is_paddle=False):
    """dots/Paddle 输出 → 可比对的标准串。"""
    if is_paddle:
        s = re.sub(r"\\boxed\{([^{}]*)\}", r"\1", s or "")
    s = qa.norm_tex(s or "")
    s = re.sub(r"\\textcolor\{[^{}]*\}\{([^{}]*)\}", r"\1", s)
    s = full_frac(s)
    s = re.sub(r"\^\{(['*]+)\}", r"^\1", s)
    s = re.sub(r"([_^])\{([+\-=,]|\\prime)\}", r"\1\2", s)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"([_^])\{([A-Za-z0-9]|\\[A-Za-z]+)\}", r"\1\2", s)
    s = re.sub(r"^\([A-D]\)", "", s)   # 选项标签 (D) 两版都可能带/不带
    return s


def fnorm(text):
    """只取公式段（$..$/$$..$$）归一化拼接——inline 行与 Paddle 公式通道比对用。"""
    return "".join(canon(x) for x in qa.formula_spans(text or ""))


def strip_cjk(s):
    return "".join(ch for ch in s if not ("\u4e00" <= ch <= "\u9fff"))


def _slot_cands(p, L, R, sa, sb):
    """返回 p 中差异槽位的候选窗口列表（借左右等值锚 L/R 定位，窗口长 = max(|sa|,|sb|)+1）。"""
    win = max(len(sa), len(sb)) + 1
    cands = []
    if L:
        start = 0
        while True:
            k = p.find(L, start)
            if k < 0:
                break
            pos = k + len(L)
            if R:
                e = p.find(R, pos, pos + win + len(R) + 8)
                if e >= 0:
                    cands.append(p[pos:e])
            cands.append(p[pos:pos + win])
            start = k + 1
    if R:
        start = 0
        while True:
            idx = p.find(R, start)
            if idx < 0:
                break
            cands.append(p[max(0, idx - win):idx])
            start = idx + 1
    return cands


def _bsim(block, w):
    if not block:
        return 0.0
    if w.startswith(block):
        return 1.0
    if block in w:
        return 0.95
    return SequenceMatcher(None, w[:len(block)] if len(w) >= len(block) else w, block).ratio()


def _block_vote(w, sa, sb, R):
    """单个分歧块：paddle 在槽位窗口 w 的读数像哪一版。返回 (verdict, score)。

    verdict: orig / crop / p_new（paddle 读了第三种内容）/ skip（纯中文等非公式差异）
    """
    if sa and sb:
        s1, s2 = _bsim(sa, w), _bsim(sb, w)
        if s1 >= 0.75 and s1 > s2 + 0.15:
            return "orig", s1
        if s2 >= 0.75 and s2 > s1 + 0.15:
            return "crop", s2
        return "p_new", max(s1, s2)
    if sa:  # 裁剪版此处为空
        s = _bsim(sa, w)
        if s >= 0.75:
            return "orig", s
        # paddle 槽位没有 sa、而是直接接上后文 R → 空的那版（crop）对
        if w == "" or (R and R.startswith(w)):
            return "crop", 1.0
        return "p_new", s
    s = _bsim(sb, w)
    if s >= 0.75:
        return "crop", s
    if w == "" or (R and R.startswith(w)):
        return "orig", 1.0
    return "p_new", s


def diff_vote(a, b, p):
    """a=整页稿标准串, b=裁剪稿标准串, p=Paddle 标准串。返回 (verdict, votes, detail)。"""
    empty = {"orig": 0, "crop": 0, "none": 0, "pnew": 0, "skip": 0}
    if not a or not p:
        return "no_data", dict(empty), []
    if a == b:
        return "same", dict(empty), []
    votes = dict(empty)
    detail = []
    ops = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for idx, (tag, i1, i2, j1, j2) in enumerate(ops):
        if tag == "equal":
            continue
        sa, sb = a[i1:i2], b[j1:j2]
        if not strip_cjk(sa) and not strip_cjk(sb):
            votes["skip"] += 1
            detail.append({"a": sa, "b": sb, "p": "", "v": "skip"})
            continue
        L = ""
        for k in range(idx - 1, -1, -1):
            if ops[k][0] == "equal":
                _, e1, e2, _, _ = ops[k]
                L = a[max(e1, e2 - 12):e2]
                break
        R = ""
        for k in range(idx + 1, len(ops)):
            if ops[k][0] == "equal":
                _, e1, e2, _, _ = ops[k]
                R = a[e1:min(e2, e1 + 12)]
                break
        cands = _slot_cands(p, L, R, sa, sb)
        if not cands and not L and not R:
            cands = [p]  # 整串单一差异块无锚（多为裁剪版读空）：直接拿整串比
        best = None
        for w in cands:
            v, sc = _block_vote(w, sa, sb, R)
            key = (v in ("orig", "crop"), sc)
            if best is None or key > best[0]:
                best = (key, w, v, sc)
        if best is None:
            w, v = "", "p_new"
        else:
            _, w, v, _ = best
        if v == "p_new":
            votes["pnew"] += 1
        else:
            votes[v] += 1
        detail.append({"a": sa, "b": sb, "p": w, "v": v})
    n_o, n_c, n_p = votes["orig"], votes["crop"], votes["pnew"]
    if n_p > 0 and n_o == 0 and n_c == 0:
        verdict = "paddle_new"
    elif n_p > 0 and (n_o or n_c):
        verdict = "mixed"
        if n_o > n_c:
            verdict = "orig+new"
        elif n_c > n_o:
            verdict = "crop+new"
    elif n_o == 0 and n_c == 0:
        verdict = "no_arb"
    elif n_o > n_c:
        verdict = "orig"
    elif n_c > n_o:
        verdict = "crop"
    else:
        verdict = "tie"
    return verdict, votes, detail


def cjk_sim(a, b):
    """中文正文相似度（inline 文本通道辅助）。"""
    def cj(s):
        s = re.sub(r"\$\$[\s\S]*?\$\$", "", s or "")
        s = re.sub(r"(?<!\$)\$[^$\n]+\$(?!\$)", "", s)
        return "".join(re.findall(r"[\u4e00-\u9fff]", s))
    x, y = cj(a), cj(b)
    if not x and not y:
        return 1.0
    return round(SequenceMatcher(None, x, y).ratio(), 3)


VERDICT_ZH = {
    "orig": "整页✓", "crop": "裁剪✓", "tie": "平票", "no_arb": "无仲裁", "no_data": "无数据",
    "same": "两版同", "paddle_bad": "Paddle复读", "paddle_new": "Paddle第三读数",
    "orig+new": "整页+新读", "crop+new": "裁剪+新读", "mixed": "混合",
}


# ---------------------------------------------------------------- 抽样
def prepare(work, n_display, n_inline, seed, include_all_syntax=True):
    triage = json.load(open(os.path.join(work, "qa", "triage.json"), encoding="utf-8"))
    disp, inl, syn = [], [], []
    seen = set()
    for p in triage["pages"]:
        for b in p.get("blocking", []):
            cat = b.get("category")
            crop = b.get("crop_png") or ""
            if cat in ("crop_empty", "crop_defect") or not crop:
                continue
            full = os.path.join(work, crop)
            if not os.path.exists(full):
                continue
            key = (p["tag"], b["idx"], b["kind"])
            if key in seen:
                continue
            seen.add(key)
            item = {
                "tag": p["tag"], "page": p.get("page"), "kind": b["kind"], "category": cat,
                "idx": b["idx"], "bbox": b.get("bbox"), "crop_png": crop,
                "orig": b.get("orig", ""), "crop_text": b.get("crop_text", ""),
            }
            if cat == "orig_syntax":
                syn.append(item)
            elif b["kind"] == "display":
                disp.append(item)
            else:
                inl.append(item)
    rnd = random.Random(seed)
    rnd.shuffle(disp)
    rnd.shuffle(inl)
    picked = []
    if include_all_syntax:
        picked += syn
    picked += disp[:max(0, n_display - (len(syn) if include_all_syntax else 0))]
    picked += inl[:n_inline]
    for it in picked:
        it["item_id"] = "%s#%s#%s" % (it["tag"], it["kind"], it["idx"])
    out = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "work": work, "seed": seed,
        "pools": {"display_conflict": len(disp), "inline_conflict": len(inl), "orig_syntax": len(syn)},
        "items": picked,
    }
    return out


def make_jobs(sample, work):
    jobs = []
    for it in sample["items"]:
        img = os.path.join(work, it["crop_png"])
        if it["kind"] == "display":
            jobs.append({"id": it["item_id"] + "|f", "img": img, "mode": "formula"})
        else:
            jobs.append({"id": it["item_id"] + "|f", "img": img, "mode": "formula"})
            jobs.append({"id": it["item_id"] + "|t", "img": img, "mode": "text"})
    return jobs


def judge(sample, paddle_out):
    res = []
    for it in sample["items"]:
        iid = it["item_id"]
        pf = (paddle_out.get(iid + "|f") or {})
        pt = (paddle_out.get(iid + "|t") or {})
        rec = dict(it)
        rec["paddle_f"] = pf.get("text", "") if pf.get("ok") else ""
        rec["paddle_t"] = pt.get("text", "") if pt.get("ok") else ""
        rec["paddle_f_sec"] = pf.get("seconds")
        rec["paddle_t_sec"] = pt.get("seconds")
        rec["paddle_err"] = pf.get("error") or pt.get("error") or ""
        deg = None
        if rec["paddle_f"]:
            rep, _seg = qa._max_repeat(rec["paddle_f"], 24)
            if rep >= 6:
                deg = "loop(x%d)" % rep
            elif len(rec["paddle_f"]) > 8000:
                deg = "too_long(%d)" % len(rec["paddle_f"])
        if deg:
            rec["paddle_degenerate"] = deg
        if it["kind"] == "display":
            a, b = canon(it["orig"]), canon(it["crop_text"])
            p = canon(rec["paddle_f"], is_paddle=True)
            verdict, votes, detail = diff_vote(a, b, p)
            if deg:
                verdict = "paddle_bad"
            rec.update({"route": "formula", "a": a, "b": b, "p": p,
                        "verdict": verdict, "votes": votes, "diff_detail": detail})
        else:
            a = strip_cjk(fnorm(it["orig"])).replace("_BLANK_", "")
            b = strip_cjk(fnorm(it["crop_text"])).replace("_BLANK_", "")
            p = strip_cjk(canon(rec["paddle_f"], is_paddle=True)).replace("_BLANK_", "")
            verdict, votes, detail = diff_vote(a, b, p)
            if deg:
                verdict = "paddle_bad"
            tsim = {"orig": cjk_sim(it["orig"], rec["paddle_t"]),
                    "crop": cjk_sim(it["crop_text"], rec["paddle_t"])} if rec["paddle_t"] else {}
            rec.update({"route": "formula_inline", "a": a, "b": b, "p": p,
                        "verdict": verdict, "votes": votes, "diff_detail": detail,
                        "text_cjk_sim": tsim})
        res.append(rec)
    return res


def write_report(work, sample, results, out_dir):
    from collections import Counter as C
    vc = C(r["verdict"] for r in results)
    kc = C((r["kind"], r["verdict"]) for r in results)
    lines = []
    lines.append("# Paddle 第三意见仲裁 · 小样本验证")
    lines.append("")
    lines.append("- 时间: %s  work: %s  seed: %s" % (sample["ts"], sample["work"], sample["seed"]))
    lines.append("- 池子: %s" % json.dumps(sample["pools"], ensure_ascii=False))
    lines.append("- 样本: %d 项（display %d / inline %d）" % (
        len(results),
        sum(1 for r in results if r["kind"] == "display"),
        sum(1 for r in results if r["kind"] == "inline")))
    lines.append("- 裁决分布: %s" % json.dumps(dict(vc), ensure_ascii=False))
    lines.append("- 分类裁决: %s" % json.dumps({"%s/%s" % k: v for k, v in kc.items()}, ensure_ascii=False))
    lines.append("")
    lines.append("| # | item | kind | cat | 裁决 | 票(整页/裁剪/无/新) | Paddle公式读数摘要 |")
    lines.append("|---|---|---|---|---|---|---|")
    for i, r in enumerate(results, 1):
        v = r.get("verdict")
        vv = VERDICT_ZH.get(v, v)
        votes = r.get("votes", {})
        pv = (r.get("p") or "")[:70].replace("|", "\\|")
        lines.append("| %d | %s | %s | %s | %s | %d/%d/%d/%d | `%s` |" % (
            i, r["item_id"], r["kind"], r.get("category", ""), vv,
            votes.get("orig", 0), votes.get("crop", 0), votes.get("none", 0),
            votes.get("pnew", 0), pv))
    lines.append("")
    lines.append("## 逐项分歧块")
    for i, r in enumerate(results, 1):
        lines.append("### %d. %s — %s" % (i, r["item_id"], r.get("verdict")))
        lines.append("- 原(整页): `%s`" % (r.get("a") or "")[:220])
        lines.append("- 原(裁剪): `%s`" % (r.get("b") or "")[:220])
        lines.append("- Paddle:   `%s`" % (r.get("p") or "")[:220])
        if r["kind"] == "inline" and r.get("paddle_t"):
            lines.append("- Paddle文本通道: `%s`  cjk_sim=%s" % (
                r["paddle_t"][:160].replace("\n", " "), r.get("text_cjk_sim")))
        for d in (r.get("diff_detail") or [])[:14]:
            lines.append("  - `%s` vs `%s` → paddle `%s`  [%s%s]" % (
                d["a"], d["b"], d["p"], d["v"], ",fuzzy" if d.get("fuzzy") else ""))
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return vc


AUTO_ADOPT = {"orig", "crop", "same"}
ACTION = {
    "orig": "keep_orig", "crop": "replace_with_crop", "same": "equivalent",
}


def propose(work, results):
    """把裁决折成拟采纳清单（只写提案，不改 meta/clean/triage）。"""
    triage = json.load(open(os.path.join(work, "qa", "triage.json"), encoding="utf-8"))
    by_key = {(r["tag"], r["kind"], r["idx"]): r for r in results}
    items, pages = [], []
    summary = {"auto_items": 0, "manual_items": 0, "clear_pages": 0,
               "partial_pages": 0, "manual_pages": 0, "verdicts": {}}
    vc = {}
    for r in results:
        vc[r["verdict"]] = vc.get(r["verdict"], 0) + 1
        act = ACTION.get(r["verdict"], "manual")
        items.append({
            "item_id": r["item_id"], "tag": r["tag"], "page": r.get("page"),
            "kind": r["kind"], "category": r.get("category"), "idx": r["idx"],
            "crop_png": r.get("crop_png"), "bbox": r.get("bbox"),
            "verdict": r["verdict"], "action": act,
            "votes": r.get("votes"), "paddle_degenerate": r.get("paddle_degenerate"),
            "orig": r.get("orig"), "crop_text": r.get("crop_text"), "paddle_f": r.get("paddle_f"),
        })
        summary["auto_items" if act != "manual" else "manual_items"] += 1
    summary["verdicts"] = vc
    for p in triage["pages"]:
        bs = p.get("blocking") or []
        if not bs:
            continue
        arr = []
        for x in bs:
            r = by_key.get((p["tag"], x["kind"], x["idx"]))
            arr.append({"kind": x["kind"], "idx": x["idx"], "category": x.get("category"),
                        "crop_png": x.get("crop_png"),
                        "verdict": r["verdict"] if r else "no_result",
                        "action": ACTION.get(r["verdict"], "manual") if r else "manual"})
        auto_n = sum(1 for a in arr if a["action"] != "manual")
        if auto_n == len(arr):
            state = "clear"
            summary["clear_pages"] += 1
        elif auto_n == 0:
            state = "manual"
            summary["manual_pages"] += 1
        else:
            state = "partial"
            summary["partial_pages"] += 1
        pages.append({"tag": p["tag"], "page": p.get("page"), "kind": p.get("kind"),
                      "state": state, "auto": auto_n, "manual": len(arr) - auto_n, "items": arr})
    out = {"work": os.path.basename(work), "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
           "summary": summary, "pages": pages, "items": items}
    return out


def write_proposal(work, prop, out_dir):
    s = prop["summary"]
    lines = ["# Paddle 第三意见仲裁 · 拟采纳清单（待确认，未改稿）", ""]
    lines.append("- 生成: %s  work: `%s`" % (prop["ts"], work))
    lines.append("- 项: 共 %d（可自动采纳 %d / 转人工 %d）" % (
        s["auto_items"] + s["manual_items"], s["auto_items"], s["manual_items"]))
    lines.append("- 页: 阻断页 %d（可整页解除 %d / 部分可解 %d / 全需人工 %d）" % (
        s["clear_pages"] + s["partial_pages"] + s["manual_pages"],
        s["clear_pages"], s["partial_pages"], s["manual_pages"]))
    lines.append("- 裁决分布: `%s`" % json.dumps(s["verdicts"], ensure_ascii=False))
    lines.append("")
    lines.append("采纳口径：`orig`=整页✓（维持不动，仅清冲突标记）；`crop`=裁剪✓（用裁剪稿替换整页对应段）；"
                 "`same`=两版归一化后等价（按非实质冲突清掉）；其余 `tie/paddle_new/orig+new/crop+new/paddle_bad/mixed/no_arb` 一律转人工。")
    lines.append("")
    lines.append("## 1. 需改字的项（crop=裁剪✓，共 %d）" % s["verdicts"].get("crop", 0))
    lines.append("")
    lines.append("| item | kind | 整页稿 | 裁剪稿（拟替换为） | Paddle 读数 |")
    lines.append("|---|---|---|---|---|")
    for it in prop["items"]:
        if it["verdict"] != "crop":
            continue
        o = (it["orig"] or "").replace("\n", " ").replace("|", "\\|")[:110]
        c = (it["crop_text"] or "").replace("\n", " ").replace("|", "\\|")[:110]
        pf = (it["paddle_f"] or "").replace("\n", " ").replace("|", "\\|")[:70]
        lines.append("| %s | %s | `%s` | `%s` | `%s` |" % (it["item_id"], it["kind"], o, c, pf))
    lines.append("")
    lines.append("## 2. 转人工项（共 %d）" % s["manual_items"])
    lines.append("")
    lines.append("| item | kind | 裁决 | 整页稿 | 裁剪稿 | Paddle 读数 |")
    lines.append("|---|---|---|---|---|---|")
    for it in prop["items"]:
        if it["action"] != "manual":
            continue
        o = (it["orig"] or "").replace("\n", " ").replace("|", "\\|")[:60]
        c = (it["crop_text"] or "").replace("\n", " ").replace("|", "\\|")[:60]
        pf = (it["paddle_f"] or "").replace("\n", " ").replace("|", "\\|")[:60]
        lines.append("| %s | %s | %s | `%s` | `%s` | `%s` |" % (
            it["item_id"], it["kind"], VERDICT_ZH.get(it["verdict"], it["verdict"]), o, c, pf))
    with open(os.path.join(out_dir, "proposal.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return s


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--stage", default="all", choices=["prepare", "run", "judge", "propose", "all"])
    ap.add_argument("--n-display", type=int, default=12)
    ap.add_argument("--n-inline", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20261222)
    ap.add_argument("--force", action="store_true", help="强制重跑 Paddle（默认复用已有 paddle_out.json）")
    args = ap.parse_args()
    work = os.path.abspath(args.work)
    out_dir = os.path.join(work, "qa", "arb")
    os.makedirs(out_dir, exist_ok=True)
    p_sample = os.path.join(out_dir, "sample.json")
    p_jobs = os.path.join(out_dir, "jobs.json")
    p_sout = os.path.join(out_dir, "paddle_out.json")

    if args.stage in ("prepare", "all"):
        sample = prepare(work, args.n_display, args.n_inline, args.seed)
        with open(p_sample, "w", encoding="utf-8") as f:
            json.dump(sample, f, ensure_ascii=False, indent=1)
        jobs = make_jobs(sample, work)
        with open(p_jobs, "w", encoding="utf-8") as f:
            json.dump(jobs, f, ensure_ascii=False, indent=1)
        print("[arb] prepared %d items, %d paddle jobs; pools=%s" % (
            len(sample["items"]), len(jobs), json.dumps(sample["pools"], ensure_ascii=False)))
    else:
        sample = json.load(open(p_sample, encoding="utf-8"))

    if args.stage in ("run", "all"):
        jobs = json.load(open(p_jobs, encoding="utf-8"))
        need_run = args.force or not os.path.exists(p_sout)
        if not need_run:
            old = json.load(open(p_sout, encoding="utf-8"))
            need_run = any(j["id"] not in old for j in jobs)
        if need_run:
            t0 = time.time()
            p = subprocess.run([PADDLE_PY, PADDLE_ARB, p_jobs, p_sout], cwd=ROOT)
            print("[arb] paddle subprocess rc=%s in %.0fs" % (p.returncode, time.time() - t0))

    if args.stage in ("judge", "all"):
        paddle_out = json.load(open(p_sout, encoding="utf-8"))
        results = judge(sample, paddle_out)
        with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
        vc = write_report(work, sample, results, out_dir)
        print("[arb] judge done: %s" % json.dumps(dict(vc), ensure_ascii=False))
        for r in results:
            print("  %-34s %-7s -> %-7s votes=%s" % (
                r["item_id"], r["kind"], r["verdict"], r.get("votes")))

    if args.stage in ("propose", "all"):
        results = json.load(open(os.path.join(out_dir, "result.json"), encoding="utf-8"))
        prop = propose(work, results)
        with open(os.path.join(out_dir, "proposal.json"), "w", encoding="utf-8") as f:
            json.dump(prop, f, ensure_ascii=False, indent=1)
        s = write_proposal(work, prop, out_dir)
        print("[arb] propose: auto=%d manual=%d | pages clear=%d partial=%d manual=%d" % (
            s["auto_items"], s["manual_items"], s["clear_pages"],
            s["partial_pages"], s["manual_pages"]))


if __name__ == "__main__":
    main()
