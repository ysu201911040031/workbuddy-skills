# -*- coding: utf-8 -*-
"""环境自检：模型连通性 + Qt 工具链 + deepagents 可用性。

用法：
    python check_env.py            # 只读环境变量里的 ARK_API_KEY
    python check_env.py --key-from-dsh   # 从 ~/.dsh/.credentials.yaml 取 key（不打印值）
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

ARK_BASE = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
ARK_MODEL = os.environ.get("ARK_MODEL", "deepseek-v4-1-flash-261017")
QT_QMAKE = r"C:\Qt\Qt5.12.12\5.12.12\mingw73_64\bin\qmake.exe"
MINGW_MAKE = r"C:\Qt\Qt5.12.12\Tools\mingw730_64\bin\mingw32-make.exe"


def key_from_dsh():
    p = os.path.expanduser("~/.dsh/.credentials.yaml")
    if not os.path.exists(p):
        return None
    txt = open(p, encoding="utf-8", errors="ignore").read()
    m = re.search(r"^\s*ARK_API_KEY\s*:\s*['\"]?([^'\"\s]+)", txt, re.M)
    return m.group(1) if m else None


def check_imports():
    ok = True
    for mod in ("langchain_openai", "langchain_core"):
        try:
            __import__(mod)
            print(f"[ok] import {mod}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"[!!] import {mod} failed: {e}")
    try:
        import deepagents  # noqa: F401
        from deepagents import create_deep_agent
        import inspect
        print("[ok] deepagents, create_deep_agent signature:", inspect.signature(create_deep_agent))
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"[!!] deepagents failed: {e}")
    return ok


def check_llm(key):
    from langchain_openai import ChatOpenAI
    llm = ChatOpenAI(model=ARK_MODEL, base_url=ARK_BASE, api_key=key, timeout=60)
    msg = llm.invoke("只回四个字：联通正常")
    print("[ok] LLM reply:", str(msg.content)[:40].replace("\n", " "))


def check_qt():
    for name, p in (("qmake", QT_QMAKE), ("mingw32-make", MINGW_MAKE)):
        if os.path.exists(p):
            out = subprocess.run([p, "-v"], capture_output=True, text=True, timeout=30).stdout.strip().splitlines()
            print(f"[ok] {name}: {out[0] if out else p}")
        else:
            print(f"[!!] {name} not found at {p}（在 PATH 里找: {shutil.which(name)}）")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-from-dsh", action="store_true")
    a = ap.parse_args()
    print(f"model={ARK_MODEL} base={ARK_BASE}")
    check_qt()
    if not check_imports():
        print("\n依赖未装齐：先运行 setup.ps1（或 uv pip install deepagents langchain-openai）")
        return 1
    key = os.environ.get("ARK_API_KEY") or (key_from_dsh() if a.key_from_dsh else None)
    if not key:
        print("[!!] 没有 ARK_API_KEY（可 export，或用 --key-from-dsh）")
        return 1
    check_llm(key)
    print("\nRESULT: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
