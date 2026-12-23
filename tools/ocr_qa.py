# -*- coding: utf-8 -*-
"""OCR 质检公共函数（纯标准库，任何 Python 都能 import）：
- 退化循环判定（raw 文本级别）
- LaTeX 归一化 / 公式段抽取 / 文本比对
- 半页重试合并去重
"""
import re
from difflib import SequenceMatcher

# ---------------------------------------------------------------- 退化循环

def _max_repeat(raw, size=24):
    s = re.sub(r"\s+", "", raw)
    if len(s) < size * 3:
        return 0, ""
    seen = {}
    step = max(1, size // 3)
    for i in range(0, len(s) - size, step):
        k = s[i:i + size]
        seen[k] = seen.get(k, 0) + 1
    k = max(seen, key=seen.get)
    return seen[k], k


def degenerate_reason(raw, max_len=12000, repeat_thr=25):
    """返回 None 或原因字符串。

    实测标定（40 页基准）：正常页 raw 最长 6379 字、任意 24 字片段最多重复 9 次
    （JSON 结构骨架）；退化页 239–506 次 + 长度 7665–9288。阈值取 25 / 12000。
    """
    if len(raw) > max_len:
        return "too_long(%d)" % len(raw)
    rep, k = _max_repeat(raw)
    if rep >= repeat_thr:
        return "repeat_loop(x%d:%s)" % (rep, k[:16])
    return None


# ---------------------------------------------------------------- LaTeX 归一

_TEX_SIMPLIFY = [
    (r"\\(left|right|big|Big|bigg|Bigg|bigl|bigr|Bigl|Bigr)\b", ""),
    (r"\\(displaystyle|textstyle|limits|nolimits)\b", ""),
    (r"\\[dq]?quad\b", ""),
    (r"\\[,;:!]", ""),
    (r"\\ ", ""),
    (r"\\hspace\*?\{[^{}]*\}", ""),   # 填空横线宽度（2cm/2.5cm/3cm）是排版噪声，不是内容
    (r"\\phantom\{[^{}]*\}", ""),
    (r"\\(dfrac|tfrac|cfrac)\b", r"\\frac"),
    (r"\\leq\b", r"\\le"),
    (r"\\geq\b", r"\\ge"),
    (r"\\neq\b", r"\\ne"),
    (r"\\rightarrow\b", r"\\to"),
    (r"\\leftarrow\b", r"\\gets"),
    (r"\\lt\b", "<"),
    (r"\\gt\b", ">"),
    (r"\\mid\b", "|"),
    (r"\\cdot\b", r"\\cdot"),
    (r"\\cdots\b", r"\\dots"),   # 省略号写法：\cdots / \ldots / \dots 视为同一内容（2026-12-22 p0037 误报）
    (r"\\ldots\b", r"\\dots"),
    (r"\\%", "%"),
]


_CIRCLED = {"①": "1", "②": "2", "③": "3", "④": "4", "⑤": "5", "⑥": "6", "⑦": "7", "⑧": "8", "⑨": "9", "⑩": "10",
            "⑪": "11", "⑫": "12", "⑬": "13", "⑭": "14", "⑮": "15", "⑯": "16", "⑰": "17", "⑱": "18", "⑲": "19", "⑳": "20"}
_SUB = {ord(c): str(i) for i, c in enumerate("₀₁₂₃₄₅₆₇₈₉")}
_SUP = {ord(c): str(i) for i, c in enumerate("⁰¹²³⁴⁵⁶⁷⁸⁹")}
_FULLWIDTH = str.maketrans("，。；：（）！？、", ",.;:()!?,")

# Unicode 希腊字母/数学符号 → LaTeX 命令（dots 整页与裁剪件常一边写 Unicode 一边写命令）
_UNI_TEX = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\varepsilon", "ζ": r"\zeta",
    "η": r"\eta", "θ": r"\theta", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu",
    "ξ": r"\xi", "π": r"\pi", "ρ": r"\rho", "σ": r"\sigma", "τ": r"\tau", "υ": r"\upsilon",
    "φ": r"\varphi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda", "Ξ": r"\Xi", "Π": r"\Pi",
    "Σ": r"\Sigma", "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
    "−": "-", "－": "-", "﹣": "-", "≤": r"\le", "≥": r"\ge", "≠": r"\ne", "→": r"\to",
    "∞": r"\infty", "×": r"\times", "·": r"\cdot", "±": r"\pm", "∈": r"\in", "∉": r"\notin",
    "⊂": r"\subset", "⊆": r"\subseteq", "∪": r"\cup", "∩": r"\cap", "∑": r"\sum", "∫": r"\int",
    "∼": r"\sim", "≈": r"\approx", "⇒": r"\Rightarrow", "⇔": r"\Leftrightarrow",
    "∂": r"\partial", "∇": r"\nabla", "∅": r"\emptyset", "∴": r"\therefore", "∵": r"\because",
}

