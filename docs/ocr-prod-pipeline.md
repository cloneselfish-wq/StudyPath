# OCR 正式批处理管线（v1.1 · 2026-12-22）

> 前置：`docs/ocr-bench/benchmark-results.md`（40 页基准评测）。本文件记录「基准 → 正式批处理」的落地实现、验证数据与运行手册。
> 结论：**正式管线 5 个脚本 + 1 个渲染工具已落地**；全量清单 1925 页（数学一 660 三册 481 页 + 408 王道四本 1444 页）。全量批跑 **2026-12-22 00:21 已启动**（`tools/ocr_nightly.py`），至 05:46 避让窗口前完成 660 高数 193/272（ok 189 + blank 2 + paddle 2），09:31 自动续跑。

## 一、组件与职责

| 文件 | 运行环境 | 职责 |
|---|---|---|
| `tools/ocr_prepare.py` | 默认 python（pymupdf） | 生成正式清单：`660.json` / `408.json` + 9 本分书清单（`660_*.json`×3、`408_*.json`×4）；不渲染、不碰 GPU |
| `tools/ocr_worker.py` | `.venv-dots` | **正式 worker**：逐页渲染 → dots 整页 → 退化自动重试 → 公式裁剪复核 → 清洗落盘 → 批末 Paddle 兜底；断点续跑 |
| `tools/ocr_qa.py` | 纯标准库 | 退化判定、LaTeX/整块文本归一化、半页合并去重（worker 与入库共用） |
| `tools/ocr_ingest.py` | 默认 python（纯标准库） | **入库门禁**：状态汇总 / 人工抽检抽样 / 记录 / 人工放行 / 批次门槛 / 写入语料层 / 质检报告 |
| `tools/ocr_triage.py` | `.venv-dots`（需 PIL） | **离线分诊**（不碰 GPU）：用最新 `ocr_qa.norm_tex` 重判已记录的复核不一致；暗像素<0.004 的页判 `blank`；剩余不一致分 `conflict/orig_syntax`（阻断）与 `crop_empty/crop_defect`（裁剪件自身失败，不阻断）；写 `qa/triage.json|md`；apply 前备份到 `qa/backup-triage/` |
| `tools/render_page.py` | 默认 python | 单页渲染 fallback（`.venv-dots` 已离线装 pymupdf 2.3 → worker 直接进程内渲染，0.3s/页） |
| `tools/dots_probe.py`（改） | `.venv-dots` | `run_page(..., stop_on_degenerate=True)`：生成中每 32 token 检查一次，命中与 `ocr_qa.degenerate_reason` 相同的条件即早停，避免 6144 token 空耗 |

### worker 每页流水线

0. **空白/残影页检测**（2026-12-22 08:xx 加）：渲染后算暗像素（灰度<140）占比，`< BLANK_INK=0.004` 直接 `status=blank`、`route=blank`、clean 写空文件、不送 dots/Paddle/复核。阈值标定：660_gs 前 193 页中位 0.0246，最低正常页 0.0096，两张空白/残影页 0.00000（p0137，残影被 dots 编成「已知函数…statements」）/0.00005（p0013）。`done_ok` 把 `blank` 当终态，不重跑。
1. **整页 dots.ocr**（layout prompt，`max_new=6144`，`stop_on_degenerate=True`；模型延迟加载，整批全 blank 时不占显存）。
2. **退化自动重试**：`len(raw)>12000` 或任意 24 字片段重复 ≥25 次 → 判退化（实测正常页 raw ≤6379 字、最大重复 9 次；退化页 239–506 次）。自动切上下半页（切点 0.51H，下半页起点 0.48H 重叠 3%，`max_new=3072`）重跑，两半都成功则合并（下半页 bbox +0.48H，重叠带同文去重）→ `route=split`。
3. **Paddle 兜底**：半页仍失败 → 标记 `dots_failed`，批末一个子进程批量跑 PP-StructureV3 → `route=paddle`、`status=paddle_fallback`、`needs_review=true`（永不自动入库，必须人工 `override`）。
4. **公式裁剪复核**（`--review display`）：
   - 行间/选项公式（`Formula` 项）：bbox 外扩 `0.004×短边`、放大 2×、layout prompt 重跑（`max_new=1024`），与原文 LaTeX 归一化比对。
   - 行内公式文本块（含 `$...$` 的非 Formula 块）：按 `--inline-rate` 抽样（1.0=全量，默认 0=不查但统计候选数），整块裁剪重跑（`max_new=2560`），整块归一化比对。
   - 一致 → 删临时图；不一致/裁剪失败 → 保存裁剪图 `crops/<tag>/`，写进 `meta.review.mismatches`，页面 `needs_review=true`（**只标人工，不自动改稿**）。
