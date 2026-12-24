<p align="center">
  <img src="app/AppScope/resources/base/media/foreground.png" width="128" alt="StudyPath icon" />
</p>

<h1 align="center">StudyPath · 考研备考助手</h1>

<p align="center">
  纯血鸿蒙（ArkTS / ArkUI）平板优先备考 App + FastAPI + SQLite 自托管后端
</p>

<p align="center">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-blue.svg" /></a>
  <img alt="HarmonyOS" src="https://img.shields.io/badge/HarmonyOS-API%2026-0A59F7.svg" />
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12+-3776AB.svg" />
</p>

## 项目简介

StudyPath 是一个面向考研复习的**自托管**刷题与背诵工具：

- **鸿蒙原生 App**：ArkTS + ArkUI，优先适配平板（横屏左侧导航 + 内容区），兼容手机；离线 KaTeX 渲染数学公式，支持查看扫描原页（双指缩放/拖动）。
- **自托管后端**：FastAPI + SQLite，单机即可运行，也可通过 nginx 反代 / 隧道暴露为 HTTPS API。
- **完整 OCR 工具链**：本地 `dots.ocr` 主引擎 + PaddleOCR 兜底/仲裁 + AI 复核 + 规则改稿 + 结构化语料与题库构建脚本（可选，用于把自己的扫描资料变成题库）。
- **学习模块**：数学一 / 408 题库刷题、英语背单词（百词斩核心词汇优先，背完核心接完整考纲剩下的词）、每周作文模板句默写/背诵、政治每日知识点。

> 本项目最初为单人备考自用而写，已做脱敏处理后开源，欢迎参考或改造为自己的复习系统。

## 功能特性

| 模块 | 说明 |
|---|---|
| 📚 题库刷题 | 按书 → 章节 → 题目浏览；会了 / 模糊 / 错题 / 收藏；筛选待做、错题、收藏；660 填空/选择分类 |
| 📝 题目详情 | 题干与答案解析分栏（解析默认遮罩）；KaTeX 数学公式渲染；一键查看扫描原页 |
| 🔤 英语单词 | 看英文想中文，翻面看释义；认识 / 模糊 / 不认识（间隔复习 box 1→6，1/2/4/7/15/30 天）；**先背百词斩核心词汇，背完后自动接上百词斩完整考纲里剩下的词**；不做基础词剔除 |
| 📱 词表采集 | `tools/phone_vocab_capture.py`：用 hdc 自动截屏 + 滑动手机里的百词斩「单词列表」，PaddleOCR 识别单词与「已熟识/逾期」状态；分别滚一遍核心词汇与完整考纲词汇，`tools/import_bcz_words.py` 取并集写库 |
| ✍️ 作文模板句 | 每周一组模板句（8 句），支持「默写」与「背诵」两种模式，可切换上周/下周，按 ISO 周轮换 |
| 🏛️ 政治 | 背诵卡片（大题模板 / 选必背 / 答题魔板，可按来源筛选、搜索、前后翻阅）+ 核心考案阅读库（5 学科 / 493 考点，可搜索）+ 政治题库（优题库基础题篇 645 / 提高题篇 630 / 强化真题集 198，带选项作答与解析）+ 每日知识点 |
| 📊 学习概览 | 首页统计已做/错题/收藏、今日任务（单词到期数与核心词总量）、接下来做这些 |
| ⚙️ 设置 | 登录页/设置页可修改后端地址、测试连接、退出登录 |

后端附带种子数据：考研英语大纲词表（5530 词，含词频与中文释义，作为释义底库）、3 周作文模板句、政治知识点种子等。实际背诵范围由百词斩采集结果决定（核心词汇 ∪ 完整考纲词汇）。

## 词库与背词顺序

词库范围 = 百词斩**核心词汇** ∪ 百词斩**完整考纲词汇**（两遍采集取并集，不再自己按词频/基础词做任何剔除）。

