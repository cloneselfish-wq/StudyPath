# -*- coding: utf-8 -*-
"""汇总 OCR 基准评测：题号检出 / 公式统计 / 噪声 / 耗时 / 人工抽检结果 → benchmark-results.md

用法: python tools/ocr_bench_report.py [metrics.json] [out.md]
"""
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(ROOT, "docs", "ocr-bench")
metrics_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, ".tmp", "bench", "metrics", "metrics.json")
out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(BENCH, "benchmark-results.md")

manifest = {m["tag"]: m for m in json.load(open(os.path.join(BENCH, "sample-manifest.json"), encoding="utf-8"))}
gt = json.load(open(os.path.join(BENCH, "ground-truth.json"), encoding="utf-8"))
metrics = json.load(open(metrics_path, encoding="utf-8"))
import re as _re
timing = {}
for lf in ("dots_run.log", "dots_run2.log", "dots_retry.log"):
    lp = os.path.join(ROOT, ".tmp", "bench", lf)
    if not os.path.exists(lp):
        continue
    for line in open(lp, encoding="utf-8", errors="ignore"):
        mm = _re.match(r"\[\d+/\d+\] (\S+) ([\d.]+)s", line)
        if mm:
            timing[mm.group(1)] = {"seconds": float(mm.group(2))}

rows = []
for rec in metrics:
    tag = rec["tag"]
    m = manifest[tag]
    g = gt.get(tag, [])
    d = rec.get("dots")
    row = {"tag": tag, "subject": rec["subject"], "book": rec["book"], "kind": rec["kind"], "page": rec["page"],
           "gt": g, "gt_n": len(g)}
    if d:
        found = set(d["qnums"])
        gs = set(g)
        row.update({
            "ok": True, "missing": sorted(gs - found), "extra": sorted(found - gs),
            "dots_chars": d["chars"], "disp": d["display"], "inline": d["inline"],
            "bad_brace": d["unbalanced_brace"], "noise": d["noise_hits"],
            "dropped": d["dropped"], "repeats": d["repeats"], "pictures": d["pictures"],
        })
    else:
        row.update({"ok": False, "missing": g, "extra": []})
    p = rec.get("paddle") or {}
    row["paddle"] = {
        "chars": p.get("chars", 0), "disp": p.get("display", 0), "inline": p.get("inline", 0),
        "noise": p.get("noise_hits", 0), "img_tags": p.get("img_tags", 0), "repeats": p.get("repeats", 0),
    }
    row["sim"] = rec.get("cjk_sim")
    t = timing.get(tag)
    row["sec"] = t.get("seconds") if t else None
    rows.append(row)

# ---------- 聚合 ----------
valid = [r for r in rows]
gt_total = sum(r["gt_n"] for r in valid)
hit = sum(r["gt_n"] - len(r["missing"]) for r in valid)
all_ok = [r for r in valid if r["ok"] and not r["missing"]]
fail_dots = [r for r in valid if not r["ok"]]
dots_rows = [r for r in rows if r["ok"]]
secs = [r["sec"] for r in dots_rows if r["sec"]]

lines = []
A = lines.append
A("# 本地开源 OCR 基准评测（数学一 660 + 408 王道主教材）")
A("")
A("> 样张：题干 10 页 + 答案 10 页 / 科，按扫描原分辨率渲染；引擎：dots.ocr 1.7B（主）+ PaddleOCR PP-StructureV3（对照）。")
A("> 题号真值：人工逐页读图登记（`docs/ocr-bench/ground-truth.json`）。")
A("")
A("## 方法与口径")
A("")
A("- **dots.ocr 1.7B**（bf16 / sdpa，本机 RTX 4070 Ti Super）：整页原分辨率输入布局 prompt，输出 JSON → 过滤页眉页脚 / 水印 / 660 答题模板区 → 干净 Markdown。")
A("- **PaddleOCR PP-StructureV3**（GPU）：作对照 + 失败页兜底。")
A("- **输出上限**：默认 3072 token；4 页在 3072 截断，用 6144 重跑全部成功（属截断，不是识别失败）。")
A("- **退化循环**：3 页整页推理陷入重复循环（`\\_\\_\\_…` / `0000…` / `yjyksj…`）；其中 2 页按上下半页切分重跑成功并合并，1 页（`math_gs_q02_p47`）切分后仍循环 → 记为失败。")
A("- **题号检出**：清洗稿行首数字匹配（少量误报来自解题步骤编号 / 地址数字，不影响「漏检」判定）；真值 = 人工逐页读图登记的题号（`ground-truth.json`）。")
A("- **噪声**：清洗后残留的公众号 / 水印 / 网站词命中数。**耗时**：单页推理秒（不含模型加载）。")
A("")
A("## 总览")
A("")
A(f"- 有效页数：{len(valid)}（原始抽样 40 页，其中 2 页抽到广告页已替换为同册相邻答案页）")
A(f"- dots.ocr 跑通：{len(dots_rows)}/{len(valid)}；失败：{len(fail_dots)}（退化循环）")
A(f"- 题号检出（人工对照）：{hit}/{gt_total} = **{hit / gt_total * 100:.1f}%**；整页题号全对：{len(all_ok)}/{len(valid)} = **{len(all_ok) / len(valid) * 100:.1f}%**")
if secs:
    A(f"- 单页耗时（dots，GPU）：中位 {st.median(secs):.0f}s，范围 {min(secs):.0f}–{max(secs):.0f}s（成功页）")
