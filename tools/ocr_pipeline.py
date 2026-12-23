# -*- coding: utf-8 -*-
"""OCR 结果质检与合并：读 dots.ocr 布局 JSON + PaddleOCR Markdown，清洗噪声、
计算客观指标，输出干净稿与 metrics.json。

用法: python tools/ocr_pipeline.py <dots_dir> <paddle_dir> <manifest.json> <out_dir>
"""
import json
import os
import re
import sys
from difflib import SequenceMatcher

NOISE_RE = re.compile(
    r"(王道计算机|计算机考研|公众号|更多资料|免费领取|关注.{0,6}(领取|获取|回复)|QQ群|qq群|微信|盗版|倒卖|www\.|https?://)"
)
TEMPLATE_WORDS = [
    "难度", "目标分", "笔记区", "答题收获", "核心结论", "易错细节", "答题区", "做题区",
    "得分", "用时", "批改", "错因", "掌握程度", "必做", "特例反例", "知识盲区", "考点提示",
]
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
# 行首题号：可带列表符/标题符/加粗；数字后可跟 .、． 或直接空格/换行；后面不能还是数字
QNUM_RE = re.compile(
    r"(?m)^\s*(?:[-*•]\s+|#{1,6}\s+)?\*{0,2}(\d{1,3})\*{0,2}(?:\s*[.．、])?(?:\s+|(?=$)|(?=[^\dA-Za-z]))"
)


def is_noise_line(text, kind_hint):
    t = text.strip()
    if not t:
        return True
    if NOISE_RE.search(t) and len(t) < 60:
        return True
    # 660 答题模板区（含 HTML 表格形式的整块模板）：命中 ≥2 个模板词且篇幅小
    if len(t) <= 800:
        hits = sum(1 for w in TEMPLATE_WORDS if w in t)
        if hits >= 2 and not re.search(r"\$[^$]+\$", t):
            return True
    return False


TPL_ITEM_RE = re.compile(
    r"^(?:难度[★☆]*|目标分\d*|必做|计算|技巧|概念|笔记区|答题收获|核心结论|易错细节|特例反例|知识盲区|答题区|考点提示|[★☆]+)$"
)


def _tpl_item(txt):
    t = re.sub(r"[\s*#\-_`]", "", txt)
    return bool(TPL_ITEM_RE.match(t))


def clean_dots(items, page_w=None, page_h=None):
    kept, dropped = [], []
    for it in items:
        cat = (it.get("category") or "Text").strip()
        txt = (it.get("text") or "").strip()
        bb = it.get("bbox")
        if cat in ("Page-header", "Page-footer"):
            dropped.append({"category": cat, "text": txt[:80]})
            continue
        if not txt:
            if cat == "Picture":
                # 660 答题模板的小图标（面积 < 0.5% 页面积）丢弃；保留真实插图
                area = ((bb[2] - bb[0]) * (bb[3] - bb[1])) if bb else 0
                if page_w and page_h and area / (page_w * page_h) < 0.005:
                    dropped.append({"category": "Picture", "text": "[小图标]"})
                else:
                    kept.append({"category": cat, "bbox": bb, "text": "[图片]"})
            continue
        if is_noise_line(txt, "math") or _tpl_item(txt):
            dropped.append({"category": cat, "text": txt[:80]})
            continue
        # 页边竖排栏目标签（「向量」「导数与微分」「660题」等）：靠边 + 短文本 + 无公式
        if page_w and bb and len(txt) <= 12 and "$" not in txt and len(txt) >= 1:
            if bb[2] < 0.10 * page_w or bb[0] > 0.90 * page_w:
                dropped.append({"category": cat, "text": txt[:80]})
                continue
        kept.append({"category": cat, "bbox": bb, "text": txt})
    return kept, dropped


def clean_paddle(md):
    lines = md.splitlines()
    out, dropped = [], 0
    for ln in lines:
        t = ln.strip()
        if not t:
            out.append("")
            continue
        if re.fullmatch(r"<div[^>]*>\s*<img[^>]*/>\s*</div>", t):
            out.append("[图片]")
            continue
        if is_noise_line(t.lstrip("# ").strip(), "paddle"):
            dropped += 1
            continue
        out.append(ln)
    txt = "\n".join(out)
    txt = re.sub(r"\n{3,}", "\n\n", txt).strip() + "\n"
    return txt, dropped


def layout_to_md(items, subtitle_map=None):
    parts = []
    for it in items:
        cat = it["category"]
        txt = it["text"]
        if txt == "[图片]":
            parts.append("[图片]")
            continue
        if cat == "Formula":
            if not (txt.startswith("$$") or txt.startswith("$")):
                txt = f"$$\n{txt}\n$$"
        elif cat == "Table":
            pass
        elif cat == "Title":
            if not txt.lstrip().startswith("#"):
                txt = "## " + txt
        elif cat == "Section-header":
            if not txt.lstrip().startswith("#"):
                txt = "### " + txt
        elif cat == "List-item":
            txt = "- " + txt
        parts.append(txt)
    return "\n\n".join(parts) + "\n"


