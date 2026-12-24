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
- **学习模块**：数学一 / 408 题库刷题、英语背单词（核心词优先 + 小学初中基础词过滤）、每周作文模板句默写/背诵、政治每日知识点。

> 本项目最初为单人备考自用而写，已做脱敏处理后开源，欢迎参考或改造为自己的复习系统。

## 功能特性

| 模块 | 说明 |
|---|---|
| 📚 题库刷题 | 按书 → 章节 → 题目浏览；会了 / 模糊 / 错题 / 收藏；筛选待做、错题、收藏；660 填空/选择分类 |
| 📝 题目详情 | 题干与答案解析分栏（解析默认遮罩）；KaTeX 数学公式渲染；一键查看扫描原页 |
| 🔤 英语单词 | 看英文想中文，翻面看释义；认识 / 模糊 / 不认识（间隔复习 box 1→6，1/2/4/7/15/30 天）；核心词优先；**小学/初中基础词（`is_basic`）永久不进背诵队列** |
| 📱 词表采集 | `tools/phone_vocab_capture.py`：用 hdc 自动截屏 + 滑动手机里的单词列表（如百词斩），PaddleOCR 识别单词与「已熟识/逾期」状态，供后续写入词库 |
| ✍️ 作文模板句 | 每周一组模板句（8 句），支持「默写」与「背诵」两种模式，可切换上周/下周，按 ISO 周轮换 |
| 🏛️ 政治知识点 | 首页每日一个知识点 + 往期列表；预留后续每日模拟题（单选/多选/大题模板）扩展 |
| 📊 学习概览 | 首页统计已做/错题/收藏、今日任务（单词到期数与核心词总量）、接下来做这些 |
| ⚙️ 设置 | 登录页/设置页可修改后端地址、测试连接、退出登录 |

后端附带种子数据：考研英语大纲词表（5530 词，含词频与核心词标记）、小学/初中基础词表（2430 词，`words_basic.json`）、3 周作文模板句、政治知识点种子等，可按需替换。

## 词库与过滤规则

| 字段 | 含义 |
|---|---|
| `words.is_core` | 核心词。默认 = 大纲词频 ≥ 40 且不在停用词表（约 2381 词）；可用后台 `/api/words/import` 或脚本改写成自己的核心词表（如百词斩某本词书） |
| `words.is_basic` | 小学/初中基础词（`server/seeds/words_basic.json`，约 2430 词，合并小学大纲 441 + 中考词表 1904 + 人教版初中 1987 去重）。**`is_basic=1` 的词彻底不进入背单词队列（新词与复习都不出现），也不计入核心词统计**，避免核心词背完后又开始背 `apple`/`student` 这类基础词 |
| `words.rank` | 词频顺序（越小越优先），用于非核心词排序 |

`/api/words/queue` 的选取顺序：

1. 到期复习词（`word_progress.box>0` 且到期，排除 `is_basic=1`）
2. 新词（未学过的词，`is_basic=0`，`is_core DESC, rank ASC` 排序）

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
│   ├── build_db.py         # SQLite 建库 + 种子数据灌入 + 基础词标记
│   └── seeds/              # words_netem.json / words_basic.json / essay_sentences.json / politics_points.json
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
- 没有语料时也能建库并灌入 `server/seeds/` 的种子数据（词表、基础词标记、作文句、政治知识点），只是题目为空。
- 旧库补 `is_basic` 列：`build_db.py` 启动时会自动 `ALTER TABLE` 补列并重新打标；也可以不重建库、直接对现有 DB 执行 `ALTER TABLE words ADD COLUMN is_basic INTEGER DEFAULT 0` 后重新跑一次 `build_db.py`（不带 `--fresh`）。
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

### 词表导入与基础词过滤

