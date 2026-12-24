#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从 tools/politics_ocr.py 的页级 OCR 行输出，把《核心考案》整理为分层阅读库
（学科 → 章/导论 → 节 → 考点，考点为带正文的叶子）。

产物 JSON：
  {"source": {"id","title","subtitle"},
   "nodes": [{"level","parent","title","content","page","seq"}, ...]}   # parent 为节点在数组中的下标，-1 为根

用法：
  .venv-paddle/Scripts/python.exe -X utf8 tools/politics_reader.py \
      --work .tmp/politics_work/hexinkaoan --out .tmp/reader_hexinkaoan.json
说明：只做结构化与清洗（去页眉页脚/水印/侧边“第X部分”），不编造内容；OCR 偶有错字。
"""
import argparse
import json
import os
import re
import statistics

# (起始页, 结束页, 学科名) —— 正文页码范围（排除封面/目录/复习建议页）
SUBJECTS = [
    (11, 104, "马克思主义基本原理"),
    (107, 163, "毛泽东思想和中国特色社会主义理论体系概论"),
    (166, 298, "习近平新时代中国特色社会主义思想概论"),
    (300, 403, "中国近现代史纲要"),
    (406, 479, "思想道德与法治"),
]
SUBJECT_NAMES = [s[2] for s in SUBJECTS]

DROP_RE = re.compile(
    r"公众号|联系微信|云上印|线上5分|酷酷学|扫码|考研政治云图|1YUN\s*TU|黄皮书系列|"
    r"优题库核心考案|萌兔|BeTon|微信刷题|侵权必究|翻印"
)
PART_TAIL_RE = re.compile(r"第[一二三四五六七八九十]+部分$")
PART_LINE_RE = re.compile(r"^第[一二三四五六七八九十]+部分")
CHAP_RE = re.compile(r"^第[一二三四五六七八九十百]+章")
SEC_RE = re.compile(r"^第[一二三四五六七八九十]+节")
KAODIAN_RE = re.compile(r"^考点\s*(\d+)\s*(.*)$")
INTRO_RE = re.compile(r"^(导论|绪论)$")
PARA_START_RE = re.compile(r"^(\d+[\.、．]|[（(][一二三四五六七八九十\d]+[）)]|[一二三四五六七八九十]+、|第[一二三四五六七八九十]+，)")


def clean_text(t):
    t = re.sub(r"\s+", " ", t).strip()
    t = PART_TAIL_RE.sub("", t).strip()
    return t


def keep_line(page, ln):
    t = clean_text(ln["text"])
    if not t:
        return None
    if ln["h"] >= 90:
        return None
    if ln["x0"] >= 820 and len(t) <= 16 and PART_LINE_RE.match(t):
        return None
    if ln["y"] >= 1270:
        return None
    if ln["y"] <= 100 and (t in ("考研政治核心考案",) or "考研政治核心考案" in t
                           or t.replace(" ", "") in SUBJECT_NAMES):
        return None
    if DROP_RE.search(t):
        return None
    if t in ("课后作业", "参考答案", "目录", "复习建议"):
        return None
    if PART_LINE_RE.match(t) and len(t) <= 10:
        return None
    if re.fullmatch(r"\d{1,3}", t):
        return None
    return t


def detect_heading(t, h):
    """识别标题并归一化（OCR 偶尔把标题与右侧“第X部分”或章名顺序搅乱）。
    返回 (kind, title) 或 (None, None)：kind ∈ chap/sec/kd/intro。"""
    t = t.replace("第第", "第")
    # 考点：允许“考点”出现在行尾（如“xxx（多选题[8]）考点17”）或数字与后文粘连（考点9020世纪…）
    if h >= 20 and len(t) <= 64 and "考点" in t and not t.startswith("考点"):
        m = re.search(r"考点\s*(\d+)\s*$", t)
        if m:
            num = int(m.group(1))
            rest = t[:m.start()].strip()
            return "kd", "考点%d %s" % (num, rest)
    if h >= 20 and len(t) <= 64:
        m = re.match(r"^考点\s*(\d+)\s*(.*)$", t)
        if m:
            num_s, rest = m.group(1), m.group(2).strip()
            if len(num_s) >= 4:
                # 考点号与下一段数字粘连：如 9020世纪 → 90 + 20世纪
                rest = num_s[-2:] + rest
                num_s = num_s[:-2]
            return "kd", ("考点%s %s" % (num_s, rest)).strip()
    # 节
    if h >= 26 and len(t) <= 48:
        m = re.match(r"^第([一二三四五六七八九十]+)节\s*(.*)$", t)
        if m:
            return "sec", ("第%s节 %s" % (m.group(1), m.group(2).strip())).strip()
    # 章（兼容“唯物辩证法第二章”“唯物史观第四章”这种颠倒）
    if h >= 28 and len(t) <= 52:
        m = re.search(r"第([一二三四五六七八九十百]+)章", t)
        if m:
            before = t[:m.start()].strip(" ·.…")
            after = t[m.end():].strip(" ·.…")
            rest = (before + " " + after).strip()
            title = ("第%s章 %s" % (m.group(1), rest)).strip() if rest else ("第%s章" % m.group(1))
            return "chap", title
    if h >= 38 and len(t) <= 6 and INTRO_RE.match(t):
        return "intro", t
    return None, None


def typical_gap(lines):
    gaps = []
    prev = None
    for ln in lines:
        if prev and prev["page"] == ln["page"]:
            g = ln["y"] - prev["y"]
            if 15 <= g <= 60:
                gaps.append(g)
        prev = ln
    return statistics.median(gaps) if gaps else 33


def build_flow(lines):
    """按行间距把 OCR 行合并为段落文本。"""
    if not lines:
        return ""
    gap0 = typical_gap(lines)
    paras, cur = [], ""
    prev = None
    for ln in lines:
        t = ln["text"]
        new_para = False
        if prev is None:
            new_para = True
        else:
            if PARA_START_RE.match(t) and len(t) < 120 and len(cur) > 20:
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


def subject_of(page):
    for a, b, name in SUBJECTS:
        if a <= page <= b:
            return name
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=".tmp/politics_work/hexinkaoan")
    ap.add_argument("--out", default=".tmp/reader_hexinkaoan.json")
    args = ap.parse_args()

    pages_dir = os.path.join(args.work, "pages")
    files = sorted(f for f in os.listdir(pages_dir) if f.endswith(".json"))
    nodes = []           # dict(level,parent,title,content,page,seq, _lines?)
    cur = None           # current leaf node dict
    cur_lines = []
    stack = {}           # level -> node index
    seq_counter = {}

    def add_node(level, title, page):
        nonlocal cur, cur_lines
        if cur is not None:
            cur["content"] = build_flow(cur_lines)
            cur_lines = []
        parent = -1
        for lv in range(level - 1, 0, -1):
            if lv in stack:
                parent = stack[lv]
                break
        for k in list(stack.keys()):
            if k >= level:
                del stack[k]
        idx = len(nodes)
        seq = seq_counter.get((parent,), 0) + 1
        seq_counter[(parent,)] = seq
        node = {"level": level, "parent": parent, "title": title, "content": "",
                "page": page, "seq": seq}
        nodes.append(node)
        stack[level] = idx
        cur = node
        return node

    last_subject = None
    for fn in files:
        d = json.load(open(os.path.join(pages_dir, fn), encoding="utf-8"))
        page = d["page"]
        subj = subject_of(page)
        if subj is None:
            continue
        if subj != last_subject:
            # 跨学科时重置层级栈（新学科作为 level 1）
            if cur is not None:
                cur["content"] = build_flow(cur_lines)
                cur_lines = []
                cur = None
            stack = {}
            add_node(1, subj, page)
            cur = None  # 学科节点本身不收集正文
            last_subject = subj
        for ln in sorted(d["lines"], key=lambda x: (x["y"], x["x0"])):
            t = keep_line(page, ln)
            if not t:
                continue
            h = ln["h"]
            kind, title = detect_heading(t, h)
            if kind == "kd":
                add_node(4, title, page)
            elif kind == "sec":
                add_node(3, title, page)
            elif kind == "chap":
                add_node(2, title, page)
            elif kind == "intro":
                add_node(2, title, page)
            elif cur is not None and cur["level"] == 4:
                cur_lines.append({"page": page, "y": ln["y"], "x0": ln["x0"], "h": h, "text": t})
    if cur is not None:
        cur["content"] = build_flow(cur_lines)

    data = {
        "source": {"id": "hexinkaoan", "title": "核心考案",
                   "subtitle": "徐涛 2027 考研政治核心考案 · 知识点 / 考点汇编"},
        "nodes": nodes,
    }
    json.dump(data, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    from collections import Counter
    lv = Counter(n["level"] for n in nodes)
    print("[reader] nodes=%d levels=%s" % (len(nodes), dict(lv)))
    kd = [n for n in nodes if n["level"] == 4]
    print("[reader] 考点 leaf=%d, with content=%d, empty=%d" % (
        len(kd), sum(1 for n in kd if n["content"].strip()), sum(1 for n in kd if not n["content"].strip())))
    print("[reader] chars total=%d" % sum(len(n["content"]) for n in kd))
    # 每个学科的考点范围
    def subj_of_idx(i):
        while i >= 0:
            if nodes[i]["level"] == 1:
                return nodes[i]["title"]
            i = nodes[i]["parent"]
        return "?"
    per = {}
    for i, n in enumerate(nodes):
        if n["level"] == 4:
            per.setdefault(subj_of_idx(i), []).append(n)
    for k, arr in per.items():
        nums = []
        for n in arr:
            m = KAODIAN_RE.match(n["title"])
            if m:
                nums.append(int(m.group(1)))
        print("  %s: %d 考点, range %s-%s" % (k, len(arr), min(nums) if nums else 0, max(nums) if nums else 0))
    print("[reader] saved", args.out)


if __name__ == "__main__":
    main()
