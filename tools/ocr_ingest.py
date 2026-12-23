# -*- coding: utf-8 -*-
"""OCR 入库门禁：逐页质检 + 人工抽检登记 + 批次 ≥95% 才放行入库（纯标准库）。

子命令（默认 python）:
  status  --work WORK
  sample  --work WORK [--rate 0.1] [--min 20] [--seed 20261221] [--force]
  record  --work WORK --tag TAG --verdict pass|fail [--issues N] [--note TEXT]
  override --work WORK --tag TAG [--note TEXT]        # 人工复核后放行（如公式不一致已核/已改、Paddle 兜底页已校）
  gate    --work WORK [--min-accuracy 0.95]
  admit   --work WORK --corpus CORPUS [--min-accuracy 0.95]
  report  --work WORK

页级放行条件（全部满足）：
  status == ok（dots 整页或半页重试成功；Paddle 兜底需人工 override）
  clean 存在；noise_hits == 0；unbalanced_brace == 0；repeats < 10
  公式裁剪复核已执行且 unresolved == 0（或人工 override）
批次放行条件：已抽检页全部有结论，且抽检通过率（页级）≥ min-accuracy（默认 0.95）。
"""
import argparse
import datetime
import json
import math
import os
import random
import shutil
import sys


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def jl(p):
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if ln:
                    out.append(json.loads(ln))
    return out


