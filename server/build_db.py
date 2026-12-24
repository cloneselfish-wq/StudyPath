# -*- coding: utf-8 -*-
"""把 ocr/corpus/*.json 灌进 SQLite（questions/books/... 以及占位表）。

用法:
  python server/build_db.py --corpus ocr/corpus --db data/studypath.db --work ocr/work

⚠️ 敏感配置提醒：
  - 登录密码只从环境变量 KAOYAN_PASSWORD 读取，禁止写死在源码/脚本里；
  - 生成的 *.db 含题库、用户与哈希后的密码，已在 .gitignore 忽略，严禁提交/推送；
  - 部署时的真实路径、域名、账号等信息不要写进本仓库。
"""
import argparse
import glob
import json
import os
import sqlite3
import time


SCHEMA = """
CREATE TABLE IF NOT EXISTS books(
  code TEXT PRIMARY KEY, subject TEXT, title TEXT, sort INTEGER
);
CREATE TABLE IF NOT EXISTS questions(
  id TEXT PRIMARY KEY, book TEXT, qnum INTEGER, qtype TEXT, grp TEXT,
  chapter TEXT, section TEXT, section_title TEXT,
  stem TEXT, answer_short TEXT, analysis TEXT,
  page INTEGER, page_tag TEXT, answer_page INTEGER, answer_page_tag TEXT,
  has_answer INTEGER,
  sort INTEGER
);
CREATE INDEX IF NOT EXISTS idx_q_book ON questions(book, sort);
CREATE TABLE IF NOT EXISTS page_images(
  tag TEXT PRIMARY KEY, book TEXT, page INTEGER, relpath TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, pass_hash TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user_id INTEGER, created_at TEXT
);
CREATE TABLE IF NOT EXISTS progress(
  user_id INTEGER, qid TEXT, status TEXT, updated_at TEXT, PRIMARY KEY(user_id, qid)
);
CREATE TABLE IF NOT EXISTS favorites(
  user_id INTEGER, qid TEXT, created_at TEXT, PRIMARY KEY(user_id, qid)
);
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, qid TEXT, result TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS words(
  id INTEGER PRIMARY KEY AUTOINCREMENT, word TEXT UNIQUE, phonetic TEXT, meaning TEXT,
  meaning_short TEXT, is_core INTEGER DEFAULT 0, rank INTEGER DEFAULT 99999, examples TEXT,
  is_basic INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS word_progress(
  user_id INTEGER, word_id INTEGER, box INTEGER DEFAULT 0, due_at TEXT, seen INTEGER DEFAULT 0,
  known INTEGER DEFAULT 0, unknown INTEGER DEFAULT 0, updated_at TEXT, PRIMARY KEY(user_id, word_id)
);
CREATE TABLE IF NOT EXISTS essay_sentences(
  id INTEGER PRIMARY KEY AUTOINCREMENT, week INTEGER, seq INTEGER, zh TEXT, en TEXT,
  UNIQUE(week, seq)
);
CREATE TABLE IF NOT EXISTS essay_progress(
  user_id INTEGER, sentence_id INTEGER, passed INTEGER DEFAULT 0, tries INTEGER DEFAULT 0,
  updated_at TEXT, PRIMARY KEY(user_id, sentence_id)
);
CREATE TABLE IF NOT EXISTS politics_points(
  id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT UNIQUE, title TEXT, content TEXT, source TEXT
);
CREATE TABLE IF NOT EXISTS settings(
  user_id INTEGER, key TEXT, value TEXT, PRIMARY KEY(user_id, key)
);
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="ocr/corpus")
    ap.add_argument("--work", default="ocr/work")
    ap.add_argument("--db", default="data/studypath.db")
    ap.add_argument("--fresh", action="store_true")
    args = ap.parse_args()
    dbp = os.path.abspath(args.db)
    os.makedirs(os.path.dirname(dbp), exist_ok=True)
    if args.fresh and os.path.exists(dbp):
        os.remove(dbp)
    con = sqlite3.connect(dbp)
    con.executescript(SCHEMA)
    # 兼容旧库：补 is_basic 列（小学/初中基础词标记）
    _cols = {r[1] for r in con.execute("PRAGMA table_info(words)")}
    if "is_basic" not in _cols:
        con.execute("ALTER TABLE words ADD COLUMN is_basic INTEGER DEFAULT 0")
    cur = con.cursor()
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    files = sorted(glob.glob(os.path.join(args.corpus, "*.json")))
    nq = 0
    for i, fp in enumerate(files):
        d = json.load(open(fp, encoding="utf-8"))
        book = d["book"]
        cur.execute("INSERT OR REPLACE INTO books(code,subject,title,sort) VALUES(?,?,?,?)",
                    (book, d.get("subject", ""), d.get("title", book), i))
        cur.execute("DELETE FROM questions WHERE book=?", (book,))
        work = os.path.join(args.work, book, "pages")
        for j, q in enumerate(d.get("questions", [])):
            qid = q.get("id") or ("%s_%d" % (book, q["qnum"]))
            cur.execute(
                "INSERT OR REPLACE INTO questions(id,book,qnum,qtype,grp,chapter,section,section_title,"
                "stem,answer_short,analysis,page,page_tag,answer_page,answer_page_tag,has_answer,sort)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (qid, book, q.get("qnum"), q.get("type") or q.get("qtype") or "", q.get("group", ""),
                 q.get("chapter", ""), q.get("section", ""), q.get("section_title", ""),
                 q.get("stem", ""), q.get("answer_short", ""), q.get("analysis", ""),
                 q.get("page"), q.get("page_tag"), q.get("answer_page"), q.get("answer_page_tag"),
                 1 if q.get("has_answer") else 0, j))
            nq += 1
        # 页面图片映射：优先 pages/<tag>.png
        for mf in sorted(glob.glob(os.path.join(args.work, book, "meta", "*.json"))):
            m = json.load(open(mf, encoding="utf-8"))
            tag = m.get("tag")
            if not tag:
                continue
            src = os.path.join(work, tag + ".png")
            if not os.path.exists(src):
                continue
            rel = "%s/pages/%s.png" % (book, tag)
            cur.execute("INSERT OR REPLACE INTO page_images(tag,book,page,relpath) VALUES(?,?,?,?)",
                        (tag, book, m.get("page"), rel))
        print("[db] %-10s questions=%d" % (book, len(d.get("questions", []))))
    con.commit()
    # 默认账号
    # ⚠️ 敏感配置：密码只能来自环境变量，严禁在源码中硬编码或打印明文；
    #    不要把真实密码、数据库文件提交到 Git。
    import hashlib
    pw = os.environ.get("KAOYAN_PASSWORD", "").strip()
    if not pw:
        raise SystemExit("[db] 未设置 KAOYAN_PASSWORD。请先 export KAOYAN_PASSWORD='强密码' 再运行（勿写入仓库）。")
    h = hashlib.sha256(("kaoyan$" + pw).encode()).hexdigest()
    row = cur.execute("SELECT id FROM users WHERE username='kaoyan'").fetchone()
    if not row:
        cur.execute("INSERT INTO users(username,pass_hash,created_at) VALUES(?,?,?)", ("kaoyan", h, now))
        print("[db] created default user kaoyan (password from KAOYAN_PASSWORD)")
    else:
        cur.execute("UPDATE users SET pass_hash=? WHERE username='kaoyan'", (h,))
    # 占位：政治每日知识点（优先读 seeds/politics_points.json，可后续替换）
    seeds = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seeds")
    pol_file = os.path.join(seeds, "politics_points.json")
    if os.path.exists(pol_file):
        for it in json.load(open(pol_file, encoding="utf-8")):
            cur.execute("INSERT OR IGNORE INTO politics_points(date,title,content,source) VALUES(?,?,?,?)",
                        (it["date"], it["title"], it["content"], it.get("source", "seed")))
    cur.execute("SELECT COUNT(*) FROM politics_points")
    if cur.execute("SELECT COUNT(*) FROM politics_points").fetchone()[0] == 0:
        seed = [
            ("2026-12-23", "矛盾的普遍性和特殊性",
             "矛盾的普遍性（共性）是指矛盾存在于一切事物中，存在于一切事物发展过程的始终；矛盾的特殊性（个性）是指具体事物的矛盾以及每一矛盾的各个方面都有其特点。共性寓于个性之中，个性也离不开共性。"),
            ("2026-12-24", "实践与认识的关系",
             "实践是认识的基础：实践是认识的来源、是认识发展的动力、是检验认识真理性的唯一标准、是认识的目的。认识对实践具有能动的反作用。"),
            ("2026-12-25", "社会存在与社会意识",
             "社会存在决定社会意识，社会意识是社会存在的反映，并反作用于社会存在。先进的社会意识对社会发展起积极的推动作用，落后的社会意识起阻碍作用。"),
        ]
        for dt, title, content in seed:
            cur.execute("INSERT OR IGNORE INTO politics_points(date,title,content,source) VALUES(?,?,?,?)",
                        (dt, title, content, "seed"))
    # 英语：每周作文模板句
    es_file = os.path.join(seeds, "essay_sentences.json")
    if os.path.exists(es_file):
        for it in json.load(open(es_file, encoding="utf-8")):
            cur.execute("INSERT OR IGNORE INTO essay_sentences(week,seq,zh,en) VALUES(?,?,?,?)",
                        (it["week"], it["seq"], it["zh"], it["en"]))
    # 英语：考研大纲词表（5530 词，词频>=40 且非停用词为核心词）
    w_file = os.path.join(seeds, "words_netem.json")
    cur.execute("SELECT COUNT(*) FROM words")
    if os.path.exists(w_file) and cur.execute("SELECT COUNT(*) FROM words").fetchone()[0] == 0:
        STOP = set("""the be a to of and in have that it for on they you with as their by not he from at will more do we
