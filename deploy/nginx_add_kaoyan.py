# -*- coding: utf-8 -*-
"""在 nginx 站点配置的 443 server 块中插入 /kaoyan/ 反代（幂等，带时间戳备份）。

⚠️ 敏感配置提醒：
  - 真实站点配置路径、锚点内容等一律通过环境变量传入，禁止写死在仓库中；
  - 用法：
      STUDYPATH_NGINX_CONF=/etc/nginx/conf.d/your-site.conf \
      STUDYPATH_NGINX_ANCHOR='location / { proxy_pass ...; }' \
      python deploy/nginx_add_kaoyan.py
"""
import os
import shutil
import time

# ⚠️ 不要硬编码真实域名 / 服务器路径；以下仅由环境变量提供。
CONF = os.environ.get("STUDYPATH_NGINX_CONF", "").strip()
ANCHOR = os.environ.get("STUDYPATH_NGINX_ANCHOR", "").strip()
if not CONF or not ANCHOR:
    raise SystemExit("请设置环境变量 STUDYPATH_NGINX_CONF 与 STUDYPATH_NGINX_ANCHOR（勿写入仓库）")

BLOCK = """
    # ── StudyPath 后端（反向代理；App Bearer Token 鉴权）──
    location ^~ /kaoyan/ {
        auth_basic off;
        proxy_pass http://127.0.0.1:18081/;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Connection        "";
        proxy_buffering on;
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
        client_max_body_size 20m;
        proxy_redirect ~^/(.*)$ /kaoyan/$1;
    }

"""

s = open(CONF, encoding="utf-8").read()
if "location ^~ /kaoyan/" in s:
    print("already present")
    raise SystemExit(0)
idx = s.find(ANCHOR)
if idx < 0:
    raise SystemExit("anchor not found")
bk = CONF + ".bak-kaoyan-" + time.strftime("%Y%m%d_%H%M%S")
shutil.copyfile(CONF, bk)
s2 = s[:idx] + BLOCK.rstrip("\n") + "\n" + s[idx:]
open(CONF, "w", encoding="utf-8").write(s2)
print("updated, backup:", bk)
