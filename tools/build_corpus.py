# -*- coding: utf-8 -*-
"""把 OCR clean 稿组装成结构化题库 JSON（先支持 660 三本；408 走独立分支）。

用法:
  .venv-dots/Scripts/python.exe tools/build_corpus.py --work ocr/work/660_gs --out ocr/corpus/660_gs.json
"""
import argparse
import glob
import json
import os
import re
import sys


def load_pages(work):
    out = []
    for f in sorted(glob.glob(os.path.join(work, "meta", "*.json"))):
        m = json.load(open(f, encoding="utf-8"))
        if not m.get("tag"):
            continue
        cs = (m.get("clean") or {}).get("chars", 0)
        if m.get("status") not in ("ok", "paddle_fallback") or cs <= 0:
            continue
        mp = os.path.join(work, m.get("clean_md") or ("clean/" + m["tag"] + ".md"))
        if not os.path.exists(mp):
            continue
        md = open(mp, encoding="utf-8").read()
        out.append({"page": m.get("page"), "tag": m["tag"], "kind": m.get("kind"), "md": md, "meta": m})
    out.sort(key=lambda x: (x["page"] or 0, x["tag"]))
    return out


def num_pat(n, anchor=None):
    base = (r"(?m)^[ \t]*(?:#{1,3}[ \t]*)?(?:\*\*)?(?:\- )?" + str(n) +
            r"(?:\*\*)?[\.、\)]?")
    if anchor:
        return re.compile(base + r"\s{0,16}(?:" + anchor + r")")
    return re.compile(base + r"[ \t]*(?=\n|$|[^\d])")


def seq_parse(pages, startn, maxn, anchor=None, skip_max=6, gap_max=6000):
    """在拼接文本中按题号顺序切块。返回 (dict qnum -> dict(text, start, end, page, pages), missing, text, pagemap)"""
    text_parts = []
    pagemap = []  # (start, end, page, tag)
    pos = 0
    for p in pages:
        t = p["md"]
        text_parts.append(t)
        pagemap.append((pos, pos + len(t), p["page"], p["tag"]))
        pos += len(t)
        text_parts.append("\n")
        pos += 1
    text = "".join(text_parts)

    def page_of(i):
        for a, b, pg, tag in pagemap:
            if a <= i <= b:
                return pg, tag
        return None, None

    hits = {}
    missing = []
    cur = startn
    pos = 0
    while cur <= maxn:
        m = num_pat(cur, anchor).search(text, pos)
        if m:
            hits[cur] = (m.start(), m.end())
            pos = m.end()
            cur += 1
            continue
        found = None
        for k in range(cur + 1, min(cur + skip_max, maxn + 1)):
            mm = num_pat(k, anchor).search(text, pos)
            if mm and mm.start() - pos < gap_max:
                found = k
                break
        if found:
            missing.extend(range(cur, found))
            cur = found
        else:
            break
    res = {}
    ks = sorted(hits)
    for i, k in enumerate(ks):
        s, e = hits[k]
        nxt = hits[ks[i + 1]][0] if i + 1 < len(ks) else len(text)
        pg, tag = page_of(s)
        res[k] = {"text": text[e:nxt].strip(), "start": s, "end": e, "next": nxt,
                  "page": pg, "tag": tag, "raw_token": text[s:e]}
    return res, missing, text, pagemap


# ---------------------------------------------------------------- TOC / chapters
def parse_toc_660(work, pages, start_pdf_page):
    """从前置页(目录)提取 [(qtype, chapter, printed_page)]；offset = 首题pdf页 - 1"""
    toc_pages = [p for p in pages if p["page"] < start_pdf_page]
    toc_text = "\n".join(p["md"] for p in toc_pages)
    items = []
    section = None
    # 纯文本行: name …… (n)
    for ln in toc_text.splitlines():
        s = ln.strip()
        if re.match(r"^#{1,3}\s*填空题", s):
            section = "填空"
            continue
        if re.match(r"^#{1,3}\s*选择题", s):
            section = "选择"
            continue
        if re.match(r"^#{1,3}\s*参考答案", s):
            section = None
            continue
        m = re.match(r"^([^\s<][^<]*?)\s*[…\.·]{3,}\s*\((\d+)\)", s)
        if m and section:
            items.append((section, m.group(1).strip(), int(m.group(2))))
            continue
        # 表格行: <td>name</td><td>(n)</td>
        for tm in re.finditer(r"<td>([^<]+)</td>\s*<td>\((\d+)\)</td>", s):
            if section:
                items.append((section, tm.group(1).strip(), int(tm.group(2))))
    # 若 TOC 文本没拿到（如乱序），退回只看 md 行，不依赖 section 标签：表格页内按出现顺序 先填空后选择
    if not items:
        for tm in re.finditer(r"<td>([^<]+)</td>\s*<td>\((\d+)\)</td>", toc_text):
            items.append((None, tm.group(1).strip(), int(tm.group(2))))
    offset = start_pdf_page - 1
    out = []
    for qt, ch, pp in items:
        out.append({"qtype": qt, "chapter": ch, "printed": pp, "pdf": pp + offset})
    return out


