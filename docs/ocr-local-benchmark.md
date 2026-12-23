# 本地开源 OCR 试跑报告（数学 660 + 408 王道）

> 日期：2026-12-21 · 执行：草莓（本机 RTX 4070 Ti Super 16G，无云 API）
> 状态：**首轮试跑完成，组合方案待定稿**。原始输出见 `docs/ocr-samples/`，工具见 `tools/paddle_probe.py`、`tools/dots_probe.py`。

## 一、结论先行

1. **本地开源跑通了，两条路线都能出结果。** PaddleOCR PP-StructureV3（GPU）1.1–8.3 s/页；dots.ocr 1.7B（本地 GPU，bf16）34.8–89.1 s/页。
2. **质量上 dots.ocr 明显更好**：版面 / 题号 / 选项分行 / 公式结构更准，王道页基本不带水印噪声；PaddleOCR 会把公式合并、带噪声词、题号丢失、甚至把填空位识成图片占位。
3. **但 dots.ocr 整页也会漏项 / 改下标**：660 高数 p16 第 7 题把 `e^{ax^3}-1` 识成 `e^x-1`；答案 p150 第 34 题把 `x\to1` 写成 `x\to1^-`（Paddle 这两处反而正确）。**把公式区域裁剪放大 2 倍重跑（4.6s）可纠正第 7 题** → 得出可落地的「整页 + 公式区域放大复核 + 双引擎对照」方案。
4. **建议组合（待拍板）**：dots.ocr 做整页主引擎（输出带 bbox 的布局 JSON）→ 公式 bbox 裁剪放大用 dots.ocr 复核 → PaddleOCR 做行级对照 / 低成本预扫 → 抽检 ≥ 95% 后入库；408 真题 / 讲义继续优先走文本层直抽。
5. **不启用云 API**，符合「先试本地开源」的决定。

## 二、环境与版本

| 项 | 实际配置 |
|---|---|
| 机器 | RTX 4070 Ti Super 16G（CUDA 12.8 运行时 / 驱动 UMD 13.3）· 34G 内存 · 28 逻辑核 · Windows |
| Python | 3.12.10（两套独立 venv，避免互相污染） |
| 路线 A：Paddle | `.venv-paddle` · `paddlepaddle-gpu==3.3.1`（cu126 轮子）+ `paddleocr==3.8.0` + `paddlex==3.8.0` + `tokenizers==0.21.4` |
| 路线 B：dots.ocr | `.venv-dots` · 复用系统 `torch==2.11.0+cu128` + `torchvision==0.26.0+cu128` + `transformers==4.51.3` + `qwen-vl-utils` |
| 模型缓存 | `.cache/paddlex/official_models`（约 2.2 GB）· `.cache/dots_ocr/DotsOCR`（权重 6.08 GB，已校验 SHA256） |

## 三、样本（均取扫描原图，不降分辨率）

| tag | 来源 | 类型 | 图像 px |
|---|---|---|---:|
| `math_q_gaoshu_p16` | 660 高数篇 p16 | 题干页（含 3 题 + 答题模板） | 2398×3390 |
| `math_a_gaoshu_p150` | 660 高数篇 p150 | 答案页（34 / 35 题 + 评注） | 2398×3390 |
| `math_q_gl_p20` | 660 概率篇 p20 | 题干页（562–564 题，含填空位） | 2398×3390 |
| `ds_q_p15` | 王道数据结构 p15 | 正文 +「1.1.3 本节试题精选」 | 1442×2010 |
| `ds_a_p16` | 王道数据结构 p16 | 「1.1.4 答案与解析」 | 1442×2010 |
| `ds_q_p50` | 王道数据结构 p50 | 正文 +「2.3.7 本节试题精选」 | 1442×2010 |

## 四、实测数据

### A. PaddleOCR PP-StructureV3（GPU，pipeline 初始化 20.0 s）