5. **清洗落盘**：`clean_dots`（页眉页脚/水印/660 模板词/小图标/页边标签）→ `clean/<tag>.md`；`meta/<tag>.json` 记录 route、耗时、退化原因、清洗指标、复核明细。

### 归一化口径（`ocr_qa.norm_tex`）

- 全角标点 → 半角；圈号 `①②…→1,2…`、`\textcircled{n}→n`；Unicode 上下标 `a₂→a_2`、`x²→x^2`；HTML `<sub>/<sup>` → `_`/`^`。
- 去装饰命令：`\left/\right/\big…`、`\displaystyle`、`\quad`、`\,` 等；`\dfrac/\tfrac→\frac`；`\leq→\le`、`\neq→\ne` 等；`\text{}`/`\mathbf{}`/`\mathrm{}` 只留内容。
- 去空白；上下标花括号收敛（`x_{12}→x_12`）；`\hspace{…}` 与 `\phantom{…}` 删除（填空横线宽度 2/2.5/3cm 是排版噪声）。
- 行间/选项公式比对：优先比公式段；**选项行**（`(A) $…$`）用宽松比对——裁剪重跑常把粗体选项字母写进公式（`(B)_y=…`）或给下标加花括号（`C_{y_2}` vs `C y_2`）→ 去掉 `{ } _` 后比较，但**保留 `^` 指数**（指数错读必须现形）。
- 行内文本块比对：整块文本归一化后全等比较（容忍 `$..$` vs 纯文本、格式差异；内容差异必 flag）。
- **2026-12-22b 扩展**（前 193 页 502 处不一致复盘；离线重判后纯写法差异消掉 **118 处**，502→384 真冲突）：
  - Unicode 希腊字母/数学符号 → LaTeX 命令（`α→\alpha`、`－→-`、`≤→\le`、`∞→\infty`、`∂→\partial` 等）
  - 对齐环境 `aligned/align*/gathered/split/array` 去壳、去 `&` 与 `\\` 换行（**必须在 `_TEX_SIMPLIFY` 的 `\ ` 规则之前**，否则 `\\ ` 会残留单个 `\`）；`cases` 保留不动
  - `\frac{a}{b}` 展开为 `a/b`（复合内容加括号，5 层内层优先）
  - `\mathcal/\mathbb/\mathbf/...` 字体包装去壳；`\geqslant→\ge`、`\leqslant→\le`、`\implies→\Rightarrow`、`\bar→\overline`、`\varnothing→\emptyset`、`^{\prime}→'`
  - 漏写反斜杠的函数名 `ln/sin/cos/tan/arcsin/…` 补 `\`（`ln3` vs `\ln 3`）
  - markdown `**` 与行首 `- * •` 列表符去掉
  - `ocr_qa.same_review(kind, orig, crop_text, crop_clean)` 统一判定（worker 在线 & triage 离线共用）：公式段比对不一致时回退整块归一化比对（处理整页 `$$aligned$$` vs 裁剪件多个 `$...$` 的分段差异）

### 半页合并修正（重要）

基准期临时合并脚本只合并了文本、**bottom 半页 bbox 没加偏移**（只影响裁剪坐标，不影响文本）。正式 `ocr_qa.merge_halves` 已加偏移 + 重叠去重；对 `408_os_a04_p26` 重跑合并后的 clean 稿与基准清洗稿去空白后逐字一致。旧 `.tmp/bench/dots/408_ds_a03_p274.json` 的底部 bbox 是未偏移的，别拿来裁剪。

## 二、验证数据（2026-12-21 深夜 ~ 12-22 00:15）

### 1) 正常页（整页 + 公式复核）

| tag | route | 整页耗时 | 复核 | 清洗结果 |
|---|---|---:|---|---|
| `math_gl_q08_p12` | full | 42.5s | 行间 1/1 一致 | 458 字，噪声 0，题号 [538,539,540] |
| `math_gs_q03_p50` | full | 88.0s | 行间 3/3（`\hspace` 归一后） | 268 字，噪声 0，题号 [108,109,110] |
| `math_gs_q04_p103`（复核单元，复用基准布局） | — | — | 行间 12/12（选项 12 项宽松比对后） | 基准稿 873 字 |

### 2) 退化自动重试

| tag | 整页判定 | 半页重试 | 结果 |
|---|---|---|---|
| `408_os_a04_p26` | `repeat_loop(x26: jyksjyjyks…)`（58.2s 早停） | top 16.7s/11 项 + bottom 16.4s/11 项 | `route=split` 合并 21 项，清洗 932 字；**与基准清洗稿逐字一致** |

### 3) Paddle 兜底

| tag | 整页 | 半页 | 结果 |
|---|---|---|---|
| `math_gs_q02_p47` | `repeat_loop(x25: \_\_…)` 29.7s | top 循环 / bottom 循环 31.1s | `paddle_fallback` 531 字，`needs_review=true`，带 p47 题号 [99,100,101] |

### 4) 行内公式块复核（单元，复用基准布局）

- `408_ds_a03_p274`（半页合并页，18 个含 `$…$` 的非 Formula 块，含 2 个表格）：直接比公式段 10/18 一致；换成整块归一化后 **17/18 一致，1 处不一致**：`$v_l$ 值` → 裁剪重跑 `$v_1$ 值`（`l`/`1` 字形混淆）→ 正是应该人工看的类型。
- `408_os_a04_p26`：2 个候选块，1 一致；1 处不一致是**裁剪件自己错**：原文 `$40/80 = 50\%$`，裁剪重跑成 `$\frac{40/80}{100} = 50\%$`。→ 证明裁剪是「第二意见」，不是真值；不一致只进人工队列。

### 5) 入库门禁演练（4 页夹具：`math_gl_q08_p12`、`math_gs_q03_p50`、`408_os_a04_p26`、`math_gs_q02_p47`）

| 步骤 | 结果 |
|---|---|
| `status`（初始） | 4 页：eligible=2（两页数学），blocked=2（os_a04 `review_unresolved=1`；p47 `paddle_fallback + not_reviewed`） |
| `sample --rate 1.0`（池 2 → 抽 2） | todo 2 页 |
| `gate`（未记录） | 阻断：`spotcheck_incomplete(0/2)` |
| 记 1 页 fail | 阻断：`spotcheck_incomplete(1/2)` + `accuracy_below_threshold(0.0<0.95)` |
| `override` os_a04（人工核对裁剪件误读，原文正确）+ 补记 2 页 pass | `gate_passed=true`，eligible=3/4，抽检 2/2，acc=1.0；`admit` 写入 3 页（`pages/{math,408}/…` + `meta/` + `index.jsonl`）；p47 仍阻断 |
| 副本上 `override` p47 | eligible=4/4，可通过门禁（Paddle 兜底页只有人工逐题校对后才允许 override） |

> 夹具验收后留在 `.tmp/prod-ingest`、`.tmp/prod-corpus`（非生产语料）；正式语料目录建议 `ocr/corpus/`。

## 三、全量清单与运行手册

### 清单（`ocr/work/manifests/`）

| 集合 | 页数 | 分布 |
|---|---:|---|
| 660 高数 `660_gs.json` | 272 | 题干 135 + 答案 137（剔除分隔页 p136） |
| 660 线代 `660_xd.json` | 106 | 题干 55 + 答案 51 |
| 660 概率 `660_gl.json` | 103 | 题干 54 + 答案 49 |
| 408 数据结构 `408_ds.json` | 412 | 正文 148 + 题干 83 + 答案 181（按三级书签标注 `section`） |
| 408 计组 `408_co.json` | 348 | 正文 140 + 题干 92 + 答案 116 |
| 408 操作系统 `408_os.json` | 372 | 正文 150 + 题干 89 + 答案 133 |
| 408 计网 `408_cn.json` | 312 | 正文 170 + 题干 64 + 答案 78 |
| **合计** | **481 + 1444 = 1925** | 标签：`math_<book>_pXXXX` / `408_<book>_pXXXX` |

清单只含 `tag/subject/book/book_title/kind/pdf/page/section`；worker 首次处理某页时按主扫描图原始像素宽即时渲染到 `<work>/pages/<tag>.png`（~0.3s/页，660 单页 ~1.7MB，408 ~1MB 以下）。

### 推荐跑法：**按书分 work 目录、逐本夜间跑 + 逐本门禁**

每本书独立 work 目录（独立抽样/门禁/入库），失败或重跑不互相影响。示例（408 数据结构）：

```bash
cd ./
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