def assign_chapters(qmeta, chapters, text):
    """返回 qnum -> chapter 索引（按 chapters 顺序，用标题在文本中的位置在期望边界附近校正）。"""
    ks = sorted(qmeta)
    if not chapters:
        return {k: -1 for k in ks}

    def first_q_on_or_after(pg):
        for k in ks:
            if (qmeta[k]["page"] or 0) >= pg:
                return k
        return ks[-1]

    bounds = []
    for i, c in enumerate(chapters):
        k0 = first_q_on_or_after(c["pdf"])
        idx = ks.index(k0)
        lo_i = max(0, idx - 2)
        hi_i = min(len(ks) - 1, idx + 2)
        seg_lo = qmeta[ks[lo_i]]["start"]
        seg_hi = qmeta[ks[hi_i]]["next"]
        seg = text[seg_lo:seg_hi]
        title = c["chapter"]
        pos = seg.find(title)
        if pos >= 0:
            abs_pos = seg_lo + pos
            newk = None
            for k in ks:
                if qmeta[k]["start"] > abs_pos:
                    newk = k
                    break
            if newk is not None and abs(newk - k0) <= 3:
                k0 = newk
        bounds.append(k0)
    for i in range(1, len(bounds)):
        if bounds[i] <= bounds[i - 1]:
            # 同名章节跨 填空/选择 重复时，期望页码本身应更大；只有明确更小时才钳
            if chapters[i]["pdf"] > chapters[i - 1]["pdf"] and bounds[i] <= bounds[i - 1]:
                bounds[i] = min(ks[-1], bounds[i - 1] + 1)
    res = {}
    for i, c in enumerate(chapters):
        lo = bounds[i]
        hi = bounds[i + 1] - 1 if i + 1 < len(chapters) else ks[-1]
        if hi < lo:
            hi = lo
        for k in ks:
            if lo <= k <= hi and k not in res:
                res[k] = i
    for k in ks:
        res.setdefault(k, 0)
    return res


def split_answer(text):
    """从答案块提取 (short_answer, analysis)"""
    t = text.strip()
    m = re.search(r"【答案】", t)
    t2 = t[m.end():] if m else t
    m2 = re.search(r"【分析】|【解答】|【解析】|【评注】|【证明】|【详解】", t2)
    if m2:
        short = t2[:m2.start()].strip()
        rest = t2[m2.start():].strip()
    else:
        short = ""
        rest = t2.strip()
    return short, rest


