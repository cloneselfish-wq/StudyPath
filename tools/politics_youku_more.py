#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""优题库·提高题篇（综合测试卷）与强化真题集（历年真题）的选择题抽取。

用法：
  .venv-paddle/Scripts/python.exe -X utf8 tools/politics_youku_more.py adv \
      --q-work .tmp/politics_work/yt_adv_q --a-work .tmp/politics_work/yt_adv_a \
      --book pol_yt_adv --title "优题库·提高题篇" --out .tmp/pol_yt_adv.json
  .venv-paddle/Scripts/python.exe -X utf8 tools/politics_youku_more.py zhenti \
      --q-work .tmp/politics_work/yt_zhenti --book pol_yt_zhenti \
      --title "优题库·强化真题集" --out .tmp/pol_yt_zhenti.json
"""
import argparse
import json
import os
import re
import statistics
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from politics_youku import (SUBJ_SLUG, Q_RE, OPT_RE, ANS_RE, join_text, build_flow)

CN = "一二三四五六七八九十"
DROP2_RE = re.compile(
    r"公众号|联系微信|云上印|线上5分|酷酷学|二维码|微信刷题|淘宝|涛涛提示|兑换相关权益|扫码兑换|"
    r"考研政治云图|YUN\s*TU|黄皮书系列|书课包|萌兔|BeTon|KUKU|fighting|优题库|社群|客服|"
    r"考研政治通关|扫码|强化真题集|"
    r"免费刷肖|支持错题导出|上岸卡|交流群|QQ群|徐涛|研途|辅导用书|核心背诵|知名教育|EYYS|副主编|编委会|出版社|考前3套卷|卷集|责任编辑|封面设计|ISBN|定价|已出版|畅销|微博|一战成硕|全年陪伴|免费领"
)
PART_TAIL_RE = re.compile(r"第[一二三四五六七八九十]+部分$")


def clean2(raw, ln=None):
    """去水印/侧标签；返回 (text, side_flag)。"""
    t = re.sub(r"\s+", " ", raw).strip()
    side = False
    if ln is not None and (ln["x0"] >= 860 or ln["h"] >= 75):
        m = re.match(r"^(?:试题部分|解析部分|第[一二三四五六七八九十]+[部分言]{0,2}|第(?=[A-D]\s*[\.、．])|部分|分)\s*", t)
        if m:
            rest = t[m.end():]
            if rest and (m.end() > 0 or re.match(r"^(\d{1,3}\s*[\.、．]|[A-D]\s*[\.、．])", rest)):
                t = rest
                side = True
    t = t.replace("试题部分", "").replace("解析部分", "").strip()
    t = PART_TAIL_RE.sub("", t).strip()
    # 左侧偶发「部分」前缀（如「部分A. …」）
    m = re.match(r"^部分\s*(?=(\d{1,3}\s*[\.、．]|[A-D]\s*[\.、．]|[一二三四五六七八九十]+、))", t)
    if m:
        t = t[m.end():]
        side = True
    return t, side


def keep2(t, ln, side=False, y_header=110):
    if not t:
        return False
    if not side:
        if ln["h"] >= 95:
            return False
        if ln["x0"] >= 860:
            return False
    if ln["y"] >= 1285:
        return False
    if ln["y"] <= y_header and DROP2_RE.search(t):
        return False
    if ln["y"] <= 115 and (t in ("马克思主义基本原理", "毛泽东思想和中国特色社会主义理论体系概论",
                                 "习近平新时代中国特色社会主义思想概论", "中国近现代史纲要", "思想道德与法治")
                           or "考研政治" in t or "优题库" in t or "真题集" in t or "思想政治理论试题" in t):
        return False
    if DROP2_RE.search(t):
        return False
    if re.fullmatch(r"[\dilLI×xX]{1,4}", t):
        return False
    if re.fullmatch(r"[A-D]{1,4}", t):
        return False
    if t in ("目录", "前言", "声明", "答案速查", "答案解析", "解题思路", "干扰选项", "识记点"):
        return False
    if side and len(t) < 8 and not re.match(r"^(\d{1,3}\s*[\.、．]|[A-D]\s*[\.、．]|[一二三四五六七八九十]+、|【)", t):
        return False
    return True


PROMO_PAGE_RE = re.compile(r"ISBN|定价|封面设计|责任编辑|研途|一战成硕|全年陪伴|考前3套卷|徐涛|辅导用书|免费领全年")


def is_promo_page(d):
    n = 0
    for l in d["lines"]:
        t, _ = clean2(l["text"], l)
        if PROMO_PAGE_RE.search(t):
            n += 1
    return n >= 2


def load_pages(work):
    pdir = os.path.join(work, "pages")
    return [json.load(open(os.path.join(pdir, fn), encoding="utf-8"))
            for fn in sorted(os.listdir(pdir)) if fn.endswith(".json")]


def clean_lines(d):
    res = []
    for ln in sorted(d["lines"], key=lambda x: (x["y"], x["x0"])):
        t, side = clean2(ln["text"], ln)
        if keep2(t, ln, side=side):
            res.append({"page": d["page"], "y": ln["y"], "x0": ln["x0"], "h": ln["h"],
                        "text": t, "side": side})
    return res


QEMB_RE = re.compile(r"(?<=[^\d\s])\s*(\d{1,3})\s*[\.、．]\s*(?=[^\d])")
AEMB_RE = re.compile(r"(?<=[^\d\s])\s*(\d{1,3})\s*[\.、．]\s*(?:【答案】|\[答案\])\s*([A-D]{1,4})")


def parse_questions(work, sections, allow_essay_break=False):
    """sections: list of {subject,label,slug,title?}; 顺序对应试卷/章节出现顺序。"""
    pages = load_pages(work)
    qs = []
    sec_ptr = -1
    cur_sec = None
    qtype = ""
    cur = None
    expected = 0
    last_opt = None
    stats = {"chapters": [], "sections": []}

    def close_q():
        nonlocal cur, last_opt
        if cur is None:
            return
        opts = []
        for k in ("A", "B", "C", "D"):
            if k in cur["_opts"]:
                txt = cur["_opts"][k].strip()
                if txt:
                    opts.append({"k": k, "t": txt})
        del cur["_opts"]
        cur["options"] = opts
        qs.append(cur)
        cur = None
        last_opt = None

    for d in pages:
        if is_promo_page(d):
            continue
        page = d["page"]
        lines = clean_lines(d)
        for idx, ln in enumerate(lines):
            t = ln["text"]
            lab = "综合测试" + t[4:] if re.match(r"^综合测试[一二三四五六七八九十]+$", t) else None
            if allow_essay_break and re.match(r"^[一二三]、.*分析题", t):
                qtype = "材料"
                close_q()
                continue
            if allow_essay_break and re.match(r"^[一二]、.*选择题", t):
                qtype = "多选" if "多项" in t else "单选"
                close_q()
                continue
            if re.match(r"^第[一二三四]部分", t):
                continue
            if lab and ln["h"] >= 30 and len(t) <= 12:
                close_q()
                found = -1
                for j in range(sec_ptr + 1, min(sec_ptr + 3, len(sections))):
                    if sections[j]["label"] == lab:
                        found = j
                        break
                if found >= 0:
                    sec_ptr = found
                    cur_sec = sections[found]
                    stats["chapters"].append((page, cur_sec["subject"][:6], lab))
                else:
                    stats["chapters"].append((page, "??", lab))
                qtype = ""
                expected = 0
                continue
            if cur_sec is not None and ln["h"] >= 22 and re.match(r"^[一二三四五六七八九十]+、", t) and "选" in t and len(t) <= 20:
                qt = "多选" if ("多" in t or "不定项" in t) else "单选"
                close_q()
                qtype = qt
                stats["sections"].append((page, qt, t))
                continue
            if cur is not None:
                emb = None
                for mm in QEMB_RE.finditer(t):
                    if mm.start() > 0 and expected < int(mm.group(1)) <= expected + 4:
                        emb = mm
                        break
                if emb is not None:
                    head = t[:emb.start()].rstrip()
                    tail = t[emb.start():].strip()
                    lines.insert(idx + 1, {"page": page, "y": ln["y"], "x0": 70, "h": 28,
                                            "text": tail, "side": True})
                    t = head
                    if not t:
                        continue
            m = Q_RE.match(t)
            if m and (ln["x0"] < 220 or ln["side"]) and ln["h"] >= 14:
                if qtype == "材料":
                    continue
                n = int(m.group(1))
                if cur_sec is not None and 0 < n <= 150 and (n == expected + 1 or (expected < n <= expected + 6)):
                    close_q()
                    rest = m.group(2).strip()
                    if len(rest) >= 4 or n == expected + 1:
                        cur = {"qnum": n, "qtype": qtype or "单选", "stem": "", "_opts": {},
                               "page": page, "sec": cur_sec}
                        expected = n
                        last_opt = None
                        t = rest
            if cur is None:
                continue
            matches = list(OPT_RE.finditer(t))
            if matches:
                pre = t[:matches[0].start()].strip()
                if pre:
                    if last_opt is not None:
                        cur["_opts"][last_opt] = join_text(cur["_opts"][last_opt], pre)
                    else:
                        cur["stem"] = join_text(cur["stem"], pre)
                for mi, mm in enumerate(matches):
                    k = mm.group(1)
                    end = matches[mi + 1].start() if mi + 1 < len(matches) else len(t)
                    seg = t[mm.end():end].strip()
                    if k in cur["_opts"]:
                        cur["_opts"][k] = join_text(cur["_opts"][k], seg)
                    else:
                        cur["_opts"][k] = seg
                    last_opt = k
            else:
                if last_opt is not None:
                    cur["_opts"][last_opt] = join_text(cur["_opts"][last_opt], t)
                else:
                    cur["stem"] = join_text(cur["stem"], t)
    close_q()
    return qs, stats


def parse_answers(work, sections, ans_re):
    pages = load_pages(work)
    sec_ptr = -1
    cur_sec = None
    cur = None
    entries = defaultdict(dict)
    expected = 0
    stats = {"chapters": [], "entries": 0}

    def close():
        nonlocal cur
        if cur is None:
            return
        cur["analysis"] = build_flow(cur["_lines"]).strip()
        del cur["_lines"]
        if cur_sec is not None:
            entries[(cur_sec["subject"], cur_sec["label"])][cur["qnum"]] = cur
        cur = None

    for d in pages:
        if is_promo_page(d):
            continue
        page = d["page"]
        lines = clean_lines(d)
        for idx, ln in enumerate(lines):
            t = ln["text"]
            lab = "综合测试" + t[4:] if re.match(r"^综合测试[一二三四五六七八九十]+$", t) else None
            if lab and ln["h"] >= 30 and len(t) <= 12:
                close()
                found = -1
                for j in range(sec_ptr + 1, min(sec_ptr + 3, len(sections))):
                    if sections[j]["label"] == lab:
                        found = j
                        break
                if found >= 0:
                    sec_ptr = found
                    cur_sec = sections[found]
                    stats["chapters"].append((page, cur_sec["subject"][:6], lab))
                else:
                    stats["chapters"].append((page, "??", lab))
                expected = 0
                continue
            if cur is not None:
                emb = None
                for mm in AEMB_RE.finditer(t):
                    if mm.start() > 0 and expected < int(mm.group(1)) <= expected + 4:
                        emb = mm
                        break
                if emb is not None:
                    lines.insert(idx + 1, {"page": page, "y": ln["y"], "x0": 70, "h": 28,
                                           "text": t[emb.start():].strip(), "side": True})
                    t = t[:emb.start()].rstrip()
                    if not t:
                        continue
            m = ans_re.match(t)
            if m and (ln["x0"] < 260 or ln["side"]) and ln["h"] >= 14:
                n = int(m.group(1))
                ans = m.group(2)
                if cur_sec is not None and (n == expected + 1 or (expected < n <= expected + 6) or n == 1):
                    close()
                    cur = {"qnum": n, "answer": ans, "page": page, "_lines": []}
                    expected = n
                    stats["entries"] += 1
                    continue
            if cur is not None:
                cur["_lines"].append(dict(ln, text=t))
    close()
    return entries, stats


def qid_of(book, q, sec):
    return "%s_%s_%s_%02d" % (book, SUBJ_SLUG[sec["subject"]], sec["slug"], q["qnum"])


def build_adv_sections():
    plan = [("马克思主义基本原理", 6), ("毛泽东思想和中国特色社会主义理论体系概论", 2),
            ("习近平新时代中国特色社会主义思想概论", 5), ("中国近现代史纲要", 5),
            ("思想道德与法治", 3)]
    secs = []
    for subj, n in plan:
        for i in range(1, n + 1):
            secs.append({"subject": subj, "label": "综合测试" + CN[i - 1], "slug": "t%d" % i,
                         "group": "综合测试" + CN[i - 1]})
    return secs


def run_adv(args):
    secs = build_adv_sections()
    qs, qstats = parse_questions(args.q_work, secs)
    print("[adv] tests=%d/%d questions=%d" % (len(set((s['subject'], s['label']) for _, _, s in [])), 0, len(qs)))
    print("[adv] chapters=%d/%d qtypes=%s" % (len(qstats["chapters"]), len(secs),
          {t: sum(1 for q in qs if q["qtype"] == t) for t in ("单选", "多选")}))
    bad = [q for q in qs if len(q["options"]) < 4]
    print("[adv] <4 options=%d %s" % (len(bad), [(q["page"], q["qnum"], len(q["options"])) for q in bad[:10]]))
    ans_re = re.compile(r"^(\d{1,3})\s*[\.、．]\s*([A-D]{1,4})\s*(?:解题思路|干扰选项)?\s*$")
    answers, astats = parse_answers(args.a_work, secs, ans_re)
    print("[adv] answers chapters=%d/%d entries=%d" % (len(astats["chapters"]), len(secs), astats["entries"]))
    out = []
    missing = []
    for i, q in enumerate(qs):
        sec = q["sec"]
        ans = answers.get((sec["subject"], sec["label"]), {}).get(q["qnum"])
        if ans is None:
            missing.append((sec["subject"][:4], sec["label"], q["qnum"], q["page"]))
        out.append({
            "id": qid_of(args.book, q, sec), "book": "", "qnum": q["qnum"], "qtype": q["qtype"],
            "group": sec["group"], "chapter": sec["subject"], "section": sec["label"],
            "section_title": sec["subject"], "stem": q["stem"].strip(), "options": q["options"],
            "answer_short": ans["answer"] if ans else "", "analysis": ans["analysis"] if ans else "",
            "has_answer": 1 if ans else 0, "page": q["page"], "answer_page": ans["page"] if ans else 0,
            "sort": i,
        })
    print("[adv] missing answers=%d %s" % (len(missing), missing[:12]))
    qcnt = defaultdict(int)
    for q in out:
        qcnt[(q["chapter"], q["section"])] += 1
    diffs = [(s["subject"][:4], s["label"], qcnt.get((s["subject"], s["label"]), 0),
              len(answers.get((s["subject"], s["label"]), {}))) for s in secs
             if qcnt.get((s["subject"], s["label"]), 0) != len(answers.get((s["subject"], s["label"]), {}))]
    print("[adv] counts diffs=%s" % diffs)
    data = {"book": args.book, "subject": "政治", "title": args.title, "questions": out}
    json.dump(data, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[adv] saved %s (%d)" % (args.out, len(out)))


# ---------------- 真题集 ----------------
Z_ANS_RE = re.compile(r"^(\d{1,3})\s*[\.、．]\s*[【\[]?\s*答案\s*[】\]]?\s*([A-D]{1,4})")
Z_YEAR_Q = re.compile(r"^(20\d{2})\s*年.*?思想政治理论试题$")
Z_YEAR_A = re.compile(r"^(20\d{2})\s*年.*?思想政治理论试题答案及解析$")
Z_SEC = re.compile(r"^[一二三]\s*[、．.]\s*(单项选择题|多项选择题|材料分析题)")


def run_zhenti(args):
    pages = load_pages(args.q_work)
    qs = []
    year = None
    qtype = ""
    cur = None
    expected = 0
    last_opt = None
    stats = {"papers": []}

    def close_q():
        nonlocal cur, last_opt
        if cur is None:
            return
        opts = []
        for k in ("A", "B", "C", "D"):
            if k in cur["_opts"]:
                txt = cur["_opts"][k].strip()
                if txt:
                    opts.append({"k": k, "t": txt})
        del cur["_opts"]
        cur["options"] = opts
        qs.append(cur)
        cur = None
        last_opt = None

    for d in pages:
        page = d["page"]
        lines = clean_lines(d)
        for idx, ln in enumerate(lines):
            t = ln["text"]
            ym = Z_YEAR_Q.match(t)
            if ym and ln["h"] >= 24 and len(t) <= 60:
                close_q()
                year = ym.group(1)
                qtype = ""
                expected = 0
                stats["papers"].append((page, year))
                continue
            if Z_YEAR_A.match(t) and ln["h"] >= 24:
                close_q()
                year = None
                continue
            if year is None:
                continue
            sm = Z_SEC.match(t)
            kind = sm.group(1) if sm else ("材料分析题" if ("材料分析题" in t and len(t) < 40) else None)
            if kind and ln["h"] >= 20 and len(t) < 80:
                close_q()
                qtype = "材料" if "分析" in kind else ("多选" if "多项" in kind else "单选")
                continue
            if qtype == "材料":
                continue
            if cur is not None:
                emb = None
                for mm in QEMB_RE.finditer(t):
                    if mm.start() > 0 and expected < int(mm.group(1)) <= expected + 4:
                        emb = mm
                        break
                if emb is not None:
                    lines.insert(idx + 1, {"page": page, "y": ln["y"], "x0": 70, "h": 28,
                                           "text": t[emb.start():].strip(), "side": True})
                    t = t[:emb.start()].rstrip()
                    if not t:
                        continue
            m = Q_RE.match(t)
            if m and (ln["x0"] < 220 or ln["side"]) and ln["h"] >= 14:
                n = int(m.group(1))
                if 0 < n <= 40 and (n == expected + 1 or (expected < n <= expected + 6)):
                    close_q()
                    rest = m.group(2).strip()
                    if len(rest) >= 4 or n == expected + 1:
                        cur = {"year": year, "qnum": n, "qtype": qtype or "单选", "stem": "",
                               "_opts": {}, "page": page}
                        expected = n
                        last_opt = None
                        t = rest
            if cur is None:
                continue
            matches = list(OPT_RE.finditer(t))
            if matches:
                pre = t[:matches[0].start()].strip()
                if pre:
                    if last_opt is not None:
                        cur["_opts"][last_opt] = join_text(cur["_opts"][last_opt], pre)
                    else:
                        cur["stem"] = join_text(cur["stem"], pre)
                for mi, mm in enumerate(matches):
                    k = mm.group(1)
                    end = matches[mi + 1].start() if mi + 1 < len(matches) else len(t)
                    seg = t[mm.end():end].strip()
                    if k in cur["_opts"]:
                        cur["_opts"][k] = join_text(cur["_opts"][k], seg)
                    else:
                        cur["_opts"][k] = seg
                    last_opt = k
            else:
                if last_opt is not None:
                    cur["_opts"][last_opt] = join_text(cur["_opts"][last_opt], t)
                else:
                    cur["stem"] = join_text(cur["stem"], t)
    close_q()
    print("[zhenti] papers=%s questions=%d" % (stats["papers"], len(qs)))
    print("[zhenti] qtypes=%s" % {t: sum(1 for q in qs if q["qtype"] == t) for t in ("单选", "多选")})
    bad = [q for q in qs if len(q["options"]) < 4]
    print("[zhenti] <4 options=%d %s" % (len(bad), [(q["year"], q["qnum"], q["page"], len(q["options"])) for q in bad[:10]]))

    # 答案解析
    answers = defaultdict(dict)
    ayear = None
    cur_a = None
    last_n = 0
    for d in pages:
        page = d["page"]
        lines = clean_lines(d)
        for idx, ln in enumerate(lines):
            t = ln["text"]
            ym = Z_YEAR_A.match(t)
            if ym and ln["h"] >= 24:
                if cur_a is not None:
                    cur_a["analysis"] = build_flow(cur_a["_lines"]).strip()
                    answers[ayear][cur_a["qnum"]] = cur_a
                    cur_a = None
                ayear = ym.group(1)
                last_n = 0
                continue
            if ayear is None:
                continue
            if cur_a is not None:
                emb = None
                for mm in AEMB_RE.finditer(t):
                    if mm.start() > 0 and last_n < int(mm.group(1)) <= last_n + 4:
                        emb = mm
                        break
                if emb is not None:
                    lines.insert(idx + 1, {"page": page, "y": ln["y"], "x0": 70, "h": 28,
                                           "text": t[emb.start():].strip(), "side": True})
                    t = t[:emb.start()].rstrip()
                    if not t:
                        continue
            if re.match(r"^\d{1,3}\s*[\.、．]\s*[【\[]?\s*答案要点", t):
                if cur_a is not None:
                    cur_a["analysis"] = build_flow(cur_a["_lines"]).strip()
                    answers[ayear][cur_a["qnum"]] = cur_a
                    cur_a = None
                continue
            if cur_a is not None and re.match(r"^(?:[一二三]\s*[、．.]\s*)?材料分析题", t):
                cur_a["analysis"] = build_flow(cur_a["_lines"]).strip()
                answers[ayear][cur_a["qnum"]] = cur_a
                cur_a = None
                continue
            m = Z_ANS_RE.match(t)
            if m and (ln["x0"] < 200 or ln["side"]) and ln["h"] >= 14:
                n = int(m.group(1))
                if n <= 33 and (n == last_n + 1 or (last_n < n <= last_n + 6) or n == 1):
                    if cur_a is not None:
                        cur_a["analysis"] = build_flow(cur_a["_lines"]).strip()
                        answers[ayear][cur_a["qnum"]] = cur_a
                    cur_a = {"qnum": n, "answer": m.group(2), "page": page, "_lines": []}
                    last_n = n
                    continue
            if cur_a is not None:
                cur_a["_lines"].append(dict(ln, text=t))
    if cur_a is not None and ayear is not None:
        cur_a["analysis"] = build_flow(cur_a["_lines"]).strip()
        answers[ayear][cur_a["qnum"]] = cur_a

    out = []
    missing = []
    for i, q in enumerate(qs):
        y = q["year"]
        ans = answers.get(y, {}).get(q["qnum"])
        if ans is None:
            missing.append((y, q["qnum"], q["page"]))
        out.append({
            "id": "%s_%s_%02d" % (args.book, y, q["qnum"]), "book": "", "qnum": q["qnum"],
            "qtype": q["qtype"], "group": y + "年真题", "chapter": "思想政治理论真题",
            "section": y + "年", "section_title": "考研真题",
            "stem": q["stem"].strip(), "options": q["options"],
            "answer_short": ans["answer"] if ans else "", "analysis": ans["analysis"] if ans else "",
            "has_answer": 1 if ans else 0, "page": q["page"], "answer_page": ans["page"] if ans else 0,
            "sort": i,
        })
    print("[zhenti] answers=%s" % {y: len(v) for y, v in answers.items()})
    print("[zhenti] missing=%d %s" % (len(missing), missing[:20]))
    anscnt = {y: len(v) for y, v in answers.items()}
    qcnt = defaultdict(int)
    for q in qs:
        qcnt[q["year"]] += 1
    print("[zhenti] count diffs=%s" % [(y, qcnt.get(y, 0), anscnt.get(y, 0)) for y in sorted(set(qcnt) | set(anscnt))])
    data = {"book": args.book, "subject": "政治", "title": args.title, "questions": out}
    json.dump(data, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[zhenti] saved %s (%d)" % (args.out, len(out)))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("adv")
    a.add_argument("--q-work", required=True)
    a.add_argument("--a-work", required=True)
    a.add_argument("--book", required=True)
    a.add_argument("--title", required=True)
    a.add_argument("--out", required=True)
    z = sub.add_parser("zhenti")
    z.add_argument("--q-work", required=True)
    z.add_argument("--book", required=True)
    z.add_argument("--title", required=True)
    z.add_argument("--out", required=True)
    args = ap.parse_args()
    if args.mode == "adv":
        run_adv(args)
    else:
        run_zhenti(args)


if __name__ == "__main__":
    main()
