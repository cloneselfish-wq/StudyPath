# -*- coding: utf-8 -*-
"""渲染单个 PDF 页到 PNG（按主扫描图原始像素宽度），默认 python 运行（带 pymupdf）。

用法: python tools/render_page.py <pdf> <page_1based> <out.png>
输出: 一行 JSON {"img":..., "w":..., "h":...}
"""
import json
import os
import sys

import pymupdf


def render(pdf, pg, out_png):
    doc = pymupdf.open(pdf)
    page = doc[pg - 1]
    zoom = 2.0
    imgs = page.get_images(full=True)
    if imgs:
        xref, w = imgs[0][0], imgs[0][2]
        rects = page.get_image_rects(xref)
        if rects and rects[0].width:
            zoom = w / rects[0].width
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    pix.save(out_png)
    doc.close()
    return {"img": out_png, "w": pix.width, "h": pix.height}


if __name__ == "__main__":
    pdf, pg, out_png = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    print(json.dumps(render(pdf, pg, out_png), ensure_ascii=False))