def build_660(work, book_code, title, startn, maxn, subject="数学一"):
    pages = load_pages(work)
    qpages = [p for p in pages if p["tag"].startswith("math_") and "_q_" in p["tag"]]
    apages = [p for p in pages if p["tag"].startswith("math_") and "_a_" in p["tag"]]
    # 首题页：从该页起能连续解析出 startn..startn+12 的题号（避开封面/目录里的零散数字）
    def first_page_with(ps, n, anchor=None, run=12):
        for i, p in enumerate(ps):
            if not num_pat(n, anchor).search(p["md"]):
                continue
            chunk = "\n".join(x["md"] for x in ps[i:i + 8])
            hit = 0
            pos = 0
            for k in range(n, n + run):
                mm = num_pat(k, anchor).search(chunk, pos)
                if not mm:
                    break
                hit += 1
                pos = mm.end()
            if hit >= run - 3:
                return i
        return 0
    qi = first_page_with(qpages, startn)
    ai = first_page_with(apages, startn, anchor=r"【答案】|【解答】|【解析】")
    qsel = qpages[qi:]
    asel = apages[ai:]
    qmap, qmiss, qtext, _ = seq_parse(qsel, startn, maxn)
    amap, amiss, atext, _ = seq_parse(asel, startn, maxn, anchor=r"【答案】|【解答】|【解析】")
    chapters = parse_toc_660(work, pages, qsel[0]["page"])
    # 给 chapters 补 qtype（若 None 用区间猜）
    chap_idx = assign_chapters(qmap, chapters, qtext)
    questions = []
    for k in sorted(qmap):
        q = qmap[k]
        ans = amap.get(k)
        stem = q["text"].strip()
        short, analysis = ("", "")
        if ans:
            short, analysis = split_answer(ans["text"])
        ci = chap_idx.get(k, -1)
        cobj = chapters[ci] if ci >= 0 else {"qtype": "", "chapter": ""}
        questions.append({
            "qnum": k,
            "type": cobj.get("qtype") or "",
            "chapter": cobj.get("chapter") or "",
            "chapter_idx": ci,
            "stem": stem,
            "page": q["page"],
            "page_tag": q["tag"],
            "has_answer": bool(ans),
            "answer_short": short,
            "analysis": analysis,
            "answer_page": ans["page"] if ans else None,
            "answer_page_tag": ans["tag"] if ans else None,
        })
    out = {
        "book": book_code, "subject": subject, "title": title,
        "source_work": os.path.abspath(work).replace("\\", "/"),
        "startn": startn, "maxn": maxn,
        "chapters": chapters,
        "counts": {"questions": len(questions), "with_answer": sum(1 for q in questions if q["has_answer"]),
                   "missing_q": qmiss, "missing_a": amiss},
        "questions": questions,
    }
    return out



# ================================================================ 408 (王道四本)
SEC_RE = re.compile(r'^(\d+)\.(\d+)\.(\d+)\s*(本节(?:试|习)?题(?:精选)?|答案(?:与)?解(?:析)?|答案解析|本节习题)')
CHAP_RE = re.compile(r'^第\s*([一二三四五六七八九十\d]+)\s*章\s*(.+)$')
SEC2_RE = re.compile(r'^(\d+\.\d+)\s+([^\.\d\s].{0,40})$')
SEC3_RE = re.compile(r'^(\d+\.\d+\.\d+)\s+(.{2,40})$')
GRP_RE = re.compile(r'^(?:[一二三四五六七八九十]+、)?\s*(单项选择题|综合应用题|简答题|算法题|设计题|应用题|解答题|计算题)')
QNUM_RE = re.compile(r'^(\d{1,2})[\.、．]\s*(.*)$')


def _strip_lead(s):
    while True:
        s2 = re.sub(r'^(?:#{1,6}\s+|[-*•]\s+|\*\*\s*)+', '', s).strip()
        if s2 == s:
            break
        s = s2
    return s


