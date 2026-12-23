# -*- coding: utf-8 -*-
"""PaddleOCR PP-StructureV3 本地批量探针：图片 -> Markdown + 计时。

用法（用 .venv-paddle 的 python 运行）:
    .venv-paddle/Scripts/python.exe tools/paddle_probe.py OUT_DIR IMG [IMG ...]
"""
import json
import os
import sys
import time

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault(
    "PADDLE_PDX_CACHE_HOME",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".cache", "paddlex"),
)

from paddleocr import PPStructureV3  # noqa: E402


def main():
    out_dir = sys.argv[1]
    imgs = sys.argv[2:]
    os.makedirs(out_dir, exist_ok=True)
    t0 = time.time()
    pipe = PPStructureV3(device="gpu:0")
    init_s = round(time.time() - t0, 1)
    print(f"[paddle] pipeline init {init_s}s", flush=True)
    stats = {"init_s": init_s, "pages": []}
    for img in imgs:
        tag = os.path.splitext(os.path.basename(img))[0]
        t1 = time.time()
        res = list(pipe.predict(img))
        dt = time.time() - t1
        r = res[0]
        md = r.markdown
        txt = md.get("markdown_texts", "") if isinstance(md, dict) else str(md)
        with open(os.path.join(out_dir, tag + ".md"), "w", encoding="utf-8") as f:
            f.write(txt)
        stats["pages"].append({"tag": tag, "seconds": round(dt, 1), "chars": len(txt)})
        print(f"[paddle] {tag} {dt:.1f}s chars={len(txt)}", flush=True)
    with open(os.path.join(out_dir, "_timing.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    print("[paddle] done", json.dumps(stats, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
