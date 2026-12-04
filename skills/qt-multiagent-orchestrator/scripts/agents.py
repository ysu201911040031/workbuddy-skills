# -*- coding: utf-8 -*-
"""多 Agent 协同开发（deepagents 0.7.43 实测），支持项目配置：Qt 目录 / 构建 / 验证 / 写作用域。

用法：
    python agents.py --config projects/demo.json --task "..." --dry
    python agents.py --config projects/demo.json --task "..."            # 派活 + 构建 + 验证闸门
    python agents.py --project . --task "..." --dry                      # 不靠配置的临时用法

配置字段（JSON）：
    project      项目根（绝对路径）
    build_dir    执行 qmake 的子目录（相对 project）；为空则不构建
    build_cmd    构建命令（默认 qmake && mingw32-make）
    verify_cmd   验收命令（如 bash checks/verify-rules.sh），失败即任务失败
    ignore       list_files 跳过的 glob 模式
    role_map     角色 -> 可写目录（相对 project，可为字符串或数组；null = 只读）
    extra_prompt 追加给 architect 的项目知识（可空）
"""
import argparse
import fnmatch
import json
import os
import subprocess
import sys

from langchain_core.tools import tool

QT_ROOT = r"C:\Qt\Qt5.12.12"
QMAKE = os.path.join(QT_ROOT, r"5.12.12\mingw73_64\bin\qmake.exe")
MAKE = os.path.join(QT_ROOT, r"Tools\mingw730_64\bin\mingw32-make.exe")
MINGW_BIN = os.path.join(QT_ROOT, r"Tools\mingw730_64\bin")
QT_BIN = os.path.join(QT_ROOT, r"5.12.12\mingw73_64\bin")

ARK_BASE = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
ARK_MODEL = os.environ.get("ARK_MODEL", "deepseek-v4-1-flash-261017")

DEFAULT_IGNORE = ["build", "build-*", ".git", "__pycache__", ".venv", "*.zip", "*.tar", "Bin*", "_backup"]

ROLE_PROMPTS = {
    "architect": """你是架构 agent（只读）。规矩：
1) 先 list_files / read_file 看清结构，不猜路径；
2) 输出「改动清单 + 接口签名 + 验收命令」；
3) 用 task 工具把模块派给 core / ui / test，description 必须含：要改的文件、契约、验收标准；
4) 不写文件（无写权限）。""",
    "core": """你是 core 模块 agent，只能改被授权的目录（越界写入会被拒绝）。
只动业务/算法/数据层，不碰 UI 排版；遵守 architect 的接口契约。回报：改了哪些文件、为什么、构建结果。""",
    "ui": """你是 ui 模块 agent，只能改被授权的目录。
只做界面与交互，业务逻辑调 core 的公开接口；信号槽连接写清楚。回报：改了什么、构建结果。""",
    "test": """你是测试 agent，只能改被授权的目录。
写可执行校验或用例，跑一遍贴真实输出，不许编造。不要在子目录里跑 qmake（会污染目录）。""",
}


def make_tools(project: str, write_scope, ignore):
    proj = os.path.abspath(project)
    scopes = []
    if write_scope:
        scopes = [write_scope] if isinstance(write_scope, str) else list(write_scope)
    scopes = [s.replace("\\", "/").rstrip("/") for s in scopes]

    def _abs(rel: str) -> str:
        p = os.path.abspath(os.path.join(proj, rel))
        if not (p == proj or p.startswith(proj + os.sep)):
            raise ValueError(f"路径越界: {rel}")
        return p

    def _ignored(name: str) -> bool:
        return any(fnmatch.fnmatch(name, pat) for pat in ignore)

    @tool
    def list_files(subdir: str = ".") -> str:
        """列出项目文件（相对路径），已按 ignore 规则过滤构建产物与大文件。"""
        root = _abs(subdir)
        out = []
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not _ignored(d)]
            for f in files:
                if _ignored(f):
                    continue
                out.append(os.path.relpath(os.path.join(base, f), proj).replace("\\", "/"))
            if len(out) > 400:
                break
        return "\n".join(sorted(out)[:400])

    @tool
    def read_file(relpath: str) -> str:
        """读取项目内文本文件（相对路径）。"""
        with open(_abs(relpath), encoding="utf-8", errors="replace") as fh:
            return fh.read()[:20000]

    @tool
    def run_shell(command: str, cwd: str = "") -> str:
        """在项目内执行命令（构建/校验/测试），输出截断到 4000 字符。"""
        env = dict(os.environ)
        tmpdir = os.path.join(proj, ".tmp")
        try:
            os.makedirs(tmpdir, exist_ok=True)   # Windows 下并发创建可能抛 WinError 5
        except OSError:
            tmpdir = os.environ.get("TEMP") or proj
        env["TMP"] = env["TEMP"] = tmpdir
        env["SHELL"] = r"C:\Windows\System32\cmd.exe"
        env["QT_QPA_PLATFORM"] = env.get("QT_QPA_PLATFORM", "offscreen")
        env["PATH"] = os.pathsep.join([QT_BIN, MINGW_BIN, r"C:\Windows\system32", r"C:\Windows"])
        work = _abs(cwd) if cwd else proj
        try:
            r = subprocess.run(command, shell=True, cwd=work, env=env, capture_output=True,
                               text=True, timeout=900, encoding="utf-8", errors="replace")
            return f"exit={r.returncode}\n" + ((r.stdout or "") + (r.stderr or ""))[-4000:]
        except subprocess.TimeoutExpired:
            return "exit=timeout(900s)"

    tools = [list_files, read_file, run_shell]

    @tool
    def write_file(relpath: str, content: str) -> str:
        """写入项目内文件（相对路径），只允许授权目录。"""
        if not scopes:
            return "拒绝：本 agent 只读"
        norm = relpath.replace("\\", "/")
        if not any(norm.startswith(s + "/") for s in scopes):
            return f"拒绝：只允许写入 {scopes}（{norm}）"
        p = _abs(norm)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        return f"已写入 {norm}（{len(content)} 字符）"

    tools.append(write_file)
    return tools


