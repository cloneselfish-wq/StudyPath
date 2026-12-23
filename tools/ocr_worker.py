# -*- coding: utf-8 -*-
"""正式 OCR 批处理 worker（dots.ocr 主引擎 + 自动退化重试 + 公式裁剪复核 + Paddle 兜底）。

用法（必须用 .venv-dots 的 python）:
  .venv-dots/Scripts/python.exe tools/ocr_worker.py --manifest M.json --out WORK_DIR \
      [--review display|none] [--inline-rate 0.0] [--tags a,b] [--force] [--limit N]

每页流水线：
  1) dots.ocr 整页 layout prompt（max_new=6144，生成中途早停防退化循环空耗）
  2) 退化/解析失败 → 自动切上下半页（0.48H–0.51H 重叠）重跑 3072 → 合并去重（route=split）
  3) 仍失败 → 记 dots_failed，批末自动调 PaddleOCR PP-StructureV3 兜底（route=paddle，强制人工复核）
  4) 公式裁剪复核：Formula 项 bbox 裁剪 ×2 → layout prompt 重跑 → LaTeX 归一化比对；
     可选 --inline-rate 对含 $...$ 的文本块按比例抽样复核
  5) 清洗落盘 clean/<tag>.md + meta/<tag>.json（指标、耗时、复核结论），断点续跑
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import dots_probe as dp  # noqa: E402
import ocr_pipeline as op  # noqa: E402
import ocr_qa as qa  # noqa: E402

PY_RENDER = os.environ.get("OCR_RENDER_PY", "python")
PADDLE_PY = os.path.join(ROOT, ".venv-paddle", "Scripts", "python.exe")
MAX_SIDE = 3200

try:  # .venv-dots 已离线装 pymupdf 2.3（.tmp/pymupdf-*.whl），可直接按需渲染页图
    import pymupdf as _fitz
except Exception:  # pragma: no cover
    _fitz = None


def wjson(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def has_inline_math_cat(text):
    return qa.has_inline_math(text)


# 空白/残影页阈值：2026-12-22 对 660_gs 前 193 页实测（暗像素占比 <140/255）：
# 中位 0.0246，最低正常页 0.0096；两张空白/残影页 math_gs_a_p0137=0.00000、math_gs_q_p0013=0.00005。
# 低于 0.004（距最低正常页 2.4 倍余量）直接判 blank：不送模型、不送 Paddle、不进复核。
# 这类页整页识别会从水印/残影里编造内容（p0137 编出「已知函数…statements」）。
BLANK_INK = 0.004


def ink_ratio(img_path):
    """暗像素(<140)占比；读图失败返回 1.0（按非空白处理）。"""
    try:
        with Image.open(img_path) as im:
            g = im.convert("L")
            hist = g.histogram()
            total = g.size[0] * g.size[1]
        return sum(hist[:140]) / float(max(1, total))
    except Exception:  # noqa: BLE001
        return 1.0


def blank_stats():
    """空白页的 clean 统计（全 0），与 clean_stats 字段保持一致。"""
    st = {"chars": 0, "noise_hits": 0, "template_left": 0, "repeats": 0, "qnums": [],
          "kept": 0, "dropped": 0, "pictures": 0}
    st.update({"display": 0, "inline": 0, "unbalanced_brace": 0, "chars_latex": 0})
    return st


def ensure_page(m, pages_dir):
    """确保页面 PNG 存在（缺失则调默认 python 渲染）；返回 (img_path, w, h, rendered)。"""
    img = m.get("img") or os.path.join(pages_dir, m["tag"] + ".png")
    rendered = False
    if not (os.path.exists(img) and os.path.getsize(img) > 1000):
        img = os.path.join(pages_dir, m["tag"] + ".png")
        os.makedirs(pages_dir, exist_ok=True)
        page_no = int(m["page"])
        if _fitz is not None:
            # 与 tools/render_page.py 同一口径：zoom = 主扫描图像素宽 / 摆放宽（原分辨率渲染）
            doc = _fitz.open(m["pdf"])
            page = doc[page_no - 1]
            zoom = 2.0
            imgs = page.get_images(full=True)
            if imgs:
                xref, w = imgs[0][0], imgs[0][2]
                rects = page.get_image_rects(xref)
                if rects and rects[0].width:
                    zoom = w / rects[0].width
            pix = page.get_pixmap(matrix=_fitz.Matrix(zoom, zoom))
            pix.save(img)
            doc.close()
        else:
            subprocess.run(
                [PY_RENDER, os.path.join(HERE, "render_page.py"), m["pdf"], str(page_no), img],
                check=True, capture_output=True, text=True, encoding="utf-8",
            )
        rendered = True
    with Image.open(img) as im:
        w, h = im.size
    return img, w, h, rendered


def clean_stats(md, subject, kept, dropped):
    st = {
        "chars": len(md),
        "noise_hits": len(op.NOISE_RE.findall(md)),
        "template_left": sum(1 for w in op.TEMPLATE_WORDS if w in md),
        "repeats": op.repeated(md, subject),
        "qnums": op.qnums(md, subject),
        "kept": len(kept),
        "dropped": len(dropped),
        "pictures": sum(1 for it in kept if it.get("text") == "[图片]"),
    }
    st.update(op.formula_stats(md))
    return st


def crop_region(img, bbox, pad, out_png, min_scale=2.0, max_side=MAX_SIDE):
    W, H = img.size
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
    x2, y2 = min(W, x2 + pad), min(H, y2 + pad)
    if x2 - x1 < 8 or y2 - y1 < 6:
        raise ValueError("bbox too small: %r" % (bbox,))
    c = img.crop((x1, y1, x2, y2)).convert("RGB")
    scale = min(min_scale, max_side / max(c.size))
    if scale < 1.2:
        scale = 1.2
    if scale != 1.0:
        c = c.resize((max(1, int(round(c.width * scale))), max(1, int(round(c.height * scale)))), Image.LANCZOS)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    c.save(out_png)
    return c.size


def review_one(model, processor, img, item, idx, kind, tag, out_dir, crop_pad, max_new):
    """裁剪重跑单块并比对。返回 dict(ok, orig, crop_text, crop_png, crop_size, seconds)。"""
    bbox = item.get("bbox")
    if not bbox:
        raise ValueError("no bbox")
    orig = (item.get("text") or "").strip()
    # 固定临时文件名（按 kind+idx），每页直接覆盖写：不调用 os.remove，避免安全删除审计把
    # 连续删临时图判成批量删除而中断进程（2026-12-22 01:05 实测：累计 50 次删除后 worker 被终止）
    tmp_png = os.path.join(out_dir, "crops", "_tmp", "%s%d.png" % (kind[0], idx))
    crop_region(img, bbox, crop_pad, tmp_png)
    t0 = time.time()
    raw, _ = dp.run_page(model, processor, tmp_png, prompt=dp.PROMPT_LAYOUT,
                         max_new_tokens=max_new, stop_on_degenerate=True)
    dt = time.time() - t0
    deg = qa.degenerate_reason(raw)
    if deg:
        raise RuntimeError("crop_degenerate:" + deg)
    items = dp.parse_layout(raw)
    crop_text = "\n".join((it.get("text") or "").strip() for it in items if (it.get("text") or "").strip())
    # 裁剪件可能带出水印行（如「资料由公众号…」），比对前按同一套噪声规则剔掉（只用于比对）
    crop_clean = "\n".join(
        ln for ln in crop_text.splitlines()
        if not (op.NOISE_RE.search(ln) and len(ln.strip()) < 60)
    )
    ok = qa.same_review(kind, orig, crop_text, crop_clean)
    res = {"ok": ok, "orig": orig, "crop_text": crop_text, "seconds": round(dt, 2)}
    if not ok:
        keep = os.path.join(out_dir, "crops", tag, "%s%03d.png" % (kind[0], idx))
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        shutil.copyfile(tmp_png, keep)  # 复制留证，不删临时图
        res["crop_png"] = "/".join(["crops", tag, "%s%03d.png" % (kind[0], idx)])
    return res


def review_page(model, processor, img_path, items, tag, out_dir, mode, inline_rate, seed, log):
    rv = {
        "mode": mode, "inline_rate": inline_rate,
        "display_total": 0, "display_ok": 0, "display_mismatch": 0, "display_error": 0,
        "inline_candidates": 0, "inline_checked": 0, "inline_ok": 0, "inline_mismatch": 0, "inline_error": 0,
        "mismatches": [], "errors": [],
    }
    if mode == "none":
        return rv
    img = Image.open(img_path).convert("RGB")
    W, H = img.size
    pad = max(8, int(round(min(W, H) * 0.004)))

    def do(kind, idx, it, cpad, max_new):
        t0 = time.time()
        try:
            res = review_one(model, processor, img, it, idx, kind, tag, out_dir, cpad, max_new)
            if os.environ.get("OCR_REVIEW_DEBUG"):
                log("  review %s idx=%d ok=%s %.1fs" % (kind, idx, res["ok"], time.time() - t0))
            return res, time.time() - t0
        except Exception as e:  # noqa: BLE001
            rv["errors"].append({"kind": kind, "idx": idx, "bbox": it.get("bbox"), "error": repr(e)[:200]})
            log("  ! review %s idx=%d failed: %s" % (kind, idx, repr(e)[:120]))
            return None, time.time() - t0

    # 1) 行间 / 选项公式（Formula 类）
    for idx, it in enumerate(items):
        if (it.get("category") or "").strip() != "Formula":
            continue
        if not (it.get("text") or "").strip():
            continue
        rv["display_total"] += 1
        res, _ = do("display", idx, it, pad, 1024)
        if res is None:
            rv["display_error"] += 1
            continue
        if res["ok"]:
            rv["display_ok"] += 1
        else:
            rv["display_mismatch"] += 1
            rv["mismatches"].append({
                "kind": "display", "idx": idx, "bbox": it.get("bbox"),
                "orig": res["orig"], "crop_text": res["crop_text"], "crop_png": res["crop_png"],
                "seconds": res["seconds"],
            })

    # 2) 含行内公式的文本块（候选数总是统计；按 inline_rate 抽样/全量复核）
    cand = [i for i, it in enumerate(items)
            if (it.get("category") or "").strip() != "Formula"
            and (it.get("text") or "").strip()
            and has_inline_math_cat(it.get("text"))]
    rv["inline_candidates"] = len(cand)
    if inline_rate > 0:
        rnd = random.Random("%s:%s" % (seed, tag))
        if inline_rate >= 1.0:
            sel = cand
        else:
            k = int(round(len(cand) * inline_rate))
            if k == 0 and cand:
                k = 1
            sel = sorted(rnd.sample(cand, min(k, len(cand))))
        for idx in sel:
            it = items[idx]
            rv["inline_checked"] += 1
            res, _ = do("inline", idx, it, max(6, pad - 2), 2560)
            if res is None:
                rv["inline_error"] += 1
                continue
            if res["ok"]:
                rv["inline_ok"] += 1
            else:
                rv["inline_mismatch"] += 1
                rv["mismatches"].append({
                    "kind": "inline", "idx": idx, "bbox": it.get("bbox"),
                    "orig": res["orig"], "crop_text": res["crop_text"], "crop_png": res["crop_png"],
                    "seconds": res["seconds"],
                })
    rv["unresolved"] = rv["display_mismatch"] + rv["display_error"] + rv["inline_mismatch"] + rv["inline_error"]
    return rv


def split_retry(model, processor, img_path, tag, out_dir, max_new):
    """上下半页切分重跑。返回 (merged_items or None, info)。"""
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    cut_top = int(round(h * 0.51))
    offset = int(round(h * 0.48))
    info = {"offset": offset, "cut_top": cut_top, "halves": {}}
    raws, parts = {}, {}
    ok = True
    tmp_dir = os.path.join(out_dir, "retry", "_tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    for name, box, shift in (("top", (0, 0, w, cut_top), 0), ("bottom", (0, offset, w, h), offset)):
        p = os.path.join(tmp_dir, "%s.png" % name)  # 固定文件名覆盖写，不删临时图
        im.crop(box).save(p)
        raw, dt = dp.run_page(model, processor, p, prompt=dp.PROMPT_LAYOUT,
                              max_new_tokens=max_new, stop_on_degenerate=True)
        os.makedirs(os.path.join(out_dir, "retry"), exist_ok=True)
        with open(os.path.join(out_dir, "retry", "%s.%s.raw.txt" % (tag, name)), "w", encoding="utf-8") as f:
            f.write(raw)
        deg = qa.degenerate_reason(raw)
        rec = {"seconds": round(dt, 1), "raw_chars": len(raw)}
        if deg:
            rec["degenerate"] = deg
            ok = False
            info["halves"][name] = rec
            continue
        try:
            its = dp.parse_layout(raw)
        except Exception as e:  # noqa: BLE001
            rec["error"] = repr(e)[:160]
            ok = False
            info["halves"][name] = rec
            continue
        rec["items"] = len(its)
        info["halves"][name] = rec
        raws[name] = raw
        parts[name] = its
    if not ok:
        return None, info, None
    merged = qa.merge_halves(parts["top"], parts["bottom"], offset)
    combined_raw = "/* top */\n" + raws["top"] + "\n/* bottom */\n" + raws["bottom"]
    info["items_merged"] = len(merged)
    return merged, info, combined_raw


def paddle_fallback(pages, out_dir, paddle_dir, existing_dir, log):
    """对 dots_failed 页跑 PaddleOCR（一个子进程批量），清洗并落盘。返回 {tag: (ok, stats, seconds)}。"""
    metas = {}
    todo = []
    for m in pages:
        tag = m["tag"]
        src = ""
        if existing_dir:
            cand = os.path.join(existing_dir, tag + ".md")
            if os.path.exists(cand):
                src = cand
        if src:
            os.makedirs(paddle_dir, exist_ok=True)
            shutil.copyfile(src, os.path.join(paddle_dir, tag + ".md"))
        elif not os.path.exists(os.path.join(paddle_dir, tag + ".md")):
            todo.append(m)
    if todo:
        log("[paddle] fallback for %d pages: %s" % (len(todo), ",".join(x["tag"] for x in todo)))
        imgs = [ensure_page(m, os.path.join(out_dir, "pages"))[0] for m in todo]
        cmd = [PADDLE_PY, os.path.join(HERE, "paddle_probe.py"), paddle_dir] + imgs
        t0 = time.time()
        subprocess.run(cmd, check=False, timeout=7200)
        log("[paddle] subprocess done in %.0fs" % (time.time() - t0))
    for m in pages:
        tag = m["tag"]
        pm = os.path.join(paddle_dir, tag + ".md")
        if os.path.exists(pm) and os.path.getsize(pm) > 0:
            raw = open(pm, encoding="utf-8").read()
            md_p, n_drop = op.clean_paddle(raw)
            with open(os.path.join(out_dir, "clean", tag + ".md"), "w", encoding="utf-8") as f:
                f.write(md_p)
            st = clean_stats(md_p, m.get("subject", ""), [], [])
            st["raw_chars"] = len(raw)
            metas[tag] = {"ok": True, "stats": st}
        else:
            metas[tag] = {"ok": False}
    return metas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--review", default="display", choices=["display", "none"])
    ap.add_argument("--inline-rate", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=20261221)
    ap.add_argument("--max-new", type=int, default=6144)
    ap.add_argument("--split-max-new", type=int, default=3072)
    ap.add_argument("--paddle-fallback", type=int, default=1)
    ap.add_argument("--paddle-existing", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--review-only", action="store_true",
                    help="不重跑整页识别，只对已有 dots 布局做公式复核（补跑/加大 inline 覆盖率时用）")
    ap.add_argument("--tags", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--stop-at", type=float, default=0.0,
                    help="epoch 秒；到达后不再开始新页（做完当前页与兜底后正常退出），供调度器避让 GPU 时段")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    out_dir = os.path.abspath(args.out)
    for sub in ("dots", "retry", "meta", "clean", "paddle", "crops", "pages"):
        os.makedirs(os.path.join(out_dir, sub), exist_ok=True)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    if args.tags:
        want = set(x.strip() for x in args.tags.split(",") if x.strip())
        manifest = [m for m in manifest if m["tag"] in want]
    log_path = os.path.join(out_dir, "worker.log")

    def log(msg):
        line = time.strftime("%H:%M:%S ") + msg
        print(line, flush=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def done_ok(m):
        mp = os.path.join(out_dir, "meta", m["tag"] + ".json")
        if not os.path.exists(mp):
            return False
        st = json.load(open(mp, encoding="utf-8")).get("status")
        if st in ("failed", "render_failed"):
            return True  # 终态：不再自动重跑，等人工放行/修复
        if st == "blank":
            return os.path.exists(os.path.join(out_dir, "clean", m["tag"] + ".md"))
        return st in ("ok", "paddle_fallback") and os.path.exists(os.path.join(out_dir, "clean", m["tag"] + ".md"))

    def stop_requested():
        return bool(args.stop_at) and time.time() >= args.stop_at

    pending = [m for m in manifest if args.force or not done_ok(m)]
    if args.limit:
        pending = pending[:args.limit]
    log("[worker] manifest=%d pending=%d out=%s review=%s inline_rate=%s" % (
        len(manifest), len(pending), out_dir, args.review, args.inline_rate))

    if args.review_only and stop_requested():
        log("[review-only] stop-at already reached, skip")
        return

    # ---- 只补复核（不重跑整页推理）----
    if args.review_only:
        targets = []
        for m in manifest:
            tag = m["tag"]
            mp = os.path.join(out_dir, "meta", tag + ".json")
            if not os.path.exists(mp):
                continue
            rec = json.load(open(mp, encoding="utf-8"))
            if rec.get("status") != "ok" or not os.path.exists(os.path.join(out_dir, "dots", tag + ".json")):
                continue
            rv = rec.get("review") or {}
            incomplete = rv.get("inline_checked", 0) < rv.get("inline_candidates", 0)
            if args.force or not rv or rv.get("mode", "none") == "none" or incomplete:
                targets.append((m, rec))
        log("[review-only] targets=%d (inline_rate=%s)" % (len(targets), args.inline_rate))
        if not targets:
            return
        model, processor = dp.load_model()
        for i, (m, rec) in enumerate(targets, 1):
            tag = m["tag"]
            img_path, w, h, _ = ensure_page(m, os.path.join(out_dir, "pages"))
            items = json.load(open(os.path.join(out_dir, "dots", tag + ".json"), encoding="utf-8"))
            tr = time.time()
            rv = review_page(model, processor, img_path, items, tag, out_dir, args.review,
                             args.inline_rate, args.seed, log)
            rec["review"] = rv
            rec["needs_review"] = rv["unresolved"] > 0
            rec["seconds"]["review_rerun"] = round(time.time() - tr, 1)
            wjson(os.path.join(out_dir, "meta", tag + ".json"), rec)
            log("[review-only %d/%d] %s display=%d/%d inline=%d/%d unresolved=%d (%.1fs)" % (
                i, len(targets), tag, rv["display_ok"], rv["display_total"],
                rv["inline_ok"], rv["inline_checked"], rv["unresolved"], time.time() - tr))
        log("[review-only] done")
        return

    if not pending:
        log("[worker] nothing pending")
        return
    if stop_requested():
        log("[worker] stop-at already reached, skip %d pending" % len(pending))
        return
    model = processor = None
    t_batch = time.time()

    for i, m in enumerate(pending, 1):
        if stop_requested():
            log("[worker] stop-at reached before page %d/%d, stopping (pending left=%d)" % (
                i, len(pending), len(pending) - i + 1))
            break
        tag, subject = m["tag"], m.get("subject", "")
        t0 = time.time()
        try:
            img_path, w, h, rendered = ensure_page(m, os.path.join(out_dir, "pages"))
        except Exception as e:  # noqa: BLE001
            log("[%d/%d] %s RENDER FAILED %r" % (i, len(pending), tag, e))
            wjson(os.path.join(out_dir, "meta", tag + ".json"),
                  {"tag": tag, "status": "render_failed", "error": repr(e), "needs_review": True})
            continue
        meta_p = os.path.join(out_dir, "meta", tag + ".json")
        ink = ink_ratio(img_path)
        if ink < BLANK_INK:
            # 空白/残影页：不送 dots（会编造内容），不送 Paddle，不进复核；clean 写空文件占位
            with open(os.path.join(out_dir, "clean", tag + ".md"), "w", encoding="utf-8") as f:
                f.write("")
            rec = {
                "tag": tag, "subject": subject, "book": m.get("book"), "kind": m.get("kind"),
                "pdf": m.get("pdf"), "page": m.get("page"), "section": m.get("section"),
                "w": w, "h": h, "rendered": rendered,
                "status": "blank", "route": "blank", "needs_review": False,
                "items": 0, "clean_md": "clean/%s.md" % tag, "clean": blank_stats(),
                "ink": round(ink, 6),
                "seconds": {"full": 0.0, "split": 0.0, "review": 0.0, "total": round(time.time() - t0, 1)},
            }
            wjson(meta_p, rec)
            log("[%d/%d] %s BLANK ink=%.5f -> skip" % (i, len(pending), tag, ink))
            continue
        rec = {
            "tag": tag, "subject": subject, "book": m.get("book"), "kind": m.get("kind"),
            "pdf": m.get("pdf"), "page": m.get("page"), "section": m.get("section"),
            "w": w, "h": h, "rendered": rendered, "ink": round(ink, 5),
            "status": "running", "route": "none", "needs_review": False,
            "seconds": {"full": 0.0, "split": 0.0, "review": 0.0, "total": 0.0},
        }
        wjson(meta_p, rec)

        # 模型延迟加载：只有真正需要推理的非空白页才占显存
        if model is None:
            model, processor = dp.load_model()

        # ---- 1) 整页 ----
        try:
            raw, dt_full = dp.run_page(model, processor, img_path, prompt=dp.PROMPT_LAYOUT,
                                       max_new_tokens=args.max_new, stop_on_degenerate=True)
        except Exception as e:  # noqa: BLE001
            log("[%d/%d] %s INFER ERROR %r" % (i, len(pending), tag, e))
            rec.update({"status": "dots_failed", "needs_review": True, "error": repr(e)[:300]})
            rec["seconds"]["total"] = round(time.time() - t0, 1)
            wjson(meta_p, rec)
            continue
        rec["seconds"]["full"] = round(dt_full, 1)
        deg_full = qa.degenerate_reason(raw)
        items, route = None, "none"
        if deg_full is None:
            try:
                items = dp.parse_layout(raw)
                route = "full"
            except Exception as e:  # noqa: BLE001
                deg_full = "parse_error:" + type(e).__name__
        if items is not None:
            rec["degenerate"] = None
            with open(os.path.join(out_dir, "dots", tag + ".raw.txt"), "w", encoding="utf-8") as f:
                f.write(raw)
        else:
            # ---- 2) 半页切分重试 ----
            with open(os.path.join(out_dir, "dots", tag + ".raw.full.txt"), "w", encoding="utf-8") as f:
                f.write(raw)
            ts = time.time()
            merged, sinfo, sraw = split_retry(model, processor, img_path, tag, out_dir, args.split_max_new)
            rec["seconds"]["split"] = round(time.time() - ts, 1)
            rec["degenerate"] = {"full": deg_full, "split": sinfo}
            if merged is not None:
                items = merged
                route = "split"
                with open(os.path.join(out_dir, "dots", tag + ".raw.txt"), "w", encoding="utf-8") as f:
                    f.write(sraw)
            else:
                rec.update({"status": "dots_failed", "route": "none", "needs_review": True,
                            "clean_md": None})
                rec["seconds"]["total"] = round(time.time() - t0, 1)
                wjson(meta_p, rec)
                log("[%d/%d] %s DOTS_FAILED full=%s split=%s (%.1fs)" % (
                    i, len(pending), tag, deg_full, json.dumps({k: v.get("degenerate") or v.get("error") for k, v in sinfo["halves"].items()}, ensure_ascii=False), time.time() - t0))
                continue

        # ---- 3) 落盘 + 清洗 ----
        rec["items"] = len(items)
        wjson(os.path.join(out_dir, "dots", tag + ".json"), items)
        kept, dropped = op.clean_dots(items, w, h)
        md = op.layout_to_md(kept)
        with open(os.path.join(out_dir, "clean", tag + ".md"), "w", encoding="utf-8") as f:
            f.write(md)
        rec["clean_md"] = "clean/%s.md" % tag
        rec["clean"] = clean_stats(md, subject, kept, dropped)
        rec["status"] = "ok"
        rec["route"] = route

        # ---- 4) 公式裁剪复核 ----
        if args.review != "none":
            tr = time.time()
            rv = review_page(model, processor, img_path, items, tag, out_dir, args.review,
                             args.inline_rate, args.seed, log)
            rec["seconds"]["review"] = round(time.time() - tr, 1)
            rec["review"] = rv
            rec["needs_review"] = rv["unresolved"] > 0
        rec["seconds"]["total"] = round(time.time() - t0, 1)
        wjson(meta_p, rec)

        if not args.quiet:
            cs = rec["clean"]
            rvs = ""
            if "review" in rec:
                r = rec["review"]
                rvs = " review disp=%d/%d" % (r["display_ok"], r["display_total"])
                if r["inline_checked"]:
                    rvs += " inline=%d/%d" % (r["inline_ok"], r["inline_checked"])
                if r["unresolved"]:
                    rvs += " UNRESOLVED=%d" % r["unresolved"]
            log("[%d/%d] %s route=%s %.1fs items=%d chars=%d noise=%d unbal=%d rep=%d%s" % (
                i, len(pending), tag, route, time.time() - t0, len(items), cs["chars"],
                cs["noise_hits"], cs["unbalanced_brace"], cs["repeats"], rvs))

    # ---- 5) Paddle 兜底（只处理本次 manifest 里 dots_failed 的页）----
    # 先释放 dots 模型显存，避免与 PaddleOCR 子进程同时驻留导致 OOM
    if model is not None:
        model = processor = None
        import gc
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass
    if args.paddle_fallback:
        failed = []
        for m in manifest:
            mp = os.path.join(out_dir, "meta", m["tag"] + ".json")
            if os.path.exists(mp) and json.load(open(mp, encoding="utf-8")).get("status") == "dots_failed":
                failed.append(m)
        if failed:
            tp = time.time()
            res = paddle_fallback(failed, out_dir, os.path.join(out_dir, "paddle"), args.paddle_existing, log)
            for m in failed:
                tag = m["tag"]
                mp = os.path.join(out_dir, "meta", tag + ".json")
                rec = json.load(open(mp, encoding="utf-8"))
                r = res.get(tag, {"ok": False})
                if r["ok"]:
                    rec.update({"status": "paddle_fallback", "route": "paddle", "clean_md": "clean/%s.md" % tag,
                                "clean": r["stats"], "needs_review": True})
                else:
                    rec.update({"status": "failed", "route": "none", "clean_md": None, "needs_review": True})
                rec["seconds"]["paddle_batch"] = round(time.time() - tp, 1)
                wjson(mp, rec)
                log("[paddle] %s -> %s" % (tag, rec["status"]))
    log("[worker] done in %.0fs" % (time.time() - t_batch))


if __name__ == "__main__":
    main()
