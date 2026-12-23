# -*- coding: utf-8 -*-
"""把仲裁/AI 复核结论落回 clean 稿（可 dry-run / 可回滚）。

决策来源：
  1) 仲裁自动（verdict ∈ orig/crop/same）：
       orig/same → 保留整页稿原文（仅消掉 unresolved）
       crop      → 用仲裁条目里的 crop_text 替换
  2) 转人工队列的条目，读 qa/ai_review/items.jsonl（按 item_id 取最后一条）：
       ai=orig   → 保留原文
       ai=crop/paddle/other → 用 AI 的 correct_latex 替换（置信 <0.8 转 pending）
  3) 其余 / 守卫触发 / 低置信 → pending（不改稿、不消 unresolved，留待人工）

守卫（任一命中 → pending）：
  empty_candidate / lost_math / short(<55%) / unbalanced{ } / display_no_dd /
  inline_gained_display / lost_bold / dropped_qnum / orig_unbalanced

用法：
  .venv-dots/Scripts/python.exe tools/ocr_apply.py --work ocr/work/660_gs            # dry-run
  .venv-dots/Scripts/python.exe tools/ocr_apply.py --work ocr/work/660_gs --apply    # 真写
  可选 --skip-other：AI=other 一律转 pending（默认采纳，过守卫后应用）
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ocr_pipeline as op  # noqa: E402

AUTO_VERDICTS = ("orig", "crop", "same")
NO_DD = "$$"


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def wjson(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def has_math(s):
    return bool(re.search(r"\$|\\[a-zA-Z]+", s or ""))


def canon_ws(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def unbalanced(s):
    return (s or "").count("{") != (s or "").count("}")


def load_arb(work):
    res = jload(os.path.join(work, "qa", "arb", "result.json"), [])
    if isinstance(res, dict):
        res = res.get("items") or list(res.values())
    out = {}
    for x in res:
        if isinstance(x, dict) and x.get("item_id"):
            out[x["item_id"]] = x
    return list(out.values())


def load_ai(work):
    p = os.path.join(work, "qa", "ai_review", "items.jsonl")
    last = {}
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8"):
            ln = ln.strip()
            if not ln:
                continue
            try:
                r = json.loads(ln)
            except Exception:  # noqa: BLE001
                continue
            last[r.get("item_id")] = r
    return last


def decide_all(items, ai_map, skip_other=False):
    decisions = []
    for x in items:
        iid = x["item_id"]
        v = x.get("verdict")
        manual = v not in AUTO_VERDICTS
        d = {"item_id": iid, "tag": x.get("tag"), "kind": x.get("kind"), "idx": x.get("idx"),
             "page": x.get("page"), "arb_verdict": v, "manual": manual,
             "category": x.get("category"), "orig": x.get("orig") or ""}
        if not manual:
            # 自动裁决但已有补充 AI 复核记录（低相似度 crop 二次复核）→ 以 AI 为准
            ai0 = ai_map.get(iid)
            if not (ai0 and ai0.get("ok")):
                if v in ("orig", "same"):
                    d.update(action="keep", source="arb_" + v, reasons=[])
                else:  # crop
                    _finalize(d, x, x.get("crop_text") or "", "arb_crop", None)
                decisions.append(d)
                continue
        ai = ai_map.get(iid)
        d["ai"] = ai
        if not ai or not ai.get("ok"):
            d.update(action="pending", source="ai_missing", reasons=["ai_missing"])
            decisions.append(d)
            continue
        av = ai.get("verdict")
        conf = ai.get("confidence")
        d["ai_verdict"] = av
        d["ai_conf"] = conf
        if conf is not None and not isinstance(conf, (int, float)):
            try:
                conf = float(conf)
            except Exception:  # noqa: BLE001
                conf = None
        if av == "orig":
            if conf is not None and conf < 0.8:
                d.update(action="pending", source="ai_orig", reasons=["low_conf"])
            elif unbalanced(d["orig"]):
                d.update(action="pending", source="ai_orig", reasons=["orig_unbalanced"])
            else:
                d.update(action="keep", source="ai_orig", reasons=[])
            decisions.append(d)
            continue
        if av not in ("crop", "paddle", "other"):
            d.update(action="pending", source="ai_" + str(av), reasons=["ai_" + str(av)])
            decisions.append(d)
            continue
        if skip_other and av == "other":
            d.update(action="pending", source="ai_other", reasons=["skip_other"])
            decisions.append(d)
            continue
        if conf is None or conf < 0.8:
            d.update(action="pending", source="ai_" + av, reasons=["low_conf"])
            decisions.append(d)
            continue
        cand = (ai.get("correct_latex") or "").strip()
        _finalize(d, x, cand, "ai_" + av, ai)
        decisions.append(d)
    return decisions


def _guard(x, orig, cand, source):
    reasons = []
    if has_math(orig) and not has_math(cand):
        reasons.append("lost_math")
    if len(orig.strip()) >= 20 and len(cand) < 0.55 * len(orig.strip()):
        reasons.append("short")
    if unbalanced(cand):
        reasons.append("unbalanced")
    if orig.strip().startswith(NO_DD) and NO_DD not in cand and source.startswith("arb_"):
        reasons.append("display_no_dd")
    if x.get("kind") == "inline" and NO_DD in cand and NO_DD not in orig:
        reasons.append("inline_gained_display")
    if "**" in orig and "**" not in cand:
        reasons.append("lost_bold")
    miss = _missing_prefix(orig, cand)
    if any(t.isdigit() for t in miss):
        reasons.append("dropped_qnum")
    if any(t.startswith("【") for t in miss):
        reasons.append("lost_marker")
    return reasons


def _lead_prefix(orig):
    """题干编号 + 【答案】类标记（按出现顺序）。"""
    s = (orig or "").lstrip()
    out = []
    m = re.match(r"(\d{1,4})[\.、]?\s+", s)
    if m:
        out.append(m.group(1))
        s = s[m.end():]
    m = re.match(r"(【[^】]{1,6}】)\s*", s)
    if m:
        out.append(m.group(1))
    return out


def _missing_prefix(orig, cand):
    toks = _lead_prefix(orig)
    flat = re.sub(r"\s+", "", cand or "")
    pos, miss = 0, []
    for t in toks:
        if flat[pos:pos + len(t)] == t:
            pos += len(t)
        else:
            miss.append(t)
    return miss


def _repair_prefix(orig, cand):
    miss = _missing_prefix(orig, cand)
    if not miss:
        return None
    return " ".join(miss) + " " + (cand or "").lstrip()


def _repair_bold(orig, cand):
    m = re.match(r"\s*\*\*(.+?)\*\*", orig)
    if not m:
        return None
    lbl = m.group(1)
    cs = cand.lstrip()
    if cs.startswith(lbl):
        return "**" + lbl + "**" + cs[len(lbl):]
    return None


def _finalize(d, x, cand, source, ai):
    orig = x.get("orig") or ""
    cand = (cand or "").strip()
    if not cand:
        d.update(action="pending", source=source, reasons=["empty_candidate"])
        return
    if canon_ws(cand) == canon_ws(orig):
        d.update(action="keep", source=source + "_unchanged", reasons=[])
        return
    reasons = _guard(x, orig, cand, source)
    # 可由确定性规则修复的前缀/加粗丢失
    if reasons and set(reasons) <= {"dropped_qnum", "lost_bold", "lost_marker"}:
        c2 = cand
        if "dropped_qnum" in reasons or "lost_marker" in reasons:
            c2 = _repair_prefix(orig, c2) or c2
        if "lost_bold" in reasons:
            c2 = _repair_bold(orig, c2) or c2
        r2 = _guard(x, orig, c2, source)
        if not r2:
            cand = c2
            reasons = []
    if reasons:
        d.update(action="pending", source=source, reasons=reasons, cand=cand)
    else:
        d.update(action="replace", source=source, reasons=[], cand=cand)


def assign_spans(md, reps):
    """reps: list of decision (action=replace) on one page. 返回 (spans, absorbed_ids)。

    - 每个 rep 在 md 里找 orig 的全部出现位置；同名重复按 idx 顺序取最早可用。
    - 长串优先占位；若短串的候选区间已被更长替换覆盖 → 记为 absorbed（并入长串替换）。
    - 无法定位 / 与已占位重叠但非包含 → conflict（转 pending）。
    """
    reps = sorted(reps, key=lambda d: (-len(d["orig"]), d.get("idx") or 0))
    taken = []  # (start, end, iid)
    spans = []
    absorbed = set()
    conflicts = []
    for d in reps:
        orig = d["orig"]
        positions = [m.start() for m in re.finditer(re.escape(orig), md)]
        if not positions:
            conflicts.append((d["item_id"], "not_found"))
            continue
        chosen = None
        for s in positions:
            e = s + len(orig)
            overlaps = [(a, b, iid) for (a, b, iid) in taken if not (e <= a or s >= b)]
            if not overlaps:
                chosen = s
                break
            # 完全被一个更长 span 包含 → absorbed
            if len(overlaps) == 1 and overlaps[0][0] <= s and e <= overlaps[0][1]:
                absorbed.add(d["item_id"])
                chosen = None
                break
        if d["item_id"] in absorbed:
            continue
        if chosen is None:
            conflicts.append((d["item_id"], "overlap_or_dup"))
            continue
        e = chosen + len(orig)
        taken.append((chosen, e, d["item_id"]))
        spans.append((chosen, e, d))
    return spans, absorbed, conflicts


def apply_book(work, apply_changes=False, skip_other=False, verbose=True):
    work = os.path.abspath(work)
    items = load_arb(work)
    ai_map = load_ai(work)
    decs = decide_all(items, ai_map, skip_other=skip_other)

    by_tag = {}
    for d in decs:
        by_tag.setdefault(d["tag"], []).append(d)

    bk_dir = os.path.join(work, "qa", "arb", "backup_apply")
    meta_dir = os.path.join(work, "meta")
    clean_dir = os.path.join(work, "clean")
    ts = now()
    pages_changed = 0
    all_pending = []
    conflicts_all = []
    counts = {}

    for tag in sorted(by_tag):
        ds = by_tag[tag]
        md_p = os.path.join(clean_dir, tag + ".md")
        meta_p = os.path.join(meta_dir, tag + ".json")
        m = jload(meta_p)
        md = open(md_p, encoding="utf-8").read() if os.path.exists(md_p) else ""
        reps = [d for d in ds if d["action"] == "replace"]
        spans, absorbed, conflicts = assign_spans(md, reps)
        # 冲突的替换转 pending
        for iid, why in conflicts:
            d = next(x for x in ds if x["item_id"] == iid)
            d["action"] = "pending"
            d["reasons"] = [why]
            conflicts_all.append((iid, why))

        # 从后往前替换
        new_md = md
        for s, e, d in sorted(spans, key=lambda t: -t[0]):
            new_md = new_md[:s] + d["cand"] + new_md[e:]

        # 该页最终 pending = pending + conflicts(已标)
        pend = [d for d in ds if d["action"] == "pending"]
        all_pending.extend(pend)

        resolved = [d for d in ds if d["action"] in ("keep", "replace")]
        for d in resolved:
            counts[d["source"]] = counts.get(d["source"], 0) + 1
        for d in absorbed:
            dd = next(x for x in ds if x["item_id"] == d)
            dd["action"] = "keep"
            dd["source"] = "absorbed_by_longer"

        changed_md = new_md != md
        if apply_changes and (changed_md or resolved):
            os.makedirs(bk_dir, exist_ok=True)
            bm = os.path.join(bk_dir, tag + ".json")
            bc = os.path.join(bk_dir, tag + ".md")
            if not os.path.exists(bm):
                if os.path.exists(meta_p):
                    shutil.copyfile(meta_p, bm)
            if not os.path.exists(bc):
                with open(bc, "w", encoding="utf-8") as f:
                    f.write(md)
            if changed_md:
                tmp = md_p + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(new_md)
                os.replace(tmp, md_p)
            # 更新 meta
            if m:
                rv = m.get("review") or {}
                ms = rv.get("mismatches_all")
                if ms is None:
                    ms = rv.get("mismatches") or []
                gone = {(d["kind"], d["idx"]) for d in resolved}
                keep_ms = [x for x in ms if (x.get("kind"), x.get("idx")) not in gone]
                rv["mismatches_all"] = keep_ms
                rv["mismatches"] = [x for x in (rv.get("mismatches") or []) if (x.get("kind"), x.get("idx")) not in gone]
                rv["arb_resolved"] = [{"kind": d["kind"], "idx": d["idx"], "item_id": d["item_id"],
                                        "action": d["action"], "source": d["source"]} for d in resolved]
                rv["arb_apply_at"] = ts
                m["review"] = rv
                # 重算 clean 统计
                st = dict(m.get("clean") or {})
                subj = m.get("subject", "")
                st["chars"] = len(new_md)
                st["noise_hits"] = len(op.NOISE_RE.findall(new_md))
                st["template_left"] = sum(1 for w in op.TEMPLATE_WORDS if w in new_md)
                st["repeats"] = op.repeated(new_md, subj)
                st["qnums"] = op.qnums(new_md, subj)
                st.update(op.formula_stats(new_md))
                m["clean"] = st
                wjson(meta_p, m)
        if changed_md:
            pages_changed += 1

    out = {"ts": ts, "work": work.replace("\\", "/"), "applied": bool(apply_changes),
           "items": len(decs), "resolved": sum(counts.values()),
           "pending": len(all_pending), "pages_changed": pages_changed,
           "sources": counts, "conflicts": conflicts_all,
           "pending_items": [{"item_id": d["item_id"], "kind": d["kind"], "reasons": d["reasons"],
                              "source": d["source"], "ai_verdict": d.get("ai_verdict"),
                              "ai_conf": d.get("ai_conf"), "arb_verdict": d["arb_verdict"],
                              "orig": d["orig"][:160], "cand": (d.get("cand") or "")[:160]}
                             for d in all_pending]}
    qa = os.path.join(work, "qa", "arb")
    wjson(os.path.join(qa, "apply_log.json"), out)
    lines = ["# 应用日志 · %s · %s" % (os.path.basename(work), "已写入" if apply_changes else "dry-run"),
             "", "- 条目 %d：已决 %d，待人工 %d；改稿页数 %d" % (out["items"], out["resolved"], out["pending"], pages_changed),
             "- 来源分布: " + ", ".join("%s=%d" % (k, v) for k, v in sorted(counts.items())), ""]
    if conflicts_all:
        lines += ["## 冲突", ""] + ["- %s: %s" % c for c in conflicts_all] + [""]
    lines += ["## 待人工（%d）" % len(all_pending), "",
              "| item_id | arb | AI | conf | 原因 | 原文摘要 |", "|---|---|---|---|---|---|"]
    for d in all_pending:
        lines.append("| %s | %s | %s | %s | %s | `%s` |" % (
            d["item_id"], d["arb_verdict"], d.get("ai_verdict") or "—", d.get("ai_conf") or "—",
            ",".join(d["reasons"]), (d["orig"] or "").replace("\n", " ").replace("|", "\\|")[:100]))
    with open(os.path.join(qa, "apply_log.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if verbose:
        print("[apply] %s %s items=%d resolved=%d pending=%d pages_changed=%d" % (
            os.path.basename(work), "APPLY" if apply_changes else "DRY", out["items"], out["resolved"],
            out["pending"], pages_changed), flush=True)
        print("        sources:", json.dumps(counts, ensure_ascii=False), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True, action="append")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--skip-other", action="store_true")
    args = ap.parse_args()
    for w in args.work:
        apply_book(w, apply_changes=args.apply, skip_other=args.skip_other)


if __name__ == "__main__":
    main()