def _key_from_dsh():
    import re
    p = os.path.expanduser("~/.dsh/.credentials.yaml")
    if not os.path.exists(p):
        return ""
    txt = open(p, encoding="utf-8", errors="ignore").read()
    m = re.search(r"^\s*ARK_API_KEY\s*:\s*['\"]?([^'\"\s]+)", txt, re.M)
    return m.group(1) if m else ""


def build_llm():
    from langchain_openai import ChatOpenAI
    key = os.environ.get("ARK_API_KEY", "") or _key_from_dsh()
    if not key:
        raise SystemExit("缺少 ARK_API_KEY")
    return ChatOpenAI(model=ARK_MODEL, base_url=ARK_BASE, api_key=key, timeout=300)


def load_cfg(args):
    cfg = {
        "project": args.project or os.getcwd(),
        "build_dir": "", "build_cmd": "", "verify_cmd": "",
        "ignore": DEFAULT_IGNORE,
        "role_map": {"architect": None, "core": "core", "ui": "ui", "test": "tests"},
        "extra_prompt": "",
    }
    if args.config:
        with open(args.config, encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    if args.project:
        cfg["project"] = args.project
    return cfg


def build_agent(cfg, llm):
    from deepagents import create_deep_agent
    from deepagents.middleware.filesystem import FilesystemPermission

    role_map = cfg["role_map"]
    ignore = cfg.get("ignore") or DEFAULT_IGNORE
    subagents = [
        {
            "name": role,
            "description": f"{role}，写作用域 {role_map.get(role)}",
            "system_prompt": ROLE_PROMPTS[role],
            "tools": make_tools(cfg["project"], role_map.get(role), ignore),
            "model": llm,
        }
        for role in ("core", "ui", "test")
    ]
    return create_deep_agent(
        model=llm,
        tools=make_tools(cfg["project"], None, ignore),
        system_prompt=ROLE_PROMPTS["architect"] + "\n\n" + (cfg.get("extra_prompt") or "")
        + f"\n\n项目根：{cfg['project']}\n构建目录：{cfg.get('build_dir') or '(不构建)'}"
        + f"\n验收命令：{cfg.get('verify_cmd') or '(未配置)'}",
        subagents=subagents,
        permissions=[FilesystemPermission(operations=["write"], paths=["/**"], mode="deny")],
    )


def gate(cfg):
    proj = cfg["project"]
    rc_all = 0
    if cfg.get("build_dir"):
        cmd = cfg.get("build_cmd") or f'"{QMAKE}" && "{MAKE}" -j4'
        print(f"[gate] 构建 @ {cfg['build_dir']}: {cmd}")
        env = dict(os.environ)
        env["PATH"] = os.pathsep.join([QT_BIN, MINGW_BIN, r"C:\Windows\system32", r"C:\Windows"])
        tmpdir = os.path.join(proj, ".tmp")
        try:
            os.makedirs(tmpdir, exist_ok=True)
        except OSError:
            tmpdir = os.environ.get("TEMP") or proj
        env["TMP"] = env["TEMP"] = tmpdir
        env["SHELL"] = r"C:\Windows\System32\cmd.exe"
        r = subprocess.run(cmd, shell=True, cwd=os.path.join(proj, cfg["build_dir"]), env=env,
                           capture_output=True, text=True, timeout=1800, encoding="utf-8", errors="replace")
        print(f"[gate] exit={r.returncode}\n" + ((r.stdout or "") + (r.stderr or ""))[-1200:])
        rc_all = rc_all or r.returncode
    if cfg.get("verify_cmd"):
        print(f"[gate] 验收: {cfg['verify_cmd']}")
        r = subprocess.run(cfg["verify_cmd"], shell=True, cwd=proj,
                           capture_output=True, text=True, timeout=900, encoding="utf-8", errors="replace")
        print(f"[gate] exit={r.returncode}\n" + ((r.stdout or "") + (r.stderr or ""))[-1500:])
        rc_all = rc_all or r.returncode
    return rc_all


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--project")
    ap.add_argument("--task", required=True)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--no-gate", action="store_true")
    a = ap.parse_args()

    cfg = load_cfg(a)
    project = os.path.abspath(cfg["project"])
    if not os.path.isdir(project):
        print("项目目录不存在:", project)
        return 2
    cfg["project"] = project
    llm = build_llm()
    agent = build_agent(cfg, llm)

    if a.dry:
        print(f"[dry] architect（{ARK_MODEL}）")
        out = agent.invoke({"messages": f"任务：{a.task}\n只做勘察与契约，不要派活、不要构建。"})
        print((out["messages"][-1].content if isinstance(out, dict) else str(out))[:4000])
        return 0

    print(f"[1/2] architect 统筹派活（{ARK_MODEL}）")
    out = agent.invoke({"messages": f"任务：{a.task}\n按契约派给 core/ui/test，汇总结果并给构建结论。"})
    print((out["messages"][-1].content if isinstance(out, dict) else str(out))[:4000])
    if a.no_gate:
        return 0
    print("[2/2] 闸门")
    return gate(cfg)


if __name__ == "__main__":
    sys.exit(main())