this or can i one but there well his she who its her our your my me him them us is are was were been being am
has had does did would could should may might must shall passage question answer section mark sheet follow write
read word according following choose best directions text paragraph""".split())
        wd = json.load(open(w_file, encoding="utf-8"))
        rows = None
        for v in wd.values():
            if isinstance(v, list):
                rows = v
                break
        nw = 0
        nc = 0
        for w in (rows or []):
            word = (w.get("单词") or "").strip()
            if not word:
                continue
            meaning = (w.get("释义") or "").strip()
            freq = int(w.get("词频") or 0)
            rank = int(w.get("序号") or 99999)
            core = 1 if (freq >= 40 and word.lower() not in STOP) else 0
            nc += core
            cur.execute("INSERT OR IGNORE INTO words(word,phonetic,meaning,meaning_short,is_core,rank,examples) VALUES(?,?,?,?,?,?,?)",
                        (word, "", meaning, meaning, core, rank, ""))
            nw += 1
        print("[db] words seeded=%d core=%d" % (nw, nc))

    # 小学/初中基础词标记（seeds/words_basic.json）：
    # is_basic=1 的词彻底不进背单词队列（含新词与复习），也不计入核心词统计；
    # 目的：防止核心词背完后，队列又开始背 apple / student 这类小学初中基础词。
    if os.path.exists(b_file := os.path.join(seeds, "words_basic.json")) and \
            cur.execute("SELECT COUNT(*) FROM words").fetchone()[0] > 0:
        try:
            bd = json.load(open(b_file, encoding="utf-8"))
            blist = bd.get("words", []) if isinstance(bd, dict) else bd
        except Exception:
            blist = []
        bset = {str(x).strip().lower() for x in blist if str(x).strip()}
        cur.execute("CREATE TEMP TABLE IF NOT EXISTS _bw(w TEXT PRIMARY KEY)")
        cur.execute("DELETE FROM _bw")
        cur.executemany("INSERT OR IGNORE INTO _bw(w) VALUES(?)", [(x,) for x in bset])
        cur.execute("UPDATE words SET is_basic=0")
        cur.execute("UPDATE words SET is_basic=1 WHERE lower(word) IN (SELECT w FROM _bw)")
        nb = cur.rowcount
        cur.execute("UPDATE words SET is_core=0 WHERE is_basic=1")
        nclean = cur.rowcount
        cur.execute("DROP TABLE IF EXISTS _bw")
        print("[db] basic words marked=%d (source=%d) core_cleared=%d" % (nb, len(bset), nclean))
    con.commit()
    print("[db] total questions=%d -> %s" % (nq, dbp))
    con.close()


if __name__ == "__main__":
    main()
