# -*- coding: utf-8 -*-
"""Paddle 裁剪件第三意见探针（用 .venv-paddle 的 python 运行）。

对裁剪件图片直接调用单任务模型（不做整页版面分析，避免 PP-StructureV3 在
窄条小图上把公式当图片/复读的问题）：
  - formula: FormulaRecognitionPipeline + PP-FormulaNet_plus-L
  - text   : TextRecognition（PP-OCRv5_server_rec 行识别）

用法:
  .venv-paddle/Scripts/python.exe tools/paddle_arb.py JOBS.json OUT.json [--mode formula|text|auto]

JOBS.json: [{"id": "...", "img": "abs_or_rel_path", "mode": "formula"|"text"}, ...]
输出 OUT.json: {id: {"ok": bool, "text": "...", "seconds": float, "error": "..."}}
"""
import importlib.machinery as _mach
import json
import os
import sys
import time
import types

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault(
    "PADDLE_PDX_CACHE_HOME",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".cache", "paddlex"),
)


def _install_torch_stub():
    """.venv-paddle 没装 torch，但 paddlex 的模型源检查会 import modelscope，
    modelscope 在 import 期用 torch 做类型注解/可用性判断。装一个惰性 stub 让它过。"""
    if "torch" in sys.modules:
        return

    class _Any(type):
        def __getattr__(cls, name):
            if name.startswith("__"):
                raise AttributeError(name)
            v = _Any(name, (object,), {})
            setattr(cls, name, v)
            return v

    class _Mod(types.ModuleType):
        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            v = _Any(name, (object,), {})
            setattr(self, name, v)
            return v

    t = _Mod("torch")
    t.__version__ = "2.0.0"
    t.__spec__ = _mach.ModuleSpec("torch", None)
    t.__path__ = []
    mp = _Mod("torch.multiprocessing")
    mp.__spec__ = _mach.ModuleSpec("torch.multiprocessing", None)
    mp.get_start_method = lambda *a, **k: "spawn"
    mp.set_start_method = lambda *a, **k: None
    t.multiprocessing = mp
    d = _Mod("torch.distributed")
    d.__spec__ = _mach.ModuleSpec("torch.distributed", None)
    d.get_rank = lambda *a, **k: 0
    d.get_world_size = lambda *a, **k: 1
    d.is_available = lambda *a, **k: False
    d.is_initialized = lambda *a, **k: False
    d.init_process_group = lambda *a, **k: None
    d.barrier = lambda *a, **k: None
    d.broadcast = lambda *a, **k: None
    t.distributed = d
    sys.modules.update({"torch": t, "torch.multiprocessing": mp, "torch.distributed": d})


_install_torch_stub()

import paddleocr  # noqa: E402

AVAILABLE = [n for n in dir(paddleocr) if "Recognition" in n or "Formula" in n]


def _res_text(r):
    """从 paddleocr 结果对象里取识别文本。"""
    j = getattr(r, "json", None)
    if j is None:
        j = r if isinstance(r, dict) else getattr(r, "res", r)
    if isinstance(j, str):
        return j
    try:
        j = json.loads(json.dumps(j, ensure_ascii=False, default=str))
    except Exception:  # noqa: BLE001
        pass
    if isinstance(j, dict):
        if isinstance(j.get("res"), dict):
            j = j["res"]
        fl = j.get("formula_res_list")
        if isinstance(fl, list):
            return "\n".join(str(x.get("rec_formula", "")) for x in fl if isinstance(x, dict))
        if isinstance(fl, dict):
            return str(fl.get("rec_formula", ""))
        for k in ("rec_formula", "rec_text", "text"):
            if isinstance(j.get(k), str):
                return j[k]
        rt = j.get("rec_texts")
        if isinstance(rt, list):
            return "\n".join(str(x) for x in rt)
        for k in ("rec_formulas", "formula"):
            if k in j:
                return "\n".join(j[k]) if isinstance(j[k], list) else str(j[k])
        return json.dumps(j, ensure_ascii=False)[:2000]
    return str(j)[:2000]


def main():
    jobs_path, out_path = sys.argv[1], sys.argv[2]
    want_mode = "auto"
    if "--mode" in sys.argv:
        want_mode = sys.argv[sys.argv.index("--mode") + 1]
    jobs = json.load(open(jobs_path, encoding="utf-8"))
    out = {}
    if "--force" not in sys.argv and os.path.exists(out_path):
        try:
            out = json.load(open(out_path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            out = {}
    pipes = {}

    def dump():
        tmp = out_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(tmp, out_path)

    def get_pipe(mode):
        if mode in pipes:
            return pipes[mode]
        if mode == "formula":
            from paddleocr import FormulaRecognitionPipeline
            p = FormulaRecognitionPipeline(
                use_layout_detection=False, use_doc_orientation_classify=False,
                use_doc_unwarping=False, formula_recognition_model_name="PP-FormulaNet_plus-L",
                device="gpu:0")
        else:
            from paddleocr import TextRecognition
            p = TextRecognition(model_name="PP-OCRv5_server_rec", device="gpu:0")
        pipes[mode] = p
        return p

    t_all = time.time()
    n_done = 0
    for j in jobs:
        jid, img = j["id"], j["img"]
        if jid in out and out[jid].get("ok"):
            continue
        mode = j.get("mode", want_mode)
        if mode == "auto":
            mode = "formula"
        rec = {"ok": False, "mode": mode}
        t0 = time.time()
        try:
            p = get_pipe(mode)
            res = list(p.predict(img))
            if not res:
                rec["error"] = "empty_result"
            else:
                rec["text"] = _res_text(res[0])
                rec["ok"] = True
        except Exception as e:  # noqa: BLE001
            rec["error"] = repr(e)[:300]
        rec["seconds"] = round(time.time() - t0, 1)
        out[jid] = rec
        n_done += 1
        if n_done % 5 == 0:
            dump()
        print("[arb] %s (%s) %.1fs %s" % (jid, mode, rec["seconds"], json.dumps(rec.get("text", rec.get("error", ""))[:160], ensure_ascii=False)), flush=True)
    dump()
    print("[arb] done total %.1fs, %d jobs, api=%s" % (time.time() - t_all, len(jobs), AVAILABLE), flush=True)


if __name__ == "__main__":
    main()
