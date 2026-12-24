# -*- coding: utf-8 -*-
"""把两遍百词斩采集结果（核心词汇 + 完整考纲词汇）合并成并集，写入 words 词库。

新方案（替代原先的“剔除小学/初中基础词”）：
  - 词库范围 = 百词斩核心词汇 ∪ 百词斩完整考纲词汇；
  - words.is_core = 1  表示在「核心词汇」列表中（优先背，队列排最前）；
  - words.bcz_all = 1  表示在「完整考纲词汇」列表中（核心背完后接着背剩下的）；
  - words.bcz_status   记录百词斩里的状态（learning=学习中，新版显示「下次复习:N天后」；
                       known=已熟识/已斩；overdue=逾期；空=未学习）；
  - words.rank         核心词按核心词表顺序，其余词按完整考纲词表顺序；
  - 已熟识(known)的词：给默认用户写入 word_progress（box=6、到期日 2099-12-31），
    相当于“已掌握”，不再作为新词出现在日常队列（可用 --no-mark-known 关闭）。

用法（用普通 python 即可）：
  python tools/import_bcz_words.py \\
      --core .tmp/bcz_core.json --all .tmp/bcz_all.json \\
      --db data/studypath.db --user kaoyan

  # 先试跑不改库：
  python tools/import_bcz_words.py --core ... --all ... --dry-run

  # 采集数比页头“共N词”少超过 2% 时默认拒绝写入；确认无误可加 --allow-incomplete
"""
import argparse
import json
import os
import sqlite3
import time
from collections import Counter


def load_capture(path, label):
    if not path or not os.path.exists(path):
        raise SystemExit("找不到 %s 采集文件: %s" % (label, path))
    d = json.load(open(path, encoding="utf-8"))
    words = []
    seen = set()
    status_by = {}
    for it in d.get("words", []):
        w = str(it.get("word", "")).strip()
        if not w:
            continue
        k = w.lower()
        if k in seen:
            continue
        seen.add(k)
        words.append(k)
        status_by[k] = (it.get("status") or "").strip().lower()
    return {
        "path": path,
        "words": words,
        "order": {w: i + 1 for i, w in enumerate(words)},
        "status": status_by,
        "list_count": d.get("list_count"),
        "tag": d.get("tag", ""),
        "captured_at": d.get("captured_at", ""),
        "unresolved": d.get("unresolved", []),
    }


def check_complete(cap, label, allow_incomplete):
    lc = cap["list_count"]
    n = len(cap["words"])
    if not lc:
        print("[bcz] ⚠️ %s 没有识别到页头“共N词”，无法校验完整性（captured=%d）" % (label, n))
        return True
    diff = abs(n - lc)
    if diff > max(3, int(lc * 0.02)):
        msg = "[bcz] ⚠️ %s 采集数 %d 与页头「共%d词」差 %d" % (label, n, lc, diff)
        if allow_incomplete:
            print(msg + "（--allow-incomplete 继续）")
            return True
        print(msg)
        print("      请检查采集输出（是否没滚到底/漏屏/OCR 误识别），确认无误后加 --allow-incomplete 重跑")
        return False
    print("[bcz] %s: captured=%d / 页头=%d ✓" % (label, n, lc))
    return True