- 大纲词表由 `server/seeds/words_netem.json` 提供，`build_db.py` 建库时自动灌入。
- `tools/import_words.py` 可单独把 json 词表导入已有 `words` 表，并同步打 `is_basic` 标记。
- 想换核心词表（例如换成某本词书/百词斩核心词），把目标词写成 `is_core=1` 即可；`is_basic=1` 的词无论 `is_core` 为何都不会出现在队列里。

### 百词斩 / 手机词表自动采集

`tools/phone_vocab_capture.py` 用于采集手机 App 单词列表（无法导出时）：

1. 手机开启 USB 调试，打开百词斩「单词列表」页，保持亮屏；
2. `hdc list targets` 确认设备已连接；
3. 用装了 PaddleOCR 的环境（如 `.venv-paddle`）运行：

```bash
.venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py \
  --out .tmp/bcz_words.json --swipe-dist 1400 --wait 0.8 --max-screens 500
# 只解析一张已有截图（离线测试）：
.venv-paddle/Scripts/python.exe -X utf8 tools/phone_vocab_capture.py --from-img shot.jpg --out .tmp/one.json
```

输出 JSON 含 `words`（单词 + 状态 `known/overdue/learning/new` + 首次出现屏号）、`unresolved`（未识别/疑似截断的词）、`screens_detail`（每屏原始解析结果）。脚本会用 `data/studypath.db` 的 `words` 表做拼写校验，自动修掉被悬浮气泡遮挡的短前缀碎片。

### OCR 题库管线（可选）

若要把自己的扫描资料转成 App 题库，可参考 `tools/` 与 [docs/ocr-prod-pipeline.md](docs/ocr-prod-pipeline.md)：

1. `tools/ocr_prepare.py` 生成页面清单；
2. `tools/ocr_worker.py` 调用本地 dots.ocr 识别，PaddleOCR 兜底；
3. `tools/ocr_triage.py` 分诊，`tools/ocr_arb.py` 多源仲裁，`tools/ocr_ai_review.py` AI 复核人工队列；
4. `tools/ocr_apply.py` 受规则保护地应用改稿；
5. `tools/build_corpus.py` 解析为结构化语料，`server/build_db.py` 入库；
6. `tools/make_page_jpg.py` 将扫描页压成 JPEG 供 App 查看原页。

> 识别引擎、GPU 与模型权重需自行准备；仓库不包含模型权重、扫描 PDF 与 OCR 产物。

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
| GET | `/api/home` | 首页统计与推荐（单词到期数、核心词数已排除基础词） |
| GET | `/api/books` | 书单与题量 |
| GET | `/api/questions?book=&chapter=&section=&status=&qtype=&limit=&offset=` | 题目列表 |
| GET | `/api/questions/{qid}` | 题目详情 |
| POST | `/api/questions/{qid}/progress` | 标记会了/模糊/错题 |
| POST | `/api/questions/{qid}/favorite` | 收藏/取消收藏 |
| GET | `/api/page/{tag}` | 扫描页图片（JPEG/PNG） |
| GET | `/api/words/queue?limit=&mode=` | 背单词队列（到期复习在前，新词核心词优先；排除 `is_basic=1`） |
| POST | `/api/words/{wid}/grade` | 单词认识度反馈（know/fuzzy/unknown） |
| POST | `/api/words/import` | 批量导入/更新词表 |
| GET | `/api/essay/current?week=` | 当前/指定周作文模板句 |
| POST | `/api/essay/{sid}/grade` | 默写结果判定 |
| GET | `/api/politics/today` | 今日政治知识点 |
| GET | `/api/politics/list` | 政治知识点列表 |

（完整字段以 `/docs` OpenAPI 文档为准。）

## 版权与免责声明

- 本项目代码以 MIT 协议开源，仅用于学习与技术交流。
- 考研教材、真题等资料的版权归原作者及出版方所有；仓库**不包含**扫描 PDF、OCR 题库文本、页面图等受版权保护内容（`data/`、`ocr/` 已忽略）。
- `server/seeds/` 中的词表等数据来自公开资料整理，如涉及版权问题请联系处理。

## License

[MIT](LICENSE)
