#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Everything 本地文件搜索 CLI —— 供 everything-search skill 调用。

双通道自适应：
  1) 优先走 es.exe（Everything 命令行接口），功能最全、无需开启 HTTP Server。
  2) es.exe 不可用时，自动回退到 Everything 内置 HTTP Server（需在 Everything 中开启）。

用法示例：
  python everything_cli.py search "*.py"
  python everything_cli.py search "report" --path D:\\docs --ext pdf,docx --max 50
  python everything_cli.py search "*.log" --size ">10mb" --sort size --json
  python everything_cli.py recent --days 7 --ext docx
  python everything_cli.py biggest --path "C:\\Users" --max 20
  python everything_cli.py count "*.mp4"
  python everything_cli.py doctor

所有输出默认 UTF-8，路径为绝对路径。
"""

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

# 已知的 Everything 安装目录（按优先级尝试）
CANDIDATE_DIRS = [
    r"C:\Program Files\Everything",
    r"C:\Program Files (x86)\Everything",
    r"C:\Everything",
]

# HTTP 回退默认端口
DEFAULT_HTTP_PORTS = [80, 8080, 8081, 8888]

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".config.json")

# 保证 Windows 控制台 UTF-8 输出
if sys.platform == "win32":
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    except Exception:
        pass


def load_config():
    """读取用户配置（可覆盖 es.exe 路径与 HTTP 端口）。"""
    try:
        with open(os.path.abspath(CONFIG_FILE), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def find_es_exe():
    """定位 es.exe。优先配置，其次候选目录，最后 PATH。"""
    cfg = load_config()
    if cfg.get("es_path") and os.path.isfile(cfg["es_path"]):
        return cfg["es_path"]

    # 放到本 skill 的 scripts/ 目录下（推荐做法，一次配置长期可用）
    bundled = os.path.join(os.path.dirname(os.path.abspath(__file__)), "es.exe")
    if os.path.isfile(bundled):
        return bundled

    for d in CANDIDATE_DIRS:
        p = os.path.join(d, "es.exe")
        if os.path.isfile(p):
            return p

    found = shutil.which("es.exe") or shutil.which("es")
    return found


def find_everything_dir():
    """定位 Everything 安装目录（用于报告与 HTTP 回退）。"""
    for d in CANDIDATE_DIRS:
        if os.path.isfile(os.path.join(d, "Everything.exe")):
            return d
    return None


# ---------------------------------------------------------------------------
# 通道 1：es.exe
# ---------------------------------------------------------------------------

def es_search(es_path, query, path=None, ext=None, max_results=100,
              sort=None, size=None, json_out=True, dm=None):
    """调用 es.exe 搜索，返回文件路径列表。"""
    cmd = [es_path]

    # query 为空或 "*" 时不加；es.exe 默认即为全匹配
    if query and query not in ("*", ""):
        # 用户写的 *xxx* 在 es.exe 中是字面量，去掉首尾通配星号更符合直觉
        q = query
        if q.startswith("*") and q.endswith("*") and len(q) > 2:
            q = q.strip("*")
        cmd.append(q)

    # 路径用 -path 参数，避免引号拼接问题
    if path:
        cmd += ["-path", path.rstrip("\\/")]

    # 扩展名：放进查询串（es.exe 的 ext: 语法，多值用分号）
    if ext:
        exts = [e.strip().lstrip(".") for e in ext.split(",") if e.strip()]
        if exts:
            cmd.append("ext:" + ";".join(exts))

    # 大小：查询串语法 size:>10mb（已验证有效）
    if size:
        cmd.append("size:" + size)

    # 注意：es.exe 1.1.0.38 的 dm: 与 ext: 组合会失效，
    # 日期过滤改由调用方在 Python 侧处理（见 dispatch_recent）。
    if sort:
        cmd += ["-sort", sort]
    cmd += ["-n", str(max_results)]
    if json_out:
        cmd += ["-json"]

    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = proc.stdout.decode("utf-8", errors="replace")
        err = proc.stderr.decode("utf-8", errors="replace").strip()
    except subprocess.TimeoutExpired:
        return None, "es.exe 执行超时（60s）"
    except FileNotFoundError:
        return None, "找不到 es.exe"
    except Exception as e:
        return None, "es.exe 执行失败: %s" % e

    if json_out and out.strip():
        try:
            data = json.loads(out)
            if isinstance(data, list):
                raw_list = data
            elif isinstance(data, dict):
                raw_list = data.get("results", data.get("files", []))
            else:
                raw_list = []
            results = []
            for item in raw_list:
                if isinstance(item, dict):
                    # es.exe 1.1.0.x uses "filename"; older/HTTP use "path"
                    results.append(item.get("filename") or item.get("path") or "")
                else:
                    results.append(str(item))
            results = [r.rstrip("\\/") if r.endswith(("\\", "/")) else r for r in results]
            return [r for r in results if r], err
        except json.JSONDecodeError:
            pass

    # 非 JSON 或解析失败：按行处理
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    return lines, err


# ---------------------------------------------------------------------------
# 通道 2：HTTP Server 回退
# ---------------------------------------------------------------------------

def http_search(port, query, path=None, ext=None, max_results=100,
                sort=None, size=None):
    """通过 Everything HTTP Server 搜索。"""
    q = query if query else "*"
    if path:
        q += ' path:"%s"' % path
    if ext:
        q += " ext:" + ext.replace(",", ";")
    if size:
        q += " size:" + size

    params = {
        "search": q,
        "json": "1",
        "path_column": "1",
        "size_column": "1",
        "date_modified_column": "1",
        "count": str(max_results),
    }
    url = "http://127.0.0.1:%d/?%s" % (port, urllib.parse.urlencode(params))
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        return [r.get("path", "") for r in data.get("results", []) if r.get("path")], ""
    except Exception as e:
        return None, "HTTP(%d) 请求失败: %s" % (port, e)


def detect_http_port():
    """探测可用的 Everything HTTP 端口。"""
    cfg = load_config()
    candidates = [cfg["http_port"]] if cfg.get("http_port") else DEFAULT_HTTP_PORTS
    for port in candidates:
        res, err = http_search(port, "*", max_results=1)
        if res is not None:
            return port
    return None


# ---------------------------------------------------------------------------
# 结果格式化
# ---------------------------------------------------------------------------

def fmt_size(path):
    try:
        n = os.path.getsize(path)
    except Exception:
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return "%.1f%s" % (n, unit)
        n /= 1024.0
    return "%.1fPB" % n


def fmt_mtime(path):
    try:
        import datetime
        t = os.path.getmtime(path)
        return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "-"


def print_results(results, as_json=False, show_meta=True, limit=None):
    if as_json:
        if show_meta:
            payload = [{"path": p, "size": os.path.getsize(p) if os.path.exists(p) else None,
                        "mtime": fmt_mtime(p)} for p in results]
        else:
            payload = results
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if not results:
        print("未找到匹配文件。")
        return

    shown = results[:limit] if limit else results
    for i, p in enumerate(shown, 1):
        if show_meta:
            print("%3d. %s  [%s  %s]" % (i, p, fmt_size(p), fmt_mtime(p)))
        else:
            print(p)
    if limit and len(results) > limit:
        print("... 共 %d 条，已显示前 %d 条" % (len(results), limit))


# ---------------------------------------------------------------------------
# 命令实现
# ---------------------------------------------------------------------------

def dispatch_search(args):
    es = find_es_exe()
    channel = None
    results = None
    note = ""

    if es:
        channel = "es.exe"
        results, err = es_search(es, args.query, args.path, args.ext,
                                 args.max, args.sort, args.size, json_out=not args.plain)
        if results is None:
            note = err
    if results is None:
        port = detect_http_port()
        if port:
            channel = "HTTP:%d" % port
            results, err = http_search(port, args.query, args.path, args.ext,
                                       args.max, args.sort, args.size)
            if results is None:
                note = err
        else:
            results = None

    if results is None:
        print("搜索失败：既未找到 es.exe，也无法连接 Everything HTTP Server。", file=sys.stderr)
        if note:
            print("详情：" + note, file=sys.stderr)
        print("提示：运行 `python everything_cli.py doctor` 查看环境诊断。", file=sys.stderr)
        return 2

    if args.quiet:
        return 0

    print("# 通道: %s | 命中: %d" % (channel, len(results)))
    print_results(results, as_json=args.json, show_meta=not args.names_only, limit=args.max)
    return 0


def dispatch_recent(args):
    """查找最近 N 天修改的文件（日期过滤在 Python 侧完成）。"""
    import time

    es = find_es_exe()
    if es:
        # 先取较大候选集（不限日期），再本地按 mtime 过滤
        results, err = es_search(es, args.query or "", args.path, args.ext,
                                 max(2000, args.max * 20), "date-modified", None)
        channel = "es.exe"
    else:
        port = detect_http_port()
        if not port:
            print("需要 es.exe 或已开启的 HTTP Server。", file=sys.stderr)
            return 2
        results, err = http_search(port, args.query or "*", args.path, args.ext, 2000)
        channel = "HTTP:%d" % port

    if results is None:
        print("查询失败：" + (err or "未知错误"), file=sys.stderr)
        return 2

    cutoff = time.time() - args.days * 86400
    fresh = []
    for p in results:
        try:
            if os.path.getmtime(p) >= cutoff:
                fresh.append(p)
        except Exception:
            continue
    fresh.sort(key=lambda x: os.path.getmtime(x), reverse=True)
    fresh = fresh[: args.max]

    print("# 最近 %d 天修改的文件（通道: %s）| 命中: %d" % (args.days, channel, len(fresh)))
    print_results(fresh, as_json=args.json, show_meta=True, limit=args.max)
    return 0


def dispatch_biggest(args):
    """查找最大的文件。"""
    es = find_es_exe()
    if es:
        results, err = es_search(es, args.query or "*", args.path, args.ext,
                                 args.max, "size", None)
    else:
        port = detect_http_port()
        if not port:
            print("需要 es.exe 或已开启的 HTTP Server。", file=sys.stderr)
            return 2
        results, err = http_search(port, args.query or "*", args.path, args.ext, args.max)
    if results is None:
        print("查询失败：" + (err or "未知错误"), file=sys.stderr)
        return 2

    # 本地按大小排序兜底
    def safe_size(p):
        try:
            return os.path.getsize(p)
        except Exception:
            return 0
    results.sort(key=safe_size, reverse=True)

    print("# 最大的 %d 个文件 | 命中: %d" % (args.max or 20, len(results)))
    print_results(results, as_json=args.json, show_meta=True, limit=args.max)
    return 0


def dispatch_count(args):
    es = find_es_exe()
    if es:
        results, err = es_search(es, args.query, args.path, args.ext, 1000000)
    else:
        port = detect_http_port()
        if not port:
            print("需要 es.exe 或已开启的 HTTP Server。", file=sys.stderr)
            return 2
        results, err = http_search(port, args.query, args.path, args.ext, 1000000)
    if results is None:
        print("查询失败：" + (err or "未知错误"), file=sys.stderr)
        return 2
    print(json.dumps({"query": args.query, "count": len(results)}, ensure_ascii=False))
    return 0


def dispatch_doctor(_args):
    """环境诊断。"""
    info = {
        "everything_dir": find_everything_dir(),
        "es_exe": find_es_exe(),
        "http_port": None,
        "channels": [],
    }
    if info["es_exe"]:
        info["channels"].append("es.exe（推荐，无需 HTTP Server）")
    port = detect_http_port()
    if port:
        info["http_port"] = port
        info["channels"].append("HTTP Server 端口 %d" % port)

    print(json.dumps(info, ensure_ascii=False, indent=2))
    if not info["channels"]:
        print("\n[!] 未检测到可用通道。请二选一：", file=sys.stderr)
        print("    A) 下载 es.exe 放入 Everything 安装目录：", file=sys.stderr)
        print("       https://www.voidtools.com/ES-1.1.0.38.x64.zip", file=sys.stderr)
        print("    B) 在 Everything 中开启 HTTP Server（工具 → 选项 → HTTP 服务器）", file=sys.stderr)
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(description="Everything 本地文件搜索工具")
    sub = p.add_subparsers(dest="command")

    def common(sp):
        sp.add_argument("query", nargs="?", default="", help="搜索关键词（支持通配符如 *.py）")
        sp.add_argument("--path", "-p", help="限定搜索目录")
        sp.add_argument("--ext", "-e", help="扩展名过滤，逗号分隔，如 pdf,docx")
        sp.add_argument("--max", "-m", type=int, default=100, help="最多返回条数")
        sp.add_argument("--sort", "-s", choices=["name", "path", "size", "date-modified", "date-created"],
                        help="排序字段")
        sp.add_argument("--size", help="大小过滤，如 >10mb、<1kb")
        sp.add_argument("--json", action="store_true", help="输出 JSON")
        sp.add_argument("--plain", action="store_true", help="不使用 es.exe 的 JSON 输出")
        sp.add_argument("--names-only", action="store_true", help="只输出路径")
        sp.add_argument("--quiet", "-q", action="store_true", help="静默模式")

    sp = sub.add_parser("search", help="通用搜索")
    common(sp)
    sp.set_defaults(func=dispatch_search)

    sp = sub.add_parser("recent", help="最近修改的文件")
    common(sp)
    sp.add_argument("--days", "-d", type=int, default=7, help="最近 N 天")
    sp.set_defaults(func=dispatch_recent)

    sp = sub.add_parser("biggest", help="最大的文件")
    common(sp)
    sp.set_defaults(func=dispatch_biggest)

    sp = sub.add_parser("count", help="统计命中数量")
    common(sp)
    sp.set_defaults(func=dispatch_count)

    sp = sub.add_parser("doctor", help="环境诊断")
    sp.set_defaults(func=dispatch_doctor)

    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