# 分式展开：\frac{A}{B} → A/B（单 token 不加括号，复合内容加括号防止优先级歧义）。
# 只用于比对归一化，不写回存档文本。
def _flat_frac(s):
    def _f(m):
        a, b = m.group(1), m.group(2)
        pa = a if re.fullmatch(r"[A-Za-z0-9.]+", a) else "(%s)" % a
        pb = b if re.fullmatch(r"[A-Za-z0-9.]+", b) else "(%s)" % b
        return pa + "/" + pb
    for _ in range(5):
        s2 = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", _f, s)
        if s2 == s:
            break
        s = s2
    return s


def _pre_tex(s):
    """公式/文本统一前置归一：全角标点、圈号、Unicode 上下标、HTML sub/sup。"""
    s = s.translate(_FULLWIDTH)
    for k, v in _CIRCLED.items():
        s = s.replace(k, " " + v + " ")
    s = re.sub(r"\\textcircled\{(\d+)\}", r" \1 ", s)
    s = re.sub(r"([₀-₉]+)", lambda m: "_" + m.group(1).translate(_SUB), s)
    s = re.sub(r"([⁰-⁹]+)", lambda m: "^" + m.group(1).translate(_SUP), s)
    s = re.sub(r"<sub>(.*?)</sub>", r"_\1", s, flags=re.S)
    s = re.sub(r"<sup>(.*?)</sup>", r"^\1", s, flags=re.S)
    s = s.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return s


def norm_tex(s):
    """LaTeX 片段/整段文本归一化：去空白/装饰命令/尾标点，保留结构（上下标、分式、括号、文本）。

    只用于「整页识别 vs 裁剪重跑」的比对，不写回存档文本。
    2026-12-22 扩展（660_gs 前 191 页 502 处不一致复盘，离线消掉 58 处纯写法差异）：
    - Unicode 希腊字母/运算符 → LaTeX 命令（α vs \\alpha）
    - 对齐环境 aligned/align*/array 等去壳、去 & 与 \\\\ 换行（多行 vs 单行）
    - 分式 \\frac{a}{b} 展开为 a/b（复合内容加括号）
    - \\mathcal/\\mathbb/\\mathbf 等字体包装去壳，\\geqslant→\\ge，varnothing→emptyset，\\prime→'
    - markdown 粗体 ** / 行首列表符 -、*、• 去掉
    """
    s = _pre_tex(s or "")
    s = "".join(_UNI_TEX.get(ch, ch) for ch in s)
    s = s.replace("**", "").replace("$$", " ").replace("$", " ")
    s = s.strip()
    # 填空横线统一成占位符：dots.ocr 整页常写作 "__________"，裁剪重跑会写成
    # \underline{\hspace{2.5cm}} / \underline{\ \ } / \underline{~}（宽度是排版噪声）
    s = re.sub(r"\\underline\s*\{(?:\\hspace\*?\{[^{}]*\}|\\ |~|\\quad|\\qquad|\s)*\}", " _BLANK_ ", s)
    s = re.sub(r"(?:\\?[_＿]){3,}", "_BLANK_", s)
    # 对齐/多行环境去壳（cases 保留：语义结构不同），换行 \\ 与对齐符 & 去掉。
    # 必须放在 _TEX_SIMPLIFY 的 `\ ` 规则之前：否则 "\\ "（换行+空格）会先被吃成单个 "\"
    s = re.sub(r"\\begin\{(aligned|align\*?|gathered|split|eqnarray\*?|array)\}(?:\{[^{}]*\})?", "", s)
    s = re.sub(r"\\end\{(aligned|align\*?|gathered|split|eqnarray\*?|array)\}", "", s)
    s = re.sub(r"\\\\\[[^\]]*\]", "", s)
    s = re.sub(r"\\\\", "", s)
    s = s.replace("&", "")
    for pat, rep in _TEX_SIMPLIFY:
        s = re.sub(pat, rep, s)
    s = re.sub(r"\\geqslant\b", r"\\ge", s)
    s = re.sub(r"\\leqslant\b", r"\\le", s)
    s = re.sub(r"\\implies\b", r"\\Rightarrow", s)
    s = re.sub(r"\\iff\b", r"\\Leftrightarrow", s)
    s = re.sub(r"\\(?:bar|overline)\b", r"\\overline", s)
    s = re.sub(r"\\varnothing\b", r"\\emptyset", s)
    # \text{...} / \mathrm{...} / \operatorname{...} / 字体包装只留内容（中英文标识）
    s = re.sub(r"\\(?:text|mathrm|operatorname|mathbf|mathit|boldsymbol|textrm|mbox|mathsf|mathcal|mathbb|mathfrak|bm)\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\^\{\\prime\}", "'", s)
    s = s.replace("\\prime", "'")
    s = re.sub(r"(?m)^\s*[-*•]\s+", "", s)   # markdown 列表符
    s = _flat_frac(s)
    s = re.sub(r"\s+", "", s)
    # 函数名漏写反斜杠：整页稿 "ln3" / "sinx" 与裁剪件 "\ln 3" / "\sin x" 等价
    s = re.sub(r"(?<![\\A-Za-z])(arcsin|arccos|arctan|sin|cos|tan|cot|sec|c[os]c|sinh|cosh|tanh|ln|log|exp|lim|max|min|sup|inf|det)", r"\\\1", s)
    # x_{1} / x^{2} / x_{12} / x_{\alpha} 与 x_1 / x^2 / x_12 / x_\alpha 等价（收敛上下标花括号）
    s = re.sub(r"([_^])\{([A-Za-z0-9]+|\\[A-Za-z]+)\}", r"\1\2", s)
    # 题号后的点：整页文本块 "3. $...$" 与裁剪件 "3\n$$...$$" 等价
    s = re.sub(r"^(\d{1,3})[.．、]", r"\1", s)
    # 首尾标点 / 空括注噪声
    s = s.strip(".,;:。，；：")
    # 成对定界符差异：\begin{cases}...\end{cases} 与 \cases{...} 不强行等价
    return s


