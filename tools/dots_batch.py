# -*- coding: utf-8 -*-
"""dots.ocr 批量推理：模型只加载一次，按 manifest 逐页跑并落盘。

用法（.venv-dots）:
    .venv-dots/Scripts/python.exe tools/dots_batch.py <out_dir> <manifest.json>
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dots_probe as dp  # noqa: E402


def main():
    out_dir = sys.argv[1]
    manifest_path = sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    # 整页布局输出通常 <1500 token；个别页会退化复读，封顶 3072 防止单页拖死（约 2min 上限）
    max_new = int(os.environ.get("DOTS_MAX_NEW", "3072"))
    model, processor = dp.load_model()
    stats = {"pages": []}
    t_all = time.time()
    for i, m in enumerate(manifest, 1):
        tag = m["tag"]
        out_md = os.path.join(out_dir, tag + ".md")
        if os.path.exists(out_md) and os.path.exists(os.path.join(out_dir, tag + ".json")):
            print(f"[{i}/{len(manifest)}] skip {tag}", flush=True)
            continue
        t0 = time.time()
        try:
            raw, dt = dp.run_page(model, processor, m["img"], max_new_tokens=max_new)
            with open(os.path.join(out_dir, tag + ".raw.txt"), "w", encoding="utf-8") as f:
                f.write(raw)
            items = dp.parse_layout(raw)
            md = dp.layout_to_markdown(items)
            notes = {"len_raw": len(raw)}
            if len(raw) > 12000:
                notes["flag"] = "long_output"
            with open(os.path.join(out_dir, tag + ".raw.txt"), "w", encoding="utf-8") as f:
                f.write(raw)
            with open(os.path.join(out_dir, tag + ".json"), "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=1)
            with open(out_md, "w", encoding="utf-8") as f:
                f.write(md)
            rec = {"tag": tag, "seconds": round(dt, 1), "items": len(items), "chars": len(md), "ok": True, **notes}
            print(f"[{i}/{len(manifest)}] {tag} {dt:.1f}s items={len(items)} chars={len(md)} raw={len(raw)}", flush=True)
        except Exception as e:  # noqa: BLE001
            rec = {"tag": tag, "seconds": round(time.time() - t0, 1), "ok": False, "error": repr(e)}
            print(f"[{i}/{len(manifest)}] {tag} FAILED {e!r}", flush=True)
        stats["pages"].append(rec)
        with open(os.path.join(out_dir, "_timing.json"), "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=1)
    print(f"[dots] batch done {len(manifest)} pages in {time.time() - t_all:.0f}s", flush=True)


if __name__ == "__main__":
    main()
