# -*- coding: utf-8 -*-
"""把 NETEMVocabulary 词表（考研英语大纲 5530 词，含词频）导入 words 表。

用法:
  python tools/import_words.py --db data/studypath.db --json .tmp/netem_full.json [--core-freq 40]
说明:
  - is_core = 1 当 词频 >= core-freq（默认 40，对应约 2444 个高频/核心词）
  - rank = 词频顺序序号（越小越优先）
  - meaning_short = 释义（原表释义本身很短）
"""
import argparse
import json
import os
import sqlite3
import time


# 功能词/试卷指令词：不算"核心词"，避免背词队列一上来就是 the / passage
STOP = set("""the be a to of and in have that it for on they you with as their by not he from at will more do we
this or can i one but there well his she who its her our your my me him them us is are was were been being am
has had does did would could should may might must shall passage question answer section mark sheet follow write
read word according following choose best directions text paragraph""".split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/studypath.db")
    ap.add_argument("--json", default=".tmp/netem_full.json")
    ap.add_argument("--core-freq", type=int, default=40)
    args = ap.parse_args()
    d = json.load(open(args.json, encoding="utf-8"))
    rows = None
    for v in d.values():
        if isinstance(v, list):
            rows = v
            break
    if not rows:
        raise SystemExit("no word list in json")
    con = sqlite3.connect(args.db)
    cur = con.cursor()
    n = 0
    core = 0
    for w in rows:
        word = (w.get("单词") or "").strip()
        if not word:
            continue
        meaning = (w.get("释义") or "").strip()
        freq = int(w.get("词频") or 0)
        rank = int(w.get("序号") or 99999)
        is_core = 1 if (freq >= args.core_freq and word.lower() not in STOP) else 0
        core += is_core
        cur.execute(
            "INSERT INTO words(word,phonetic,meaning,meaning_short,is_core,rank,examples) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(word) DO UPDATE SET meaning=excluded.meaning, meaning_short=excluded.meaning_short, "
            "is_core=excluded.is_core, rank=excluded.rank",
            (word, "", meaning, meaning, is_core, rank, ""))
        n += 1
    con.commit()
    # 其它词：未达阈值的全部置 0（防止 STOP 词残留）
    cur.execute("UPDATE words SET is_core=0 WHERE word IN (%s)" % ",".join("?" * len(STOP)), list(STOP))
    # 小学/初中基础词标记（若库表已有 is_basic 列且存在种子文件）
    cols = {r[1] for r in con.execute("PRAGMA table_info(words)")}
    basic_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "server", "seeds", "words_basic.json")
    if "is_basic" in cols and os.path.exists(basic_file):
        bd = json.load(open(basic_file, encoding="utf-8"))
        blist = bd.get("words", []) if isinstance(bd, dict) else bd
        bset = {str(x).strip().lower() for x in blist if str(x).strip()}
        cur.execute("CREATE TEMP TABLE IF NOT EXISTS _bw(w TEXT PRIMARY KEY)")
        cur.execute("DELETE FROM _bw")
        cur.executemany("INSERT OR IGNORE INTO _bw(w) VALUES(?)", [(x,) for x in bset])
        cur.execute("UPDATE words SET is_basic=0")
        cur.execute("UPDATE words SET is_basic=1 WHERE lower(word) IN (SELECT w FROM _bw)")
        nb = cur.rowcount
        cur.execute("UPDATE words SET is_core=0 WHERE is_basic=1")
        cur.execute("DROP TABLE IF EXISTS _bw")
        print("[words] basic marked=%d" % nb)
    con.commit()
    print("[words] imported=%d core=%d (freq>=%d, stoplist=%d) at %s" % (
        n, core, args.core_freq, len(STOP), time.strftime("%H:%M:%S")))


if __name__ == "__main__":
    main()
