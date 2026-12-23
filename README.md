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

- **鸿蒙原生 App**：ArkTS + ArkUI，适配平板（横屏双栏）与手机；离线 KaTeX 渲染数学公式，支持查看扫描原页。
- **自托管后端**：FastAPI + SQLite，单机即可运行，也可通过 nginx 反代 / 隧道暴露为 HTTPS API。
- **完整 OCR 工具链**：本地 `dots.ocr` 主引擎 + PaddleOCR 兜底/仲裁 + AI 复核 + 结构化语料与题库构建脚本（可选，用于把自己的扫描资料变成题库）。

> 本项目最初为单人备考自用而写，现整理脱敏后开源，欢迎参考或改造为自己的复习系统。

## 功能特性

| 模块 | 说明 |
|---|---|
| 📚 题库刷题 | 按书 → 章节 → 题目浏览；会了 / 模糊 / 错题 / 收藏；筛选待做、错题、收藏；660 填空/选择分类 |
| 📝 题目详情 | 题干与答案解析分栏；KaTeX 数学公式渲染；一键查看扫描原页（双指缩放/拖动） |
| 🔤 英语单词 | 看英文想中文，翻面看释义；认识 / 模糊 / 不认识；核心词优先（`is_core`） |
| ✍️ 作文模板句 | 每周一组模板句，支持「默写」与「背诵」两种模式，可切换上周/下周 |
| 🏛️ 政治知识点 | 首页每日一个知识点 + 往期列表；预留后续每日模拟题扩展 |
| 📊 学习概览 | 首页统计已做/错题/收藏、今日任务、下一步推荐 |
| ⚙️ 设置 | 登录页/设置页可修改后端地址、测试连接、退出登录 |

后端附带种子数据：考研英语大纲词表（5530 词，其中核心词 2381）、3 周作文模板句、政治知识点种子等，可按需替换。

## 技术栈

- **App**：HarmonyOS / OpenHarmony API 26（`compatibleSdkVersion 26.0.0`），ArkTS + ArkUI，Stage 模型
- **公式渲染**：本地 KaTeX 0.16.22（`resources/rawfile/katex/*`），Web 组件 + `javaScriptProxy` 回传高度
- **后端**：Python + FastAPI + Uvicorn + SQLite（标准库 `sqlite3`）
- **OCR 管线**（可选）：dots.ocr 1.7B、PaddleOCR PP-StructureV3、GLM 视觉模型复核、规则仲裁/改稿/语料解析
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
│   ├── build_db.py         # SQLite 建库 + 种子数据灌入
│   └── seeds/              # 词表、作文句、政治知识点种子
├── tools/                  # OCR 预处理/识别/仲裁/AI 复核/改稿/语料构建与工具脚本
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
- 没有语料时也能建库并灌入 `server/seeds/` 的种子数据，只是题目为空。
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

模板见 [.env.example](.env.example)。

## 数据与 OCR 管线（可选）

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
| GET | `/api/home` | 首页统计与推荐 |
| GET | `/api/books` | 书单与题量 |
| GET | `/api/questions?book=&chapter=&section=&status=&qtype=&limit=&offset=` | 题目列表 |
| GET | `/api/questions/{qid}` | 题目详情 |
| POST | `/api/questions/{qid}/progress` | 标记会了/模糊/错题 |
| POST | `/api/questions/{qid}/favorite` | 收藏/取消收藏 |
| GET | `/api/page/{tag}` | 扫描页图片（JPEG/PNG） |
| GET | `/api/words/queue` | 背单词队列（核心词优先） |
| POST | `/api/words/{wid}/grade` | 单词认识度反馈 |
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
