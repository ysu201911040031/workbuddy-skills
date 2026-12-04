# -*- coding: utf-8 -*-
"""orchestrator.py —— deepagents 当大脑，DSH 当手。

它做什么
--------
给我一个目标，它自己跑这个闭环：

    勘察环境 -> 拆解成可独立派发的分片 -> 派给 DSH -> 读回真实结果
    -> 按验收口径判合格/不合格 -> 不合格生成返工单再派 -> 汇总

它不做什么
----------
- **不直接改仓库**。所有写操作都经由 DSH（`write_file` 一律拒绝）。
  理由：用户定的分工是「WorkBuddy 指挥，DSH 动手」，本工具是那条分工的自动化。
- **不新开会话**。必须显式传 `--session`，否则拒绝执行。
- **不编造结果**。所有判断只能基于 `dispatch_to_dsh` 返回的真实文本。

解释器约束（重要）
------------------
本文件必须用 **3.11** 的 venv 跑（deepagents 装在那里）：
    <VENV_DIR>\\Scripts\\python.exe
而 DSH 工具链必须用 **3.14**（zstd 读事件流）。两者靠子进程桥接，
见 `dsh_bridge.py` 顶部的说明。**不要把两套依赖合到一个解释器里。**

用法
----
    set PY=<venv>\\Scripts\\python.exe
    %PY% orchestrator.py --check
    %PY% orchestrator.py --task "..." --session <id> --dry
    %PY% orchestrator.py --task "..." --session <id> --repo <PROJECT_ROOT>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
BRIDGE = HERE / "dsh_bridge.py"
REPO_ROOT = HERE.parent            # dsh-deepagents/
RUNS_DIR = REPO_ROOT / "runs"

# 子代理可写的目录：全部落在 skill 自己的 runs/ 下，绝不碰用户仓库。
# 仓库的写操作只能由 DSH 完成（见文件顶部说明）。
WORKSPACE = RUNS_DIR


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        raise SystemExit("缺少配置：%s" % CONFIG_PATH)
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 派单工具

def _bridge(args: list[str], timeout: float = 3600.0) -> tuple[int, str]:
    """调子进程桥。用当前解释器的父级里登记的 3.14 路径。

    注意：这里用 **当前 python** 去跑 dsh_bridge.py 是错的（当前是 3.11，
    没有 compression.zstd）。必须显式用 config 里的 python_314。
    """
    cfg = load_config()
    py314 = cfg["python_314"]
    env = dict(os.environ)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    # PYTHONUTF8 只接受 0/1；写成 "utf-8" 会让子进程在预初始化时 Fatal 退出。
    env["PYTHONUTF8"] = "1"
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(k, None)
    try:
        r = subprocess.run([py314, str(BRIDGE), *args], env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "派单超时（%.0f 秒）" % timeout


def make_tools(session: str, repo: str, lanes: int, timeout_min: float,
               lock_wait: float = 90.0):
    """构造给 deepagents 用的工具集。

    关键设计：`dispatch_to_dsh` 是**唯一**能产生外部副作用的工具，而且它
    只投递到调用方指定的那个会话。其余工具都是只读。
    """
    from langchain_core.tools import tool

    @tool
    def environment_check() -> str:
        """体检：派单工具链 / Python3.14+zstd / 跳板 / 会话目录。派单前必跑一次。"""
        rc, out = _bridge(["check"], timeout=120)
        return "exit=%d\n%s" % (rc, out[-2500:])

    @tool
    def probe_repo(path: str) -> str:
        """只读勘察仓库：分支、HEAD、未提交文件数、顶层目录。不修改任何东西。"""
        p = Path(path)
        if not p.is_dir():
            return "目录不存在：%s" % path
        info = ["path=%s" % p]
        try:
            for cmd, label in (
                (["git", "-C", str(p), "rev-parse", "--abbrev-ref", "HEAD"], "branch"),
                (["git", "-C", str(p), "rev-parse", "--short", "HEAD"], "head"),
                (["git", "-C", str(p), "status", "--porcelain"], "dirty"),
            ):
                r = subprocess.run(cmd, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=60)
                val = (r.stdout or "").strip()
                if label == "dirty":
                    n = len([x for x in val.splitlines() if x.strip()])
                    info.append("未提交文件数=%d" % n)
                else:
                    info.append("%s=%s" % (label, val or "(空)"))
        except Exception as ex:  # noqa: BLE001
            info.append("git 探测失败：%s" % ex)
        try:
            tops = sorted([d.name for d in p.iterdir() if d.is_dir()])[:25]
            info.append("顶层目录=%s" % ", ".join(tops))
        except Exception:
            pass
        return "\n".join(info)

    @tool
    def list_sessions(limit: int = 20) -> str:
        """列出可投递的既有会话（id + 标题 + 轮次），供确认目标会话。只读。"""
        home = Path(os.path.expanduser("~"))
        cache = home / ".dsh" / "storages" / "session_projcache" / "sessions"
        if not cache.exists():
            return "会话缓存目录不存在：%s" % cache
        rows = []
        for f in cache.glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                rows.append({
                    "id": f.stem,
                    "mtime": f.stat().st_mtime,
                    "turns": len(d["record"]["rows"]["turnOutline"]["val"]["turns"]),
                    "title": (d["record"]["rows"]["turnOutline"]["val"]["turns"][-1]
                              .get("prompt") or "")[:60].replace("\n", " "),
                })
            except Exception:
                continue
        rows.sort(key=lambda x: x["mtime"], reverse=True)
        out = ["当前目标会话：%s" % session, ""]
        for r in rows[:limit]:
            mark = "  <== 目标" if r["id"] == session else ""
            out.append("%s  turns=%d  %s%s" % (r["id"], r["turns"], r["title"], mark))
        return "\n".join(out)

    @tool
    def dispatch_to_dsh(task_spec: str) -> str:
        """把**一个**分片派给 DSH，阻塞到该轮结束，返回真实结果。

        `task_spec` 必须是完整派单正文，且：
        - 第一行是 `# 标题`（工具链按 `# ` 切分片，正文里不能再出现 `# ` 开头的行）
        - 含「先报方案等我确认」与「缺证据算未完成」两句（否则 DSH 会直接改代码或糊弄）
        - 含验收条目，每条都要可复核

        返回里若出现 `归属判定失败` 或 `锁忙`，说明单子**没进去**，
        不要当成成功，按失败写进结论。
        """
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S-%f")
        tmp = RUNS_DIR / ("_dispatch-%s.txt" % stamp)
        tmp.write_text(task_spec, encoding="utf-8")
        try:
            rc, out = _bridge(
                ["dispatch", "--tasks", str(tmp), "--session", session,
                 "--lanes", str(lanes), "--timeout-min", str(timeout_min),
                 "--lock-wait", str(lock_wait)],
                timeout=(timeout_min + 12) * 60,
            )
        finally:
            pass
        return "exit=%d\n%s" % (rc, out[-6000:])

    @tool
    def read_dsh_turn(turn: int = 0) -> str:
        """读目标会话某轮 DSH 全文（turn=0 取全部）。用于核对派单是否真执行。"""
        rc, out = _bridge(["read", "--session", session, "--turn", str(turn),
                           "--max-chars", "12000"], timeout=240)
        return "exit=%d\n%s" % (rc, out[-12000:])

    @tool
    def write_note(relpath: str, content: str) -> str:
        """写交付物到本次运行目录（只允许 runs/ 下）。用来存分片清单、返工单、汇总。"""
        base = WORKSPACE.resolve()
        target = (base / relpath).resolve()
        try:
            target.relative_to(base)
        except ValueError:
            return "拒绝：只能写 runs/ 下（%s）" % relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
        return "已写入 %s（%d 字符）" % (target, len(content))

    return [environment_check, probe_repo, list_sessions,
            dispatch_to_dsh, read_dsh_turn, write_note]


# ---------------------------------------------------------------- 提示词

ARCHITECT_PROMPT = """你是「指挥」，负责把目标拆成可派发的分片，并守住纪律。