| 字段 | 含义 |
|---|---|
| `words.is_core` | `1` = 在百词斩「核心词汇」列表里，优先背；`0` = 其余考纲词 |
| `words.bcz_all` | `1` = 在百词斩「完整考纲词汇」列表里 |
| `words.bcz_status` | 百词斩里的状态：`learning`（学习中，2026-12 新版界面显示「下次复习:N天后」）、`known`（已熟识/已斩）、`overdue`（已逾期N天）、`new`（未学习，新版界面右侧为空），可能为空 |
| `words.rank` | 列表内顺序（核心词按核心词表顺序，其余按完整考纲顺序，越小越优先） |
| `words.meaning` / `meaning_short` | 中文释义，来自大纲词表底库；百词斩词表里有、底库没有的词用有道公开词典接口补齐（当前并集 5134 词全部有释义） |

`/api/words/queue` 的选取顺序：

1. 到期复习词（`word_progress.box>0` 且到期，且属于当前并集词库）
2. 新词（未学过的词）：`is_core DESC, rank ASC` —— **先背完核心词汇，再背完整考纲里剩下的词**

百词斩里标记为「已熟识/已斩」的词，导入时可写入 `word_progress`（`box=6`、到期日 2099-12-31）视作已掌握，不再占用日常新词队列；需要重新背时可清掉对应进度或用 `--no-mark-known` 重新导入。

## 通用轮子（配置驱动，新内容尽量不改 App）

后端与 App 已抽成一组通用容器，新增资料通常只需要往 SQLite 加数据 / 改配置，不用重新发版：

| 轮子 | 数据 / 配置 | 说明 |
|---|---|---|
| 模块导航 | `modules(key,title,icon,kind,sort,pinned,enabled,config)` | App 左侧导航与「内容中心」完全由 `/api/modules` 驱动。`kind` 支持 `home/books/words/essay/hub/reader/cards/daily/settings`；`hub` 的 `config.tabs` 可自由组合 `cards`（按 deck）/ `books`（按 subject）/ `reader`（按 source）/ `daily`。新增科目或模块只加一行（或改 config） |
| 通用阅读库 | `reader_sources` + `reader_nodes(parent_id,level,seq,title,content,page)` | 任意树形资料（考点、讲义、笔记、法条…）都能放进来，按 source 复用同一套 TOC / 搜索 / 上下节阅读界面（`/api/reader/*`） |
| 通用卡片引擎 | `politics_cards.deck`（默认 `politics`） | 原来绑定「政治」的背诵卡片改为按 deck 取数（`/api/cards/*`），新 deck 只加数据；旧 `/api/politics/cards*` 保留兼容 |
| 通用选择题 | `questions.options`（JSON `[{"k":"A","t":"…"}]`）+ `books.subject` | 题干/选项/多选/提交判定由 App 统一渲染；任何科目、任何书只要有 `options` 就能用同一套作答界面；政治题库（优题库）即按 `books.subject='政治'` 复用刷题界面 |

## 技术栈

- **App**：HarmonyOS / OpenHarmony API 26（`compatibleSdkVersion 26.0.0`），ArkTS + ArkUI，Stage 模型
- **公式渲染**：本地 KaTeX 0.16.22（`resources/rawfile/katex/*`），Web 组件 + `javaScriptProxy` 回传高度
- **后端**：Python + FastAPI + Uvicorn + SQLite（标准库 `sqlite3`）
- **OCR / 采集**：dots.ocr 1.7B、PaddleOCR（PP-StructureV3 / PP-OCRv5/6）、GLM 视觉模型复核、hdc 自动截屏滑动 + OCR
- **部署**：systemd + nginx（可选反向 SSH 隧道），详见 [docs/deploy-kaoyan.md](docs/deploy-kaoyan.md)

## 仓库结构

```
.
├── app/                    # 鸿蒙 App 工程（DevEco Studio 打开此目录）
│   ├── AppScope/           # 应用级配置与图标资源
│   └── entry/src/main/
│       ├── ets/            # ArkTS 源码（views / components / common / pages）
│       └── resources/      # rawfile（katex 离线包等）、media、element
├── server/
│   ├── app.py              # FastAPI 全部接口
│   ├── build_db.py         # SQLite 建库 + 种子数据灌入 + 词库字段迁移
│   └── seeds/              # words_netem.json / essay_sentences.json / politics_points.json
├── tools/                  # OCR 预处理/识别/仲裁/AI 复核/改稿/语料构建；词表导入；百词斩采集等工具
├── deploy/                 # systemd 服务模板、nginx 反代脚本（均为占位模板）
├── docs/                   # 开发、部署、OCR 管线与探测报告文档
├── .env.example            # 环境变量模板（⚠️ 含安全提示，请勿填真实值提交）
├── .gitignore              # 已忽略 .env / 数据库 / 签名 / 构建产物 / 私有配置
├── LICENSE                 # MIT
└── README.md
```

