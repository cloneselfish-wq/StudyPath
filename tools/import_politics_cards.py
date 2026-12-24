#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把 tools/politics_cards.py 产出的政治背诵卡片 JSON 导入 SQLite（整表替换）。

用法：
  .venv-paddle/Scripts/python.exe -X utf8 tools/import_politics_cards.py \
      --json .tmp/politics_cards.json --db data/studypath.db

说明：
  - 目标表 politics_cards（schema 同时写在 server/build_db.py）；
  - 每次全量替换（DELETE + INSERT，单事务），不会动 politics_points / 题目等其它表；
  - 卡片内容为 OCR 整理结果，仅本地/私有使用，不提交公开仓库。
"""
import argparse
import json
import os
import sqlite3
import time

DDL = """CREATE TABLE IF NOT EXISTS politics_cards(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  category TEXT, source_id TEXT, source TEXT, book TEXT,
  seq INTEGER, title TEXT, content TEXT, page INTEGER,
  updated_at TEXT,
  UNIQUE(source_id, seq)
)"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=".tmp/politics_cards.json")
    ap.add_argument("--db", default="data/studypath.db")
    args = ap.parse_args()

    cards = json.load(open(args.json, encoding="utf-8"))
    cards = [c for c in cards if (c.get("content") or "").strip()]
    con = sqlite3.connect(args.db)
    con.execute(DDL)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    cur = con.cursor()
    cur.execute("DELETE FROM politics_cards")
    for c in cards:
        cur.execute(
            "INSERT OR REPLACE INTO politics_cards(category,source_id,source,book,seq,title,content,page,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (c["category"], c["source_id"], c["source"], c.get("book", ""), int(c["seq"]),
             c["title"], c["content"], int(c.get("page", 0)), now))
    con.commit()
    print("[polcards] imported=%d" % len(cards))
    for r in con.execute("SELECT category, COUNT(*) c FROM politics_cards GROUP BY category ORDER BY MIN(id)"):
        print("  %s: %d" % (r[0], r[1]))
    print("[polcards] total=%d" % con.execute("SELECT COUNT(*) FROM politics_cards").fetchone()[0])
    con.close()


if __name__ == "__main__":
    main()