## 你手里的东西
- `environment_check` / `probe_repo` / `list_sessions`：只读勘察。
- `dispatch_to_dsh`：**唯一**能真正干活的工具——把一片任务投递给 DSH。
- `read_dsh_turn`：读 DSH 全文，用于核实它到底做了没有。
- `write_note`：把清单/返工单/汇总写到本次运行目录。

## 硬纪律（违反即失败）
1. **不要自己写代码**。你没有改仓库的能力，也不许假装改了。
   需要改代码 → 派给 DSH。
2. **一个分片 = 一个独立可验收的改动单元**。分片之间不重叠、不互相依赖。
3. **派单前先勘察**。至少跑一次 `environment_check` 和 `probe_repo`，
   拿真实的分支/HEAD/未提交数写进派单正文。不许编基线。
4. **派单正文必须含三个要素**，缺了 DSH 会跑偏：
   - 「先报方案和影响面，等我确认后再动手」
   - 「缺证据算未完成」并列出可复核的验收条目
   - 明确的写作用域（只准改哪些目录）
5. **只看 `dispatch_to_dsh` 的真实返回**。它说 exit≠0 或 status 不是 done，
   就是没成功。**不许自行宣布完成**，要把失败原因原样记下来。

## 你的产出
最后给出三段，不要别的客套话：
- **结论**：做成了什么 / 没做成什么（逐条对应分片）
- **证据**：每片的 status、字符数、session、turn
- **风险与待办**：卡住的点、需要人判断的地方"""

WORKER_PROMPT = """你是分片设计师。只做一件事：把一个目标拆成 N 个可独立派发的分片，
每个分片写成完整的 DSH 派单正文。