## 快速开始

### 1. 准备后端环境

```bash
python3 -m venv .venv-server
.venv-server/bin/pip install fastapi uvicorn
```

> 国内网络可使用镜像：`-i https://mirrors.cloud.tencent.com/pypi/simple`。

### 2. 初始化数据库

```bash
# 示例：先设置强密码（不要提交到 Git；可写入本机 .env 或 shell 环境）
export KAOYAN_PASSWORD='change-me-to-a-strong-password'

python server/build_db.py \
  --corpus ocr/corpus \
  --db data/studypath.db \
  --work ocr/work \
  --fresh
```

说明：
- `ocr/corpus/*.json` 是 OCR 管线产出的题库语料，**仓库不包含**（受教材版权与体积限制）。
- 没有语料时也能建库并灌入 `server/seeds/` 的种子数据（词表底库、作文句、政治知识点），只是题目为空。
- 旧库迁移：`build_db.py` 启动时会自动补 `bcz_all` / `bcz_status` 列并移除废弃的 `is_basic` 列；不重建库直接跑一次 `build_db.py`（不带 `--fresh`）即可。
- 重建会清空 `sessions` / `progress` 等用户数据，更新前请先备份 `data/studypath.db`。

### 3. 启动后端

```bash
cd server
../.venv-server/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8080
```

验证：

```bash
curl http://127.0.0.1:8080/api/ping
curl http://127.0.0.1:8080/docs        # FastAPI 文档
```

默认账号 `kaoyan`，密码为你建库时设置的 `KAOYAN_PASSWORD`。登录后请求需带 `Authorization: Bearer <token>`。

### 4. 构建/运行鸿蒙 App

1. 先配置私有后端地址（本地未跟踪文件）：

```bash
cd app/entry/src/main/ets/common
cp LocalOverrides.example.ets LocalOverrides.ets
# 编辑 LocalOverrides.ets：PRIVATE_DEFAULT_BASE = 'https://你的域名/kaoyan'
```

2. 用 DevEco Studio 打开 `app/`，在 **Project Structure → Signing Configs** 勾选自动签名，选择真机 Run；
   或在命令行打包（未签名，仅用于验证编译）：

```bash
cd app
D="<DevEco Studio 安装目录>"
export PATH="$D/tools/node:$D/tools/ohpm/bin:$D/tools/hvigor/bin:$PATH"
export DEVECO_SDK_HOME="$D/sdk"
"$D/tools/hvigor/bin/hvigorw.bat" assembleHap --no-daemon --product default
```

3. 登录页也可直接填写后端地址、账号、密码；App 会把登录态保存在本机 preferences 中。
4. 真机系统 API 必须 ≥ `compatibleSdkVersion`（当前写 `26.0.0`），否则安装会报 `00401019`。

更多细节见 [docs/app-dev.md](docs/app-dev.md)、[docs/deploy-kaoyan.md](docs/deploy-kaoyan.md)。

## 配置项（环境变量）

| 变量 | 用途 | 默认 |
|---|---|---|
| `KAOYAN_DB` | SQLite 数据库路径 | `../data/studypath.db`（相对 `server/`） |
| `KAOYAN_PAGES` | 页面图片根目录 | `../ocr/work`（相对 `server/`） |
| `KAOYAN_PASSWORD` | 建库/重置时设置 `kaoyan` 账号密码（**必填**，不写入代码） | 无 |
| `ZHIPU_KEY` / `ZHIPU_API_KEY` | OCR AI 复核的可选 API Key | 无 |
| `ASTRBOT_SSH_HOST` / `ASTRBOT_CMD_CONFIG` | 可选：远端读取密钥配置的主机与路径 | 无 |
| `STUDYPATH_MATH_DIR` / `STUDYPATH_408_DIR` | 本地教材 PDF 所在目录 | `materials/math/`、`materials/408/` |
| `STUDYPATH_NGINX_CONF` / `STUDYPATH_NGINX_ANCHOR` | nginx 反代脚本的站点配置路径与插入锚点 | 必填（脚本校验） |
| `HDC` | 手机采集脚本使用的 hdc.exe 路径 | DevEco 自带路径 |

