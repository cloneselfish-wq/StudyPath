#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把政治题库 JSON（优题库·基础题篇/提高题篇/强化真题集 等）导入 questions/books（按 book 全量替换）。

用法：
  .venv-paddle/Scripts/python.exe -X utf8 tools/import_politics_questions.py \
      --json .tmp/pol_yt_base.json --json .tmp/pol_yt_adv.json --json .tmp/pol_yt_zhenti.json \
      --db data/studypath.db

说明：
  - questions 表通过 options 列（JSON 数组 [{"k":"A","t":"..."}]）复用通用选择题 UI；
  - 只替换对应 book 的 questions 行与 books 行，不动政治卡片、阅读库、进度/收藏等其他表；
  - 解析为空（原书只给答案）时补一句提示，避免客户端空白。
"""
import argparse
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
from build_db import migrate  # noqa: E402

NO_ANALYSIS = "原书本题仅给出答案，未附文字解析。"


def import_one(con, path, sort_default):
    d = json.load(open(path, encoding="utf-8"))
    book = d["book"]
    subject = d.get("subject") or "政治"
    title = d.get("title") or book
    row = con.execute("SELECT sort FROM books WHERE code=?", (book,)).fetchone()
    if row is not None:
        sort = row[0]
    else:
        mx = con.execute("SELECT COALESCE(MAX(sort),0) FROM books").fetchone()[0]
        sort = max(mx + 1, sort_default)
    con.execute("INSERT OR REPLACE INTO books(code,subject,title,sort) VALUES(?,?,?,?)",
                (book, subject, title, sort))
    con.execute("DELETE FROM questions WHERE book=?", (book,))
    seen = set()
    n = 0
    for i, q in enumerate(d.get("questions", [])):
        qid = q["id"]
        if qid in seen:
            raise SystemExit("[polq] duplicate id: %s" % qid)
        seen.add(qid)
        opts = q.get("options") or []
        opts_json = json.dumps(opts, ensure_ascii=False) if not isinstance(opts, str) else opts
        analysis = (q.get("analysis") or "").strip()
        ans = (q.get("answer_short") or "").strip()
        if not analysis and ans:
            analysis = NO_ANALYSIS
        con.execute(
            "INSERT INTO questions(id,book,qnum,qtype,grp,chapter,section,section_title,"
            "stem,answer_short,analysis,page,page_tag,answer_page,answer_page_tag,has_answer,sort,options)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (qid, book, q.get("qnum"), q.get("qtype", ""), q.get("group", ""),
             q.get("chapter", ""), q.get("section", ""), q.get("section_title", ""),
             (q.get("stem") or "").strip(), ans, analysis,
             q.get("page", 0), None, q.get("answer_page", 0), None,
             1 if (q.get("has_answer") or ans) else 0, i, opts_json))
        n += 1
    con.commit()
    print("[polq] %-14s imported=%d sort=%d title=%s" % (book, n, sort, title))
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="append", required=True)
    ap.add_argument("--db", default="data/studypath.db")
    args = ap.parse_args()
    con = sqlite3.connect(args.db)
    migrate(con)
    total = 0
    for i, p in enumerate(args.json):
        total += import_one(con, p, 100 + i)
    # 政治科目汇总
    rows = con.execute(
        "SELECT b.code,b.title,COUNT(q.id) FROM books b LEFT JOIN questions q ON q.book=b.code "
        "WHERE b.subject='政治' GROUP BY b.code ORDER BY b.sort").fetchall()
    for r in rows:
        print("[polq]   %s %s: %d" % (r[0], r[1], r[2]))
    print("[polq] total imported=%d" % total)
    con.close()


if __name__ == "__main__":
    main()
