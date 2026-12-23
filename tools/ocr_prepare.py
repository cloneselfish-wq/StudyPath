# -*- coding: utf-8 -*-
"""生成正式 OCR 清单（只写 manifest，不渲染；渲染由 worker 按页即时完成）。

用法（默认 python，需 pymupdf）:
  python tools/ocr_prepare.py --out ocr/work/manifests
产出:
  660.json  数学一《基础过关660》三册（题干页 + 答案页，剔除分隔页）
  408.json  408 王道主教材四本（按书签标注 kind: 题干/答案/正文 + section）
"""
import argparse
import json
import os
import sys

import pymupdf

# 素材目录：版权教材 PDF 请放本地，通过环境变量指定，不要提交到仓库。
MATH_DIR = os.environ.get("STUDYPATH_MATH_DIR", "materials/math/")
T408_DIR = os.environ.get("STUDYPATH_408_DIR", "materials/408/")
if not MATH_DIR.endswith(("/", "\\")):
    MATH_DIR += "/"
if not T408_DIR.endswith(("/", "\\")):
    T408_DIR += "/"

# book -> (文件名, 显示名, 题干页范围, 答案页范围)  —— 页码 1-based，分隔页在 range 外
MATH = {
    "gs": ("《基础过关660》-高数篇.pdf", "660·高数篇", (1, 136), (137, 274)),
    "xd": ("《基础过关660》-线代篇.pdf", "660·线代篇", (1, 56), (57, 108)),
    "gl": ("《基础过关660》-概率篇.pdf", "660·概率篇", (1, 55), (56, 105)),
}
T408 = {
    "ds": ("2026数据结构_带书签.pdf", "王道·数据结构"),
    "co": ("2026计算机组成原理_带书签.pdf", "王道·计算机组成原理"),
    "os": ("2026操作系统_带书签.pdf", "王道·操作系统"),
    "cn": ("2026计算机网络_带书签.pdf", "王道·计算机网络"),
}


def build_math():
    out = []
    for b, (fn, title, (q0, q1), (a0, a1)) in MATH.items():
        pdf = MATH_DIR + fn
        n = pymupdf.open(pdf).page_count
        for kind, (lo, hi) in (("题干", (q0, q1)), ("答案", (a0, a1))):
            for pg in range(lo, min(hi, n + 1)):
                tag = "math_%s_%s_p%04d" % (b, "q" if kind == "题干" else "a", pg)
                out.append({
                    "tag": tag, "subject": "数学一", "book": b, "book_title": title,
                    "kind": kind, "pdf": pdf, "page": pg,
                })
    return out


def build_408():
    out = []
    for b, (fn, title) in T408.items():
        pdf = T408_DIR + fn
        doc = pymupdf.open(pdf)
        toc = sorted([(p, lv, t.strip()) for lv, t, p in doc.get_toc(simple=True) if p], key=lambda x: (x[0], x[1]))
        lvl3 = [(p, t) for p, lv, t in toc if lv == 3]
        chapters = [(p, t) for p, lv, t in toc if lv == 1]
        n = doc.page_count
        doc.close()
        for pg in range(1, n + 1):
            kind, section, chapter = "正文", "", ""
            for p, t in chapters:
                if p <= pg:
                    chapter = t
            for p, t in lvl3:
                if p <= pg:
                    section = t
            if "答案与解析" in section:
                kind = "答案"
            elif "题精选" in section:
                kind = "题干"
            out.append({
                "tag": "408_%s_p%04d" % (b, pg), "subject": "408", "book": b, "book_title": title,
                "kind": kind, "pdf": pdf, "page": pg, "chapter": chapter, "section": section,
            })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ocr", "work", "manifests"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    for name, rows in (("660", build_math()), ("408", build_408())):
        path = os.path.join(args.out, name + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
        by_kind = {}
        for r in rows:
            k = (r["book"], r["kind"])
            by_kind[k] = by_kind.get(k, 0) + 1
        print(name, len(rows), "pages ->", path)
        for (b, k), c in sorted(by_kind.items()):
            print("   %-4s %-4s %4d" % (b, k, c))
        # 按书拆成独立清单（便于按书独立跑批、独立抽检门禁）
        for b in sorted({r["book"] for r in rows}):
            sub = [r for r in rows if r["book"] == b]
            sp = os.path.join(args.out, "%s_%s.json" % (name, b))
            with open(sp, "w", encoding="utf-8") as f:
                json.dump(sub, f, ensure_ascii=False, indent=1)
            print("   -> %s (%d)" % (os.path.basename(sp), len(sub)))


if __name__ == "__main__":
    main()