模板见 [.env.example](.env.example)。

## 工具链

### 词表导入与百词斩两遍采集

- 大纲词表由 `server/seeds/words_netem.json` 提供（5530 词 + 中文释义），`build_db.py` 建库时自动灌入，作为释义底库。
- 百词斩词书无法直接导出，用 `tools/phone_vocab_capture.py` 自动滚屏截屏 + OCR 采集（见下）。
  **两遍采集**：先切到「核心词汇」列表，用 `--tag core` 跑一遍；再切到「完整考纲/全部词汇」列表，用 `--tag all` 跑一遍；
  然后用 `tools/import_bcz_words.py` 把两份 JSON 取并集写入 `words` 表。

```bash
# 第 1 遍：手机打开百词斩【核心词汇】的单词列表（筛选选「全部」），保持亮屏
.venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py \
  --tag core --out .tmp/bcz_core.json --swipe-dist 1050 --wait 0.5 --max-screens 500

# 第 2 遍：手机切到【完整考纲/全部词汇】的单词列表，保持亮屏
.venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py \
  --tag all --out .tmp/bcz_all.json --swipe-dist 1050 --wait 0.5 --max-screens 1000

# 合并两遍并集入库（先试跑可加 --dry-run 不改库）
python tools/import_bcz_words.py --core .tmp/bcz_core.json --all .tmp/bcz_all.json --db data/studypath.db

# 只解析一张已有截图（离线测试）：
.venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py --from-img shot.jpg --out .tmp/one.json
```

- 采集脚本会识别页头「共N词」，输出 `list_count`、`tag`、`words`（单词 + `known/overdue/learning/new` 状态；新版百词斩把已学词显示为「下次复习:N天后」，识别为 `learning`，未学习行右侧为空）、`unresolved`、`screens_detail`；脚本只用 `data/studypath.db` 的 `words` 表做提示（`unresolved` 列出不在底库的词供人工复核），**不自动改写/丢弃单词**——实测底库缺很多派生词，按编辑距离“纠错”会改错（recognize→recognise），自动丢短词还会误删 `bun`/`arc` 这类真词。
- 2026-12 新版百词斩列表实测：每屏 10 行、底部悬浮工具条遮住第 9 行（脚本跳过 y∈[0.86H, 0.95H]），`uinput` 惯性约 1.45×，采集步长用 `--swipe-dist 1050`（实际滚 ~6.5 行）才能保证被遮行在下一屏露出；步长 1600 时每屏滚 ~10 行会漏 579 词。
- `import_bcz_words.py` 会校验采集数与页头词数（差超过 2% 默认拒绝写库，确认后可加 `--allow-incomplete`），把 `is_core`（是否核心词）、`bcz_all`（是否完整考纲词）、`bcz_status`、`rank`（核心词按核心表顺序、其余按完整考纲顺序）写入 `words`；未出现在大纲底库的新词会以空释义新增并列出（可再用有道 `dict.youdao.com/suggest` 补齐释义）；`known` 词默认写入已掌握进度（`--no-mark-known` 可关闭）。
- 其它词表导入：`tools/import_words.py` 可单独把 json 词表导入已有 `words` 表（`is_core` 依据词频阈值）。

### OCR 题库管线（可选）

若要把自己的扫描资料转成 App 题库，可参考 `tools/` 与 [docs/ocr-prod-pipeline.md](docs/ocr-prod-pipeline.md)：

1. `tools/ocr_prepare.py` 生成页面清单；
2. `tools/ocr_worker.py` 调用本地 dots.ocr 识别，PaddleOCR 兜底；
3. `tools/ocr_triage.py` 分诊，`tools/ocr_arb.py` 多源仲裁，`tools/ocr_ai_review.py` AI 复核人工队列；
4. `tools/ocr_apply.py` 受规则保护地应用改稿；
5. `tools/build_corpus.py` 解析为结构化语料，`server/build_db.py` 入库；
6. `tools/make_page_jpg.py` 将扫描页压成 JPEG 供 App 查看原页。

