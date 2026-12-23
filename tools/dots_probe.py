# -*- coding: utf-8 -*-
"""dots.ocr 本地推理探针：单页图片 -> 布局 JSON + Markdown。

用法（用 .venv-dots 的 python 运行）:
    .venv-dots/Scripts/python.exe tools/dots_probe.py IMG [OUT_PREFIX]
"""
import json
import os
import sys
import time

import types

import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoProcessor
from qwen_vl_utils import process_vision_info

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, ".cache", "dots_ocr", "DotsOCR")

PROMPT_LAYOUT = """Please output the layout information from the PDF image, including each layout element's bbox, its category, and the corresponding text content within the bbox.

1. Bbox format: [x1, y1, x2, y2]

2. Layout Categories: The possible categories are ['Caption', 'Footnote', 'Formula', 'List-item', 'Page-footer', 'Page-header', 'Picture', 'Section-header', 'Table', 'Text', 'Title'].

3. Text Extraction & Formatting Rules:
    - Picture: For the 'Picture' category, the text field should be omitted.
    - Formula: Format its text as LaTeX.
    - Table: Format its text as HTML.
    - All Others (Text, Title, etc.): Format their text as Markdown.

4. Constraints:
    - The output text must be the original text from the image, with no translation.
    - All layout elements must be sorted according to human reading order.

5. Final Output: The entire output must be a single JSON object.
"""

CAT_TO_MD = {
    "Title": "##",
    "Section-header": "###",
    "Page-header": "",
    "Page-footer": "",
    "Caption": "",
    "Footnote": "",
    "List-item": "-",
    "Text": "",
    "Formula": "",
    "Picture": "",
    "Table": "",
}


def _sdpa_forward_no_mask(self, hidden_states, cu_seqlens, rotary_pos_emb=None):
    """单图场景下直接用 SDPA（无 mask），走显存高效 kernel。

    原版 VisionSdpaAttention 会建 [1, seq, seq] 布尔 mask，4 万 token 时高达 1.7GB/层；
    单图时 cu_seqlens=[0, seq] 全注意力，mask 等价于 None。
    """
    mod = sys.modules[type(self).__module__]
    seq_length = hidden_states.shape[0]
    q, k, v = (
        self.qkv(hidden_states)
        .reshape(seq_length, 3, self.num_heads, -1)
        .permute(1, 0, 2, 3)
        .unbind(0)
    )
    q = mod.apply_rotary_pos_emb_vision(q.unsqueeze(0), rotary_pos_emb).squeeze(0)
    k = mod.apply_rotary_pos_emb_vision(k.unsqueeze(0), rotary_pos_emb).squeeze(0)
    q = q.transpose(0, 1).unsqueeze(0)
    k = k.transpose(0, 1).unsqueeze(0)
    v = v.transpose(0, 1).unsqueeze(0)
    from torch.nn.attention import SDPBackend, sdpa_kernel

    with sdpa_kernel([SDPBackend.EFFICIENT_ATTENTION, SDPBackend.FLASH_ATTENTION, SDPBackend.MATH]):
        out = F.scaled_dot_product_attention(q, k, v, dropout_p=0.0, is_causal=False)
    out = out.squeeze(0).transpose(0, 1).reshape(seq_length, -1)
    return self.proj(out)


def patch_vision_attention(model):
    n = 0
    for blk in model.vision_tower.blocks:
        if type(blk.attn).__name__ == "VisionSdpaAttention":
            blk.attn.forward = types.MethodType(_sdpa_forward_no_mask, blk.attn)
            n += 1
    print(f"[dots] patched {n} vision attention blocks to mask-free SDPA", flush=True)


def load_model():
    t0 = time.time()
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_DIR,
        attn_implementation="sdpa",
        torch_dtype=torch.bfloat16,
        device_map="cuda:0",
        trust_remote_code=True,
    )
    processor = AutoProcessor.from_pretrained(MODEL_DIR, trust_remote_code=True)
    patch_vision_attention(model)
    print(f"[dots] model loaded in {time.time() - t0:.1f}s", flush=True)
    return model, processor