A("")

# 分科统计
A("## 分科 / 分类型")
A("")
A("| 分组 | 页数 | 题号命中 / 真值 | 整页全对页 | dots 失败页 | dots 中位耗时 | dots 噪声命中 | Paddle 噪声命中 |")
A("|---|---:|---:|---:|---:|---:|---:|---:|")
groups = {}
for r in valid:
    groups.setdefault((r["subject"], r["kind"]), []).append(r)
for k in sorted(groups):
    rs = groups[k]
    g_t = sum(x["gt_n"] for x in rs)
    h_t = sum(x["gt_n"] - len(x["missing"]) for x in rs)
    ok_n = sum(1 for x in rs if x["ok"] and not x["missing"])
    fail_n = sum(1 for x in rs if not x["ok"])
    tt = [x["sec"] for x in rs if x["sec"]]
    A(f"| {k[0]} · {k[1]} | {len(rs)} | {h_t}/{g_t} ({h_t / g_t * 100:.1f}%) | {ok_n} | {fail_n} | "
      f"{(str(round(st.median(tt))) + 's') if tt else '—'} | {sum(x.get('noise', 0) for x in rs if x['ok'])} | {sum(x['paddle']['noise'] for x in rs)} |")
A("")

A("## 逐页结果")
A("")
A("| tag | GT 题号 | dots 漏 | dots 多 | dots 字数 | 公式块(行内) | 括号不配对 | dots 噪声 | Paddle 噪声 | Paddle 图占位 | 中文字符相似度 | 耗时 |")
A("|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
for r in valid:
    if r["ok"]:
        A(f"| {r['tag']} | {','.join(map(str, r['gt']))} | {','.join(map(str, r['missing'])) or '—'} | {','.join(map(str, r['extra'])) or '—'} | "
          f"{r['dots_chars']} | {r['disp']}({r['inline']}) | {r['bad_brace']} | {r['noise']} | {r['paddle']['noise']} | {r['paddle']['img_tags']} | "
          f"{r['sim'] if r['sim'] is not None else '—'} | {str(r['sec']) + 's' if r['sec'] else '—'} |")
    else:
        A(f"| {r['tag']} | {','.join(map(str, r['gt']))} | 全部(失败) | — | — | — | — | — | {r['paddle']['noise']} | {r['paddle']['img_tags']} | — | — |")
A("")

A("## 问题清单（dots 成功页）")
A("")
prob = [r for r in dots_rows if r["missing"] or r["extra"] or r["bad_brace"] or r["noise"] or r["repeats"] >= 10]
if not prob:
    A("- 无（题号 / 公式 / 噪声指标均在阈值内）")
for r in prob:
    bits = []
    if r["missing"]:
        bits.append(f"漏题号 {r['missing']}")
    if r["extra"]:
        bits.append(f"额外检出数字 {r['extra']}（多为解题步骤/地址编号）")
    if r["bad_brace"]:
        bits.append(f"括号不配对公式 {r['bad_brace']}")
    if r["noise"]:
        bits.append(f"噪声词 {r['noise']}")
    if r["repeats"] >= 10:
        bits.append(f"重复片段 {r['repeats']}x（疑似复读）")
    A(f"- `{r['tag']}`: " + "；".join(bits))
A("")
if fail_dots:
    A("## dots 失败页（退化循环）")
    A("")
    for r in fail_dots:
        A(f"- `{r['tag']}`：整页与上下半页切分都陷入重复输出；备用路径 = PaddleOCR 输出 + 人工校对。")
    A("")

open(out_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("written", out_path, "| recall", f"{hit}/{gt_total}", f"{hit / gt_total * 100:.1f}%", "| all_ok", len(all_ok), "/", len(valid))
