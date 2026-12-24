#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""幂等迁移已有 SQLite 库：补通用扩展表/列/默认模块配置（server/build_db.migrate）。
用法：python tools/migrate_db.py --db data/studypath.db
"""
import argparse
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
from build_db import migrate  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/studypath.db")
    args = ap.parse_args()
    con = sqlite3.connect(args.db)
    migrate(con)
    print("[migrate] ok:", args.db)
    print("  modules:", [r[0] for r in con.execute("SELECT key FROM modules ORDER BY sort")])
    print("  questions.options:", [r[1] for r in con.execute("PRAGMA table_info(questions)") if r[1] == "options"])
    print("  politics_cards.deck:", [r[1] for r in con.execute("PRAGMA table_info(politics_cards)") if r[1] == "deck"])
    con.close()


if __name__ == "__main__":
    main()