def _as_stopping(processor, prompt_len):
    """生成中途早停：一旦输出满足与 ocr_qa.degenerate_reason 相同的退化条件就停，
    避免 6144 token 全跑完才判失败（每 32 步检查一次）。"""
    from transformers import StoppingCriteria, StoppingCriteriaList
    import ocr_qa

    class _Stop(StoppingCriteria):
        def __init__(self):
            self.step = 0

        def __call__(self, input_ids, scores, **kwargs):
            self.step += 1
            if self.step % 32 or input_ids.shape[1] - prompt_len < 160:
                return False
            new = input_ids[0][prompt_len:]
            txt = processor.decode(new, skip_special_tokens=True, clean_up_tokenization_spaces=False)
            if len(txt) > 12000:
                return True
            rep, _ = ocr_qa._max_repeat(txt)
            return rep >= 25

    return StoppingCriteriaList([_Stop()])


def run_page(model, processor, image_path, prompt=PROMPT_LAYOUT, max_new_tokens=8192, stop_on_degenerate=False):
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": image_path},
                {"type": "text", "text": prompt},
            ],
        }
    ]
    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    image_inputs, video_inputs = process_vision_info(messages)
    inputs = processor(
        text=[text], images=image_inputs, videos=video_inputs, padding=True, return_tensors="pt"
    )
    inputs = inputs.to("cuda")
    t0 = time.time()
    gen_kw = {}
    if stop_on_degenerate:
        gen_kw["stopping_criteria"] = _as_stopping(processor, inputs.input_ids.shape[1])
    with torch.inference_mode():
        generated_ids = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False, **gen_kw)
    trimmed = [out[len(inp):] for inp, out in zip(inputs.input_ids, generated_ids)]
    out = processor.batch_decode(trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]
    return out, time.time() - t0


def strip_code_fence(s):
    s = s.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        if s.rstrip().endswith("```"):
            s = s.rstrip()[:-3]
    return s.strip()


def parse_layout(raw):
    s = strip_code_fence(raw)
    # 有时前后有说明文字，截取最外层 JSON 对象
    if not s.startswith("{") and not s.startswith("["):
        i = min([x for x in (s.find("{"), s.find("[")) if x >= 0] or [-1])
        if i >= 0:
            s = s[i:]
    if s.endswith("]") or s.endswith("}"):
        pass
    try:
        data = json.loads(s)
    except Exception:
        # 截到最后一个闭合括号
        for end in range(len(s), 0, -1):
            if s[end - 1] in "]}":
                try:
                    data = json.loads(s[:end])
                    break
                except Exception:
                    continue
        else:
            raise
    if isinstance(data, dict):
        data = [data]
    return data


def layout_to_markdown(items):
    parts = []
    for it in items:
        cat = (it.get("category") or it.get("label") or "Text").strip()
        txt = (it.get("text") or "").strip()
        if not txt:
            continue
        if cat == "Formula":
            if not (txt.startswith("$$") or txt.startswith("$")):
                txt = f"$$\n{txt}\n$$"
        elif cat == "Table":
            pass
        elif cat == "Title":
            txt = txt if txt.lstrip().startswith("#") else f"## {txt}"
        elif cat == "Section-header":
            txt = txt if txt.lstrip().startswith("#") else f"### {txt}"
        elif cat == "List-item":
            txt = f"- {txt}"
        parts.append(txt)
    return "\n\n".join(parts) + "\n"


def main():
    img = sys.argv[1]
    out_prefix = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(img)[0]
    prompt = PROMPT_LAYOUT
    if len(sys.argv) > 3 and sys.argv[3] == "ocr":
        prompt = "Extract ALL text from the image, in human reading order. Format formulas as LaTeX and tables as HTML. Output plain Markdown, no explanation."
    model, processor = load_model()
    raw, dt = run_page(model, processor, img, prompt=prompt)
    print(f"[dots] {os.path.basename(img)} inferred in {dt:.1f}s, raw chars={len(raw)}", flush=True)
    base = out_prefix
    with open(base + ".raw.txt", "w", encoding="utf-8") as f:
        f.write(raw)
    try:
        items = parse_layout(raw)
        with open(base + ".json", "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=1)
        md = layout_to_markdown(items)
        with open(base + ".md", "w", encoding="utf-8") as f:
            f.write(md)
        print(f"[dots] parsed {len(items)} layout items -> {base}.json / .md", flush=True)
    except Exception as e:
        print(f"[dots] JSON parse failed: {e!r}; raw saved to {base}.raw.txt", flush=True)


if __name__ == "__main__":
    main()
