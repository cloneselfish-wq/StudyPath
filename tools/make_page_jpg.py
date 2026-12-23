# -*- coding: utf-8 -*-
"""把 ocr/work/<book>/pages/<tag>.png 压成适合移动端加载的 JPEG。

输出: data/pages/<book>/pages/<tag>.jpg（与 DB relpath 同构，仅扩展名不同）
用法: .venv-ocr/Scripts/python.exe tools/make_page_jpg.py [--books 660_gs,408_ds] [--width 1500] [--quality 80]
"""
import argparse
import glob
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from PIL import Image

Image.MAX_IMAGE_PIXELS = None


def conv(job):
    src, dst, width, quality = job
    try:
        if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
            return (dst, -1, -1)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        im = Image.open(src)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGB")
        elif im.mode != "RGB":
            im = im.convert("RGB")
        w, h = im.size
        if w > width:
            nh = int(round(h * width / w))
            im = im.resize((width, nh), Image.LANCZOS)
        tmp = dst + ".tmp"
        im.save(tmp, "JPEG", quality=quality, optimize=True, progressive=True)
        os.replace(tmp, dst)
        return (dst, os.path.getsize(dst), 0)
    except Exception as e:  # noqa
        return (dst, -1, str(e))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="ocr/work")
    ap.add_argument("--out", default="data/pages")
    ap.add_argument("--books", default="")
    ap.add_argument("--width", type=int, default=1500)
    ap.add_argument("--quality", type=int, default=80)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    books = [b for b in args.books.split(",") if b] or [
        os.path.basename(os.path.dirname(os.path.dirname(p)))
        for p in sorted(glob.glob(os.path.join(args.work, "*", "pages")))
    ]
    jobs = []
    for b in books:
        for src in sorted(glob.glob(os.path.join(args.work, b, "pages", "*.png"))):
            tag = os.path.splitext(os.path.basename(src))[0]
            dst = os.path.join(args.out, b, "pages", tag + ".jpg")
            jobs.append((src, dst, args.width, args.quality))
    t0 = time.time()
    total = 0
    done = 0
    errs = 0
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for dst, size, err in ex.map(conv, jobs, chunksize=4):
            if err == -1:
                done += 1
                continue
            if size < 0:
                errs += 1
                print("[jpg] ERROR", dst, err, flush=True)
                continue
            done += 1
            total += size
    print("[jpg] books=%d pages=%d errors=%d bytes=%.1fMB in %.1fs" % (
        len(books), done, errs, total / 1048576.0, time.time() - t0))


if __name__ == "__main__":
    main()
