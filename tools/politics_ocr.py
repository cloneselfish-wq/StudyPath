#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""政治资料扫描件 OCR（PaddleOCR PP-OCRv6 GPU，约 0.6-1.0 s/页）。

用途：把政治类扫描 PDF（无文本层）按页 OCR 成结构化行文本 JSON，供后续
卡片/题库抽取管线使用。

用法（用 .venv-paddle 的 python，里面装了 paddleocr + pymupdf）：
  # 整本扫描（可断点续跑：已完成的页会跳过）
  .venv-paddle/Scripts/python.exe -X utf8 tools/politics_ocr.py \
      --pdf "path/to/xxx.pdf" --tag shizheng

  # 只跑某几页 / 指定范围（页码 1 起）
  .venv-paddle/Scripts/python.exe -X utf8 tools/politics_ocr.py --pdf ... --tag t --pages 1-10

输出（默认 work 目录 .tmp/politics_work/<tag>/）：
  img/p0001.png   每页渲染图（dpi 140，可 --dpi 调整）
  pages/p0001.json   {"page":1,"w":...,"h":...,"lines":[{"y","x0","x1","h","score","text"},...]}
  pages.jsonl     每页一行（合并视图，便于快速浏览 / 喂给下游抽取脚本）

注意：不删除任何文件（环境对单轮大量删除敏感）；重跑同一页会覆盖同名文件。
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_ocr(device="gpu"):
    from paddleocr import PaddleOCR
    kw = dict(lang="ch", use_doc_orientation_classify=False, use_doc_unwarping=False,
              use_textline_orientation=False)
    if device != "cpu":
        try:
            return PaddleOCR(device="gpu:0", **kw)
        except Exception as e:  # pragma: no cover
            print("[polocr] gpu init failed -> cpu:", str(e)[:150], flush=True)
    return PaddleOCR(device="cpu", **kw)


def ocr_page(ocr, img_path):
    """返回按阅读顺序排好的行列表。"""
    res = ocr.predict(img_path)
    lines = []
    for r in res:
        d = r.json["res"] if hasattr(r, "json") else r
        if isinstance(d, dict) and "res" in d and isinstance(d["res"], dict):
            d = d["res"]
        texts = d.get("rec_texts", [])
        scores = d.get("rec_scores", [])
        polys = d.get("rec_polys", None)
        if polys is None:
            polys = d.get("dt_polys", [])
        for t, s, poly in zip(texts, scores, polys):
            try:
                xs = [float(pt[0]) for pt in poly]
                ys = [float(pt[1]) for pt in poly]
            except Exception:
                continue
            lines.append({
                "y": int(round((min(ys) + max(ys)) / 2)),
                "x0": int(round(min(xs))),
                "x1": int(round(max(xs))),
                "h": int(round(max(ys) - min(ys))),
                "score": round(float(s), 3),
                "text": str(t).strip(),
            })
    # 阅读顺序：同行的按 x 排序（行高容差），不同行按 y
    lines.sort(key=lambda d: (d["y"], d["x0"]))
    # 合并同一行的多个片段（同一水平线、间距小）
    merged = []
    for ln in lines:
        if merged:
            prev = merged[-1]
            same_row = abs(ln["y"] - prev["y"]) <= max(10, int(0.5 * max(ln["h"], prev["h"])))
            if same_row and ln["x0"] - prev["x1"] <= 40:
                prev["text"] = prev["text"] + ln["text"]
                prev["x1"] = max(prev["x1"], ln["x1"])
                prev["score"] = min(prev["score"], ln["score"])
                continue
        merged.append(dict(ln))
    return merged


def parse_page_ranges(spec, n):
    """'1-10,15' -> 排序后的 0-based 索引列表；空 -> 全部。"""
    if not spec:
        return list(range(n))
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a) - 1, int(b)))
        else:
            out.append(int(part) - 1)
    return [i for i in out if 0 <= i < n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True, help="扫描 PDF 路径")
    ap.add_argument("--tag", required=True, help="输出子目录名/书标识")
    ap.add_argument("--work", default="", help="工作目录（默认 .tmp/politics_work/<tag>）")
    ap.add_argument("--dpi", type=int, default=140)
    ap.add_argument("--pages", default="", help="页码范围，如 1-10,15（默认全部）")
    ap.add_argument("--device", default="gpu", choices=["gpu", "cpu"])
    ap.add_argument("--force", action="store_true", help="重跑已完成页")
    args = ap.parse_args()

    import pymupdf

    work = args.work or os.path.join(ROOT, ".tmp", "politics_work", args.tag)
    img_dir = os.path.join(work, "img")
    pg_dir = os.path.join(work, "pages")
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(pg_dir, exist_ok=True)

    doc = pymupdf.open(args.pdf)
    n = doc.page_count
    todo = parse_page_ranges(args.pages, n)
    print("[polocr] %s pages=%d todo=%d -> %s" % (args.tag, n, len(todo), work), flush=True)

    ocr = load_ocr(args.device)
    t_all = time.time()
    done = 0
    for i in todo:
        pg = i + 1
        pj = os.path.join(pg_dir, "p%04d.json" % pg)
        if os.path.exists(pj) and not args.force:
            continue
        t0 = time.time()
        png = os.path.join(img_dir, "p%04d.png" % pg)
        pix = doc[i].get_pixmap(dpi=args.dpi)
        pix.save(png)
        try:
            lines = ocr_page(ocr, png)
        except Exception as e:
            print("[polocr] page %d OCR 失败: %r" % (pg, e), flush=True)
            continue
        rec = {"page": pg, "w": pix.width, "h": pix.height, "lines": lines}
        with open(pj, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=0)
        done += 1
        # 合并视图（每页一行，供 grep/下游读取）
        with open(os.path.join(work, "pages.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        low = sum(1 for ln in lines if ln["score"] < 0.9)
        print("[polocr] p%03d/%d lines=%d low=%d %.1fs" % (pg, n, len(lines), low, time.time() - t0), flush=True)

    print("[polocr] done=%d elapsed=%.1fs" % (done, time.time() - t_all), flush=True)


if __name__ == "__main__":
    main()
