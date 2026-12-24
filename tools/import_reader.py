#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把阅读库 JSON（tools/politics_reader.py 等产出）导入 reader_sources / reader_nodes（按 source 全量替换）。

用法：python tools/import_reader.py --json .tmp/reader_hexinkaoan.json --db data/studypath.db
"""
import argparse
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
from build_db import migrate  # noqa: E402


def import_one(con, path):
    d = json.load(open(path, encoding="utf-8"))
    src = d["source"]
    con.execute("INSERT OR REPLACE INTO reader_sources(id,title,subtitle,sort) VALUES(?,?,?,?)",
                (src["id"], src["title"], src.get("subtitle", ""), src.get("sort", 0)))
    con.execute("DELETE FROM reader_nodes WHERE source_id=?", (src["id"],))
    idmap = {}
    for i, n in enumerate(d["nodes"]):
        parent_rowid = 0
        if n.get("parent", -1) >= 0:
            parent_rowid = idmap[n["parent"]]
        cur = con.execute(
            "INSERT INTO reader_nodes(source_id,parent_id,level,seq,title,content,page) VALUES(?,?,?,?,?,?,?)",
            (src["id"], parent_rowid, n.get("level", 1), n.get("seq", i), n["title"],
             n.get("content", ""), n.get("page", 0)))
        idmap[i] = cur.lastrowid
    con.commit()
    cnt = con.execute("SELECT COUNT(*) FROM reader_nodes WHERE source_id=?", (src["id"],)).fetchone()[0]
    leaves = con.execute("SELECT COUNT(*) FROM reader_nodes WHERE source_id=? AND content<>''",
                         (src["id"],)).fetchone()[0]
    print("[reader] %s imported nodes=%d leaves=%d" % (src["id"], cnt, leaves))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="append", required=True)
    ap.add_argument("--db", default="data/studypath.db")
    args = ap.parse_args()
    con = sqlite3.connect(args.db)
    migrate(con)
    for p in args.json:
        import_one(con, p)
    con.close()


if __name__ == "__main__":
    main()
