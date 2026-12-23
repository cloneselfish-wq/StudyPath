# -*- coding: utf-8 -*-
"""抽样：数学一(660 三册) + 408(王道四本) 各 10 页题干 + 10 页答案，
按原始扫描分辨率渲染 PNG，输出 manifest。"""
import json
import os
import random
import warnings

import pymupdf

warnings.filterwarnings("ignore")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, ".tmp", "bench", "pages")
os.makedirs(OUT, exist_ok=True)

# 素材目录：版权教材 PDF 请放本地，通过环境变量指定，不要提交到仓库。
MATH_DIR = os.environ.get("STUDYPATH_MATH_DIR", "materials/math/")
T408_DIR = os.environ.get("STUDYPATH_408_DIR", "materials/408/")
if not MATH_DIR.endswith(("/", "\\")):
    MATH_DIR += "/"
if not T408_DIR.endswith(("/", "\\")):
    T408_DIR += "/"

# 660 三册：题干页 / 分隔页 / 答案页
MATH = {
    "gs": ("《基础过关660》-高数篇.pdf", list(range(1, 136)), list(range(137, 274))),
    "xd": ("《基础过关660》-线代篇.pdf", list(range(1, 56)), list(range(57, 108))),
    "gl": ("《基础过关660》-概率篇.pdf", list(range(1, 55)), list(range(56, 105))),
}

T408 = {
    "ds": "2026数据结构_带书签.pdf",
    "os": "2026操作系统_带书签.pdf",
    "co": "2026计算机组成原理_带书签.pdf",
    "cn": "2026计算机网络_带书签.pdf",
}


def ranges_from_toc(toc):
    """返回 [(q_pages, a_pages)] 每节题干/答案页区间（不含其它小节）。"""
    ents = sorted([(pg, lvl, t.strip()) for lvl, t, pg in toc if lvl == 3 and pg])
    out = []
    for i, (pg, lvl, t) in enumerate(ents):
        if "答案与解析" in t:
            nxt = ents[i + 1][0] if i + 1 < len(ents) else None
            a_pages = [p for p in range(pg, (nxt or pg + 1))]
            # 找同节题干入口
            q_pages = []
            for j in range(i - 1, -1, -1):
                pass
            prev = ents[i - 1] if i > 0 else None
            if prev and ("题精选" in prev[2]):
                q_pages = list(range(prev[0], pg))
            out.append((q_pages, a_pages))
    return out


def pick(pages_by_book, n, seed):
    rnd = random.Random(seed)
    books = list(pages_by_book)
    # 轮转分配，保证每本覆盖
    chosen = []
    k = 0
    while len(chosen) < n:
        b = books[k % len(books)]
        pool = [p for p in pages_by_book[b] if p not in [c[1] for c in chosen if c[0] == b]]
        if not pool:
            k += 1
            continue
        chosen.append((b, rnd.choice(pool)))
        k += 1
    # 按书分组排序
    order = {b: i for i, b in enumerate(books)}
    chosen.sort(key=lambda x: (order[x[0]], x[1]))
    return chosen


def render(doc, pg, tag):
    page = doc[pg - 1]
    # 以主扫描图像素宽度为准
    zoom = 2.0
    imgs = page.get_images(full=True)
    if imgs:
        xref, w = imgs[0][0], imgs[0][2]
        rects = page.get_image_rects(xref)
        if rects and rects[0].width:
            zoom = w / rects[0].width
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    path = os.path.join(OUT, tag + ".png")
    pix.save(path)
    return path, pix.width, pix.height


def main():
    manifest = []

    # 数学：三册轮转 10 题干 + 10 答案
    mat_q = {k: v[1] for k, v in MATH.items()}
    mat_a = {k: v[2] for k, v in MATH.items()}
    docs = {k: pymupdf.open(MATH_DIR + v[0]) for k, v in MATH.items()}
    for kind, pools, seed in (("q", mat_q, 121), ("a", mat_a, 122)):
        for i, (b, pg) in enumerate(pick(pools, 10, seed), 1):
            tag = f"math_{b}_{kind}{i:02d}_p{pg}"
            path, w, h = render(docs[b], pg, tag)
            manifest.append({
                "tag": tag, "subject": "数学一", "book": b, "kind": "题干" if kind == "q" else "答案",
                "pdf": MATH_DIR + MATH[b][0], "page": pg, "img": path, "w": w, "h": h,
            })
    for d in docs.values():
        d.close()

    # 408：四本轮转 10 题干 + 10 答案
    docs = {}
    q_pools = {k: [] for k in T408}
    a_pools = {k: [] for k in T408}
    for k, fn in T408.items():
        d = pymupdf.open(T408_DIR + fn)
        docs[k] = d
        for qp, ap in ranges_from_toc(d.get_toc(simple=True)):
            q_pools[k].extend(qp)
            a_pools[k].extend(ap)
    for kind, pools, seed in (("q", q_pools, 221), ("a", a_pools, 222)):
        for i, (b, pg) in enumerate(pick(pools, 10, seed), 1):
            tag = f"408_{b}_{kind}{i:02d}_p{pg}"
            path, w, h = render(docs[b], pg, tag)
            manifest.append({
                "tag": tag, "subject": "408", "book": b, "kind": "题干" if kind == "q" else "答案",
                "pdf": T408_DIR + T408[b], "page": pg, "img": path, "w": w, "h": h,
            })
    for d in docs.values():
        d.close()

    out = os.path.join(ROOT, "docs", "ocr-bench", "sample-manifest.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print("pages:", len(manifest))
    for m in manifest:
        print(f"  {m['tag']:28s} {m['w']}x{m['h']}")


if __name__ == "__main__":
    main()
