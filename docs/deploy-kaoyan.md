# StudyPath 后端部署与运维

> 本文给出通用部署拓扑与命令示例，真实域名、IP、账号、路径均以 `<...>` 占位。
> ⚠️ 请勿把真实服务器信息、密码、密钥、内网域名写进仓库或提交到 Git！

## 1. 链路

```
鸿蒙 App ──HTTPS──> https://<your-domain>/kaoyan/...
                     │  前置 nginx（443，location ^~ /kaoyan/，auth_basic off）
                     │  proxy_pass http://127.0.0.1:18081/
                     ▼
                  nginx 127.0.0.1:18081  ← 可选：反向 SSH 隧道（从内网机器转发）
                     ▼
                  内网后端 127.0.0.1:18081  uvicorn app:app（systemd: kaoyan.service）
                     ├─ SQLite  /opt/studypath/data/studypath.db
                     └─ 页面图  /opt/studypath/pages_root/<book>/pages/<tag>.jpg
```

也可直接让 nginx 反代到后端监听端口（无隧道场景）。

## 2. 后端文件与命令

| 项 | 位置（示例） |
|---|---|
| 代码 | `/opt/studypath/app.py`（本地 `server/app.py`） |
| venv | `/opt/studypath/venv`（fastapi / uvicorn） |
| DB | `/opt/studypath/data/studypath.db`（本地 `data/studypath.db`） |
| 页面图 | `/opt/studypath/pages_root/<book>/pages/<tag>.jpg`（本地 `data/pages`，由 `tools/make_page_jpg.py` 从 PNG 压缩） |
| systemd | `/etc/systemd/system/kaoyan.service`（模板见 `deploy/kaoyan.service`） |

```bash
# 示例：更新代码/DB 后（把占位符换成你的服务器与路径）
scp server/app.py <your-server>:/opt/studypath/app.py
scp data/studypath.db <your-server>:/opt/studypath/data/studypath.db
ssh <your-server> "sudo systemctl restart kaoyan.service"
ssh <your-server> "journalctl -u kaoyan.service -n 50 --no-pager"
```

> 后端 18081 端口仅为示例，避开服务器上已占用的端口即可。

## 3. nginx 反代

- 在 443 server 块中插入 `location ^~ /kaoyan/`（通过环境变量指定站点配置与锚点）：

```bash
STUDYPATH_NGINX_CONF=/etc/nginx/conf.d/<your-site>.conf \
STUDYPATH_NGINX_ANCHOR='location / {' \
python deploy/nginx_add_kaoyan.py
```

- 校验/重载：`sudo nginx -t && sudo systemctl reload nginx`
- `/kaoyan/` 关闭了 Basic Auth（`auth_basic off`），由后端 Bearer Token 鉴权。
- ⚠️ 站点配置文件路径、域名、上游端口都只保留在服务器本地，不进 Git。

## 4. 账号与数据

- 账号固定为 `kaoyan`；密码仅在首次建库/重置时通过环境变量传入：

```bash
KAOYAN_PASSWORD='<强密码>' python server/build_db.py \
  --corpus ocr/corpus --db data/studypath.db --work ocr/work --fresh
```

- ⚠️ `KAOYAN_PASSWORD` 不要写进脚本/文档/仓库；`data/studypath.db` 含用户与密码哈希，已忽略，切勿提交。
- 登录：`POST /api/login {username,password}` → `{token}`，之后 `Authorization: Bearer <token>`。
- 重建题库：`python tools/build_corpus.py --work ocr/work/<book> --out ocr/corpus/<book>.json` → `build_db.py ...`（`--fresh` 会清空 sessions/progress，先备份 DB）。
- 页面图重压：`.venv-ocr/Scripts/python tools/make_page_jpg.py --width 1500 --quality 80`，产物 `data/pages/<book>/pages/*.jpg`。

## 5. 本地自测

```bash
KAOYAN_PASSWORD='<强密码>' python server/build_db.py --corpus ocr/corpus --db data/studypath.db --work ocr/work
cd server && ../.venv-server/Scripts/python -m uvicorn app:app --host 127.0.0.1 --port 8080
curl http://127.0.0.1:8080/api/ping
```
