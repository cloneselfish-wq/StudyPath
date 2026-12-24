#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从「优题库」试题册 + 解析册的页级 OCR 行输出中抽取政治选择题（单选/多选）与答案解析。

用法：
  .venv-paddle/Scripts/python.exe -X utf8 tools/politics_youku.py \
      --q-work .tmp/politics_work/yt_base_q --a-work .tmp/politics_work/yt_base_a \
      --book pol_yt_base --title "优题库·基础题篇" \
      --reader .tmp/reader_hexinkaoan.json --out .tmp/pol_yt_base.json

输出 JSON: {"book","subject","title","questions":[{id,qnum,qtype,chapter,section,section_title,
stem,options,answer_short,analysis,has_answer,page,answer_page,sort}]}
"""
import argparse
import json
import os
import re
import statistics
from collections import defaultdict

SUBJECTS = ["马克思主义基本原理", "毛泽东思想和中国特色社会主义理论体系概论",
            "习近平新时代中国特色社会主义思想概论", "中国近现代史纲要", "思想道德与法治"]
SUBJ_SLUG = {
    "马克思主义基本原理": "my",
    "毛泽东思想和中国特色社会主义理论体系概论": "mz",
    "习近平新时代中国特色社会主义思想概论": "xq",
    "中国近现代史纲要": "sg",
    "思想道德与法治": "sf",
}

DROP_RE = re.compile(
    r"公众号|联系微信|云上印|线上5分|酷酷学|二维码|微信刷题|淘宝|涛涛提示|兑换相关权益|扫码兑换|"
    r"考研政治云图|YUN\s*TU|黄皮书系列|书课包|萌兔|BeTon|KUKU|fighting|优题库核心考案|社群|客服|"
    r"考研政治通关|扫码|免费刷肖|徐涛|研途|辅导用书|核心背诵|知名教育|EYYS|编委会|出版社|"
    r"考前3套卷|卷集|副主编|责任编辑|封面设计|ISBN|定价|已出版|畅销|微博|一战成硕|全年陪伴"
)
PART_TAIL_RE = re.compile(r"第[一二三四五六七八九十]+部分$")
PART_LINE_RE = re.compile(r"^第[一二三四五六七八九十]+部分")
CH_RE = re.compile(r"第([一二三四五六七八九十]+)(?:\s*[~～\-—至]\s*第?([一二三四五六七八九十]+))?\s*章")
SECTION_RE = re.compile(r"^[一二三四五六七八九十]+、\s*([^，。]{0,12}题)")
Q_RE = re.compile(r"^(\d{1,3})\s*[\.、．]\s*(.*)$")
OPT_RE = re.compile(r"([A-D])\s*[\.、．]\s*")
ANS_RE = re.compile(r"^(\d{1,3})\s*[\.、．]\s*([A-D]{1,4})\s*(?:识记点|分)?\s*$")
ANS_RE2 = re.compile(r"^(\d{1,3})\s*[\.、．]\s*([A-D]{1,4})\s+(.+)$")
EMB_Q_RE = re.compile(r"(?<=[^\d\s])\s*(\d{1,3})\s*[\.、．]\s*(?=[^\d])")
EMB_A_RE = re.compile(r"(?<=[^\d\s])\s*(\d{1,3})\s*[\.、．]\s*([A-D]{1,4})(?=\s*(?:识记点)?\s*$)")
PARA_START_RE = re.compile(r"^(\d+[\.、．]|[（(][一二三四五六七八九十\d]+[）)]|[一二三四五六七八九十]+、|第[一二三四五六七八九十]+，)")


def clean(t):
    t = re.sub(r"\s+", " ", t).strip()
    t = PART_TAIL_RE.sub("", t).strip()
    return t


def keep_line(t, ln, y_header=125, side=False):
    if not t:
        return False
    if not side:
        if ln["h"] >= 90:
            return False
        if ln["x0"] >= 860:
            return False
    if ln["y"] >= 1285:
        return False
    if ln["y"] <= y_header and (t in SUBJECTS or "核心考案" in t or "优题库" in t or "通关" in t):
        return False
    if DROP_RE.search(t):
        return False
    if PART_LINE_RE.match(t) and len(t) <= 10:
        return False
    if re.fullmatch(r"\d{1,3}", t):
        return False
    if t in ("目录", "前言", "声明", "答案速查", "答案解析", "学科考查要点", "识记点"):
        return False
    if side and len(t) < 8 and not re.match(r"^(\d{1,3}\s*[\.、．]|[A-D]\s*[\.、．]|[一二三四五六七八九十]+、)", t):
        return False
    return True


def chapter_label(t):
    tt = t.replace(" ", "")
    if tt.startswith("导论"):
        return "导论"
    if tt.startswith("绪论"):
        return "绪论"
    m = re.match(r"^第([一二三四五六七八九十]+)(?:[~～\-—至]第?([一二三四五六七八九十]+))?章", tt)
    if m:
        return ("第%s章" % m.group(1)) if not m.group(2) else ("第%s~%s章" % (m.group(1), m.group(2)))
    return None


def qtype_of(t):
    if "选择" not in t:
        return None
    if "多" in t or "不定项" in t:
        return "多选"
    if "单" in t or "选择" in t:
        return "单选"
    return None


def build_flow(lines):
    if not lines:
        return ""
    gaps = []
    prev = None
    for ln in lines:
        if prev and prev["page"] == ln["page"]:
            g = ln["y"] - prev["y"]
            if 15 <= g <= 60:
                gaps.append(g)
        prev = ln
    gap0 = statistics.median(gaps) if gaps else 33
    paras, cur = [], ""
    prev = None
    for ln in lines:
        t = ln["text"]
        new_para = False
        if prev is None:
            new_para = True
        else:
            if PARA_START_RE.match(t) and len(cur) > 20:
                new_para = True
            elif prev["page"] == ln["page"]:
                if ln["y"] - prev["y"] > 1.5 * gap0:
                    new_para = True
            else:
                if cur and cur[-1] in "。！？!?…”」』；;）)":
                    new_para = True
        if new_para:
            if cur:
                paras.append(cur)
            cur = t
        else:
            if cur and re.search(r"[A-Za-z0-9]$", cur) and re.match(r"^[A-Za-z0-9]", t):
                cur += " " + t
            else:
                cur += t
        prev = ln
    if cur:
        paras.append(cur)
    return "\n".join(paras)


def load_pages(work):
    pdir = os.path.join(work, "pages")
    out = []
    for fn in sorted(os.listdir(pdir)):
        if fn.endswith(".json"):
            out.append(json.load(open(os.path.join(pdir, fn), encoding="utf-8")))
    return out


def clean_lines(d):
    res = []
    for ln in sorted(d["lines"], key=lambda x: (x["y"], x["x0"])):
        raw = re.sub(r"\s+", " ", ln["text"]).strip()
        side = False
        mm = re.match(r"^第[一二三四五六七八九十]+部分\s*", raw)
        if mm:
            side = True
            raw = raw[mm.end():]
        t = clean(raw)
        if keep_line(t, ln, side=side):
            res.append({"page": d["page"], "y": ln["y"], "x0": ln["x0"], "h": ln["h"], "text": t,
                        "side": side})
    return res


def build_sections(reader_path):
    """从核心考案阅读库构造优题库的 51 个章节顺序（习概 6/7、8/9 合并）。"""
    d = json.load(open(reader_path, encoding="utf-8"))
    ns = d["nodes"]
    children = defaultdict(list)
    for i, n in enumerate(ns):
        children[n["parent"]].append(i)
    sections = []
    for si in children[-1]:
        subj = ns[si]["title"]
        for ci in children[si]:
            title = ns[ci]["title"]
            lab = chapter_label(title)
            if lab is None:
                continue
            if subj.startswith("习近平") and lab == "第六章":
                sections.append({"subject": subj, "label": "第六~七章",
                                 "title": "高质量发展与战略支撑"})
                continue
            if subj.startswith("习近平") and lab == "第七章":
                continue
            if subj.startswith("习近平") and lab == "第八章":
                sections.append({"subject": subj, "label": "第八~九章",
                                 "title": "社会主义民主政治与法治建设"})
                continue
            if subj.startswith("习近平") and lab == "第九章":
                continue
            name = re.sub(r"^第[一二三四五六七八九十]+章\s*", "", title)
            sections.append({"subject": subj, "label": lab, "title": name.strip(" ·.…")})
    for s in sections:
        if s["title"] == s["label"]:
            s["title"] = ""
    return sections


def parse_questions(work, sections):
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
        page = d["page"]
        lines = clean_lines(d)
        for idx, ln in enumerate(lines):
            t = ln["text"]
            # 章节标题
            lab = chapter_label(t)
            if lab and ln["h"] >= 30 and len(t) <= 50:
                close_q()
                # 在 canonical sections 中找下一个匹配
                found = -1
                for j in range(sec_ptr + 1, min(sec_ptr + 4, len(sections))):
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
            # 题型小节标题
            if cur_sec is not None and ln["h"] >= 22 and re.match(r"^[一二三四五六七八九十]+、", t) and "选" in t and len(t) <= 20:
                qt = qtype_of(t)
                if qt:
                    close_q()
                    qtype = qt
                    stats["sections"].append((page, qt, t))
                    continue
            # 同一行内粘连了下一题题号（多为侧标签合并行）
            if cur is not None:
                emb = None
                for mm in EMB_Q_RE.finditer(t):
                    if mm.start() > 0 and expected < int(mm.group(1)) <= expected + 4:
                        emb = mm
                        break
                if emb is not None:
                    head = t[:emb.start()].rstrip()
                    tail = t[emb.start():].strip()
                    lines.insert(idx + 1, {"page": page, "y": ln["y"], "x0": 70, "h": 28,
                                            "text": tail, "side": True})
                    ln = dict(ln)
                    ln["text"] = head
                    t = head
                    if not t:
                        continue
            # 新题
            m = Q_RE.match(t)
            if m and (ln["x0"] < 220 or ln["side"]) and ln["h"] >= 18:
                n = int(m.group(1))
                if cur_sec is not None and 0 < n <= 150 and (n == expected + 1 or (expected < n <= expected + 6)):
                    close_q()
                    # 忽略明显不是题目的行（过短/含章节关键词）
                    rest = m.group(2).strip()
                    if len(rest) >= 4 or n == expected + 1:
                        cur = {"qnum": n, "qtype": qtype or "单选", "stem": "", "_opts": {},
                               "page": page, "sec": cur_sec}
                        expected = n
                        last_opt = None
                        t = rest
                    # 题干与选项同行（如「35. ……关键的因素为A. 资本周转的时间」）继续走选项解析
            if cur is None:
                continue
            # 选项解析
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


CN_DIGIT = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
            "十一": 11, "十二": 12, "十三": 13, "十四": 14, "十五": 15, "十六": 16, "十七": 17}


def label_slug(label):
    if label == "导论":
        return "d"
    if label == "绪论":
        return "x"
    if "~" in label:
        parts = re.findall(r"[一二三四五六七八九十]+", label)
        return "c%s_%s" % (CN_DIGIT.get(parts[0], parts[0]), CN_DIGIT.get(parts[1], parts[1]))
    m = re.search(r"第(.+?)章", label)
    return "c%s" % CN_DIGIT.get(m.group(1), m.group(1)) if m else "c0"


MADV_RE = re.compile(r"第([一二三四五六七八九十]+)章")


def join_text(a, b):
    if not a:
        return b
    if not b:
        return a
    if re.search(r"[A-Za-z0-9]$", a) and re.match(r"^[A-Za-z0-9]", b):
        return a + " " + b
    return a + b


def parse_answers(work, sections):
    """解析解析册：按章节 → (qnum -> (answer, analysis, page))"""
    pages = load_pages(work)
    sec_ptr = -1
    cur_sec = None
    cur = None
    entries = defaultdict(dict)   # (subject,label) -> {qnum: {...}}
    expected = 0
    stats = {"chapters": [], "entries": 0, "unresolved": 0}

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
        page = d["page"]
        lines = clean_lines(d)
        for idx, ln in enumerate(lines):
            t = ln["text"]
            lab = chapter_label(t)
            if lab and ln["h"] >= 30 and len(t) <= 50:
                close()
                found = -1
                for j in range(sec_ptr + 1, min(sec_ptr + 4, len(sections))):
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
                for mm in EMB_A_RE.finditer(t):
                    if mm.start() > 0 and expected < int(mm.group(1)) <= expected + 4:
                        emb = mm
                        break
                if emb is not None:
                    lines.insert(idx + 1, {"page": page, "y": ln["y"], "x0": 70, "h": 28,
                                           "text": t[emb.start():].strip(), "side": True})
                    t = t[:emb.start()].rstrip()
                    if not t:
                        continue
            m = ANS_RE.match(t) or ANS_RE2.match(t)
            if m and (ln["x0"] < 260 or ln["side"]) and ln["h"] >= 18:
                n = int(m.group(1))
                ans = m.group(2)
                if cur_sec is not None and (n == expected + 1 or (expected < n <= expected + 6) or n == 1):
                    close()
                    rest = m.group(3).strip() if m.lastindex and m.lastindex >= 3 else ""
                    cur = {"qnum": n, "answer": ans, "page": page, "_lines": []}
                    expected = n
                    stats["entries"] += 1
                    if rest:
                        cur["_lines"].append({"page": page, "y": ln["y"], "x0": ln["x0"], "h": ln["h"],
                                              "text": rest})
                    continue
            if cur is not None:
                if t in ("识记点",) or len(t) > 0:
                    cur["_lines"].append(dict(ln, text=t))
    close()
    return entries, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--q-work", required=True)
    ap.add_argument("--a-work", default="")
    ap.add_argument("--book", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--reader", default=".tmp/reader_hexinkaoan.json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    sections = build_sections(args.reader)
    print("[youku] canonical sections=%d" % len(sections))
    qs, qstats = parse_questions(args.q_work, sections)
    print("[youku] detected chapters=%d/%d" % (len(qstats["chapters"]), len(sections)))
    print("[youku] parsed questions=%d, qtype: %s" % (
        len(qs), {t: sum(1 for q in qs if q["qtype"] == t) for t in ("单选", "多选")}))
    bad = [q for q in qs if len(q["options"]) < 4]
    print("[youku] questions with <4 options: %d (sample %s)" % (
        len(bad), [(q["page"], q["qnum"], len(q["options"])) for q in bad[:10]]))

    answers = {}
    astats = None
    if args.a_work:
        answers, astats = parse_answers(args.a_work, sections)
        print("[youku] answer chapters=%d/%d entries=%d" % (
            len(astats["chapters"]), len(sections), astats["entries"]))

    out = []
    missing = []
    for i, q in enumerate(qs):
        sec = q["sec"]
        subj = sec["subject"]
        label = sec["label"]
        qid = "%s_%s_%s_%02d" % (args.book, SUBJ_SLUG[subj], label_slug(label), q["qnum"])
        ans = answers.get((subj, label), {}).get(q["qnum"]) if answers else None
        if answers and ans is None:
            missing.append((subj[:4], label, q["qnum"], q["page"]))
        out.append({
            "id": qid, "book": "", "qnum": q["qnum"], "qtype": q["qtype"], "group": q["qtype"],
            "chapter": subj, "section": label, "section_title": sec["title"],
            "stem": q["stem"].strip(), "options": q["options"],
            "answer_short": ans["answer"] if ans else "",
            "analysis": ans["analysis"] if ans else "",
            "has_answer": 1 if (ans and ans["answer"]) else 0,
            "page": q["page"], "answer_page": ans["page"] if ans else 0, "sort": i,
        })
    # 逐章对比题数与解析数
    if answers:
        print("[youku] missing answers=%d sample %s" % (len(missing), missing[:12]))
        qcnt = defaultdict(int)
        for q in out:
            qcnt[(q["chapter"], q["section"])] += 1
        diffs = []
        for sec in sections:
            k = (sec["subject"], sec["label"])
            nq = qcnt.get(k, 0)
            na = len(answers.get(k, {}))
            if nq != na:
                diffs.append((sec["label"], nq, na))
        print("[youku] chapter count diffs (label,q,a): %s" % diffs)

    data = {"book": args.book, "subject": "政治", "title": args.title, "questions": out}
    json.dump(data, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[youku] saved %s (%d questions)" % (args.out, len(out)))


if __name__ == "__main__":
    main()