def parse_408(work):
    pages = load_pages(work)
    # 只保留 kind 非纯正文? 不过正文也有标题；统一扫描
    items = []
    sec = None
    mode = None
    grp = ""
    chap = ""
    cur = None
    exp = {}

    def flush():
        nonlocal cur
        if cur is not None:
            cur["text"] = "\n".join(cur["lines"]).strip()
            if cur["text"]:
                items.append(cur)
            cur = None

    for p in pages:
        for raw in p["md"].splitlines():
            s = raw.strip()
            if not s:
                continue
            plain = _strip_lead(s)
            if not plain or plain.startswith(("<table", "</table", "<tr")):
                continue
            m = SEC_RE.match(plain)
            if m and len(plain) < 40:
                flush()
                sec = "%s.%s" % (m.group(1), m.group(2))
                mode = "ans" if "答案" in m.group(4) else "q"
                grp = ""
                continue
            m = CHAP_RE.match(plain)
            if m and len(plain) < 40:
                flush(); mode = None; grp = ""
                chap = "第%s章 %s" % (m.group(1), m.group(2).strip())
                continue
            m = SEC2_RE.match(plain)
            if m and len(plain) < 40:
                flush(); mode = None; grp = ""
                continue
            m3 = SEC3_RE.match(plain)
            if m3 and len(plain) < 50:
                flush(); mode = None; grp = ""
                continue
            if mode and len(plain) < 24:
                if "单项选择题" in plain or "单选题" in plain:
                    flush(); grp = "单项选择题"; continue
                if "综合应用题" in plain or "综合应用" in plain:
                    flush(); grp = "综合应用题"; continue
            m = GRP_RE.match(plain)
            if m and mode and len(plain) < 30:
                flush(); grp = m.group(1); continue
            if mode == "q" and grp == "综合应用题":
                # 个别节（408_cn 6.5）答案段没有标题，综合题之后直接出现「01. C」选择题答案
                ma = re.match(r'^0?1[\s\.、．]*[A-D](?:\s|$|①)', plain)
                if ma and exp.get(("q", sec, grp), 1) > 1 and ("ans", sec, "单项选择题") not in exp:
                    flush()
                    mode = "ans"
                    grp = "单项选择题"
                    exp[("ans", sec, grp)] = 1
            if mode:
                m = QNUM_RE.match(plain)
                if m:
                    num = int(m.group(1))
                    key = (mode, sec, grp)
                    e = exp.get(key, 1)
                    if num == e or (num > e and num <= e + 2):
                        exp[key] = num + 1
                        flush()
                        cur = {"mode": mode, "sec": sec, "grp": grp, "num": num, "chap": chap,
                               "lines": [m.group(2).strip()] if m.group(2).strip() else [],
                               "page": p["page"], "tag": p["tag"], "raw_first": s}
                        continue
                if mode == "ans" and cur is None:
                    ms = re.match(r'^(【解答】|【答案】|【解析】|解答|答案)[:：]?\s*(.*)$', plain)
                    if ms:
                        key = (mode, sec, grp)
                        e = exp.get(key, 1)
                        exp[key] = e + 1
                        cur = {"mode": mode, "sec": sec, "grp": grp, "num": e, "chap": chap,
                               "lines": [plain], "page": p["page"], "tag": p["tag"], "raw_first": s}
                        continue
            if cur is not None:
                cur["lines"].append(s)
    flush()
    return items


def parse_toc_408(work):
    """从目录页 html 表格提取章/节标题"""
    pages = load_pages(work)
    chap_titles = {}
    sec_titles = {}
    for p in pages[:24]:
        md = p["md"]
        if "<table" not in md:
            continue
        for m in re.finditer(r"<td[^>]*>([^<]+)</td>\s*<td[^>]*>\s*\d+\s*</td>", md):
            txt = m.group(1).strip().replace("&nbsp;", " ")
            mc = re.match(r"^第\s*(\d+)\s*章\s*(.+)$", txt)
            if mc:
                chap_titles[int(mc.group(1))] = mc.group(2).strip()
                continue
            ms = re.match(r"^\*?(\d+\.\d+)\s+([^\d\s].+)$", txt)
            if ms:
                sec_titles[ms.group(1)] = ms.group(2).strip()
        # 三格拆开: <td>第3章</td><td>标题</td><td>页</td> / <td>3.1</td><td>标题</td><td>页</td>
        for m in re.finditer(r"<td[^>]*>\s*([^<]+?)\s*</td>\s*<td[^>]*>\s*([^<]+?)\s*</td>\s*<td[^>]*>\s*\d+\s*</td>", md):
            a1 = m.group(1).strip(); a2 = m.group(2).strip()
            mc = re.match(r"^第\s*(\d+)\s*章$", a1)
            if mc:
                chap_titles[int(mc.group(1))] = a2
                continue
            ms = re.match(r"^\*?(\d+\.\d+)$", a1)
            if ms:
                sec_titles[ms.group(1)] = a2
    return chap_titles, sec_titles


