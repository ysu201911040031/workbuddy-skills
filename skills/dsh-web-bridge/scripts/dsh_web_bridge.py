# -*- coding: utf-8 -*-
"""DSH Web 跳板：让虚拟桌面（或其他会话）的浏览器接入真实桌面的 DeepSeek Harness。

背景（为什么需要这东西）
------------------------
Harness 桌面版分层：Electron 主进程 -> Host 子进程 -> Web 界面（回环端口）。
Host 把 url 通过 IPC 交给主进程，url 里带一次性 launch token；该 token 由
`randomBytes` 生成，只存在进程内存的 WeakMap，不落盘、不进日志、无法推导。
所以第二个 Harness 实例拿不到入口，只能让浏览器"连"过去。

鉴权原理
--------
浏览器 Cookie 用持久化密钥签名（不是 launch token）：
    ~/.dsh/.credentials.yaml
      records.client-connection/browser-session.payload.secret
Cookie 结构：
    v1.<base64url(JSON payload)>.<base64url(HMAC-SHA256(secret, body))>
    payload = {version:1, authority:"127.0.0.1:<port>", issuedAt, expiresAt}
    cookie 名 = "dsh-auth-" + base64url(SHA256(authority))
该 Cookie 是 HttpOnly，JS 写不了，浏览器也不接受 Authorization 头，
所以必须由服务端 Set-Cookie —— 这就是本脚本存在的原因。

用法
----
    python dsh_web_bridge.py                  # 自动探测 Host 端口
    python dsh_web_bridge.py --port 54197     # 手工指定
    python dsh_web_bridge.py --listen 54200   # 改跳板端口
    python dsh_web_bridge.py --check          # 只体检，不起服务

浏览器访问 http://127.0.0.1:54200/ 即可进入 Harness 界面。
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

CREDENTIALS = os.path.expanduser(r"~\.dsh\.credentials.yaml")
SECRET_RECORD = "client-connection/browser-session"
DEFAULT_LISTEN = 54200
COOKIE_TTL_DAYS = 7
# 不是 Web 界面的端口：8326 是 OpenAI 兼容网关，9230 是 inspector
SKIP_PORTS = {8326, 9230}

_state = {"authority": None, "secret": None}


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def read_secret() -> str:
    """读持久化签名密钥。密钥不写死在脚本里，避免随脚本泄露。"""
    if _state["secret"]:
        return _state["secret"]
    try:
        with open(CREDENTIALS, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise SystemExit("读不到凭据文件 %s：%s" % (CREDENTIALS, exc))

    block = re.search(
        r"^\s{2}%s:\s*$(.*?)(?=^\s{2}\S|\Z)" % re.escape(SECRET_RECORD),
        text,
        re.M | re.S,
    )
    if not block:
        raise SystemExit("凭据文件里没有 %s 记录（Harness 还没生成？）" % SECRET_RECORD)
    found = re.search(r"secret:\s*([A-Za-z0-9_\-]+)", block.group(1))
    if not found:
        raise SystemExit("凭据记录里没有 secret 字段")
    _state["secret"] = found.group(1)
    return _state["secret"]


def host_candidates():
    """列出 Harness 进程监听的回环端口。

    不依赖 psutil：调 PowerShell 拿端口，免得为一个跳板去装第三方包。
    """
    ps = (
        "$pids = Get-Process -Name 'DeepSeek Harness' -ErrorAction SilentlyContinue | "
        "Select-Object -ExpandProperty Id;"
        "if (-not $pids) { exit 0 };"
        "Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | "
        "Where-Object { $pids -contains $_.OwningProcess -and "
        "$_.LocalAddress -in @('127.0.0.1','::1') } | "
        "Select-Object -ExpandProperty LocalPort -Unique"
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
    except Exception:
        return []
    ports = set()
    for line in out.splitlines():
        line = line.strip()
        if line.isdigit():
            ports.add(int(line))
    return sorted(p for p in ports if p not in SKIP_PORTS)


def looks_like_host(port: int, timeout: float = 2.0) -> bool:
    """无 Cookie 探一次：命中 'dsh web authentication required' 就是 Host。"""
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:%d/" % port, headers={"Host": "127.0.0.1:%d" % port}
        )
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except urllib.error.HTTPError as exc:
        body = exc.read(200).decode("utf-8", "ignore").lower()
        return exc.code == 401 and "dsh web" in body
    except Exception:
        return False


def discover() -> str:
    ports = host_candidates()
    for port in ports:
        if looks_like_host(port):
            return "127.0.0.1:%d" % port
    raise SystemExit(
        "没找到 Harness Web 端口（候选 %s）。Harness 开着吗？或用 --port 指定。" % (ports or "无")
    )


def build_cookie(authority: str, secret_b64: str):
    secret = base64.urlsafe_b64decode(secret_b64 + "=" * (-len(secret_b64) % 4))
    now = int(time.time() * 1000)
    max_age = COOKIE_TTL_DAYS * 24 * 3600
    payload = {
        "version": 1,
        "authority": authority,
        "issuedAt": now,
        "expiresAt": now + max_age * 1000,
    }
    body = b64u(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(secret, body.encode(), hashlib.sha256).digest()
    value = "v1.%s.%s" % (body, b64u(sig))
    name = "dsh-auth-" + b64u(hashlib.sha256(authority.encode()).digest())
    return name, value, max_age


class Handler(BaseHTTPRequestHandler):
    server_version = "DshWebBridge/1.0"

    def do_GET(self):
        authority = _state["authority"]
        if authority is None:
            try:
                authority = discover()
            except SystemExit as exc:
                self.send_error(503, str(exc))
                return
            _state["authority"] = authority
        name, value, max_age = build_cookie(authority, read_secret())
        self.send_response(303)
        self.send_header(
            "Set-Cookie",
            "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax"
            % (name, value, max_age),
        )
        self.send_header("Location", "http://%s/" % authority)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def log_message(self, fmt, *args):
        print(
            "%s [cookie-jump] %s -> %s"
            % (time.strftime("%H:%M:%S"), fmt % args, _state["authority"]),
            flush=True,
        )


def check() -> int:
    """体检：密钥、端口、鉴权是否都通。"""
    print("[1] 凭据密钥 : ", end="")
    try:
        print("OK (len=%d)" % len(read_secret()))
    except SystemExit as exc:
        print("FAIL -", exc)
        return 1

    print("[2] 端口候选 : ", end="")
    ports = host_candidates()
    print(ports or "无")

    print("[3] 识 别 Host: ", end="")
    try:
        authority = discover()
        print(authority)
    except SystemExit as exc:
        print("FAIL -", exc)
        return 1

    print("[4] 签 Cookie: ", end="")
    name, value, _ = build_cookie(authority, read_secret())
    print("OK (%s)" % name[:28] + "...")

    print("[5] 带 Cookie: ", end="")
    try:
        req = urllib.request.Request(
            "http://%s/" % authority,
            headers={"Host": authority, "Cookie": "%s=%s" % (name, value)},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            size = len(resp.read())
        print("HTTP %d, %d bytes" % (resp.status, size))
        if resp.status != 200 or size < 1000:
            print("    -> 异常：状态或体积不对")
            return 1
    except Exception as exc:
        print("FAIL -", exc)
        return 1

    print("\n结论：链路可用。浏览器访问 http://127.0.0.1:%d/ 即可。" % DEFAULT_LISTEN)
    return 0


def main():
    ap = argparse.ArgumentParser(description="DSH Web 跳板")
    ap.add_argument("--port", type=int, help="Harness Web 端口，缺省自动探测")
    ap.add_argument("--listen", type=int, default=DEFAULT_LISTEN, help="跳板监听端口")
    ap.add_argument("--check", action="store_true", help="只体检，不起服务")
    args = ap.parse_args()

    if args.check:
        sys.exit(check())

    if args.port:
        _state["authority"] = "127.0.0.1:%d" % args.port
    else:
        _state["authority"] = discover()

    print(
        "%s listening on http://127.0.0.1:%d/  ->  %s"
        % (time.strftime("%Y-%m-%d %H:%M:%S"), args.listen, _state["authority"]),
        flush=True,
    )
    HTTPServer(("127.0.0.1", args.listen), Handler).serve_forever()


if __name__ == "__main__":
    main()
