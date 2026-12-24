#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""政治背诵卡片抽取：把 `tools/politics_ocr.py` 的页级 OCR 行文本按书结构
组装成卡片（标题 / 正文 / 出处 / 分类 / 顺序）。

数据来源（.tmp/politics_work/<tag>/pages）：
  - （默认剔除）shizheng → 《2027 考研时政总结（2026.1—11）》 41 条时政
    ——时政每年都换，旧版对下一年考研无参考价值；加 --include-shizheng 才输出
  - lujie     → 腿姐《时政 7 页纸 + 大题 9 页纸 + 最小范围背诵》
                   * （默认剔除）时政 7 页纸 60 条（类别：时政）
                   * 大题 9 页纸（34/35/36/37/38 题模板）（类别：大题模板）
                   * 最小范围背诵（选必背 6 个板块） （类别：选必背）
  - mipeng16  → 米神魔笛背诵 16 题 16 张卡（类别：大题模板）
                   + 答题魔板 5 题（类别：答题魔板）

用法：
  .venv-paddle/Scripts/python.exe -X utf8 tools/politics_cards.py \
      --work .tmp/politics_work --out .tmp/politics_cards.json

说明：
  - 只做结构化与轻度清洗（去页眉页脚/水印/星号、按段落间距合并断行），
    不编造内容；OCR 可能仍有少量错字，靠抽检修正。
  - 不写入数据库（导入见 tools/import_politics_cards.py）。