def build_408(work, book_code, title):
    items = parse_408(work)
    chap_titles, sec_titles = parse_toc_408(work)
    q = {}
    a = {}
    for it in items:
        d = q if it["mode"] == "q" else a
        d.setdefault((it["sec"], it["grp"]), {})[it["num"]] = it
    # 答案侧未写分组名（grp=""）而题目侧为单项选择题 → 归并到单项选择题
    for _sec in sorted({k[0] for k in list(a)}):
        if (_sec, "") in a and (_sec, "单项选择题") in q and (_sec, "单项选择题") not in a:
            a[(_sec, "单项选择题")] = a.pop((_sec, ""))
    # 修正缺失分组：若一侧 sec 只有一个分组且另一侧 grp 为空
    secs = sorted({k[0] for k in list(q) + list(a)})
    for sec in secs:
        qg = [g for (s, g) in q if s == sec]
        ag = [g for (s, g) in a if s == sec]
        if len(qg) == 1:
            for g in list(ag):
                if g == "":
                    a[(sec, qg[0])] = a.pop((sec, g))
                    ag = [qg[0]]
        if len(ag) == 1:
            for g in list(qg):
                if g == "":
                    q[(sec, ag[0])] = q.pop((sec, g))
                    qg = [ag[0]]
    questions = []
    unmatched_a = []
    matched_a = set()
    for (sec, grp) in sorted(q):
        ch_num = int(sec.split(".")[0])
        ch_title = chap_titles.get(ch_num, "")
        sec_title = sec_titles.get(sec, "")
        for num in sorted(q[(sec, grp)]):
            it = q[(sec, grp)][num]
            ans = a.get((sec, grp), {}).get(num)
            short = ""
            analysis = ""
            if ans:
                matched_a.add((sec, grp, num))
                t = ans["text"].strip()
                m = re.match(r'^(?:【答案】\s*)?([A-D])(?:\s|$|\n)', t)
                if grp == "单项选择题" and m:
                    short = m.group(1)
                    analysis = t[m.end():].strip()
                else:
                    short = "解答" if grp != "单项选择题" else ""
                    analysis = t
            questions.append({
                "id": "%s_%s_%s_%02d" % (book_code, sec, "x" if grp == "单项选择题" else "z", num),
                "qnum": num,
                "type": "选择" if grp == "单项选择题" else ("综合" if grp else ""),
                "group": grp,
                "chapter": ("第%d章 %s" % (ch_num, ch_title)).strip(),
                "section": sec,
                "section_title": sec_title,
                "stem": it["text"],
                "page": it["page"],
                "page_tag": it["tag"],
                "has_answer": bool(ans),
                "answer_short": short,
                "analysis": analysis,
                "answer_page": ans["page"] if ans else None,
                "answer_page_tag": ans["tag"] if ans else None,
            })
    for (sec, grp), mp in a.items():
        for num in mp:
            if (sec, grp, num) not in matched_a and (sec, "单项选择题" if grp == "" else grp, num) not in matched_a:
                unmatched_a.append("%s|%s|%d" % (sec, grp, num))
    out = {
        "book": book_code, "subject": "408", "title": title,
        "source_work": os.path.abspath(work).replace("\\", "/"),
        "chapters_toc": {str(k): v for k, v in chap_titles.items()},
        "sections_toc": sec_titles,
        "counts": {"questions": len(questions), "with_answer": sum(1 for x in questions if x["has_answer"]),
                   "unmatched_answers": len(unmatched_a)},
        "unmatched_answers": unmatched_a[:200],
        "questions": questions,
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    work = args.work
    base = os.path.basename(os.path.normpath(work))
    if base == "660_gs":
        out = build_660(work, "660_gs", "基础过关660·高等数学", 1, 360)
    elif base == "660_xd":
        out = build_660(work, "660_xd", "基础过关660·线性代数", 361, 510)
    elif base == "660_gl":
        out = build_660(work, "660_gl", "基础过关660·概率论与数理统计", 511, 660)
    elif base == "408_ds":
        out = build_408(work, "408_ds", "2026数据结构考研复习指导")
    elif base == "408_os":
        out = build_408(work, "408_os", "2026操作系统考研复习指导")
    elif base == "408_co":
        out = build_408(work, "408_co", "2026计算机组成原理考研复习指导")
    elif base == "408_cn":
        out = build_408(work, "408_cn", "2026计算机网络考研复习指导")
    else:
        raise SystemExit("unsupported work: " + base)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    c = out["counts"]
    if out.get("subject") == "408":
        print("[corpus] %s: questions=%d with_answer=%d unmatched_answers=%d -> %s" % (
            out["book"], c["questions"], c["with_answer"], c["unmatched_answers"], args.out))
    else:
        print("[corpus] %s: questions=%d with_answer=%d missing_q=%s missing_a=%s -> %s" % (
            out["book"], c["questions"], c["with_answer"], c["missing_q"], c["missing_a"], args.out))
    # 章节统计
    from collections import Counter
    if out.get("subject") == "408":
        cc = Counter((q["chapter"], q["section"], q["type"]) for q in out["questions"])
    else:
        cc = Counter((q["type"], q["chapter"]) for q in out["questions"])
    for k, n in cc.items():
        print("   %s: %d" % (" | ".join(k), n))


if __name__ == "__main__":
    main()