> 识别引擎、GPU 与模型权重需自行准备；仓库不包含模型权重、扫描 PDF 与 OCR 产物。

### 政治背诵卡片（可选）

若要把自己的政治扫描资料转成 App 背诵卡片：

1. `tools/politics_ocr.py --pdf <扫描PDF> --tag <标签>`：用 PaddleOCR 对纯扫描 PDF 做行级 OCR（可断点续跑，产物写到 `.tmp/politics_work/<tag>/`）；
2. `tools/politics_cards.py --work .tmp/politics_work --out .tmp/politics_cards.json`：按书结构抽取卡片（标题 / 正文 / 分类 / 来源 / 页码）并轻清洗；**默认剔除时政类卡片**（时政每年都换，旧版对下一年考研无意义；如需保留加 `--include-shizheng`）；
3. `tools/import_politics_cards.py --json .tmp/politics_cards.json --db data/studypath.db`：全量替换写入 `politics_cards` 表（单事务，不动其它表）。

卡片正文是 OCR 整理结果，可能仍有少量错字；扫描 PDF、OCR 产物与卡片 JSON 均不提交仓库。

### 政治阅读库与优题库（可选）

在政治背诵卡片之外，还可以把「核心考案」之类的知识点书和「优题库」做成阅读库 / 选择题题库：

1. `tools/politics_ocr.py --pdf <扫描PDF> --tag <标签> --work .tmp/politics_work/<标签>`：与卡片共用的行级 PaddleOCR；
2. `tools/politics_reader.py --work .tmp/politics_work/hexinkaoan --out .tmp/reader_hexinkaoan.json`：按「学科 → 章 → 节 → 考点」重建层级并抽取正文；
3. `tools/import_reader.py --json .tmp/reader_hexinkaoan.json --db data/studypath.db`：写入 `reader_sources` / `reader_nodes`（按 source 全量替换）；
4. `tools/politics_youku.py --q-work .tmp/politics_work/yt_base_q --a-work .tmp/politics_work/yt_base_a --book pol_yt_base --title "优题库·基础题篇" --out .tmp/pol_yt_base.json`：从优题库「试题册 + 解析册」抽取单选/多选题（题干、4 选项、答案、解析，按章分组）；
5. `tools/politics_youku_more.py adv|zhenti ...`：提高题篇（按综合测试卷分组）与强化真题集（按年份）的选择题抽取；
6. `tools/import_politics_questions.py --json .tmp/pol_yt_base.json --json .tmp/pol_yt_adv.json --json .tmp/pol_yt_zhenti.json --db data/studypath.db`：写入 `books(subject='政治')` 与 `questions`（含 `options` JSON，按 book 全量替换）；
7. 旧库升级：`tools/migrate_db.py --db data/studypath.db`（幂等补 `modules` / `reader_*` 表与 `options` / `deck` 列，并写入默认模块配置）。

> 优题库抽取依赖对应试题册/解析册的 OCR 产物（`yt_base_q` / `yt_base_a` / `yt_adv_q` / `yt_adv_a` / `yt_zhenti`），这些 PDF、OCR 产物与 JSON 均不提交仓库。


## 🔐 安全与脱敏约定（重要）

本仓库已做脱敏处理，**公开仓库内不包含任何真实密码、API Key、Token、证书、服务器域名/IP、SSH 别名或个人路径**。为防止后续误提交，已配置多重保护：

1. **`.gitignore`**：忽略 `.env*`、`app/.sign/`、`sign-config.json5`、`LocalOverrides.ets`、`*.p12/*.p7b/*.cer`、`data/`、`ocr/`、`*.db`、构建产物、`.workbuddy/`、`.tmp/` 等。
2. **私有配置外置**：
   - App 默认后端地址：复制 `LocalOverrides.example.ets` → `LocalOverrides.ets`（已被忽略）；
   - 后端密码与 API Key：使用本机环境变量或未跟踪的 `.env` / 服务器上的 `EnvironmentFile`；
   - 部署站点路径/域名：通过环境变量传给 `deploy/nginx_add_kaoyan.py`。
