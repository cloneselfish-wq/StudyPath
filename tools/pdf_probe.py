#!/usr/bin/env python3
"""PDF 题库体检探针（StudyPath / P0）

用法:
    python tools/pdf_probe.py <pdf> [<pdf> ...] [--json out.json]

每个 PDF 输出:
  - 页数 / 体积 / 元数据（creator、producer）
  - 文本层：有字符的页数、总字符数、字符数分位
  - 图像：每页图片数分布、像素尺寸、滤波（是否 JPEG 扫描）
  - DPI 估算：图像宽度 px / 页面宽度 inch
  - 判定：text_layer（有文本层）/ scanned（纯扫描）/ mixed（混合）
"""
import sys, os, json, argparse
import statistics as st

import pymupdf

MATH_CHARS = set("∫∬∭∮∑∏√∞≤≥≠≈≡∈∉⊂⊃⊆⊇∪∩∅∀∃∂∇±×÷°∠⊥∥αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ→←↔⇒⇔")


def probe(path: str) -> dict:
    d = pymupdf.open(path)
    pages = d.page_count
    chars, img_counts, img_dims, filters = [], [], [], {}
    math_hits = 0
    page_dpis = []          # 每页主图的有效 DPI（图像宽 px / 图像摆放宽度 inch）
    page_main = []          # 每页主图的像素尺寸
    for page in d:
        t = page.get_text("text") or ""
        chars.append(len(t.strip()))
        math_hits += sum(1 for ch in t if ch in MATH_CHARS)
        imgs = page.get_images(full=True)
        img_counts.append(len(imgs))
        page_area = page.rect.width * page.rect.height
        best_cov, best_dpi, best_dim = 0.0, None, None
        for im in imgs:
            xref, _smask, w, h, _bpc, _cs, _alt, _nm, flt, _ref = im
            img_dims.append((w, h))
            filters[flt] = filters.get(flt, 0) + 1
            for r in page.get_image_rects(xref):
                if not r.width or not r.height:
                    continue
                cov = (r.width * r.height) / page_area if page_area else 0
                if cov > best_cov:
                    best_cov, best_dpi, best_dim = cov, w / (r.width / 72), (w, h)
        if best_dpi:
            page_dpis.append(best_dpi)
            page_main.append(best_dim)

    text_pages = sum(1 for c in chars if c > 20)
    padded = chars + [0] * (pages - len(chars))
    mean_c = sum(padded) / pages if pages else 0
    if text_pages / max(pages, 1) < 0.05:
        verdict = "scanned"          # 无文本层，纯扫描图像
    elif mean_c < 80:
        verdict = "mixed"            # 疑似 OCR 残余 / 混合
    else:
        verdict = "text_layer"

    # 图像分辨率 → 每页主图有效 DPI 的中位数
    dpi_est = round(st.median(page_dpis)) if page_dpis else None

    meta = {k: v for k, v in (d.metadata or {}).items()
            if v and k in ("creator", "producer", "title", "format", "creationDate", "modDate")}
    toc = d.get_toc(simple=True) or []
    d.close()

    return {
        "file": os.path.basename(path),
        "size_mb": round(os.path.getsize(path) / 1e6, 1),
        "pages": pages,
        "verdict": verdict,
        "text_layer": {
            "pages_with_text": text_pages,
            "total_chars": sum(chars),
            "chars_mean": round(mean_c, 1),
            "math_chars": math_hits,
        },
        "images": {
            "per_page": {str(k): img_counts.count(k) for k in sorted(set(img_counts))},
            "px_median": [int(st.median(w for w, _ in page_main)), int(st.median(h for _, h in page_main))] if page_main else None,
            "dpi_est": dpi_est,
            "filters": filters,
        },
        "metadata": meta,
        "toc": toc[:10],
        "toc_count": len(toc),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--json", dest="json_out", default=None)
    a = ap.parse_args()
    out = []
    for p in a.pdfs:
        try:
            out.append(probe(p))
        except Exception as e:  # 损坏/加密/超大文件不拖垮整批
            out.append({"file": os.path.basename(p), "path": p, "error": str(e)})

    for r in out:
        if "error" in r:
            print(f"== {r['file']}\n   ERROR: {r['error']}")
            continue
        tl, im = r["text_layer"], r["images"]
        print(f"== {r['file']}")
        print(f"   pages={r['pages']} size={r['size_mb']}MB verdict={r['verdict']}")
        print(f"   text: pages_with_text={tl['pages_with_text']} total_chars={tl['total_chars']} mean={tl['chars_mean']} math={tl['math_chars']}")
        print(f"   images: per_page={im['per_page']} median_px={im['px_median']} dpi~{im['dpi_est']} filters={im['filters']}")
        print(f"   meta: {r['metadata']} toc_count={r['toc_count']} {r['toc'][:3]}")

    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print("saved ->", a.json_out)


if __name__ == "__main__":
    main()
