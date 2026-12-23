# -*- coding: utf-8 -*-
"""把评测样张拼成带标签的联系表（2x2/张），供人工核对题号/版面。"""
import json
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, ".tmp", "bench", "sheets")
os.makedirs(OUT, exist_ok=True)

manifest = json.load(open(os.path.join(ROOT, "docs", "ocr-bench", "sample-manifest.json"), encoding="utf-8"))
sel = sys.argv[1] if len(sys.argv) > 1 else "all"
if sel == "q":
    manifest = [m for m in manifest if m["kind"] == "题干"]
elif sel == "a":
    manifest = [m for m in manifest if m["kind"] == "答案"]

COLS, ROWS = 2, 2
TW = 760  # 单页显示宽


def main():
    n = len(manifest)
    for s in range(0, n, COLS * ROWS):
        chunk = manifest[s:s + COLS * ROWS]
        ims = []
        for m in chunk:
            im = Image.open(m["img"]).convert("RGB")
            th = int(im.height * TW / im.width)
            ims.append((m["tag"], im.resize((TW, th), Image.LANCZOS)))
        row_h = [max(im.height for _, im in ims[r * COLS:(r + 1) * COLS]) for r in range((len(ims) + COLS - 1) // COLS)]
        W, H = TW * COLS, sum(row_h) + 0
        sheet = Image.new("RGB", (W, H), "white")
        dr = ImageDraw.Draw(sheet)
        y = 0
        for r in range((len(ims) + COLS - 1) // COLS):
            for c in range(COLS):
                k = r * COLS + c
                if k >= len(ims):
                    break
                tag, im = ims[k]
                x = c * TW
                sheet.paste(im, (x, y))
                dr.rectangle([x, y, x + 290, y + 22], fill=(255, 235, 0))
                dr.text((x + 4, y + 4), tag, fill=(200, 0, 0))
            y += row_h[r]
        out = os.path.join(OUT, f"{sel}_{s // (COLS * ROWS) + 1}.jpg")
        sheet.save(out, quality=82)
        print(out, sheet.size)


if __name__ == "__main__":
    main()