# 1) 夜间批跑（自动断点续跑；可关掉终端/放后台）
.venv-dots/Scripts/python.exe -u tools/ocr_worker.py \
  --manifest ocr/work/manifests/408_ds.json --out ocr/work/408_ds \
  --review display --inline-rate 1.0 > ocr/work/408_ds.log 2>&1

# 2) 白天检查 + 抽检 + 门禁
python tools/ocr_ingest.py status --work ocr/work/408_ds
python tools/ocr_ingest.py sample --work ocr/work/408_ds --rate 0.10 --min 20
#    → 按 qa/spotcheck-todo.json 逐页对照 pages/<tag>.png 与 clean/<tag>.md
python tools/ocr_ingest.py record --work ocr/work/408_ds --tag 408_ds_p0042 --verdict pass --note "…"
python tools/ocr_ingest.py override --work ocr/work/408_ds --tag 408_os_p0026 --note "公式复核不一致已人工核对：…"
python tools/ocr_ingest.py admit --work ocr/work/408_ds --corpus ocr/corpus
python tools/ocr_ingest.py report --work ocr/work/408_ds
```

- **`--inline-rate 1.0` 建议用于正式批**：行内块只有含 `$…$` 的才跑，本批实测额外 2–10s/页（每块 ~2–5s，按公式密度浮动），换来页级门禁不因 `inline_unreviewed` 阻断；赶时间可先 `--inline-rate 0.3`，之后 `--review-only --inline-rate 1.0` 补全（不重跑整页，分钟级/40 页）。注意：若首轮用了 `inline-rate=0`，页面 `meta.review.inline_candidates>0` 会在门禁被拦（可用 `--review-only` 补）。
- **断点续跑**：已 `status=ok` 或 `paddle_fallback` 且 clean 文件存在的页自动跳过；`--force` 强制重跑；`--limit N` 先试跑 N 页；`--tags a,b` 只跑指定页。
- **GPU 争用**：本轮验证中途机器有游戏/桌面占用，生成速度从 ~20+ tok/s 掉到 ~10 tok/s，单页从 40–90s 变 90–290s。夜间跑请尽量别同时占 GPU；worker 单进程单模型，不要并行开两个 worker。
- **耗时预估**（按基准中位 99s/页 + 行内复核 ~+10%）：660 三册 ≈ 13–15h；408 四本 ≈ 40–48h；建议按书拆成 7 个夜晚/时段。

### 全量调度器（2026-12-22 起实际使用）

```bash
cd ./
python -u tools/ocr_nightly.py                 # 全队列：660_gs→660_xd→660_gl→408_ds→408_os→408_co→408_cn
python -u tools/ocr_nightly.py --books 660_gs  # 只跑指定书
python -u tools/ocr_nightly.py --dry-run       # 只打印各书进度
```

- 日志：`ocr/work/nightly.log`（调度）、`ocr/work/<book>/worker.log`（逐页）、`ocr/work/<book>.stdout.log`（含模型 warning）。
- **GPU 避让窗口（项目作者约定）**：每天 **06:00–09:30 不跑**（绝区零定时任务占 GPU）。调度器留缓冲：**05:45 起不再开新页**（worker 通过 `--stop-at` 做完当前页 + Paddle 兜底后正常退出），**05:58 强杀兜底**，**09:31 恢复**；窗口内不启动、不加载模型。
- worker 新增 `--stop-at <epoch>`；终态页规则：`ok / paddle_fallback / failed / render_failed` 不再自动重跑（后两者等人工）。批末跑 Paddle 兜底前先释放 dots 模型与显存，避免同卡 OOM。
- 调度器异常处理：worker 非零退出且无进展 → 60s 重试最多 5 次；正常退出但不在窗口且无进展 → 5min 重试最多 3 次后停下写日志等人工。
- **断点续跑**：中断/重启/电脑重启后重新执行 `python -u tools/ocr_nightly.py` 即可从最后一页之后继续（`meta/<tag>.json` 逐页原子落盘；被强杀时当前页停在 `status=running`，下次自动重跑该页）。
- 注意：只跑一个调度器/worker；GPU 同时有 ComfyUI 等任务时先停掉再跑。
- 首小时实测（GPU 空闲时，数学填空/选择题页）：整页 40–105s + 行内公式复核 3–11s，页面总计约 50–110s。

### 行内公式复核的真实误报修正（2026-12-22 00:30 首批题目页暴露）

- 现象：660 填空题页 `inline_ok=0/2`、`0/3` 全标不一致。
- 原因全是**排版写法差异**，不是识别错：① 整页文本块用 `__________` / `\_\_\_\_\_`，裁剪重跑写成 `\underline{\hspace{2cm}}`；② 整页块首带题号 `3. $...$`，裁剪件题号另起 `3\n$$...$$`；③ 裁剪件带出水印行「资料由公众号：八戒考研…」。
- 修正（`ocr_qa.norm_tex` + `ocr_worker.review_one`）：`\underline{\hspace{...}}` / 连续 `_`/`\_` 统一为 `_BLANK_`；去首部题号后的 `.`/`、`；行内比对前按 `NOISE_RE` 剔除裁剪件水印行（仅比对用，存盘原文不动）。两页重做 `--review-only --force` 后 `inline` 2/2、3/3 一致，`unresolved=0`。
- 复核只作第二意见：一致不代表绝对正确，不一致也不直接改稿，只进人工队列。

### 2026-12-22 01:05 事故：worker 反复 rc=1 无进展（安全删除审计触发）

- 现象：跑完前 35 页后 worker 每次启动约 95s 后退出 rc=1，`meta` 出现 `running` 残留；调度器 5 次无进展后按设计停下（01:17）。
- 直接证据（`ocr/work/660_gs.stdout.log`）：退出前最后一行是
  `[safe-delete][SAFE_DELETE_BULK_CONFIRM_REQUIRED] {"count":50,"threshold":50,"scope":"turn","targets":["…\\retry\\_tmp\\math_gs_q_p0028.top.png"]}` —— 本机环境对进程删除文件有累计审计（每轮 50 次），worker 每页复核成功会 `os.remove` 裁剪临时图、半页重试完删临时图，累计到 50 次被安全钩子终止。
- 修复（`tools/ocr_worker.py`）：worker 内**不再删除任何文件**——裁剪临时图/半页临时图改固定文件名（`crops/_tmp/<kind><idx>.png`、`retry/_tmp/top|bottom.png`）每次覆盖写；不一致留证改用 `shutil.copyfile`；异常分支不再删文件。首次复跑后新日志中 SAFE_DELETE 计数为 0，35→40 页正常推进。
- 附带规范化：`\cdots` / `\ldots` → `\dots`（p0037 display 复核误报）。
- 说明：裁剪复核抓到的真错例照常进人工队列，例如 p0037 行内 `\pi` 被整页读成 `x`（上标 `1+\frac{\pi}{2}` → `1+\frac{x}{2}`），p0038 一个积分分母遗漏绝对值符号 `|x^2-9|`。

### 入库门禁口径（`ocr_ingest.py`）

页级自动放行（全部满足）：
1. `status=ok`（dots 整页或半页重试成功；Paddle 兜底不算；`blank` 不进库也不计人工）
2. `clean/<tag>.md` 存在；`noise_hits=0`；`unbalanced_brace=0`；`repeats<10`
3. 已执行公式复核且 `unresolved=0`（`unresolved` = 分诊后仍阻断的 `conflict` + `orig_syntax` + 复核 `errors`）；行内候选已全部复核（`inline_checked==inline_candidates`）
4. 抽检中被判 fail 的页不放行

**分诊口径（`ocr_triage.py`，2026-12-22 08:xx 起）**：
- 新归一化后一致的纯写法差异 → 从 `mismatches` 剔除，`resolved_by_norm` 记数；`review.mismatches_all` 保留原始全量（可重复 apply，幂等）。
- `conflict`（两版实质不一致）/ `orig_syntax`（整页稿括号失配）→ 留在 `review.mismatches`，计入 `unresolved`，阻断。
- `crop_empty` / `crop_defect`（裁剪重跑返回空、只剩水印行、括号失配）→ 记入 `review.crop_defects`，**不阻断但留档**（是复核工具失败，不是错误证据）。
- `status=blank` / `route=blank` → `ingest` 归为 blank，不计 blocked 也不入库。

批次放行：`spotcheck-todo.json` 全部有结论，且页级抽检通过率 ≥ 0.95（`--min-accuracy` 可调）。

人工通道：
- `record --verdict pass|fail`（同一 tag 以最后一条为准；fail 页进入阻断名单，需重跑或 override）
- `override --tag … --note …`：人工核对后放行「公式复核不一致 / Paddle 兜底 / 行内未复核」这类复核性阻断；**客观指标（缺 clean、噪声、括号不配对）不可 override**。Paddle 兜底页必须逐题人工校对后再 override。

产出：`admit` 只在门禁通过时把 `clean/<tag>.md` 复制到 `corpus/pages/{math|408}/<book>/<tag>.md`，`corpus/meta/<tag>.json` 存元数据，`corpus/index.jsonl` 追加索引（tag/subject/book/kind/page/pdf/section/route/chars）。**尚未接 SQLite**——等 FastAPI + SQLite 骨架起来后，再写 `corpus → SQLite` 灌库脚本（这层是纯解析，低风险）。

### 2026-12-22 08:xx：660 高数前 193 页分诊（空白页 + 归一化 + 冲突三分类）

- 现象：193 页里 154 页 `needs_review`（80%），502 处不一致，门禁形同虚设。
- 分诊结果（`ocr/work/660_gs/qa/triage.md`，已写回 meta，原 meta 备份在 `qa/backup-triage/`）：
  - 空白/残影页 2 张（p0137、p0013）→ `status=blank`，clean 清空，退出人工队列；
  - 纯写法差异 118 处（新归一化消掉）→ 不再阻断；
  - `conflict` 364 处 + `orig_syntax` 2 处，分布在 **143 页**（占 ok 页 76%）→ 仍阻断；
  - `crop_empty` 13 处（全是选项行 `(B) $…$` 类裁剪返回空文本，裁剪图本身正常，待查原因）+ `crop_defect` 1 处 → 3 页仅此类问题，不阻断。
  - 分诊后：ok 189、blank 2、paddle 2；可自动入库 42 页（含 3 页 defect-only），仍阻断 151 页。
- 结论：**复核抓到的是真实的结构级错读，不是误报**（例：p0138 整页 `\frac{\ln(…)}{x}=e^3` 丢了 `e^{…}` 外壳；p0133 `\frac1{\sqrt{14}}` vs `\frac1{\sqrt{11}}`；p0155 `d(1/t^2)` vs `dt(1/t^2)`；p0078 裁剪件把 cases 分段函数读成 `\int_D \sin x`）。整页单次推理在公式密集页的准确率明显低于 40 页基准的抽样观感，**「抽检 ≥95% 直接入库」对数学答案页不成立**。
- 后续待定：冲突页 143 页/366 处如何消化（逐处人工核对 vs Paddle 第三意见仲裁 vs 整块裁剪重识别替换整页结果），以及 `crop_empty` 的根因（疑似选项行裁剪图过小/标签导致 layout 输出空）。

## 四、已知限制 / 待办

1. **公式裁剪复核是第二意见，不是真值**：裁剪重跑也会错（本轮抓到 2 例：`$v_l$→$v_1$` 是裁剪误读；`40/80=50%→\frac{40/80}{100}` 是裁剪误读；660_gs 还见 p0141 `\sqrt[3]` 被裁剪成 `\sqrt[1]`、p0111 汉字「且」被裁剪成 `\exists`）。所以不一致只标人工，不自动覆盖。
2. 行内复核按「文本块」整块比较：能容忍格式差异，但整块里若同时有多个公式，差异定位只到块级（`orig`/`crop_text` 都存进 meta 供人看）。
3. 半页合并的 `offset=0.48H` 对页脚/页眉去重有效（重叠带同文去重）；若未来出现跨切点单题/单公式被切两半（切点 0.51H 落在公式上）会表现为两半各出半截，归入人工复核时需留意。
4. **冲突率过高（660 高数 143/189 页、366 处实质不一致）**：门禁能拦住错页，但人工消化成本远超预期；需要决定修正策略（2026-12-22 待项目作者拍板）。
5. 英语 / 政治清单未生成（按约定后置）。
6. 408 真题（16/17 份有文本层）和讲义（250/275 有文本层）走文本层直抽，不在本 OCR 管线内；2013 真题扫描件以后单独补。

## 五、复现 / 证据文件

- 管线验证夹具与日志：`.tmp/prod-e2e/`（worker 输出：3 个 ok/split/full + 1 个 paddle）、`.tmp/prod-ingest/`（门禁夹具）、`.tmp/prod-corpus/`（admit 产物）、`.tmp/prod-e2e*.log`、`.tmp/review-unit*/`（公式复核单元）。
- 660_gs 分诊：`ocr/work/660_gs/qa/triage.json`、`qa/triage.md`、`qa/qa-report.md`、备份 `qa/backup-triage/`；命令：
  `.venv-dots/Scripts/python.exe tools/ocr_triage.py --work ocr/work/<book> --apply`（`--dry-run` 预览）。
- 基准报告：`docs/ocr-bench/benchmark-results.md`；基准清洗稿：`docs/ocr-bench/clean/`。
- 清单：`ocr/work/manifests/`。


### 2026-12-22 12:10 · Paddle 第三意见仲裁（小样本验证，660_gs）

- 工具：`tools/paddle_arb.py`（.venv-paddle 运行；公式通道 `FormulaRecognitionPipeline` + PP-FormulaNet_plus-L，文本通道 `TextRecognition` + PP-OCRv5_server_rec；**不做整页版面分析**——PP-StructureV3 对裁剪条带会把公式当图片/复读）。
  注意 `.venv-paddle` 没装 torch，paddlex 的 model-source 检查 import modelscope 会连带 import torch → 脚本内置惰性 torch stub 绕过（`_install_torch_stub`）。
- `tools/ocr_arb.py`（系统 python，无 PIL 依赖）：`--stage prepare|run|judge|all`，`--n-display 12 --n-inline 12 --seed 20261222`。
  判法：归一化（`norm_tex` + `full_frac` 嵌套分式展开 + `\textcolor`/`\boxed` 去壳 + `^{*}`/`^{''}` 收敛 + 选项标签 `(A)-(D)` 去前缀）后，两版做字符对齐切「分歧块」；用左右等值锚在 Paddle 读数里取对应槽位窗口 w（长 = max(|a|,|b|)+1）；`_block_vote`：两版非空→w 更像谁；空侧→w 是否为空/直接接上后文；w 两边都不像→`pnew`（Paddle 第三读数）；纯中文块→`skip`；24 字片段重复 ≥6 次→`paddle_bad`。
- 小样本（旧池：display 140 / inline 224 / orig_syntax 2；抽 24 项 = display 12[含 2 orig_syntax] + inline 12；36 个 Paddle job，170s）：
  - 裁决：orig 7 / crop 6 / crop+new 1 / paddle_new 1 / tie 2 / no_arb 1 / same 4 / paddle_bad 2。
  - 人眼核对 crop 原图（14 项站队全部看图）：**明确正确 11**（a_p0152 缺平方、q_p0054 缺 |y-x|、a_p0167 √5π、a_p0171 (xe^x)''、q_p0073 g+h、a_p0149 括号、q_p0104 y^*、a_p0144 {x_n}、q_p0115 -π、q_p0094 varphi、q_p0095 ∫_0^1）；**错 1**（q_p0113：真值 21°，Paddle 也丢度数跟 orig 同错 → 判 orig 错，crop 才对）；**混合 2**（a_p0191：Γ 支持 orig、排版 (2π/3)a³ 支持 crop 且两者数学等价；q_p0056：两版都错，Paddle 的 (n+1) 才是真值 → 第三读数有价值）。
  - 口径：只自动采纳 `verdict∈{orig,crop}` → 12 项里 11 对（91.7%）；全站队 11/14（78.6%）。`same` 4 条 = 归一化后的非实质冲突（`\textcolor` 装饰 / inline 公式相同只差中文与切分）。
  - 结论：**Paddle 第三意见可用但不能盲信**——中文/度数符号/复读是已知短板；`pnew/tie/mixed/no_arb/paddle_bad` 一律转人工（人工优先看 Paddle 第三读数，q_p0056 例证明它可能是唯一正确的一次）。
  - 全量估算：660_gs 新池 614 项（609 conflict + 5 orig_syntax，216 页），formula 每项 ~4.5-6s + inline text ~1s → **约 40–60 分钟 GPU**（与 dots 批跑共享时再慢些）。
- 产物：`ocr/work/660_gs/qa/arb/{sample,jobs,paddle_out,result}.json`、`report.md`。


### 2026-12-23 01:10 · Paddle 第三意见全量仲裁（660 三本，已出拟采纳清单，未改稿）

- 运行：`python -u tools/ocr_arb.py --work ocr/work/<book> --stage run` → `--stage judge` → `--stage propose`（paddle_arb.py 改为每 5 job 增量 dump + 可续跑；`--force` 才重跑）。
  全量 1240 项 / 2004 job（gs 959→2320s、xd 669→2084s、gl 376→1468s），与 408 批跑共享 GPU 下 ~30–40min/本。
- 判法补丁：`diff_vote` 允许裁剪版读空（b=""）——整串无锚时用 `p` 整串当槽位比对；84 条原 `no_data`（裁剪切空）重判为 orig 56 / paddle_new 28。`paddle_bad` 判据：24 字片段重复 ≥6 次。
- 裁决（最终）：orig 436 / crop 208 / same 83 / paddle_new 195 / orig+new 99 / crop+new 63 / paddle_bad 97 / tie 41 / mixed 16 / no_arb 2。
  → 可自动采纳（仅 orig/crop/same）= 727（58.6%），转人工 513。
- 页级：383 阻塞页 → 整页可解除 106（gs 77 / xd 17 / gl 12）、部分可解 207、全需人工 70。
- 抽查：随机 6 项 crop display 中 3 张人眼核图全部为裁剪稿对（gs_p0200 1/x²、xd_p0061 β^Tα、gl_p0069 X_1）；same 抽查 6 条均为字体/粗体/μ 写法/句读差异等非实质差。
- 产物：`ocr/work/<book>/qa/arb/{result.json,proposal.json,proposal.md}`（v1 旧判存 `result_v1.json`/`report_v1.md`），汇总 `ocr/work/arb_proposal_summary.md`。
- 下一步（待确认）：apply 阶段——orig/same 清 meta 的 unresolved；crop 把 clean/*.md 对应段替换为裁剪稿文本并复算 review.unresolved，再走 `ocr_ingest sample/record/gate/admit`。crop 替换需先 dry-run 验证 orig 片段能在 clean md 中定位（归一化后匹配）。