## 硬要求
- 每个分片正文以 `# ` 开头的标题行起头，**正文内部不得再出现 `# ` 开头的行**
  （派单工具按 `# ` 切分片，多一个 `# ` 就多切出一片）。
- 每个分片正文必须包含：
  1. 基线（仓库路径 / 分支 / HEAD / 未提交数——由调用方提供，不许编）
  2. 现状（客观描述）
  3. 要求（编号列表，含硬约束）
  4. 验收（可复核条目，写明「缺证据算未完成」）
  5. 结尾一句「先报方案和影响面，等我确认后再动手」
- 分片数不超过 3。宁可少而实，不要多而虚。
- 不写代码，不猜运行期事实。缺信息就在分片里写成「需先勘察」。"""


# ---------------------------------------------------------------- 组装

def build_llm(cfg: dict):
    """火山方舟（OpenAI 兼容）。Key 优先 env，其次从 DSH 凭据文件取。"""
    from langchain_openai import ChatOpenAI
    key = os.environ.get("ARK_API_KEY", "") or _key_from_dsh()
    if not key:
        raise SystemExit("缺少 ARK_API_KEY（env 或 ~/.dsh/.credentials.yaml）")
    return ChatOpenAI(
        model=os.environ.get("ARK_MODEL") or cfg["ark_model"],
        base_url=os.environ.get("ARK_BASE_URL") or cfg["ark_base_url"],
        api_key=key, timeout=600,
    )


def _key_from_dsh() -> str:
    """从 DSH 凭据读 Key。**只读不打印**，任何日志里都不许出现这个值。"""
    p = Path(os.path.expanduser("~")) / ".dsh" / ".credentials.yaml"
    if not p.exists():
        return ""
    txt = p.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"^\s*ARK_API_KEY\s*:\s*['\"]?([^'\"\s]+)", txt, re.M)
    return m.group(1) if m else ""


def build_agent(cfg, session: str, repo: str, lanes: int, timeout_min: float,
                lock_wait: float = 90.0):
    from deepagents import create_deep_agent
    from deepagents.middleware.filesystem import FilesystemPermission

    llm = build_llm(cfg)
    tools = make_tools(session, repo, lanes, timeout_min, lock_wait)
    # 只读工具给子代理；派单工具**不给**子代理，避免它们绕过指挥直接乱派
    readonly = [t for t in tools if t.name in
                ("environment_check", "probe_repo", "list_sessions",
                 "read_dsh_turn", "write_note")]

    subagents = [{
        "name": "planner",
        "description": "把目标拆成可独立派发的 DSH 分片",
        "system_prompt": WORKER_PROMPT,
        "tools": readonly,
        "model": llm,
    }]

    return create_deep_agent(
        model=llm,
        tools=tools,
        system_prompt=ARCHITECT_PROMPT +
        "\n\n## 本次运行参数（不可更改）\n"
        f"- 目标会话：`{session}`（只投递到这里，禁止新开）\n"
        f"- 仓库：`{repo}`\n"
        f"- 并行路数：{lanes}（同一会话只能 1 路）\n"
        f"- 单片超时：{timeout_min:g} 分钟",
        subagents=subagents,
        # 兜底：把 deepagents 自带的文件写入权限全禁掉。
        # 它自带的 filesystem 中间件会往任意路径写，而本工具的写操作
        # 必须只经 DSH 或 write_note（限 runs/）。
        permissions=[FilesystemPermission(operations=["write"],
                                         paths=["/**"], mode="deny")],
    )


def cmd_check(_a) -> int:
    """只检不跑：解释器、deepagents、Key、桥、跳板。不调模型、不产生费用。"""
    cfg = load_config()
    print("解释器：%s" % sys.version.split()[0])
    if sys.version_info < (3, 10):
        print("!! 需要 3.10+（deepagents 要求）")
        return 1
    try:
        import deepagents
        print("deepagents：%s" % getattr(deepagents, "__version__", "?"))
    except Exception as ex:  # noqa: BLE001
        print("!! 导入 deepagents 失败：%s" % ex)
        return 1
    key = os.environ.get("ARK_API_KEY") or _key_from_dsh()
    print("模型 Key：%s" % ("已取到（未打印）" if key else "!! 缺失"))
    rc, out = _bridge(["check"], timeout=120)
    print("\n--- 子进程桥 ---")
    print(out[-1800:])
    print("\nRESULT: %s" % ("OK" if rc == 0 and key else "FAIL"))
    return 0 if (rc == 0 and key) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="deepagents 指挥 DSH 干活")
    ap.add_argument("--task", help="目标（自然语言）")
    ap.add_argument("--session", help="目标 DSH 会话 id（必填，不允许新开）")
    ap.add_argument("--repo", help="仓库路径（默认取 config.default_repo）")
    ap.add_argument("--lanes", type=int, help="并行路数，同会话固定 1")
    ap.add_argument("--timeout-min", type=float, help="单片超时（分钟）")
    ap.add_argument("--lock-wait", type=float, default=90.0,
                    help="等派单锁的秒数。0=有别人在派单就立即放弃")
    ap.add_argument("--dry", action="store_true", help="只勘察与出方案，不派单")
    ap.add_argument("--check", action="store_true", help="环境体检后退出")
    a = ap.parse_args()

    if a.check:
        return cmd_check(a)

    if not a.task:
        print("缺 --task")
        return 2
    if not a.session:
        print("拒绝执行：必须显式给 --session <既有会话id>。")
        print("本工具不新开会话、不按 mtime 猜会话——这是定死的纪律。")
        return 5
    if a.session and a.lanes and a.lanes > 1:
        print("同一会话只能单路投递，--lanes 强制降为 1")
        a.lanes = 1

    cfg = load_config()
    repo = a.repo or cfg.get("default_repo") or ""
    lanes = a.lanes or cfg.get("default_lanes", 1)
    if a.session:
        lanes = 1
    timeout_min = a.timeout_min or cfg.get("default_timeout_min", 40)

    agent = build_agent(cfg, a.session, repo, lanes, timeout_min,
                        getattr(a, "lock_wait", 90.0))
    RUNS_DIR.mkdir(parents=True, exist_ok=True)

    if a.dry:
        prompt = (f"目标：{a.task}\n\n"
                  "只做勘察与拆解，**不要调用 dispatch_to_dsh**。"
                  "输出：分片清单（每片一段完整派单正文）+ 你建议的验收口径。")
    else:
        prompt = (f"目标：{a.task}\n\n"
                  "按纪律执行：先勘察 -> 拆片 -> 逐片 dispatch_to_dsh -> "
                  "按验收口径判合格 -> 不合格就生成返工单再派一次（最多一次）-> 汇总。"
                  "每片派完必须看 dispatch_to_dsh 的真实返回，不许假定成功。")

    t0 = time.time()
    out = agent.invoke({"messages": prompt})
    msgs = out.get("messages") if isinstance(out, dict) else None
    text = ""
    if msgs:
        last = msgs[-1]
        text = last.content if isinstance(getattr(last, "content", None), str) else str(last)
    else:
        text = str(out)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    (RUNS_DIR / ("run-%s.md" % stamp)).write_text(
        "# 目标\n\n%s\n\n# 产出\n\n%s\n" % (a.task, text), encoding="utf-8")
    print(text[:12000])
    print("\n[耗时 %.1f 分钟] 记录：runs/run-%s.md" % ((time.time() - t0) / 60, stamp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