def formula_stats(md):
    blocks = re.findall(r"\$\$[\s\S]*?\$\$", md)
    rest = re.sub(r"\$\$[\s\S]*?\$\$", "", md)
    inline = re.findall(r"(?<!\$)\$[^$\n]+\$(?!\$)", rest)
    segs = blocks + inline
    bad_brace = 0
    for s in segs:
        if s.count("{") != s.count("}"):
            bad_brace += 1
    return {"display": len(blocks), "inline": len(inline), "unbalanced_brace": bad_brace, "chars_latex": sum(len(s) for s in segs)}


def qnums(md, subject):
    # 直接对原文匹配行首数字（不做 $$ 块剥离：遇到不配对的 $$ 会误吞正文）
    nums = [int(m.group(1)) for m in QNUM_RE.finditer(md)]
    seen, res = set(), []
    for n in nums:
        if n in seen or n < 1 or n > 999:
            continue
        seen.add(n)
        res.append(n)
    return res


def repeated(md, subject):
    """检测异常重复（PaddleOCR 公式/行循环）。返回重复最多的 20 字片段次数。"""
    s = md if subject != "数学一" else re.sub(r"[\s\\{}]", "", md)
    if len(s) < 60:
        return 0
    best = 0
    for size in (40, 20):
        seen = {}
        for i in range(0, len(s) - size, max(1, size // 4)):
            k = s[i:i + size]
            if not k.strip():
                continue
            seen[k] = seen.get(k, 0) + 1
        best = max([best] + list(seen.values()))
    return best


def cjk_only(md):
    return "".join(CJK_RE.findall(md))


def main():
    dots_dir, paddle_dir, manifest_path, out_dir = sys.argv[1:5]
    os.makedirs(out_dir, exist_ok=True)
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    metrics = []
    for m in manifest:
        tag, subject = m["tag"], m["subject"]
        if m.get("exclude"):
            continue
        rec = {"tag": tag, "subject": subject, "book": m["book"], "kind": m["kind"], "page": m["page"]}
        # ---- dots ----
        dj = os.path.join(dots_dir, tag + ".json")
        if os.path.exists(dj):
            items = json.load(open(dj, encoding="utf-8"))
            kept, dropped = clean_dots(items, m.get("w"), m.get("h"))
            md_d = layout_to_md(kept)
            with open(os.path.join(out_dir, tag + ".dots.clean.md"), "w", encoding="utf-8") as f:
                f.write(md_d)
            raw_txt = " ".join((it.get("text") or "") for it in items)
            rec["dots"] = {
                "items": len(items), "kept": len(kept), "dropped": len(dropped),
                "noise_hits": len(NOISE_RE.findall(md_d)),
                "raw_noise_hits": len(NOISE_RE.findall(raw_txt)),
                "template_left": sum(1 for w in TEMPLATE_WORDS if w in md_d),
                "chars": len(md_d), **formula_stats(md_d),
                "qnums": qnums(md_d, subject),
                "repeats": repeated(md_d, subject),
                "pictures": sum(1 for it in kept if it["text"] == "[图片]"),
            }
        # ---- paddle ----
        pm = os.path.join(paddle_dir, tag + ".md")
        if os.path.exists(pm):
            raw = open(pm, encoding="utf-8").read()
            md_p, n_drop = clean_paddle(raw)
            with open(os.path.join(out_dir, tag + ".paddle.clean.md"), "w", encoding="utf-8") as f:
                f.write(md_p)
            rec["paddle"] = {
                "dropped": n_drop, "noise_hits": len(NOISE_RE.findall(md_p)),
                "raw_noise_hits": len(NOISE_RE.findall(raw)),
                "chars": len(md_p), **formula_stats(md_p),
                "qnums": qnums(md_p, subject),
                "repeats": repeated(md_p, subject),
                "img_tags": raw.count("img_in_image_box"),
            }
        # ---- 双引擎中文文本相似度（粗略：仅看汉字序列，越低分歧越大）----
        if "dots" in rec and "paddle" in rec:
            a = cjk_only(open(os.path.join(out_dir, tag + ".dots.clean.md"), encoding="utf-8").read())
            b = cjk_only(open(os.path.join(out_dir, tag + ".paddle.clean.md"), encoding="utf-8").read())
            rec["cjk_sim"] = round(SequenceMatcher(None, a, b).ratio(), 3)
        metrics.append(rec)
        print(tag, json.dumps({k: rec[k] for k in rec if k in ("dots", "paddle", "cjk_sim")}, ensure_ascii=False)[:300])
    with open(os.path.join(out_dir, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=1)
    print("done", len(metrics))


if __name__ == "__main__":
    main()