| 页面 | 耗时 | 输出字符数 |
|---|---:|---:|
| math_q_gaoshu_p16 | 8.3 s | 384 |
| math_a_gaoshu_p150 | 6.3 s | 1445 |
| math_q_gl_p20 | 3.4 s | 860 |
| ds_q_p15 | 1.3 s | 1118 |
| ds_a_p16 | 1.1 s | 1069 |
| ds_q_p50 | 1.3 s | 1124 |

### B. dots.ocr 1.7B（GPU，bf16，sdpa；模型加载 2.7–5.5 s）

| 页面 | 耗时 | 原始输出字符数 | 布局条目数 |
|---|---:|---:|---:|
| math_q_gaoshu_p16 | 87.4 s | 4714 | 68 |
| math_a_gaoshu_p150 | 64.4 s | 3329 | 24 |
| math_q_gl_p20 | 89.1 s | 4783 | 68 |
| ds_q_p15 | 34.8 s | 2493 | 19 |
| ds_a_p16 | 42.5 s | 2611 | 24 |
| ds_q_p50 | 50.9 s | 2720 | 24 |
| （复核）第 7 题公式裁剪放大 2× | **4.6 s** | 189 | 1 |

> 按此速度，660（484 页）约 8–12 h GPU，王道四本（1444 页）约 14–25 h GPU；可离线夜间批量跑，不计入 App 运行时。

## 五、质量对比（逐页看真实输出）

### 1. 数学题干页（660 高数 p16）

- **PaddleOCR**：三题的公式大体对（第 7 题 `e^{ax^3}` 正确），但**题号 6/7/8 丢失**、题干和「答题区 / 目标分」模板混排，第 2 题被拆成多段公式块。
- **dots.ocr**：正确切出 `6 / 7 / 8` 三题，题干与模板区分清楚，公式用 `$...$` / `\begin{cases}` 表达；**错误：第 7 题分子 `e^{ax^3}-1` 被识成 `e^x-1`**（漏了 `ax^3`）。
- **复核实验**：裁剪第 7 题公式区域（`.tmp/ocr_samples/crop_q7_formula_x2.png`，2× 放大）→ dots.ocr 布局 prompt → 4.6 s，**正确输出 `\frac{e^{ax^3}-1}{x-\arcsin x}`**。
  - 附带观察：同一裁剪图用泛化「提取全部文字」prompt 时出现 16k 字符的下划线退化输出（耗时 255 s）；**务必用布局 prompt 或公式专用 prompt，不要用泛化 OCR prompt**。

### 2. 数学答案页（660 高数 p150）

- **PaddleOCR**：推导步骤被合并进同一个 `aligned` 大公式块（如 34 题求导 + 代入 + 极限挤在一起）；出现「拉尔虾」「[Tal]」等噪声词、个别繁体字。
- **dots.ocr**：`34【答案】0`、`35【答案】y=1/3x-1`、步骤公式、`【评注】` 分行正确，基本逐行可读；**错误：三个 `\lim_{x\to1}` 下标都写成 `x\to1^-`**（裁剪原图核对为 `x\to1`；Paddle 此处正确）；部分 `$$` 块混入中文（如 `$$\n又 $\lim...`）。

### 3. 数学概率题干页（660 概率 p20，562–564）

- **PaddleOCR**：563/564 题尚可，562 题出现 `[Ya]`、`ab示效` 等乱码；把 `X_1,\cdots,X_5` 识成 `X_s`；两个填空位置输出成 `<img src="imgs/...">` 图片占位。
- **dots.ocr**：562–564 题号 / 题干 / 填空位完整；`X_1,\cdots,X_5`、`f(x)=Ae^{-x^2+x}` 正确；模板文字（难度 / 目标分 / 答题区）会一并保留，需后处理过滤。

### 4. 408 题干页（数据结构 p15、p50）

