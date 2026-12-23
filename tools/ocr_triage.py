# -*- coding: utf-8 -*-
"""离线复核分诊：不重跑 GPU，只对已有 meta 做三件事——
  1) 用最新 ocr_qa.norm_tex 重判已记录的公式复核不一致（纯写法差异自动消掉）
  2) 页面 PNG 暗像素占比 < BLANK_INK → 判空白/残影页（status=blank，清空 clean 稿）
  3) 把剩下的不一致分类：conflict（两版实质不一致）/ orig_syntax（整页稿括号失配）/
     crop_empty|crop_defect（裁剪重跑失败，证据无效）
输出 qa/triage.json + qa/triage.md，并（默认 apply）写回 meta；写回前备份到 qa/backup-triage/。

用法（需要 PIL，所以用 .venv-dots 的 python）:
  .venv-dots/Scripts/python.exe tools/ocr_triage.py --work ocr/work/660_gs --apply
  .venv-dots/Scripts/python.exe tools/ocr_triage.py --work ocr/work/660_gs --dry-run
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import ocr_pipeline as op  # noqa: E402
import ocr_qa as qa  # noqa: E402

NORM_VERSION = "2026-12-22b"
BLANK_INK = 0.004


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


def ink_ratio(img_path):
    """暗像素(<140)占比；与 ocr_worker.ink_ratio 同一口径。读图失败返回 1.0。"""
    try:
        from PIL import Image
        with Image.open(img_path) as im:
            g = im.convert("L")
            hist = g.histogram()
            total = g.size[0] * g.size[1]
        return sum(hist[:140]) / float(max(1, total))
    except Exception:  # noqa: BLE001
        return 1.0


def blank_stats():
    return {"chars": 0, "noise_hits": 0, "template_left": 0, "repeats": 0, "qnums": [],
            "kept": 0, "dropped": 0, "pictures": 0, "display": 0, "inline": 0,
            "unbalanced_brace": 0, "chars_latex": 0}


def _braces_unbalanced(s):
    return (s or "").count("{") != (s or "").count("}")


def _crop_clean_lines(crop_text):
    """与 worker 一致：过噪水印行只用于比对，不改存档。"""
    return "\n".join(
        ln for ln in (crop_text or "").splitlines()
        if not (op.NOISE_RE.search(ln) and len(ln.strip()) < 60)
    )


def same_after_norm(kind, orig, crop_text):
    """复刻 ocr_worker 的比对口径（共用 ocr_qa.same_review，用当前最新归一化）。"""
    return qa.same_review(kind, orig, crop_text, _crop_clean_lines(crop_text))


def classify(m):
    """对仍未一致的不一致项分类。返回 (category, note)。"""
    orig = m.get("orig") or ""
    crop = m.get("crop_text") or ""
    cc = _crop_clean_lines(crop)
    if not crop.strip():
        return "crop_empty", "裁剪重跑返回空文本"
    if not cc.strip():
        return "crop_defect", "裁剪件只剩噪声/水印行"
    if _braces_unbalanced(crop) or "\\&" in crop:
        return "crop_defect", "裁剪件 LaTeX 花括号失配或断行符残缺"
    if _braces_unbalanced(orig):
        return "orig_syntax", "整页稿 LaTeX 花括号失配（大概率整页错读）"
    return "conflict", "两版实质不一致"


def triage(work, apply_changes=True):
    work = os.path.abspath(work)
    meta_dir = os.path.join(work, "meta")
    clean_dir = os.path.join(work, "clean")
    pages_dir = os.path.join(work, "pages")
    qa_dir = os.path.join(work, "qa")
    bak_dir = os.path.join(qa_dir, "backup-triage")
    os.makedirs(qa_dir, exist_ok=True)
    ts = now()

    summary = {"pages_total": 0, "pages_ok": 0, "blank": 0, "pages_with_blocking": 0,
               "pages_with_defect_only": 0, "pages_clean": 0,
               "mismatch_total": 0, "resolved_by_norm": 0,
               "conflict": 0, "orig_syntax": 0, "crop_empty": 0, "crop_defect": 0}
    pages_out, blanks_out = [], []
    changed = 0

    for fn in sorted(os.listdir(meta_dir)):
        if not fn.endswith(".json"):
            continue
        mp = os.path.join(meta_dir, fn)
        m = jload(mp)
        if not m or not m.get("tag"):
            continue
        summary["pages_total"] += 1
        tag = m["tag"]
        status = m.get("status")
        if status not in ("ok", "blank"):
            continue

        img = os.path.join(pages_dir, tag + ".png")
        ink = ink_ratio(img)
        # ---- 1) 空白/残影页 ----
        if ink < BLANK_INK:
            prev_status = status
            bm = jload(os.path.join(bak_dir, "meta", tag + ".json"))
            if status == "blank" and bm and bm.get("status"):
                prev_status = bm["status"]
            blanks_out.append({"tag": tag, "ink": round(ink, 6), "page": m.get("page"),
                               "kind": m.get("kind"), "prev_status": prev_status})
            summary["blank"] += 1
            if status != "blank" or (m.get("clean") or {}).get("chars", 0) > 0:
                old_clean_p = os.path.join(clean_dir, tag + ".md")
                if apply_changes and os.path.exists(old_clean_p):
                    dst = os.path.join(bak_dir, "clean", tag + ".md")
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    if not os.path.exists(dst):
                        shutil.copyfile(old_clean_p, dst)
                new_m = dict(m)
                new_m.update({"status": "blank", "route": "blank", "needs_review": False,
                              "items": 0, "clean_md": "clean/%s.md" % tag, "clean": blank_stats(),
                              "ink": round(ink, 6),
                              "review": {"mode": "blank", "inline_rate": 0.0, "display_total": 0,
                                         "display_ok": 0, "display_mismatch": 0, "display_error": 0,
                                         "inline_candidates": 0, "inline_checked": 0, "inline_ok": 0,
                                         "inline_mismatch": 0, "inline_error": 0, "unresolved": 0,
                                         "mismatches": [], "errors": [], "resolved_by_norm": 0,
                                         "crop_defects": []},
                              "triage": {"at": ts, "norm_version": NORM_VERSION, "blank": True,
                                         "ink": round(ink, 6)}})
                if apply_changes:
                    _backup(bak_dir, meta_dir, clean_dir, tag)
                    with open(old_clean_p, "w", encoding="utf-8") as f:
                        f.write("")
                    wjson(mp, new_m)
                    changed += 1
            continue

        if status != "ok":
            continue
        summary["pages_ok"] += 1
        rv = m.get("review") or {}
        ms = rv.get("mismatches_all")
        if ms is None:
            ms = rv.get("mismatches") or []
        summary["mismatch_total"] += len(ms)

        blocking, defects, resolved = [], [], []
        for x in ms:
            kind = x.get("kind")
            orig = x.get("orig") or ""
            crop = x.get("crop_text") or ""
            if same_after_norm(kind, orig, crop):
                resolved.append(x)
                continue
            cat, note = classify(x)
            item = {"kind": kind, "idx": x.get("idx"), "bbox": x.get("bbox"),
                    "crop_png": x.get("crop_png"), "category": cat, "note": note,
                    "orig": orig, "crop_text": crop}
            if cat in ("conflict", "orig_syntax"):
                blocking.append(item)
                summary[cat] += 1
            else:
                defects.append(item)
                summary[cat] += 1
        summary["resolved_by_norm"] += len(resolved)

        n_block = len(blocking) + len(rv.get("errors") or [])
        old_unresolved = rv.get("unresolved", 0)
        old_needs = bool(m.get("needs_review"))
        if blocking:
            summary["pages_with_blocking"] += 1
        elif defects:
            summary["pages_with_defect_only"] += 1
        else:
            summary["pages_clean"] += 1

        if blocking or defects or resolved or old_unresolved != n_block or old_needs != (n_block > 0):
            # 依分诊结果重算计数（从 mismatches_all 全量推导，可重复 apply 不累加）
            disp_block = sum(1 for x in blocking if x["kind"] == "display")
            inl_block = sum(1 for x in blocking if x["kind"] == "inline")
            disp_res = sum(1 for x in resolved if x.get("kind") == "display")
            inl_res = sum(1 for x in resolved if x.get("kind") == "inline")
            def_disp = sum(1 for x in defects if x["kind"] == "display")
            def_inl = sum(1 for x in defects if x["kind"] == "inline")
            errs = rv.get("errors") or []
            disp_err = sum(1 for e in errs if e.get("kind") == "display")
            inl_err = sum(1 for e in errs if e.get("kind") == "inline")
            disp_total = rv.get("display_total", 0)
            inl_checked = rv.get("inline_checked", 0)
            new_rv = dict(rv)
            new_rv.update({
                "mismatches_all": ms,
                "mismatches": blocking,
                "crop_defects": defects,
                "resolved_by_norm": len(resolved),
                "display_mismatch": disp_block,
                "inline_mismatch": inl_block,
                "display_ok": max(0, disp_total - disp_err - disp_block - def_disp - disp_res),
                "inline_ok": max(0, inl_checked - inl_err - inl_block - def_inl - inl_res),
                "display_defect": def_disp,
                "inline_defect": def_inl,
                "unresolved": n_block,
            })
            new_m = dict(m)
            new_m["review"] = new_rv
            new_m["needs_review"] = n_block > 0
            new_m["triage"] = {"at": ts, "norm_version": NORM_VERSION, "blank": False,
                               "resolved": len(resolved), "conflict": sum(1 for x in blocking if x["category"] == "conflict"),
                               "orig_syntax": sum(1 for x in blocking if x["category"] == "orig_syntax"),
                               "crop_defects": len(defects)}
            if apply_changes:
                _backup(bak_dir, meta_dir, clean_dir, tag)
                wjson(mp, new_m)
            changed += 1

        if blocking or defects:
            pages_out.append({
                "tag": tag, "page": m.get("page"), "kind": m.get("kind"), "route": m.get("route"),
                "resolved": len(resolved), "blocking": blocking, "defects": defects,
            })

    report = {"ts": ts, "work": work.replace("\\", "/"), "norm_version": NORM_VERSION,
              "applied": apply_changes, "summary": summary, "pages": pages_out, "blanks": blanks_out}
    wjson(os.path.join(qa_dir, "triage.json"), report)
    md = render_md(report)
    with open(os.path.join(qa_dir, "triage.md"), "w", encoding="utf-8") as f:
        f.write(md)
    return report, changed


def _backup(bak_dir, meta_dir, clean_dir, tag):
    dst = os.path.join(bak_dir, "meta", tag + ".json")
    if not os.path.exists(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(meta_dir, tag + ".json"), dst)
        cp = os.path.join(clean_dir, tag + ".md")
        cd = os.path.join(bak_dir, "clean", tag + ".md")
        os.makedirs(os.path.dirname(cd), exist_ok=True)
        if os.path.exists(cp) and not os.path.exists(cd):
            shutil.copyfile(cp, cd)


def _clip(s, n=220):
    s = (s or "").replace("|", "\\|").replace("\n", " ").replace("\r", "")
    return s if len(s) <= n else s[:n] + "…"


def render_md(rep):
    s = rep["summary"]
    L = ["# OCR 复核分诊报告", "",
         "> 生成时间：%s ｜ work=`%s` ｜ 归一化版本 `%s` ｜ %s" % (
             rep["ts"], rep["work"], rep["norm_version"], "已写回 meta" if rep["applied"] else "仅预览（未写回）"), ""]
    L += ["## 总览", "", "| 指标 | 值 |", "|---|---:|",
          "| 已处理页（ok/blank） | %d |" % s["pages_ok"],
          "| 空白/残影页（跳过，不进人工） | %d |" % s["blank"],
          "| 复核不一致原始条数 | %d |" % s["mismatch_total"],
          "| 新归一化消掉（纯写法差异） | %d |" % s["resolved_by_norm"],
          "| 两版实质不一致 conflict | %d |" % s["conflict"],
          "| 整页稿括号失配 orig_syntax | %d |" % s["orig_syntax"],
          "| 裁剪件空返回 crop_empty | %d |" % s["crop_empty"],
          "| 裁剪件残缺 crop_defect | %d |" % s["crop_defect"],
          "| 仍有阻断项的页 | %d |" % s["pages_with_blocking"],
          "| 仅裁剪件失败的页 | %d |" % s["pages_with_defect_only"],
          "| 完全干净的页 | %d |" % s["pages_clean"], ""]
    L += ["> 口径：`conflict`/`orig_syntax` 计入 `review.unresolved`（阻断自动入库）；"
          "`crop_empty`/`crop_defect` 是复核工具自身失败、不是错误证据，记入 `review.crop_defects` 不阻断但留档；"
          "空白页 `status=blank`，不参与入库也不计人工负担。", ""]
    if rep["blanks"]:
        L += ["## 空白/残影页", "", "| tag | page | ink | 处理前 status |", "|---|---:|---:|---|"]
        for b in rep["blanks"]:
            L.append("| %s | %s | %.6f | %s |" % (b["tag"], b["page"], b["ink"], b["prev_status"]))
        L.append("")
    pages = rep["pages"]
    L += ["## 待人工处理（两版实质不一致 / 整页稿语法失配）", ""]
    if not pages:
        L.append("无。")
    else:
        L += ["| tag | 页 | 类型 | 阻断项 | 裁剪件问题 | 已消写法差异 |", "|---|---:|---|---:|---:|---:|"]
        for p in pages:
            L.append("| %s | %s | %s | %d | %d | %d |" % (
                p["tag"], p["page"], p["kind"], len(p["blocking"]), len(p["defects"]), p["resolved"]))
        L.append("")
        for p in pages:
            if not p["blocking"]:
                continue
            L += ["### %s（第 %s 页，%s，%s）" % (p["tag"], p["page"], p["kind"], p["route"]), "",
                  "| idx | 类型 | 分类 | 整页稿（归一后截断） | 裁剪重跑 | 裁剪图 |", "|---:|---|---|---|---|---|"]
            for x in p["blocking"]:
                L.append("| %d | %s | %s | `%s` | `%s` | %s |" % (
                    x["idx"], x["kind"], x["category"], _clip(qa.norm_tex(x["orig"]), 180),
                    _clip(x["crop_text"], 180), x.get("crop_png") or "—"))
            L.append("")
    if pages:
        defects = [(p["tag"], x) for p in pages for x in p["defects"]]
        if defects:
            L += ["## 附：裁剪件失败项（证据无效，不阻断）", "", "| tag | idx | 类型 | 分类 | 说明 |", "|---|---:|---|---|---|"]
            for tag, x in defects:
                L.append("| %s | %s | %s | %s | %s |" % (tag, x["idx"], x["kind"], x["category"], x["note"]))
            L.append("")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="写回 meta（默认；写前备份）")
    g.add_argument("--dry-run", action="store_true", help="只出报告不写 meta")
    args = ap.parse_args()
    rep, changed = triage(args.work, apply_changes=not args.dry_run)
    s = rep["summary"]
    print("triage[%s]: pages_ok=%d blank=%d | mismatch=%d resolved=%d conflict=%d orig_syntax=%d "
          "crop_empty=%d crop_defect=%d | blocking_pages=%d defect_only=%d clean=%d | changed=%d" % (
              "apply" if rep["applied"] else "dry", s["pages_ok"], s["blank"], s["mismatch_total"],
              s["resolved_by_norm"], s["conflict"], s["orig_syntax"], s["crop_empty"], s["crop_defect"],
              s["pages_with_blocking"], s["pages_with_defect_only"], s["pages_clean"], changed))
    print("report ->", os.path.join(os.path.abspath(args.work), "qa", "triage.md"))


if __name__ == "__main__":
    main()