3. **提交前自动扫描**：安装钩子后每次 `git commit` 会运行 `tools/check_secrets.py --staged`，拦截私钥、常见 Token、真实密码字面量及证书/数据库/签名文件：

```bash
cp tools/hooks/pre-commit .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
```

4. **配置文件中已写安全注释**：`server/app.py`、`server/build_db.py`、`tools/ocr_ai_review.py`、`deploy/*`、`.env.example`、`LocalOverrides.example.ets`、`tools/check_secrets.py` 等文件头部均有「勿提交真实敏感信息」提醒。

> 如果曾误提交密码/密钥：**先改密码/吊销 Key**，再用 `git filter-repo` 等方式清理历史并强制推送；不要只做一次删除提交。

## API 一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 服务说明页（非网页前端） |
| GET | `/api/ping` | 健康检查 |
| POST | `/api/login` | 账号密码登录，返回 Bearer Token |
| GET | `/api/home` | 首页统计与推荐（单词到期数、核心词数 `core_total`、并集总词数 `total`） |
| GET | `/api/books` | 书单与题量 |
| GET | `/api/questions?book=&chapter=&section=&status=&qtype=&limit=&offset=` | 题目列表 |
| GET | `/api/questions/{qid}` | 题目详情 |
| POST | `/api/questions/{qid}/progress` | 标记会了/模糊/错题 |
| POST | `/api/questions/{qid}/favorite` | 收藏/取消收藏 |
| GET | `/api/page/{tag}` | 扫描页图片（JPEG/PNG） |
| GET | `/api/words/queue?limit=&mode=` | 背单词队列（到期复习在前，新词按百词斩核心词 → 其余考纲词的顺序；范围 = 核心 ∪ 完整考纲） |
| POST | `/api/words/{wid}/grade` | 单词认识度反馈（know/fuzzy/unknown） |
| POST | `/api/words/import` | 批量导入/更新词表 |
| GET | `/api/essay/current?week=` | 当前/指定周作文模板句 |
| POST | `/api/essay/{sid}/grade` | 默写结果判定 |
| GET | `/api/politics/today` | 今日政治知识点 |
| GET | `/api/politics/list` | 政治知识点列表 |
| GET | `/api/politics/cards/meta` | 政治背诵卡片分类与来源计数（需登录） |
| GET | `/api/politics/cards?category=&source=&q=&limit=&offset=` | 政治背诵卡片列表（标题 / 110 字预览 / 分类 / 来源 / 页码，支持关键词搜索） |
| GET | `/api/politics/cards/{cid}` | 政治背诵卡片详情（全文 + 同来源上一张/下一张） |
| GET | `/api/modules` | 模块导航配置（App 侧栏 / 内容中心，后台 DB 驱动） |
| GET | `/api/reader/sources` | 通用阅读库来源列表 |
| GET | `/api/reader/{source}/toc?parent=` | 阅读库目录（按 parent 逐层展开） |
| GET | `/api/reader/{source}/search?q=` | 阅读库全文搜索 |
| GET | `/api/reader/node/{nid}` | 阅读库节点详情（含面包屑 / 上节 / 下节） |
| GET | `/api/cards/meta?deck=` | 通用卡片分类与来源计数（按 deck） |
| GET | `/api/cards?deck=&category=&source=&q=&limit=&offset=` | 通用卡片列表（按 deck） |
| GET | `/api/cards/{cid}` | 通用卡片详情（含上一张 / 下一张） |

（完整字段以 `/docs` OpenAPI 文档为准。）

## 版权与免责声明

- 本项目代码以 MIT 协议开源，仅用于学习与技术交流。
- 考研教材、真题等资料的版权归原作者及出版方所有；仓库**不包含**扫描 PDF、OCR 题库文本、页面图等受版权保护内容（`data/`、`ocr/` 已忽略）。
- `server/seeds/` 中的词表等数据来自公开资料整理，如涉及版权问题请联系处理。

## License

[MIT](LICENSE)