"""
import argparse
import glob
import json
import os
import re
import statistics

JUNK_RE = re.compile(
    r"联系微信|配套课程|公众号.{0,4}研大|操作简单|线上.{0,6}打印|分/页|刺猬|云印|"
    r"扫码|正版|翻印|严禁外传|淘宝|拼多多|包邮|客服|盗版|水印"
)
STAR_RE = re.compile(r"[★☆\s]+")
PARA_START_RE = re.compile(
    r"^(（?\d{1,2}[）\)\.、]|[①-⑳]|（[一二三四五六七八九十]{1,3}）|[一二三四五六七八九十]{1,3}、|"
    r"第[一二三四五六七八九十\d]{1,3}[，、,]|【|\(?\s*\d+\s*[）\)])"
)


def load_pages(work, tag):
    pages = []
    for f in sorted(glob.glob(os.path.join(work, tag, "pages", "p*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        h = d.get("h") or 1400
        keep = []
        for ln in d["lines"]:
            t = (ln.get("text") or "").strip()
            if not t:
                continue
            if JUNK_RE.search(t):
                continue
            # 孤立页码（位于页眉/页脚区域）
            if re.fullmatch(r"[-—\s]*\d{1,3}[-—\s]*", t) and (ln["y"] > 0.91 * h or ln["y"] < 0.12 * h):
                continue
            # 页眉（书眉/页脚）关键字
            if ln["y"] < 0.13 * h and re.search(r"考研时政总结|还原考场|时政7页纸|时政 7 页纸|大题9页纸|大题 9 页纸", t):
                continue
            if ln["y"] > 0.93 * h and re.search(r"配套|联系|打印|公众号|微信|ALPASS|腿姐|小太阳", t):
                continue
            keep.append({"page": d["page"], "y": ln["y"], "x0": ln.get("x0", 0), "text": t})
        pages.append({"page": d["page"], "lines": keep})
    return pages


def flatten(pages, pmin=None, pmax=None):
    out = []
    for pg in pages:
        if pmin and pg["page"] < pmin:
            continue
        if pmax and pg["page"] > pmax:
            continue
        out.extend(pg["lines"])
    return out


def typical_gap(lines):
    gaps = []
    prev = None
    for ln in lines:
        if prev and prev["page"] == ln["page"]:
            g = ln["y"] - prev["y"]
            if 15 <= g <= 60:
                gaps.append(g)
        prev = ln
    return statistics.median(gaps) if gaps else 34


def build_flow(lines):
    """按行间距把 OCR 行合并为段落文本（中文直接拼接，英文/数字之间补空格）。"""
    if not lines:
        return ""
    gap0 = typical_gap(lines)
    paras, cur = [], ""
    prev = None
    for ln in lines:
        t = ln["text"].strip()
        if not t:
            continue
        new_para = False
        if prev is None:
            new_para = True
        else:
            if PARA_START_RE.match(t) and len(t) < 120:
                new_para = True
            elif prev["page"] == ln["page"]:
                if ln["y"] - prev["y"] > 1.5 * gap0:
                    new_para = True
            else:  # 跨页
                if cur and cur[-1] in "。！？!?…”」』；;":
                    new_para = True
        if new_para:
            if cur:
                paras.append(cur)
            cur = t
        else:
            # 拼接断行：中英之间的位置不额外加空格（中文排版）
            if cur and re.search(r"[A-Za-z0-9]$", cur) and re.match(r"^[A-Za-z0-9]", t):
                cur += " " + t
            else:
                cur += t
        prev = ln
    if cur:
        paras.append(cur)
    return "\n".join(paras)


def strip_stars(t):
    return STAR_RE.sub("", t).strip()


def short_title(t, limit=26):
    t = strip_stars(t.strip())
    m = re.split(r"[：。！？；]", t)
    cand = m[0].strip() if m and m[0].strip() else t
    if len(cand) > limit:
        # 尝试在逗号处截短
        c2 = re.split(r"[，,]", cand)[0].strip()
        if 4 <= len(c2) <= limit:
            cand = c2
        else:
            cand = cand[:limit].rstrip("，,、；：") + "…"
    return cand


# ---------------------------------------------------------------- 各来源
def extract_shizheng(work):
    pages = load_pages(work, "shizheng")
    lines = flatten(pages, 1, 34)
    HEAD = re.compile(r"^\s*(\d{1,2})\s*[\.,，、]\s*(.+)$")
    heads = []
    expect = 1
    for i, ln in enumerate(lines):
        m = HEAD.match(ln["text"])
        if not m:
            continue
        num = int(m.group(1))
        if num != expect:
            continue
        # 标题可能跨行（如第 16 条折成两行，只有续行带 ★/☆）：只要标题里还没星号、
        # 且下一行含 ★/☆ 就并入标题；不含星号的行是正文，不能吞进来（否则会把正文首行当标题）。
        title = m.group(2).strip()
        j = i + 1
        while j < len(lines) and not re.search(r"[★☆]", title) and j - i <= 2:
            nxt = lines[j]
            if (nxt["page"] == ln["page"] and nxt["y"] - lines[j - 1]["y"] <= 45
                    and re.search(r"[★☆]", nxt["text"]) and len(nxt["text"]) <= 40):
                title += nxt["text"].strip()
                j += 1
            else:
                break
        heads.append({"num": num, "idx": i, "end_title_idx": j, "title_raw": title, "line": ln})
        expect += 1
        if expect > 41:
            break
    cards = []
    for k, h in enumerate(heads):
        start = h["end_title_idx"]
        end = heads[k + 1]["idx"] if k + 1 < len(heads) else len(lines)
        body_lines = lines[start:end]
        content = build_flow(body_lines)
        title = strip_stars(h["title_raw"])
        cards.append({
            "category": "时政",
            "source_id": "shizheng",
            "source": "2027考研时政总结（2026.1—11）",
            "book": "2027考研时政总结【2026年1-11月】.pdf",
            "seq": h["num"],
            "title": "%d. %s" % (h["num"], title),
            "content": content,
            "page": h["line"]["page"],
        })
    return cards, len(heads)


def extract_lujie(work):
    pages = load_pages(work, "lujie")
    cards = []

    # ---- 1) 时政 7 页纸：p4–p11，编号 1–60
    lines = flatten(pages, 4, 11)
    HEAD = re.compile(r"^\s*(\d{1,2})\s*[\.、]\s*(.+)$")
    heads = []
    expect = 1
    for i, ln in enumerate(lines):
        m = HEAD.match(ln["text"])
        if m and int(m.group(1)) == expect:
            heads.append({"num": expect, "idx": i, "title_raw": m.group(2).strip(), "line": ln})
            expect += 1
    for k, h in enumerate(heads):
        end = heads[k + 1]["idx"] if k + 1 < len(heads) else len(lines)
        body_lines = lines[h["idx"] + 1:end]
        full = h["title_raw"]
        content = build_flow(body_lines)
        # 正文以标题行原文开头（编号去掉）
        text = full + ("\n" + content if content else "")
        cards.append({
            "category": "时政",
            "source_id": "lujie_7p",
            "source": "腿姐 27 时政 7 页纸",
            "book": "2027考研政治腿姐时政7页+大题9页纸--腿姐陆寓丰.pdf",
            "seq": h["num"],
            "title": "%d. %s" % (h["num"], short_title(full)),
            "content": text,
            "page": h["line"]["page"],
        })
    n_7p = len(heads)

    # ---- 2) 大题 9 页纸：p12–p20
    lines = flatten(pages, 12, 20)
    HEAD2 = re.compile(r"^(?:[一二三四五]、\s*)?【.{1,40}】?.*$")
    heads = []
    for i, ln in enumerate(lines):
        t = ln["text"].strip()
        if t.startswith("【") and len(t) <= 80:
            heads.append({"idx": i, "line": ln, "title": t})
        elif re.match(r"^[一二三四五]、\s*【", t) and len(t) <= 80:
            heads.append({"idx": i, "line": ln, "title": t})
    # 去掉重复/子行（同一卡片里的次级【】行也算新卡）
    for k, h in enumerate(heads):
        end = heads[k + 1]["idx"] if k + 1 < len(heads) else len(lines)
        body = lines[h["idx"] + 1:end]
        content = build_flow(body)
        title = strip_stars(h["title"])
        cards.append({
            "category": "大题模板",
            "source_id": "lujie_9p",
            "source": "腿姐 27 大题 9 页纸",
            "book": "2027考研政治腿姐时政7页+大题9页纸--腿姐陆寓丰.pdf",
            "seq": k + 1,
            "title": title if len(title) <= 60 else title[:60] + "…",
            "content": content,
            "page": h["line"]["page"],
        })
    n_9p = len(heads)

    # ---- 3) 最小范围背诵：p21–p34
    lines = flatten(pages, 21, 34)
    SEC = re.compile(r"^（([一二三四五六])）\s*(.+)$")
    ITEM = re.compile(r"^(\d{1,2})\s*[\.、]\s*(.+)$")
    sec = None
    heads = []
    for i, ln in enumerate(lines):
        t = ln["text"].strip()
        m = SEC.match(t)
        if m and len(t) <= 60:
            sec = m.group(2).strip()
            continue
        m = ITEM.match(t)
        if m and sec:
            heads.append({"idx": i, "line": ln, "num": int(m.group(1)), "sec": sec,
                          "title_raw": m.group(2).strip()})
    for k, h in enumerate(heads):
        end = heads[k + 1]["idx"] if k + 1 < len(heads) else len(lines)
        # 遇到下一个大节标题行时截断
        body = []
        for ln in lines[h["idx"] + 1:end]:
            if SEC.match(ln["text"].strip()) and len(ln["text"].strip()) <= 60:
                break
            body.append(ln)
        content = h["title_raw"] + ("\n" + build_flow(body) if body else "")
        sec_short = h["sec"].split("（")[0][:14]
        cards.append({
            "category": "选必背",
            "source_id": "lujie_min",
            "source": "腿姐 27 冲刺最小范围背诵",
            "book": "2027考研政治腿姐时政7页+大题9页纸--腿姐陆寓丰.pdf",
            "seq": k + 1,
            "title": "%s · %d. %s" % (sec_short, h["num"], short_title(h["title_raw"], 24)),
            "content": content,
            "page": h["line"]["page"],
        })
    n_min = len(heads)
    return cards, (n_7p, n_9p, n_min)


def extract_mipeng16(work):
    pages = load_pages(work, "mipeng16")
    cards = []
    # ---- 16 题：p3–p26
    lines = flatten(pages, 3, 26)
    HEAD = re.compile(r"^第\s*(\d{1,2})\s*题\s*(.*)$")
    heads = []
    expect = 1
    for i, ln in enumerate(lines):
        m = HEAD.match(ln["text"])
        if m and int(m.group(1)) == expect:
            heads.append({"num": expect, "idx": i, "title_raw": m.group(2).strip() or lines[i + 1]["text"].strip(), "line": ln})
            expect += 1
    for k, h in enumerate(heads):
        end = heads[k + 1]["idx"] if k + 1 < len(heads) else len(lines)
        body = lines[h["idx"] + 1:end]
        content = build_flow(body)
        title = "第%d题 %s" % (h["num"], h["title_raw"][:50])
        cards.append({
            "category": "大题模板",
            "source_id": "mipeng16",
            "source": "米神魔笛背诵 16 题",
            "book": "2027考研政治-米神魔笛背诵16题-米鹏.pdf",
            "seq": h["num"],
            "title": title,
            "content": content,
            "page": h["line"]["page"],
        })
    n16 = len(heads)

    # ---- 答题魔板：p27–p53
    lines = flatten(pages, 27, 53)
    HEAD2 = re.compile(r"^[（(]?\s*第\s*\d{1,2}\s*题\s*[）)]?\s*(.*)$")
    heads = []
    for i, ln in enumerate(lines):
        t = ln["text"].strip()
        m = HEAD2.match(t)
        if m and ("分析题" in t or "分析" in t):
            heads.append({"idx": i, "line": ln, "title": t})
    for k, h in enumerate(heads):
        end = heads[k + 1]["idx"] if k + 1 < len(heads) else len(lines)
        body = lines[h["idx"] + 1:end]
        content = build_flow(body)
        cards.append({
            "category": "答题魔板",
            "source_id": "mipeng_moban",
            "source": "米神分析题答题魔板",
            "book": "2027考研政治-米神魔笛背诵16题-米鹏.pdf",
            "seq": k + 1,
            "title": h["title"][:60],
            "content": content,
            "page": h["line"]["page"],
        })
    nm = len(heads)
    return cards, (n16, nm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=".tmp/politics_work")
    ap.add_argument("--out", default=".tmp/politics_cards.json")
    ap.add_argument("--show", type=int, default=0, help="打印前 N 张卡片预览")
    ap.add_argument("--include-shizheng", action="store_true",
                    help="连时政卡片一起输出（默认剔除：时政每年换，旧版对下一年考研无意义）")
    args = ap.parse_args()

    all_cards = []
    sz, ns = extract_shizheng(args.work)
    lj, (n7, n9, nmin) = extract_lujie(args.work)
    mp, (n16, nm) = extract_mipeng16(args.work)

    print("[cards] shizheng=%d (expect 41, 默认不入库)" % len(sz))
    print("[cards] lujie 7p=%d (默认不入库) 9p=%d min=%d" % (len(lj) - n9 - nmin, n9, nmin))
    print("[cards] mipeng16=%d moban=%d" % (n16, nm))
    # 时政（shizheng 总结 + 腿姐时政 7 页纸）依赖当年时政热点，2027 版对 2028 考研无效 → 默认剔除
    exclude_sources = set() if args.include_shizheng else {"shizheng", "lujie_7p"}
    all_cards = [c for c in all_cards if c["source_id"] not in exclude_sources]
    if "shizheng" not in exclude_sources:
        all_cards = sz + lj + mp
    else:
        all_cards = [c for c in (lj + mp) if c["source_id"] not in exclude_sources]
    n0 = len(all_cards)
    all_cards = [c for c in all_cards if len(c["content"].strip()) >= 4]
    print("[cards] dropped empty/too-short:", n0 - len(all_cards))
    from collections import Counter
    print("[cards] by category:", dict(Counter(c["category"] for c in all_cards)))
    print("[cards] by source:", dict(Counter(c["source_id"] for c in all_cards)))
    print("[cards] total=%d" % len(all_cards))
    len_ok = [c for c in all_cards if len(c["content"]) < 30]
    print("[cards] short(<30) n=%d:" % len(len_ok), [(c["source_id"], c["seq"], c["title"][:18]) for c in len_ok][:12])

    json.dump(all_cards, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[cards] saved", args.out)

    if args.show:
        step = max(1, len(all_cards) // args.show)
        for c in all_cards[::step][:args.show]:
            print("=" * 20, c["source_id"], c["seq"], c["title"])
            print(c["content"][:300].replace("\n", " / "))


if __name__ == "__main__":
    main()