- **PaddleOCR**：正文准确率不错，但 p15 四个选项被粘成一行（`A.数据元素B.数据对象...`）；水印「王道计算机教育 / 机教育 / WWW」混入正文（如「本节试题精选WWW」）；`存存在` 重复字。
- **dots.ocr**：选项逐行拆开（A/B/C/D 各一行），题号 01–05、`二、综合应用题`、章节标题完整；正文无「机教育」类水印噪声；页脚公众号 / 页码仍在输出末尾，需要按 `Page-header / Page-footer` 或规则过滤。

### 5. 408 答案页（数据结构 p16）

- **PaddleOCR**：答案内容基本正确；噪声：`计 01.【解答】综合应用题王道计算机教育`、`[_口开市面]`，`O(1)` 识成 `0(1)`。
- **dots.ocr**：`1.1.4 答案与解析`、`01. D` … `05. C`、综合应用题解答结构清楚，无上述噪声；仅标题层级重复 `##`（这是本报告转换脚本的拼接问题，已修，不是模型错）。

## 六、工程坑（已解决 / 需记住）

| 问题 | 现象 | 处理 |
|---|---|---|
| Paddle CPU 崩溃 | `ConvertPirAttribute2RuntimeAttribute not support ... onednn_instruction.cc` | 改用 `paddlepaddle-gpu==3.3.1`（cu126 官方轮子），GPU 正常 |
| Paddle tokenizer 不兼容 | `tokenizers 1.0` 无 `from_buffer` → `AttributeError` | 固定 `tokenizers==0.21.4`（<0.22） |
| dots.ocr processor 报错 | transformers 4.57 要求 `video_processor` 非空 → `TypeError` | 降到官方要求的 `transformers==4.51.3` |
| dots.ocr 显存 OOM | 无 flash-attn 时回退 eager，41k patch 注意力申请 38.7 GiB | `config.json` 的 `vision_config.attn_implementation` 改 `sdpa`；脚本内把 42 层改为 mask-free SDPA（单图等价），显存可控 |
| 权重下载 | hf-mirror 约 110 KB/s；ModelScope `dots-studio/dots.ocr` 约 23 MB/s | 从 ModelScope 下载；注意 `curl -C -` 续传曾导致首文件多出 16 MB，已重下并核对 SHA256 |
| venv 隔离 | 在共享 torch 的 venv 里安装 Paddle GPU 会把 nvidia-cudnn 放进 venv，导致 torch 导入失败 | 两条线各建独立 venv：`.venv-paddle`、`.venv-dots` |

## 七、建议的本地开源管线（待确认）

```
PDF 页 ──▶ (有文本层？) ── 是 ─▶ PyMuPDF 直抽（408 真题 16 份、讲义 250 份）──▶ 校验
                │
                否（660 三本、王道四本主教材）
                ▼
        dots.ocr 整页（布局 JSON + Markdown）
                │
        ├─ 过滤：Page-header / Page-footer / 水印行 / 答题模板词
        ├─ 按 category=Formula 的 bbox 裁剪 + 放大 → dots.ocr 布局 prompt 复核（约 5s/公式）
        ├─ PaddleOCR 行级对照（不一致 → 人工队列）
        └─ 按题号 / 书签 join 题干↔答案 → JSON → 抽检 ≥ 95% → 灌 SQLite
```

- 模板词过滤：660 题干页的「难度 / 目标分 / 必做 / 笔记区 / 答题收获 / 核心结论 / 易错细节 / 特例反例 / 知识盲区 / 答题区」；408 页脚「王道计算机教育 / 2026 年…复习指导 / 公众号水印 / 页码」。
- 题干页与答案页切段可直接用已有结论：660 按分隔页；408 按书签（`本节试题精选 / 答案与解析`，101 段）。

## 八、下一步

1. 待项目作者确认：是否按「dots.ocr 主引擎 + 公式裁剪复核 + Paddle 对照」定稿 P0 题库管线。
2. 下一步跑一轮**准确率抽样**（建议每科随机 10 页题干 + 10 页答案，人工对照）给出可量化数字（当前只有 6 页定性对比）。
3. 写正式批处理脚本（断点续跑、JSON 落盘、抽检清单、人工复核队列）。
