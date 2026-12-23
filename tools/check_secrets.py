#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""提交前敏感信息守门员（本地钩子调用，也可手动运行）。

用法：
  python -X utf8 tools/check_secrets.py --staged   # 只检查本次暂存区（pre-commit）
  python -X utf8 tools/check_secrets.py --all      # 检查工作区待提交范围的文本文件

⚠️ 本文件是公开的！请勿在里面写入你真实的域名/IP/密码/密钥（哪怕是正则示例）。
   它只做通用模式拦截；真正的敏感配置必须放本地未跟踪文件（.env / LocalOverrides.ets / .sign/）。

安装钩子：
  cp tools/hooks/pre-commit .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit
"""
import argparse
import os
import re
import subprocess
import sys

# 禁止提交的文件路径 / 扩展名（任何情况下都不应进入 Git）
FORBIDDEN_PATH_PATTERNS = [
    (r"(^|/)\.env($|\.)", "环境变量文件（除非是 .env.example 模板）"),
    (r"(^|/)LocalOverrides\.ets$", "App 私有后端地址覆盖文件"),
    (r"(^|/)sign-config\.json5$", "鸿蒙签名配置（含证书密码）"),
    (r"(^|/)\.sign/", "鸿蒙签名目录"),
    (r"\.(p12|p7b|cer|key|pem|jks|keystore|pfx)$", "证书/私钥文件"),
    (r"\.(hap|har|hsp|app|appx|aab)$", "打包产物"),
    (r"\.(db|sqlite|sqlite3)$", "SQLite 数据库"),
    (r"(^|/)(\.workbuddy|\.tmp|\.cache)/", "本地工作区/缓存"),
    (r"(^|/)(data|ocr/work)/", "本地数据/OCR 中间产物"),
]
ALLOW_PATHS = {
    ".env.example",
    "app/entry/src/main/ets/common/LocalOverrides.example.ets",
}

# 高置信度密钥内容模式
SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"), "私钥内容"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "GitHub Token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "GitHub Token"),
    (re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}\b"), "API Key（sk-*）"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS Access Key"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "Slack Token"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"), "Google API Key"),
]

# 敏感环境变量赋值（非占位符才拦截）
ENV_PAT = re.compile(
    r"(?im)^\s*(?:export\s+)?(KAOYAN_PASSWORD|ZHIPU_KEY|ZHIPU_API_KEY|"
    r"ASTRBOT_SSH_HOST|ASTRBOT_CMD_CONFIG|STUDYPATH_NGINX_CONF)\s*=\s*['\"]?([^\s'\"#]+)"
)
PLACEHOLDER_HINTS = ("change-me", "your-", "<", ">", "example", "placeholder", "xxx", "****", "${", "$(", "test")


def is_placeholder(val: str) -> bool:
    low = val.lower()
    if len(val) < 4:
        return True
    return any(h in low for h in PLACEHOLDER_HINTS)


def check_text(path: str, text: str):
    problems = []
    # build-profile.json5 若被 DevEco 写入签名材料（证书路径/密码），必须拦截
    if path.replace("\\", "/").endswith("build-profile.json5"):
        if re.search(r"signingConfigs\s*\"?\s*:\s*\[\s*\{", text) or re.search(
            r'"(?:certpath|storeFile|storePassword|keyPassword)"\s*:', text
        ):
            problems.append((path, 0, "build-profile.json5 含真实签名配置/证书路径，请勿提交（可用 git update-index --skip-worktree 忽略本地改动）"))
    for rx, label in SECRET_PATTERNS:
        for m in rx.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            problems.append((path, line, f"疑似{label}，请删除并轮换该密钥"))
    for m in ENV_PAT.finditer(text):
        name, val = m.group(1), m.group(2)
        if not is_placeholder(val):
            line = text.count("\n", 0, m.start()) + 1
            masked = (val[:2] + "***") if len(val) > 2 else "***"
            problems.append((path, line, f"敏感变量 {name} 含非占位值 ({masked})，请改用本机环境变量"))
    return problems


def check_path(path: str):
    p = path.replace("\\", "/")
    if p in ALLOW_PATHS or p.endswith(".env.example"):
        return []
    for pat, why in FORBIDDEN_PATH_PATTERNS:
        if re.search(pat, p):
            return [(path, 0, f"禁止提交该文件：{why}；如为误添加请 git rm --cached 并从历史清除")]
    return []


def scan_paths(paths):
    problems = []
    for p in paths:
        if not p or not os.path.isfile(p):
            continue
        problems.extend(check_path(p))
        try:
            raw = open(p, "rb").read()
        except Exception:
            continue
        if b"\x00" in raw[:8192]:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", errors="replace")
        problems.extend(check_text(p, text))
    return problems


def staged_files():
    out = subprocess.check_output(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"], stderr=subprocess.DEVNULL
    )
    return [x for x in out.decode("utf-8", errors="replace").split("\0") if x]


def all_files():
    out = subprocess.check_output(["git", "ls-files", "-z"], stderr=subprocess.DEVNULL)
    return [x for x in out.decode("utf-8", errors="replace").split("\0") if x]


def main():
    ap = argparse.ArgumentParser(description="StudyPath 提交前敏感信息扫描")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--staged", action="store_true", help="检查暂存区（pre-commit 用）")
    g.add_argument("--all", action="store_true", help="检查所有已跟踪文件")
    args = ap.parse_args()
    files = staged_files() if args.staged else all_files()
    probs = scan_paths(files)
    if not probs:
        print("[check_secrets] OK：未发现敏感的密码/密钥/证书/私有配置（%d 个文件）" % len(files))
        return 0
    print("[check_secrets] ❌ 发现疑似敏感内容，已阻止提交！", file=sys.stderr)
    for path, line, why in probs:
        loc = f"{path}:{line}" if line else path
        print(f"  - {loc} :: {why}", file=sys.stderr)
    print("\n处理建议：", file=sys.stderr)
    print("  1) 敏感值改放本机未跟踪文件（.env / app/.../LocalOverrides.ets / .sign/），不要入库；", file=sys.stderr)
    print("  2) 已误提交的文件执行 git rm --cached <file> 并加入 .gitignore；", file=sys.stderr)
    print("  3) 若密钥已泄露，立即修改密码/吊销 Key，再清理 Git 历史。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