def canon_text(t):
    """整段文本（可含多个 $...$ 与普通文字）的归一化比较键。"""
    return norm_tex(t or "")


def same_review(kind, orig, crop_text, crop_clean=None):
    """公式裁剪复核的判定：'display' = Formula 行间/选项公式；'inline' = 含 $...$ 的文本块。

    crop_clean 是剔除水印噪声行后的裁剪文本（调用方用 ocr_pipeline.NOISE_RE 算好，缺省直接用 crop_text）。
    worker（在线复核）与 ocr_triage（离线重判）共用这一份逻辑，避免两边漂移。
    """
    orig = orig or ""
    crop_text = crop_text or ""
    if crop_clean is None:
        crop_clean = crop_text
    if kind == "display":
        o, c = canon_formula_list(orig), canon_formula_list(crop_text)
        if o or c:
            crop_joined = "".join(c)
            opt = bool(re.match(r"^\s*\([A-D]\)\s*\$", orig))
            # 裁剪图里的选项标签残留："(B)y=..." / "(B)_{y}=..."（模型把选项字母当成下标）
            m = re.match(r"^\(([A-D])\)(?:_\{?([A-Za-z])\}?)?(.*)$", crop_joined)
            if m and opt:
                crop_joined = (m.group(2) or "") + m.group(3)
            if opt:
                # 选项行粗体排版，裁剪重跑常把下标花括号/下划线写得不一样：忽略 {} 与 _，保留 ^
                loose = lambda s: s.replace("{", "").replace("}", "").replace("_", "")  # noqa: E731
                if loose("".join(o)) == loose(crop_joined):
                    return True
            elif "".join(o) == crop_joined:
                return True
        elif canon_text(orig) == canon_text(crop_text):
            return True
        # 分段方式不同（整页一个 $$aligned$$ vs 裁剪件拆成多个 $...$）：回退整块归一化比对
        return canon_text(orig) == canon_text(crop_clean)
    return norm_tex(orig) == norm_tex(crop_clean)


def cjk_only(s):
    return "".join(re.findall(r"[\u4e00-\u9fff]", s or ""))


def text_sim(a, b):
    return round(SequenceMatcher(None, cjk_only(a), cjk_only(b)).ratio(), 3)


# ---------------------------------------------------------------- 公式段

_INLINE_RE = re.compile(r"(?<!\$)\$([^$\n]+)\$(?!\$)")

def has_inline_math(text):
    return bool(_INLINE_RE.search(text or ""))


def inline_formulas(text):
    t = re.sub(r"\$\$[\s\S]*?\$\$", " ", text or "")
    return _INLINE_RE.findall(t)


_FORMULA_SPAN_RE = re.compile(r"\$\$([\s\S]*?)\$\$|(?<!\$)\$([^$\n]+)\$(?!\$)")

def formula_spans(text):
    """按出现顺序返回行间/行内公式内容（不含 $ 定界符）。"""
    return [m.group(1) if m.group(1) is not None else m.group(2) for m in _FORMULA_SPAN_RE.finditer(text or "")]


def canon_formula_list(text):
    """公式段归一化列表（用于 行内/行间 混排时的比对）。"""
    return [norm_tex(x) for x in formula_spans(text) if norm_tex(x)]


# ---------------------------------------------------------------- 半页合并

def _item_key(it):
    return canon_text(it.get("text") or "")


def merge_halves(top_items, bottom_items, offset_y):
    """合并上下半页布局项：下半页 bbox 上移 offset_y；重叠带内同文项只保留 one 份。"""
    merged = []
    top_keys = set()
    for it in top_items:
        merged.append(dict(it))
        top_keys.add(_item_key(it))
    for it in bottom_items:
        b = list(it.get("bbox") or [0, 0, 0, 0])
        b[1] += offset_y
        b[3] += offset_y
        nit = dict(it)
        nit["bbox"] = b
        k = _item_key(nit)
        if k and k in top_keys:
            continue
        merged.append(nit)
    merged.sort(key=lambda x: ((x.get("bbox") or [0, 0, 0, 0])[1], (x.get("bbox") or [0, 0, 0, 0])[0]))
    return merged
