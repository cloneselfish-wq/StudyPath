# -*- coding: utf-8 -*-
"""StudyPath FastAPI 后端（家服 Docker 上跑；云服 nginx /kaoyan 反代）。

启动: uvicorn app:app --host 0.0.0.0 --port 8080
环境变量:
  KAOYAN_DB     SQLite 路径（默认 ../data/studypath.db）
  KAOYAN_PAGES  页面 PNG 根目录（默认 ../ocr/work）

⚠️ 敏感配置提醒：不要把真实域名/内网地址、密码、Token 写进源码或提交到 Git；
   本文件仅保留示例占位地址，实际地址通过 App 登录页/设置页配置。
"""
import datetime
import hashlib
import json
import os
import secrets
import sqlite3
import time

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("KAOYAN_DB", os.path.join(BASE, "..", "data", "studypath.db"))
PAGES_ROOT = os.environ.get("KAOYAN_PAGES", os.path.join(BASE, "..", "ocr", "work"))

app = FastAPI(title="StudyPath API", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

_LANDING = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>StudyPath API</title>
<style>body{font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f6f7f9;color:#1f2329;margin:0;padding:40px 16px}
main{max-width:560px;margin:0 auto;background:#fff;border-radius:14px;padding:28px 24px;box-shadow:0 2px 12px rgba(0,0,0,.06)}
h1{font-size:20px;margin:0 0 6px}p{line-height:1.7;color:#4e5969;margin:8px 0}code{background:#f2f3f5;padding:2px 6px;border-radius:6px}
.ok{display:inline-block;background:#e8ffea;color:#00a01a;border-radius:999px;padding:2px 10px;font-size:12px;margin-left:8px;vertical-align:middle}
a{color:#165dff;text-decoration:none}li{line-height:2}</style></head>
<body><main>
<h1>StudyPath API <span class="ok">online</span></h1>
<p>这是考研复习 App 的后端接口服务，不是网页。App 内把服务器地址填 <code>https://your-server.example.com/kaoyan</code>（替换为你自己的部署地址），登录后即可使用。</p>
<ul>
<li><a href="./docs">接口文档 /docs</a></li>
<li><a href="./api/ping">健康检查 /api/ping</a></li>
<li><a href="./api/books">书目 /api/books</a>（需登录 Bearer token）</li>
</ul>
<p>账号：<code>kaoyan</code></p>
</main></body></html>"""


@app.get("/", include_in_schema=False)
def root():
    return HTMLResponse(_LANDING)


def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.date.today().isoformat()


def current_user(authorization: str = Header(default=""), con: sqlite3.Connection = Depends(db)):
    tok = ""
    if authorization.lower().startswith("bearer "):
        tok = authorization[7:].strip()
    if not tok:
        raise HTTPException(status_code=401, detail="missing token")
    row = con.execute("SELECT u.id, u.username FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?",
                      (tok,)).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="invalid token")
    return {"id": row["id"], "username": row["username"]}


class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, con: sqlite3.Connection = Depends(db)):
    row = con.execute("SELECT id, pass_hash FROM users WHERE username=?", (body.username,)).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="bad credentials")
    h = hashlib.sha256(("kaoyan$" + body.password).encode()).hexdigest()
    if h != row["pass_hash"]:
        raise HTTPException(status_code=401, detail="bad credentials")
    tok = secrets.token_hex(16)
    con.execute("INSERT INTO sessions(token,user_id,created_at) VALUES(?,?,?)", (tok, row["id"], now_str()))
    con.commit()
    return {"token": tok, "username": body.username}


@app.get("/api/ping")
def ping():
    return {"ok": True, "ts": now_str()}


# ------------------------------------------------------------------ home
@app.get("/api/home")
def home(user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    today = today_str()
    total_q = con.execute("SELECT COUNT(*) c FROM questions").fetchone()["c"]
    done_q = con.execute("SELECT COUNT(*) c FROM progress WHERE user_id=? AND status IN ('done','uncertain')",
                         (uid,)).fetchone()["c"]
    wrong_q = con.execute("SELECT COUNT(*) c FROM progress WHERE user_id=? AND status='wrong'",
                          (uid,)).fetchone()["c"]
    fav_q = con.execute("SELECT COUNT(*) c FROM favorites WHERE user_id=?", (uid,)).fetchone()["c"]
    today_att = con.execute("SELECT COUNT(*) c, SUM(CASE WHEN result='ok' THEN 1 ELSE 0 END) ok FROM attempts "
                            "WHERE user_id=? AND substr(created_at,1,10)=?", (uid, today)).fetchone()
    # 今日新题建议：按后台模块配置（kind=books）依次各取下一道未做题（模块/科目均可 DB 配置）
    nxt = []
    for m in con.execute("SELECT key,config FROM modules WHERE enabled=1 AND kind='books' ORDER BY sort"):
        try:
            cfg = json.loads(m["config"] or "{}")
        except Exception:
            cfg = {}
        subj = cfg.get("subject", "")
        if not subj:
            continue
        row = con.execute(
            "SELECT q.id,q.book,q.chapter,q.section_title,q.qnum,q.stem FROM questions q "
            "LEFT JOIN progress p ON p.qid=q.id AND p.user_id=? "
            "JOIN books b ON b.code=q.book WHERE b.subject=? AND p.qid IS NULL "
            "ORDER BY q.book, q.sort LIMIT 1", (uid, subj)).fetchone()
        if row:
            nxt.append({"module": m["key"], "subject": subj, "qid": row["id"], "book": row["book"],
                        "chapter": row["chapter"], "section_title": row["section_title"], "qnum": row["qnum"],
                        "preview": (row["stem"] or "")[:80]})
    pp = con.execute("SELECT date,title,content FROM politics_points WHERE date=? ORDER BY id LIMIT 1",
                     (today,)).fetchone()
    if not pp:
        pp = con.execute("SELECT date,title,content FROM politics_points ORDER BY date DESC LIMIT 1").fetchone()
    # 词库范围：百词斩核心词汇(is_core=1) ∪ 完整考纲词汇(bcz_all=1)；不再按基础词做任何剔除
    ACTIVE = "(w.is_core=1 OR w.bcz_all=1)"
    words_due = con.execute(
        "SELECT COUNT(*) c FROM word_progress wp JOIN words w ON w.id=wp.word_id WHERE wp.user_id=? "
        "AND " + ACTIVE + " AND wp.box>0 AND (wp.due_at IS NULL OR substr(wp.due_at,1,10)<=?)", (uid, today)).fetchone()["c"]
    words_core = con.execute("SELECT COUNT(*) c FROM words WHERE is_core=1").fetchone()["c"]
    words_total = con.execute("SELECT COUNT(*) c FROM words WHERE is_core=1 OR bcz_all=1").fetchone()["c"]
    return {
        "date": today,
        "questions": {"total": total_q, "done": done_q, "wrong": wrong_q, "fav": fav_q},
        "today": {"answered": today_att["c"] or 0, "correct": today_att["ok"] or 0},
        "next_questions": nxt,
        "words": {"due": words_due, "core_total": words_core, "total": words_total},
        "politics": dict(pp) if pp else None,
    }


# ------------------------------------------------------------------ books / questions
@app.get("/api/books")
def books(user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    out = []
    for b in con.execute("SELECT code,subject,title FROM books ORDER BY sort"):
        rows = con.execute(
            "SELECT q.chapter, q.section, MAX(q.section_title) st, COUNT(*) total, "
            "SUM(CASE WHEN p.status IN ('done','uncertain') THEN 1 ELSE 0 END) done, "
            "SUM(CASE WHEN p.status='wrong' THEN 1 ELSE 0 END) wrong, "
            "SUM(CASE WHEN f.qid IS NOT NULL THEN 1 ELSE 0 END) fav "
            "FROM questions q "
            "LEFT JOIN progress p ON p.qid=q.id AND p.user_id=? "
            "LEFT JOIN favorites f ON f.qid=q.id AND f.user_id=? "
            "WHERE q.book=? GROUP BY q.chapter, q.section ORDER BY MIN(q.sort)",
            (uid, uid, b["code"])).fetchall()
        groups = []
        for r in rows:
            # 通用分组名：有 section 用「section + section_title」（408/政治），否则用 chapter（660 等）
            parts = [r["section"], r["st"]] if r["section"] else [r["chapter"]]
            name = " ".join([x for x in parts if x]).strip() or (r["chapter"] or "")
            groups.append({"chapter": r["chapter"], "section": r["section"], "name": name,
                           "total": r["total"], "done": r["done"] or 0, "wrong": r["wrong"] or 0,
                           "fav": r["fav"] or 0})
        qts = [r["qtype"] for r in con.execute(
            "SELECT qtype, MIN(sort) s FROM questions WHERE book=? AND qtype<>'' GROUP BY qtype ORDER BY s",
            (b["code"],))]
        out.append({"code": b["code"], "subject": b["subject"], "title": b["title"], "qtypes": qts,
                    "total": sum(g["total"] for g in groups), "done": sum(g["done"] for g in groups),
                    "groups": groups})
    return {"books": out}


@app.get("/api/questions")
def list_questions(book: str = "", chapter: str = "", section: str = "", qtype: str = "",
                   status: str = "", limit: int = 50, offset: int = 0,
                   user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    where = []; args = [uid, uid]
    if book:
        where.append("q.book=?"); args.append(book)
    if chapter:
        where.append("q.chapter=?"); args.append(chapter)
    if section:
        where.append("q.section=?"); args.append(section)
    if qtype:
        where.append("q.qtype=?"); args.append(qtype)
    if status == "wrong":
        where.append("p.status='wrong'")
    elif status == "fav":
        where.append("f.qid IS NOT NULL")
    elif status == "todo":
        where.append("(p.qid IS NULL OR p.status='none')")
    sql_where = (" WHERE " + " AND ".join(where)) if where else ""
    base = ("FROM questions q LEFT JOIN progress p ON p.qid=q.id AND p.user_id=? "
            "LEFT JOIN favorites f ON f.qid=q.id AND f.user_id=?" + sql_where)
    total = con.execute("SELECT COUNT(*) c " + base, args).fetchone()["c"]
    rows = con.execute(
        "SELECT q.id,q.book,q.qnum,q.qtype,q.chapter,q.section,q.section_title,q.stem,"
        "p.status,f.qid IS NOT NULL fav " + base + " ORDER BY q.sort LIMIT ? OFFSET ?",
        args + [limit, offset]).fetchall()
    return {"total": total, "items": [{
        "id": r["id"], "book": r["book"], "qnum": r["qnum"], "qtype": r["qtype"],
        "chapter": r["chapter"], "section": r["section"], "section_title": r["section_title"],
        "preview": (r["stem"] or "")[:120], "status": r["status"] or "none", "fav": bool(r["fav"])
    } for r in rows]}


@app.get("/api/questions/{qid}")
def get_question(qid: str, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    r = con.execute("SELECT q.*, p.status, b.subject FROM questions q "
                    "LEFT JOIN progress p ON p.qid=q.id AND p.user_id=? "
                    "LEFT JOIN books b ON b.code=q.book WHERE q.id=?", (uid, qid)).fetchone()
    if not r:
        raise HTTPException(404, "question not found")
    fav = con.execute("SELECT 1 FROM favorites WHERE user_id=? AND qid=?", (uid, qid)).fetchone()
    return {
        "id": r["id"], "book": r["book"], "subject": r["subject"] or "", "qnum": r["qnum"],
        "qtype": r["qtype"], "group": r["grp"],
        "chapter": r["chapter"], "section": r["section"], "section_title": r["section_title"],
        "stem": r["stem"], "options": r["options"] or "",
        "answer_short": r["answer_short"], "analysis": r["analysis"],
        "has_answer": bool(r["has_answer"]), "status": r["status"] or "none", "fav": bool(fav),
        "page": r["page"], "page_tag": r["page_tag"],
        "page_url": ("/api/page/" + r["page_tag"]) if r["page_tag"] else "",
        "answer_page": r["answer_page"], "answer_page_tag": r["answer_page_tag"],
        "answer_page_url": ("/api/page/" + r["answer_page_tag"]) if r["answer_page_tag"] else "",
    }


class ProgressIn(BaseModel):
    status: str  # done | uncertain | wrong | none


@app.post("/api/questions/{qid}/progress")
def set_progress(qid: str, body: ProgressIn, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    if not con.execute("SELECT 1 FROM questions WHERE id=?", (qid,)).fetchone():
        raise HTTPException(404, "question not found")
    st = body.status
    if st == "none":
        con.execute("DELETE FROM progress WHERE user_id=? AND qid=?", (uid, qid))
    else:
        if st not in ("done", "uncertain", "wrong"):
            raise HTTPException(400, "bad status")
        con.execute("INSERT INTO progress(user_id,qid,status,updated_at) VALUES(?,?,?,?) "
                    "ON CONFLICT(user_id,qid) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at",
                    (uid, qid, st, now_str()))
        con.execute("INSERT INTO attempts(user_id,qid,result,created_at) VALUES(?,?,?,?)",
                    (uid, qid, "ok" if st == "done" else "bad", now_str()))
    con.commit()
    return {"ok": True, "status": st}


class FavIn(BaseModel):
    on: bool = True


@app.post("/api/questions/{qid}/favorite")
def set_fav(qid: str, body: FavIn, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    if body.on:
        con.execute("INSERT OR IGNORE INTO favorites(user_id,qid,created_at) VALUES(?,?,?)",
                    (uid, qid, now_str()))
    else:
        con.execute("DELETE FROM favorites WHERE user_id=? AND qid=?", (uid, qid))
    con.commit()
    return {"ok": True, "fav": body.on}


@app.get("/api/page/{tag}")
def page_image(tag: str, con: sqlite3.Connection = Depends(db)):
    r = con.execute("SELECT relpath FROM page_images WHERE tag=?", (tag,)).fetchone()
    if not r:
        raise HTTPException(404, "page not found")
    rel = r["relpath"]
    stem = os.path.splitext(rel)[0]
    for ext, media in ((".jpg", "image/jpeg"), (".jpeg", "image/jpeg"), (".webp", "image/webp"), (".png", "image/png")):
        fp = os.path.join(PAGES_ROOT, stem + ext)
        if os.path.exists(fp):
            return FileResponse(fp, media_type=media, headers={"Cache-Control": "public, max-age=86400"})
    raise HTTPException(404, "page file missing")


# ------------------------------------------------------------------ words
@app.get("/api/words/queue")
def words_queue(limit: int = 20, mode: str = "mix",
                user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    today = today_str()
    # 背单词队列：词库 = 百词斩核心词汇(is_core=1) ∪ 完整考纲词汇(bcz_all=1) 的并集；
    # 先背核心词（is_core=1），核心词背完后自动接上完整考纲里剩下的词；不再剔除任何基础词。
    ACTIVE = "(w.is_core=1 OR w.bcz_all=1)"
    due = con.execute(
        "SELECT w.id,w.word,w.phonetic,w.meaning,w.meaning_short,w.is_core,wp.box FROM word_progress wp "
        "JOIN words w ON w.id=wp.word_id WHERE wp.user_id=? AND " + ACTIVE + " AND wp.box>0 AND "
        "(wp.due_at IS NULL OR substr(wp.due_at,1,10)<=?) ORDER BY wp.due_at LIMIT ?",
        (uid, today, limit)).fetchall()
    out = [dict(r) for r in due]
    rest = limit - len(out)
    if rest > 0 and mode != "review":
        fresh = con.execute(
            "SELECT w.id,w.word,w.phonetic,w.meaning,w.meaning_short,w.is_core,0 box FROM words w "
            "LEFT JOIN word_progress wp ON wp.word_id=w.id AND wp.user_id=? "
            "WHERE wp.word_id IS NULL AND " + ACTIVE + " "
            "ORDER BY w.is_core DESC, w.rank ASC, w.id ASC LIMIT ?",
            (uid, rest)).fetchall()
        out += [dict(r) for r in fresh]
    return {"items": out}


class WordGradeIn(BaseModel):
    grade: str  # know | fuzzy | unknown


@app.post("/api/words/{wid}/grade")
def words_grade(wid: int, body: WordGradeIn, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    uid = user["id"]
    row = con.execute("SELECT box FROM word_progress WHERE user_id=? AND word_id=?", (uid, wid)).fetchone()
    box = row["box"] if row else 0
    g = body.grade
    if g == "know":
        box = min(box + 1 if box > 0 else 1, 6)
    elif g == "fuzzy":
        box = max(1, box) if box else 1
    elif g == "unknown":
        box = 1
    else:
        raise HTTPException(400, "bad grade")
    days = {1: 1, 2: 2, 3: 4, 4: 7, 5: 15, 6: 30}.get(box, 1)
    due = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
    con.execute(
        "INSERT INTO word_progress(user_id,word_id,box,due_at,seen,known,unknown,updated_at) "
        "VALUES(?,?,?,?,1,?,?,?) ON CONFLICT(user_id,word_id) DO UPDATE SET box=excluded.box, "
        "due_at=excluded.due_at, seen=seen+1, known=known+excluded.known, unknown=unknown+excluded.unknown, "
        "updated_at=excluded.updated_at",
        (uid, wid, box, due, 1 if g == "know" else 0, 1 if g == "unknown" else 0, now_str()))
    con.commit()
    return {"ok": True, "box": box, "due_at": due}


# ------------------------------------------------------------------ words admin (import)
class WordIn(BaseModel):
    word: str
    phonetic: str = ""
    meaning: str = ""
    meaning_short: str = ""
    is_core: bool = False
    rank: int = 99999
    examples: str = ""


@app.post("/api/words/import")
def words_import(items: list[WordIn], user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    n = 0
    for it in items:
        con.execute(
            "INSERT INTO words(word,phonetic,meaning,meaning_short,is_core,rank,examples) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(word) DO UPDATE SET phonetic=excluded.phonetic, meaning=excluded.meaning, "
            "meaning_short=excluded.meaning_short, is_core=excluded.is_core, rank=excluded.rank",
            (it.word.strip(), it.phonetic, it.meaning, it.meaning_short, 1 if it.is_core else 0, it.rank, it.examples))
        n += 1
    con.commit()
    return {"ok": True, "count": n}


# ------------------------------------------------------------------ essay
@app.get("/api/essay/current")
def essay_current(week: int = 0, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    if not week:
        r = con.execute("SELECT MAX(week) w, MIN(week) m FROM essay_sentences").fetchone()
        maxw = (r["w"] or 1) if r else 1
        minw = (r["m"] or 1) if r else 1
        span = maxw - minw + 1
        # 按 ISO 周轮换：每周换一组，循环使用
        week = minw + ((datetime.date.today().isocalendar()[1] - 1) % span)
    rows = con.execute(
        "SELECT s.id,s.week,s.seq,s.zh,s.en,COALESCE(ep.passed,0) passed,COALESCE(ep.tries,0) tries "
        "FROM essay_sentences s LEFT JOIN essay_progress ep ON ep.sentence_id=s.id AND ep.user_id=? "
        "WHERE s.week=? ORDER BY s.seq", (user["id"], week)).fetchall()
    return {"week": week, "items": [dict(r) for r in rows]}


class EssayGradeIn(BaseModel):
    passed: bool = True


@app.post("/api/essay/{sid}/grade")
def essay_grade(sid: int, body: EssayGradeIn, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    con.execute(
        "INSERT INTO essay_progress(user_id,sentence_id,passed,tries,updated_at) VALUES(?,?,?,1,?) "
        "ON CONFLICT(user_id,sentence_id) DO UPDATE SET passed=excluded.passed, tries=tries+1, updated_at=excluded.updated_at",
        (user["id"], sid, 1 if body.passed else 0, now_str()))
    con.commit()
    return {"ok": True}


# ------------------------------------------------------------------ politics
@app.get("/api/politics/today")
def politics_today(con: sqlite3.Connection = Depends(db)):
    r = con.execute("SELECT date,title,content,source FROM politics_points WHERE date=? ORDER BY id LIMIT 1",
                    (today_str(),)).fetchone()
    if not r:
        r = con.execute("SELECT date,title,content,source FROM politics_points ORDER BY date DESC LIMIT 1").fetchone()
    return dict(r) if r else {}


@app.get("/api/politics/list")
def politics_list(limit: int = 30, con: sqlite3.Connection = Depends(db)):
    rows = con.execute("SELECT date,title FROM politics_points ORDER BY date DESC LIMIT ?", (limit,)).fetchall()
    return {"items": [dict(r) for r in rows]}


# ---- 通用卡片/背诵 deck（politics = 政治背诵卡片；新内容按 deck 入库即可复用同一套 App 界面）
def _cards_meta(con, deck):
    cats = con.execute(
        "SELECT category, COUNT(*) c FROM politics_cards WHERE deck=? GROUP BY category ORDER BY MIN(id)",
        (deck,)).fetchall()
    srcs = con.execute(
        "SELECT category, source, COUNT(*) c FROM politics_cards WHERE deck=? "
        "GROUP BY category, source ORDER BY MIN(id)", (deck,)).fetchall()
    out_src = [{"category": r["category"], "source": r["source"], "count": r["c"]} for r in srcs]
    out_cat = []
    for r in cats:
        out_cat.append({"category": r["category"], "count": r["c"],
                        "sources": [x for x in out_src if x["category"] == r["category"]]})
    return {"deck": deck, "categories": out_cat}


def _cards_list(con, deck, category, source, q, limit, offset):
    where, args = ["deck=?"], [deck]
    if category:
        where.append("category=?")
        args.append(category)
    if source:
        where.append("source=?")
        args.append(source)
    if q:
        where.append("(title LIKE ? OR content LIKE ?)")
        args += ["%" + q + "%", "%" + q + "%"]
    w = " WHERE " + " AND ".join(where)
    total = con.execute("SELECT COUNT(*) c FROM politics_cards" + w, args).fetchone()["c"]
    rows = con.execute(
        "SELECT id,deck,category,source,seq,title,substr(replace(content,char(10),' '),1,110) preview,page "
        "FROM politics_cards" + w + " ORDER BY id LIMIT ? OFFSET ?", args + [limit, offset]).fetchall()
    return {"total": total, "items": [dict(r) for r in rows]}


def _card_detail(con, cid):
    r = con.execute("SELECT * FROM politics_cards WHERE id=?", (cid,)).fetchone()
    if not r:
        raise HTTPException(404, "card not found")
    prev = con.execute(
        "SELECT id,title FROM politics_cards WHERE deck=? AND source=? AND (seq<? OR (seq=? AND id<?)) "
        "ORDER BY seq DESC, id DESC LIMIT 1",
        (r["deck"], r["source"], r["seq"], r["seq"], cid)).fetchone()
    nxt = con.execute(
        "SELECT id,title FROM politics_cards WHERE deck=? AND source=? AND (seq>? OR (seq=? AND id>?)) "
        "ORDER BY seq ASC, id ASC LIMIT 1",
        (r["deck"], r["source"], r["seq"], r["seq"], cid)).fetchone()
    out = dict(r)
    out["prev"] = dict(prev) if prev else None
    out["next"] = dict(nxt) if nxt else None
    return out


@app.get("/api/cards/meta")
def cards_meta(deck: str = "politics", user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    return _cards_meta(con, deck)


@app.get("/api/cards")
def cards_list(deck: str = "politics", category: str = "", source: str = "", q: str = "", limit: int = 300,
               offset: int = 0, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    return _cards_list(con, deck, category, source, q, limit, offset)


@app.get("/api/cards/{cid}")
def card_detail(cid: int, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    return _card_detail(con, cid)


# 兼容旧版 App（旧包仍在调用 /api/politics/cards*）
@app.get("/api/politics/cards/meta")
def politics_cards_meta(user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    return _cards_meta(con, "politics")


@app.get("/api/politics/cards")
def politics_cards(category: str = "", source: str = "", q: str = "", limit: int = 300,
                   offset: int = 0, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    return _cards_list(con, "politics", category, source, q, limit, offset)


@app.get("/api/politics/cards/{cid}")
def politics_card(cid: int, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    return _card_detail(con, cid)


# ------------------------------------------------------------------ modules / reader（服务端配置驱动的通用模块与知识库阅读）
@app.get("/api/modules")
def modules(user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    out = []
    for r in con.execute("SELECT key,title,icon,kind,sort,pinned,config FROM modules WHERE enabled=1 "
                         "ORDER BY pinned, sort"):
        try:
            cfg = json.loads(r["config"] or "{}")
        except Exception:
            cfg = {}
        out.append({"key": r["key"], "title": r["title"], "icon": r["icon"], "kind": r["kind"],
                    "sort": r["sort"], "pinned": bool(r["pinned"]), "config": cfg})
    return {"modules": out}


@app.get("/api/reader/sources")
def reader_sources(user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    rows = con.execute(
        "SELECT s.id,s.title,s.subtitle,"
        "(SELECT COUNT(*) FROM reader_nodes n WHERE n.source_id=s.id) count "
        "FROM reader_sources s ORDER BY sort, id").fetchall()
    return {"sources": [dict(r) for r in rows]}


@app.get("/api/reader/{source}/toc")
def reader_toc(source: str, parent: int = 0, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    rows = con.execute(
        "SELECT n.id,n.title,n.level,n.page,"
        "(SELECT COUNT(*) FROM reader_nodes c WHERE c.parent_id=n.id) children "
        "FROM reader_nodes n WHERE n.source_id=? AND n.parent_id=? ORDER BY n.seq, n.id",
        (source, parent)).fetchall()
    return {"source": source, "parent": parent, "items": [{
        "id": r["id"], "title": r["title"], "level": r["level"], "page": r["page"],
        "children": r["children"], "leaf": bool(r["children"] == 0)} for r in rows]}


@app.get("/api/reader/{source}/search")
def reader_search(source: str, q: str = "", limit: int = 40, user=Depends(current_user),
                  con: sqlite3.Connection = Depends(db)):
    q = q.strip()
    if not q:
        return {"items": []}
    rows = con.execute(
        "SELECT id,title,substr(replace(content,char(10),' '),1,120) preview,page FROM reader_nodes "
        "WHERE source_id=? AND (title LIKE ? OR content LIKE ?) ORDER BY id LIMIT ?",
        (source, "%" + q + "%", "%" + q + "%", limit)).fetchall()
    return {"items": [dict(r) for r in rows]}


@app.get("/api/reader/node/{nid}")
def reader_node(nid: int, user=Depends(current_user), con: sqlite3.Connection = Depends(db)):
    r = con.execute("SELECT * FROM reader_nodes WHERE id=?", (nid,)).fetchone()
    if not r:
        raise HTTPException(404, "node not found")
    src = con.execute("SELECT title FROM reader_sources WHERE id=?", (r["source_id"],)).fetchone()
    crumbs = []
    cur = r
    guard = 0
    while cur is not None and guard < 20:
        crumbs.append({"id": cur["id"], "title": cur["title"]})
        if cur["parent_id"] == 0:
            break
        cur = con.execute("SELECT id,title,parent_id FROM reader_nodes WHERE id=?", (cur["parent_id"],)).fetchone()
        guard += 1
    crumbs.reverse()
    prev = con.execute(
        "SELECT id,title FROM reader_nodes WHERE source_id=? AND parent_id=? AND "
        "(seq<? OR (seq=? AND id<?)) ORDER BY seq DESC, id DESC LIMIT 1",
        (r["source_id"], r["parent_id"], r["seq"], r["seq"], nid)).fetchone()
    nxt = con.execute(
        "SELECT id,title FROM reader_nodes WHERE source_id=? AND parent_id=? AND "
        "(seq>? OR (seq=? AND id>?)) ORDER BY seq ASC, id ASC LIMIT 1",
        (r["source_id"], r["parent_id"], r["seq"], r["seq"], nid)).fetchone()
    return {"id": r["id"], "source_id": r["source_id"], "source_title": src["title"] if src else "",
            "parent_id": r["parent_id"], "title": r["title"], "content": r["content"] or "",
            "page": r["page"], "breadcrumb": crumbs,
            "prev": dict(prev) if prev else None, "next": dict(nxt) if nxt else None}