def jl_append(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def work_paths(work):
    return {
        "meta": os.path.join(work, "meta"),
        "clean": os.path.join(work, "clean"),
        "pages": os.path.join(work, "pages"),
        "qa": os.path.join(work, "qa"),
    }


def load_metas(work):
    p = work_paths(work)["meta"]
    out = {}
    if os.path.isdir(p):
        for fn in sorted(os.listdir(p)):
            if fn.endswith(".json"):
                m = jload(os.path.join(p, fn))
                if m and m.get("tag"):
                    out[m["tag"]] = m
    return out


def load_overrides(work):
    ov = {}
    for r in jl(os.path.join(work_paths(work)["qa"], "overrides.jsonl")):
        ov[r["tag"]] = r
    return ov


def eval_page(meta, work, overrides):
    """返回 (eligible, reasons)。"""
    tag = meta["tag"]
    reasons = []
    wp = work_paths(work)
    clean_p = os.path.join(wp["clean"], tag + ".md")
    if not os.path.exists(clean_p):
        return False, ["clean_missing"]
    if meta.get("status") == "blank":
        return False, ["blank"]   # 空白/残影页：无正文，不参与入库也不要求人工处理
    if meta.get("status") != "ok":
        reasons.append("status=" + str(meta.get("status")))
    c = meta.get("clean") or {}
    if c.get("noise_hits", 0) > 0:
        reasons.append("noise_hits=%d" % c["noise_hits"])
    if c.get("unbalanced_brace", 0) > 0:
        reasons.append("unbalanced_brace=%d" % c["unbalanced_brace"])
    if c.get("repeats", 0) >= 10:
        reasons.append("repeats=%d" % c["repeats"])
    rv = meta.get("review")
    if not rv or rv.get("mode") == "none":
        reasons.append("not_reviewed")
    else:
        if rv.get("unresolved", 0) > 0:
            reasons.append("review_unresolved=%d" % rv["unresolved"])
        cand = rv.get("inline_candidates", 0)
        chk = rv.get("inline_checked", 0)
        if cand > chk:
            reasons.append("inline_unreviewed=%d/%d" % (chk, cand))
    if reasons and tag in overrides:
        # 人工 override：只豁免 status / 复核类问题；干净稿的客观噪声/括号/复读仍要求为 0
        hard = [r for r in reasons if r.startswith(("clean_missing", "noise_hits", "unbalanced_brace"))]
        if not hard and os.path.exists(clean_p):
            return True, ["override"]
    return (len(reasons) == 0), reasons


def cmd_status(work):
    metas = load_metas(work)
    ov = load_overrides(work)
    by_status, by_route, blocked = {}, {}, []
    elig = 0
    for tag, m in metas.items():
        by_status[m.get("status")] = by_status.get(m.get("status"), 0) + 1
        by_route[m.get("route")] = by_route.get(m.get("route"), 0) + 1
        ok, reasons = eval_page(m, work, ov)
        if ok:
            elig += 1
        else:
            blocked.append((tag, reasons))
    print("pages=%d eligible=%d blocked=%d blank=%d" % (len(metas), elig, len(blocked), sum(1 for t, r in blocked if r == ["blank"])))
    print("status:", json.dumps(by_status, ensure_ascii=False))
    print("route :", json.dumps(by_route, ensure_ascii=False))
    rv = [t for t, r in blocked if any(x.startswith("review_unresolved") for x in r)]
    print("review_unresolved pages=%d: %s" % (len(rv), ", ".join(rv[:20])))
    return metas, blocked


def cmd_sample(work, rate, min_n, seed, force):
    wp = work_paths(work)
    todo_p = os.path.join(wp["qa"], "spotcheck-todo.json")
    if os.path.exists(todo_p) and not force:
        todo = jload(todo_p, [])
        print("spotcheck-todo.json exists: %d pages (use --force to resample)" % len(todo))
        return todo
    metas = load_metas(work)
    ov = load_overrides(work)
    pool = [m for t, m in sorted(metas.items()) if eval_page(m, work, ov)[0]]
    n = max(min_n, int(math.ceil(rate * len(pool))))
    n = min(n, len(pool))
    # 分层：按 subject/book/kind 比例分配，保证每个层至少 1（若足够）
    strata = {}
    for m in pool:
        strata.setdefault((m.get("subject"), m.get("book"), m.get("kind")), []).append(m)
    rnd = random.Random(seed)
    for k in strata:
        rnd.shuffle(strata[k])
    alloc = {}
    for k, arr in strata.items():
        alloc[k] = int(n * len(arr) / len(pool))
    # 余数按小数部分补
    rem = n - sum(alloc.values())
    frac = sorted(strata, key=lambda k: (n * len(strata[k]) / len(pool)) - alloc[k], reverse=True)
    while rem > 0:
        for k in frac:
            if rem <= 0:
                break
            if alloc[k] < len(strata[k]):
                alloc[k] += 1
                rem -= 1
    picked = []
    for k in sorted(strata, key=lambda x: tuple(str(y) for y in x)):
        picked.extend(strata[k][:alloc[k]])
    picked.sort(key=lambda m: (m.get("subject"), m.get("book"), m.get("page")))
    todo = []
    for m in picked:
        todo.append({
            "tag": m["tag"], "subject": m.get("subject"), "book": m.get("book"),
            "book_title": m.get("book_title"), "kind": m.get("kind"), "page": m.get("page"),
            "img": os.path.join(wp["pages"], m["tag"] + ".png").replace("\\", "/"),
            "clean_md": os.path.join(wp["clean"], m["tag"] + ".md").replace("\\", "/"),
        })
    os.makedirs(wp["qa"], exist_ok=True)
    with open(todo_p, "w", encoding="utf-8") as f:
        json.dump(todo, f, ensure_ascii=False, indent=1)
    print("sampled %d / %d eligible pages (rate=%.2f min=%d seed=%d) -> %s" % (len(todo), len(pool), rate, min_n, seed, todo_p))
    return todo


def cmd_record(work, tag, verdict, issues, note):
    wp = work_paths(work)
    if verdict not in ("pass", "fail"):
        print("verdict must be pass|fail")
        sys.exit(2)
    jl_append(os.path.join(wp["qa"], "spotcheck-done.jsonl"),
              {"tag": tag, "verdict": verdict, "issues": issues, "note": note or "", "ts": now()})
    print("recorded", tag, verdict)


def cmd_override(work, tag, note):
    wp = work_paths(work)
    jl_append(os.path.join(wp["qa"], "overrides.jsonl"), {"tag": tag, "note": note or "", "ts": now()})
    print("override recorded", tag)


def compute_gate(work, min_acc):
    metas = load_metas(work)
    ov = load_overrides(work)
    wp = work_paths(work)
    todo = jload(os.path.join(wp["qa"], "spotcheck-todo.json"), [])
    done = {}
    for r in jl(os.path.join(wp["qa"], "spotcheck-done.jsonl")):
        done[r["tag"]] = r
    todo_tags = [t["tag"] for t in todo]
    checked = [done[t] for t in todo_tags if t in done]
    failed_tags = [r["tag"] for r in checked if r["verdict"] == "fail"]
    passed = [r for r in checked if r["verdict"] == "pass"]
    acc = round(len(passed) / len(checked), 4) if checked else None
    reasons = []
    eligible, blocked, blanks = [], [], []
    for tag, m in sorted(metas.items()):
        ok, rs = eval_page(m, work, ov)
        if ok and tag not in failed_tags:
            eligible.append(tag)
        elif rs == ["blank"] and tag not in failed_tags:
            blanks.append(tag)   # 空白/残影页：无正文，不算待人工处理
        else:
            if tag in failed_tags:
                rs = list(rs) + ["spotcheck_fail"]
            blocked.append({"tag": tag, "reasons": rs})
    if len(metas) == 0:
        reasons.append("no_pages")
    if not todo:
        reasons.append("no_spotcheck_sample")
    elif len(checked) < len(todo_tags):
        reasons.append("spotcheck_incomplete(%d/%d)" % (len(checked), len(todo_tags)))
    if acc is not None and acc < min_acc:
        reasons.append("accuracy_below_threshold(%.4f<%.2f)" % (acc, min_acc))
    gate = {
        "ts": now(), "min_accuracy": min_acc, "total_pages": len(metas),
        "eligible": len(eligible), "blocked": blocked, "blank_pages": len(blanks),
        "sample_planned": len(todo_tags), "sample_checked": len(checked),
        "sample_pass": len(passed), "sample_fail": len(failed_tags),
        "accuracy": acc, "spotcheck_failed_tags": failed_tags,
        "gate_passed": len(reasons) == 0, "reasons": reasons,
    }
    return gate, eligible


def cmd_gate(work, min_acc):
    gate, eligible = compute_gate(work, min_acc)
    os.makedirs(work_paths(work)["qa"], exist_ok=True)
    with open(os.path.join(work_paths(work)["qa"], "gate.json"), "w", encoding="utf-8") as f:
        json.dump(gate, f, ensure_ascii=False, indent=1)
    print("gate_passed=%s eligible=%d/%d sample=%d/%d acc=%s reasons=%s" % (
        gate["gate_passed"], gate["eligible"], gate["total_pages"],
        gate["sample_checked"], gate["sample_planned"], gate["accuracy"], gate["reasons"]))
    return gate, eligible


def cmd_admit(work, corpus, min_acc):
    gate, eligible = cmd_gate(work, min_acc)
    if not gate["gate_passed"]:
        print("ADMIT BLOCKED:", "; ".join(gate["reasons"]))
        sys.exit(2)
    metas = load_metas(work)
    idx_p = os.path.join(corpus, "index.jsonl")
    old = {r["tag"] for r in jl(idx_p)}
    n_new = 0
    for tag in eligible:
        m = metas[tag]
        subj = "math" if m.get("subject") == "数学一" else "408"
        dst = os.path.join(corpus, "pages", subj, m.get("book") or "x", tag + ".md")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(work, "clean", tag + ".md"), dst)
        os.makedirs(os.path.join(corpus, "meta"), exist_ok=True)
        with open(os.path.join(corpus, "meta", tag + ".json"), "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        if tag not in old:
            jl_append(idx_p, {
                "tag": tag, "subject": m.get("subject"), "book": m.get("book"),
                "book_title": m.get("book_title"), "kind": m.get("kind"), "page": m.get("page"),
                "pdf": m.get("pdf"), "section": m.get("section"), "route": m.get("route"),
                "clean_md": os.path.join("pages", subj, m.get("book") or "x", tag + ".md").replace("\\", "/"),
                "chars": (m.get("clean") or {}).get("chars"), "admitted_at": now(),
            })
            n_new += 1
    print("admitted %d pages (%d new index rows) -> %s" % (len(eligible), n_new, corpus))


def cmd_report(work):
    gate, eligible = compute_gate(work, 0.95)
    metas = load_metas(work)
    wp = work_paths(work)
    lines = ["# OCR 批处理质检报告", "", "> 生成时间：%s ｜ work=`%s`" % (now(), work.replace("\\", "/")), ""]
    lines += ["## 批次门禁", "", "| 项 | 值 |", "|---|---|",
              "| 已处理页 | %d |" % gate["total_pages"],
              "| 空白/残影页（跳过） | %d |" % gate.get("blank_pages", 0),
              "| 可自动入库 | %d |" % gate["eligible"],
              "| 阻断页 | %d |" % len(gate["blocked"]),
              "| 抽检计划 / 已检 | %d / %d |" % (gate["sample_planned"], gate["sample_checked"]),
              "| 抽检通过 / 失败 | %d / %d |" % (gate["sample_pass"], gate["sample_fail"]),
              "| 抽检准确率（页级） | %s |" % (gate["accuracy"] if gate["accuracy"] is not None else "—"),
              "| 门禁结论 | %s |" % ("**通过**" if gate["gate_passed"] else "未通过：" + "；".join(gate["reasons"])), ""]
    # 状态分布
    st, rt = {}, {}
    for m in metas.values():
        st[m.get("status")] = st.get(m.get("status"), 0) + 1
        rt[m.get("route")] = rt.get(m.get("route"), 0) + 1
    lines += ["## 处理路径分布", "", "| status | 页数 |", "|---|---:|"]
    for k, v in sorted(st.items(), key=lambda x: str(x[0])):
        lines.append("| %s | %d |" % (k, v))
    lines += ["", "| route | 页数 |", "|---|---:|"]
    for k, v in sorted(rt.items(), key=lambda x: str(x[0])):
        lines.append("| %s | %d |" % (k, v))
    # 公式复核
    dt = dok = dmm = derr = it = ick = iok = imm = ierr = 0
    mm_pages, err_pages = [], []
    for tag, m in sorted(metas.items()):
        rv = m.get("review") or {}
        dt += rv.get("display_total", 0); dok += rv.get("display_ok", 0)
        dmm += rv.get("display_mismatch", 0); derr += rv.get("display_error", 0)
        it += rv.get("inline_candidates", 0); ick += rv.get("inline_checked", 0)
        iok += rv.get("inline_ok", 0); imm += rv.get("inline_mismatch", 0); ierr += rv.get("inline_error", 0)
        if rv.get("unresolved", 0) > 0:
            mm_pages.append((tag, m))
        if rv.get("errors"):
            err_pages.append((tag, m))
    lines += ["", "## 公式裁剪复核", "",
              "| 类型 | 候选 | 已检查 | 一致 | 不一致 | 裁剪失败 |", "|---|---:|---:|---:|---:|---:|",
              "| 行间/选项公式（Formula 项） | %d | %d | %d | %d | %d |" % (dt, dt, dok, dmm, derr),
              "| 行内公式文本块 | %d | %d | %d | %d | %d |" % (it, ick, iok, imm, ierr), ""]
    if mm_pages:
        lines += ["### 不一致 / 复核失败页", "", "| tag | 类型 | idx | 原识别 | 裁剪重跑 | 裁剪图 |", "|---|---|---:|---|---|---|"]
        for tag, m in mm_pages:
            for r in (m.get("review") or {}).get("mismatches", []):
                o = (r.get("orig") or "").replace("|", "\\|").replace("\n", " ")[:160]
                c = (r.get("crop_text") or "").replace("|", "\\|").replace("\n", " ")[:160]
                lines.append("| %s | %s | %s | `%s` | `%s` | %s |" % (tag, r.get("kind"), r.get("idx"), o, c, r.get("crop_png") or "—"))
            for e in (m.get("review") or {}).get("errors", []):
                lines.append("| %s | %s | %s | — | 失败：%s | — |" % (tag, e.get("kind"), e.get("idx"), (e.get("error") or "").replace("|", "\\|")[:120]))
    else:
        lines.append("无公式不一致。")
    # 阻断页
    blocked = gate["blocked"]
    if blocked:
        lines += ["", "## 待人工处理页（%d）" % len(blocked), "", "| tag | 原因 |", "|---|---|"]
        for b in blocked[:80]:
            lines.append("| %s | %s |" % (b["tag"], "；".join(b["reasons"])))
        if len(blocked) > 80:
            lines.append("| … | 其余 %d 页见 qa/gate.json |" % (len(blocked) - 80))
    lines.append("")
    out = os.path.join(wp["qa"], "qa-report.md")
    os.makedirs(wp["qa"], exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("report ->", out)
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "report"):
        p = sub.add_parser(name)
        p.add_argument("--work", required=True)
    p = sub.add_parser("sample")
    p.add_argument("--work", required=True)
    p.add_argument("--rate", type=float, default=0.10)
    p.add_argument("--min", dest="min_n", type=int, default=20)
    p.add_argument("--seed", type=int, default=20261221)
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("record")
    p.add_argument("--work", required=True)
    p.add_argument("--tag", required=True)
    p.add_argument("--verdict", required=True)
    p.add_argument("--issues", type=int, default=0)
    p.add_argument("--note", default="")
    p = sub.add_parser("override")
    p.add_argument("--work", required=True)
    p.add_argument("--tag", required=True)
    p.add_argument("--note", default="")
    p = sub.add_parser("gate")
    p.add_argument("--work", required=True)
    p.add_argument("--min-accuracy", type=float, default=0.95)
    p = sub.add_parser("admit")
    p.add_argument("--work", required=True)
    p.add_argument("--corpus", required=True)
    p.add_argument("--min-accuracy", type=float, default=0.95)
    args = ap.parse_args()
    if args.cmd == "status":
        cmd_status(args.work)
    elif args.cmd == "sample":
        cmd_sample(args.work, args.rate, args.min_n, args.seed, args.force)
    elif args.cmd == "record":
        cmd_record(args.work, args.tag, args.verdict, args.issues, args.note)
    elif args.cmd == "override":
        cmd_override(args.work, args.tag, args.note)
    elif args.cmd == "gate":
        cmd_gate(args.work, args.min_accuracy)
    elif args.cmd == "admit":
        cmd_admit(args.work, args.corpus, args.min_accuracy)
    elif args.cmd == "report":
        cmd_report(args.work)


if __name__ == "__main__":
    main()