def migrate(con):
    cols = {r[1] for r in con.execute("PRAGMA table_info(words)")}
    if "bcz_all" not in cols:
        con.execute("ALTER TABLE words ADD COLUMN bcz_all INTEGER DEFAULT 0")
    if "bcz_status" not in cols:
        con.execute("ALTER TABLE words ADD COLUMN bcz_status TEXT DEFAULT ''")
    if "is_basic" in cols:
        try:
            con.execute("ALTER TABLE words DROP COLUMN is_basic")
        except Exception as e:
            print("[bcz] drop legacy is_basic skipped:", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--core", default=".tmp/bcz_core.json", help="核心词汇采集 JSON")
    ap.add_argument("--all", dest="all_path", default=".tmp/bcz_all.json", help="完整考纲词汇采集 JSON")
    ap.add_argument("--db", default="data/studypath.db")
    ap.add_argument("--user", default="kaoyan", help="写入已熟识进度的用户名")
    ap.add_argument("--mark-known", dest="mark_known", action="store_true", default=True)
    ap.add_argument("--no-mark-known", dest="mark_known", action="store_false")
    ap.add_argument("--allow-incomplete", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    core = load_capture(args.core, "核心词汇")
    allc = load_capture(args.all_path, "完整考纲词汇")
    ok1 = check_complete(core, "core", args.allow_incomplete)
    ok2 = check_complete(allc, "all", args.allow_incomplete)
    if not (ok1 and ok2):
        raise SystemExit(2)

    union = list(core["words"]) + [w for w in allc["words"] if w not in core["order"]]
    overlap = sum(1 for w in core["words"] if w in allc["order"])

    merged_status = {}
    for w in union:
        st = core["status"].get(w) or ""
        if w in allc["order"]:
            st = st or allc["status"].get(w) or ""
        merged_status[w] = st

    print("[bcz] core=%d all=%d overlap=%d union=%d" % (len(core["words"]), len(allc["words"]), overlap, len(union)))
    print("[bcz] status:", dict(Counter(merged_status[w] or "?" for w in union)))

    if not os.path.exists(args.db):
        raise SystemExit("DB 不存在: %s" % args.db)
    con = sqlite3.connect(args.db)
    con.row_factory = sqlite3.Row
    migrate(con) if not args.dry_run else None

    existing = {}
    for r in con.execute("SELECT id, word FROM words"):
        existing[(r["word"] or "").strip().lower()] = r["id"]
    missing = [w for w in union if w not in existing]
    print("[bcz] words 表已有=%d, 命中=%d, 需新增=%d" % (len(existing), len(union) - len(missing), len(missing)))
    if missing:
        print("[bcz] 不在原 NETEM 词表里的新增词（无释义）前 30:", missing[:30])

    if args.dry_run:
        print("[bcz] dry-run，不写库")
        return

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    cur = con.cursor()
    # 清空旧标记（原 NETEM 词频核心词 / 旧 is_basic 方案全部作废），以百词斩两表并集为准
    cur.execute("UPDATE words SET is_core=0, bcz_all=0, bcz_status=''")
    n_ins = 0
    n_upd = 0
    id_by_word = {}
    for w in union:
        in_core = w in core["order"]
        in_all = w in allc["order"]
        st = merged_status[w]
        rank = core["order"][w] if in_core else allc["order"][w]
        is_core = 1 if in_core else 0
        bcz_all = 1 if in_all else 0
        wid = existing.get(w)
        if wid is not None:
            cur.execute("UPDATE words SET is_core=?, bcz_all=?, bcz_status=?, rank=? WHERE id=?",
                        (is_core, bcz_all, st, rank, wid))
            n_upd += 1
        else:
            cur.execute(
                "INSERT INTO words(word,phonetic,meaning,meaning_short,is_core,rank,examples,bcz_all,bcz_status) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (w, "", "", "", is_core, rank, "", bcz_all, st))
            wid = cur.lastrowid
            n_ins += 1
        id_by_word[w] = wid

    known_marked = 0
    if args.mark_known:
        urow = con.execute("SELECT id FROM users WHERE username=?", (args.user,)).fetchone()
        if not urow:
            print("[bcz] ⚠️ 用户 %r 不存在，跳过已熟识标记" % args.user)
        else:
            uid = urow["id"]
            for w in union:
                if merged_status[w] != "known":
                    continue
                wid = id_by_word[w]
                cur.execute(
                    "INSERT INTO word_progress(user_id,word_id,box,due_at,seen,known,unknown,updated_at) "
                    "VALUES(?,?,6,'2099-12-31',1,1,0,?) ON CONFLICT(user_id,word_id) DO UPDATE SET "
                    "box=MAX(box,6), due_at=CASE WHEN due_at IS NULL OR due_at<'2099-12-31' "
                    "THEN '2099-12-31' ELSE due_at END, known=known+1, seen=seen+1, updated_at=excluded.updated_at",
                    (uid, wid, now))
                known_marked += 1

    con.commit()
    print("[bcz] 写入完成: updated=%d inserted=%d known_marked=%d" % (n_upd, n_ins, known_marked))
    row = con.execute("SELECT COUNT(*) c FROM words WHERE is_core=1").fetchone()
    row2 = con.execute("SELECT COUNT(*) c FROM words WHERE is_core=1 OR bcz_all=1").fetchone()
    print("[bcz] 词库: 核心=%d 并集=%d" % (row["c"], row2["c"]))
    # 队列预览（与 /api/words/queue 新词顺序一致）
    print("[bcz] 新词顺序预览(前 8):",
          [r["word"] for r in con.execute(
              "SELECT word FROM words WHERE is_core=1 OR bcz_all=1 ORDER BY is_core DESC, rank ASC, id ASC LIMIT 8")])
    print("[bcz] 核心背完后接着的(前 8):",
          [r["word"] for r in con.execute(
              "SELECT word FROM words WHERE bcz_all=1 AND is_core=0 ORDER BY rank ASC, id ASC LIMIT 8")])
    con.close()


if __name__ == "__main__":
    main()
