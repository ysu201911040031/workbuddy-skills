# -*- coding: utf-8 -*-
"""dsh_bridge.py —— WorkBuddy 侧与 DSH 派单工具链之间的**子进程桥**。

为什么必须是子进程，不能 import
--------------------------------
1. `dsh_lane.py` 读会话事件流用 `compression.zstd`，**只有 Python 3.14+ 有**。
   在 3.11 下 import 不报错，但读事件流会**静默返回空**——表现为「永远读不到结果」，
   看起来一切正常。这是本机踩过的坑，别再犯。
2. deepagents 装在 3.11 的 venv（`H:\\agent\\DSH\\...\\qt-agents\\.venv`），
   两套依赖互不兼容，无法合并到一个解释器。

所以本脚本**约定由 3.14 执行**，对外暴露三个子命令：
    check                       环境体检（不调模型、不派单）
    dispatch --tasks F --session S   真派单，读回结果
    read --session S --turn N    读某轮 DSH 全文（zstd 解压）

设计约束（用户明令，写进代码而不是靠记性）
------------------------------------------
- **不提供默认会话**。`dispatch` 必须显式给 `--session`，缺了就拒绝执行。
  禁止按 mtime 反查「最近活跃会话」——并发下必然认错会话。
- **不重派**。指纹没命中说明单子可能已经进去了，重派会开出第二个会话。
  这类情况一律判失败交人工，绝不自动重试。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
RUNS_DIR = HERE.parent / "runs"
HOME = Path(os.path.expanduser("~"))
ROOTS = HOME / ".dsh" / "sessions"
SESSION_CACHE = HOME / ".dsh" / "storages" / "session_projcache" / "sessions"


def load_config() -> dict:
    """读配置。缺文件直接报错——不猜默认路径，猜错会写到别处。"""
    if not CONFIG_PATH.exists():
        raise SystemExit("缺少配置文件：%s" % CONFIG_PATH)
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    for key in ("dsh_parallel_dir", "python_314", "bridge_url"):
        if not cfg.get(key):
            raise SystemExit("配置缺字段：%s" % key)
    return cfg


def _child_env() -> dict:
    """子进程环境。两件事必须做，都是踩过的坑：

    1. 强制 UTF-8 —— 本机控制台 GBK，中文输出不设这个会乱码；
       乱码进到模型上下文里会被误判（把「已写入」看成天书）。
    2. 丢掉代理变量 —— 本机 HTTP_PROXY=127.0.0.1:49322 会让 urllib 把
       回环请求也发给代理，表现为「目标计算机积极拒绝」。NO_PROXY 不生效。
    """
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    # PYTHONUTF8 只接受 0/1。写成 "utf-8" 会让 3.14 在预初始化阶段直接
    # Fatal Python error 退出（踩过：表现为「子进程一行输出都没有」）。
    env["PYTHONUTF8"] = "1"
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(k, None)
    return env


def run_py(script: str, args: list[str], cwd: Path | None = None,
           timeout: float | None = None) -> tuple[int, str]:
    """用 3.14 跑一个脚本文件，返回 (退出码, 合并输出)。"""
    cfg = load_config()
    try:
        r = subprocess.run(
            [cfg["python_314"], script, *args],
            cwd=str(cwd or HERE), env=_child_env(), timeout=timeout,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "超时（%.0f 秒）" % (timeout or 0)
    except FileNotFoundError:
        return 127, "找不到解释器：%s（检查 config.json 的 python_314）" % cfg["python_314"]


def run_py_code(code: str, args: list[str], timeout: float = 60.0) -> tuple[int, str]:
    """用 3.14 执行一段内联代码（免落地临时脚本）。"""
    cfg = load_config()
    try:
        r = subprocess.run(
            [cfg["python_314"], "-c", code, *args],
            env=_child_env(), timeout=timeout,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "超时（%.0f 秒）" % timeout


def probe_http(url: str, timeout: float = 5.0) -> int | None:
    """探测 HTTP 状态码，强制直连回环。

    **401 也算活着**：跳板给未带 Cookie 的请求回 401 是正常的（它靠 Set-Cookie
    签会话）。只把「无响应 / 连接拒绝」当死。踩过：一开始拿 200 当判据，
    结果每次体检都报「跳板不通」，实际服务好好地在那。
    """
    code = ("import sys,urllib.request as u,urllib.error as e\n"
            "o=u.build_opener(u.ProxyHandler({}))\n"
            "try:\n"
            "    print(o.open(sys.argv[1],timeout=%f).status)\n"
            "except e.HTTPError as ex:\n"
            "    print(ex.code)\n" % timeout)
    rc, out = run_py_code(code, [url], timeout=timeout + 8)
    if rc != 0:
        return None
    try:
        return int(out.strip().splitlines()[-1])
    except Exception:
        return None


def cmd_check(_a) -> int:
    """体检。四项全绿才认为可以派单。不调模型，不产生费用。"""
    cfg = load_config()
    ok = True

    print("[1/4] 派单工具链")
    lane = Path(cfg["dsh_parallel_dir"]) / "dsh_lane.py"
    fan = Path(cfg["dsh_parallel_dir"]) / "dsh_fanout.py"
    if lane.exists() and fan.exists():
        print("    ok  %s" % cfg["dsh_parallel_dir"])
    else:
        ok = False
        print("    !!  缺 dsh_lane.py / dsh_fanout.py：%s" % cfg["dsh_parallel_dir"])

    print("[2/4] Python 3.14 与 zstd")
    rc, out = run_py_code("import sys,compression.zstd;"
                          "print(sys.version.split()[0])", [])
    if rc == 0:
        print("    ok  3.14 = %s（compression.zstd 可用）" % out.strip())
    else:
        ok = False
        print("    !!  %s" % out.strip()[:200])

    print("[3/4] 跳板（Harness 入口）")
    status = probe_http(cfg["bridge_url"])
    # 200 = 已带 Cookie；401 = 服务在、只是没带 Cookie（正常）。
    # 两者都算活着，只有连不上才算死。
    if status in (200, 401, 303):
        print("    ok  %s -> %s" % (cfg["bridge_url"], status))
    else:
        ok = False
        print("    !!  %s -> %s（连不上）" % (cfg["bridge_url"], status))
        print("        先跑：python ~/.workbuddy/skills/dsh-web-bridge/"
              "scripts/dsh_web_bridge.py --check")

    print("[4/4] 会话目录与并发锁")
    n = len(list(SESSION_CACHE.glob("*.json"))) if SESSION_CACHE.exists() else 0
    if n:
        print("    ok  %d 个会话缓存" % n)
    else:
        ok = False
        print("    !!  %s 下没有会话缓存" % SESSION_CACHE)

    locks, why = _acquire_locks("__probe__", wait=0)
    if locks is None:
        # 锁被占不是环境坏了，是「现在有人在派单」。报出来让人等，不算 FAIL。
        print("    !   并发锁被占：%s" % why)
        print("        现在派单会与它抢 profile/端口/结果目录，建议等它跑完。")
    else:
        _release_locks(locks)
        print("    ok  session 锁 + fanout 锁均可获取（当前无并发派单）")

    print("\nRESULT: %s" % ("OK" if ok else "FAIL"))
    return 0 if ok else 1


def _snapshot_prev_results(par: Path) -> str | None:
    """派单前记录旧结果指纹。

    工具链把结果固定写到 `dsh-parallel/results/`，多次派单会互相覆盖。
    记录 mtime 是为了事后判断「这次真的写了新结果」，而不是把上一次的当成这一次的。

    ⚠️ 这个判据**只够发现覆盖**，不够确认归属：另一个进程同时派单时，
    它写的结果也会让 mtime 变化，看起来就像「我拿到了新结果」。
    所以真正的归属判定必须靠 `_match_by_fingerprint`。
    """
    p = par / "results" / "results.json"
    if not p.exists():
        return None
    st = p.stat()
    return "%d:%d" % (st.st_mtime_ns, st.st_size)


# ---------------------------------------------------------------- 并发互斥

def _acquire_locks(session_id: str, wait: float = 90.0):
    """拿「会话锁」和「派单器锁」。

    为什么必须两把（实测教训）
    --------------------------
    `dsh_fanout.py` **没有用 dsh_lock**（只有 dsh_approve.py 用了），
    所以两个进程同时派单会：
      - 抢同一个 `profiles/lane0-*` 目录 → 互相踩 SingletonLock
      - 抢同一批 CDP 端口（9333 起）→ 后起的手连不上
      - 写同一个 `results/results.json` → 无法分辨是谁的结果

    实测症状：出现 `lane0-a1-173053` / `173128` / `173330` 连续三个 profile，
    6 分钟空白转，最后什么都没派进去。

    锁粒度取「一进程一派单器」而不是更细，因为结果目录本身就是单例。
    """
    sys.path.insert(0, str(load_config()["dsh_parallel_dir"]))
    try:
        from dsh_lock import Lock, LockBusy  # noqa: F401
    except Exception as ex:  # noqa: BLE001
        return None, "拿不到 dsh_lock：%s" % ex

    owner = "dsh-deepagents-%d" % os.getpid()
    locks = [
        Lock("session", session_id, owner=owner, ttl=7200),
        Lock("fanout", "global", owner=owner, ttl=7200),
    ]
    got = []
    for L in locks:
        if not L.acquire(wait=wait):
            for g in got:
                g.release()
            holder = L.holder() or {}
            return None, ("锁忙：%s/%s 被 %s 持有（原因：%s）。"
                          "别的流程正在派单，等它跑完再来。"
                          % (L.kind, L.key, holder.get("owner"),
                             (holder.get("note") or "")[:60]))
        L.note("dsh-deepagents 派单中 pid=%d" % os.getpid())
        got.append(L)
    return got, ""


def _release_locks(locks) -> None:
    for L in locks or []:
        try:
            L.release()
        except Exception:
            pass


def _read_session_turns(session_id: str) -> list[dict]:
    """读会话缓存里的轮次摘要（只读 JSON，不碰 zstd）。"""
    p = SESSION_CACHE / ("%s.json" % session_id)
    if not p.exists():
        return []
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d["record"]["rows"]["turnOutline"]["val"]["turns"]
    except Exception:
        return []


def _match_by_fingerprint(before_turns: int, session_id: str,
                          tasks_path: Path) -> dict:
    """按「本轮新增的 prompt 是否与我发的清单对得上」判定归属。

    这是唯一可信的归属判据。不用 mtime、不用文件大小——那些会被并发写干扰。
    判据分三档，从严到宽：
      1. 新增轮次数量 == 我发的分片数，且每一轮的 prompt 都以我清单里的标题开头
      2. 至少有一轮 prompt 命中我的标题
      3. 无命中 → 不是我派进去的
    """
    titles = []
    try:
        for line in tasks_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                titles.append(line[2:].strip())
    except Exception:
        pass

    turns = _read_session_turns(session_id)
    new = turns[before_turns:] if len(turns) > before_turns else []
    matched = []
    for t in new:
        prompt = (t.get("prompt") or "")
        head = prompt.strip().splitlines()[0] if prompt.strip() else ""
        for title in titles:
            if title and title[:20] in head:
                matched.append(title)
                break

    return {
        "newTurns": len(new),
        "expected": len(titles),
        "matched": matched,
        "ok": len(matched) > 0,
        "exact": len(matched) == len(titles) and len(titles) > 0,
        "prompts": [(t.get("prompt") or "")[:80].replace("\n", " ") for t in new],
    }


def cmd_dispatch(a) -> int:
    """真派单。必须显式给 --session。"""
    cfg = load_config()
    if not a.session:
        print("拒绝执行：必须显式指定 --session <会话id>。")
        print("本工具不新开会话、不按 mtime 猜会话——这是用户定的纪律。")
        print("确实要新开时，请人工在 dsh_fanout.py 上加 --new-session 手动执行。")
        return 5

    sid = a.session if a.session.startswith("session-") else "session-" + a.session
    par = Path(cfg["dsh_parallel_dir"])

    if a.dry_run:
        # dry-run 也要锁：它同样会起浏览器占 profile 目录
        pass

    prev = _snapshot_prev_results(par)
    before_turns = len(_read_session_turns(sid))

    tasks_src = Path(a.tasks).resolve()
    if not tasks_src.exists():
        print("任务清单不存在：%s" % tasks_src)
        return 2

    locks, err = _acquire_locks(sid, wait=a.lock_wait)
    if locks is None:
        print("拒绝执行：%s" % err)
        return 8

    try:
        run_id = time.strftime("%Y%m%d-%H%M%S")
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        run_dir = RUNS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        tasks_snapshot = run_dir / "tasks.txt"
        shutil.copy2(tasks_src, tasks_snapshot)

        timeout_sec = max(60.0, (a.timeout_min + 10) * 60)
        args = ["--tasks", str(tasks_snapshot), "--session", sid,
                "--lanes", str(a.lanes), "--timeout-min", str(a.timeout_min)]
        if a.dry_run:
            args.append("--dry-run")

        print("派单：session=%s lanes=%d timeout=%gmin" % (sid, a.lanes, a.timeout_min))
        print("清单：%s（快照 -> %s）" % (tasks_src, tasks_snapshot))
        print("基线：before_turns=%d" % before_turns)
        rc, out = run_py(str(par / "dsh_fanout.py"), args,
                         cwd=par, timeout=timeout_sec)
        (run_dir / "fanout.log").write_text(out, encoding="utf-8")

        if a.dry_run:
            print(out[-4000:])
            return rc

        # 归属判定：指纹优先，不用 mtime
        match = _match_by_fingerprint(before_turns, sid, tasks_snapshot)
        (run_dir / "match.json").write_text(
            json.dumps(match, ensure_ascii=False, indent=2), encoding="utf-8")

        cur = _snapshot_prev_results(par)
        changed = prev != cur

        if not match["ok"]:
            print(out[-2500:])
            print("\n!! 归属判定失败：会话里没找到与我清单匹配的新轮次")
            print("   新增轮次=%d 期望=%d 结果文件变化=%s"
                  % (match["newTurns"], match["expected"], changed))
            for p in match["prompts"]:
                print("   实际新 prompt：%s" % p)
            print("   可能原因：单子没进去 / 被别的流程覆盖了结果文件")
            return 9

        if not changed:
            print(out[-2500:])
            print("\n!! 会话里匹配到了新轮次，但结果文件未更新：%s" % match)
            return 7

        res_path = par / "results" / "results.json"
        shutil.copy2(res_path, run_dir / "results.json")
        raw_src = par / "results" / "raw"
        if raw_src.exists():
            shutil.copytree(raw_src, run_dir / "raw", dirs_exist_ok=True)

        data = json.loads(res_path.read_text(encoding="utf-8"))
        print("\n=== 派单结果（指纹已核对）===")
        for t in data:
            line = "  #%d %-34s %-8s %5.1fs %6d字 source=%s" % (
                t.get("idx", 0), (t.get("title") or "")[:34], t.get("status"),
                t.get("elapsedSec") or 0, t.get("resultChars") or 0,
                t.get("resultSource"))
            print(line)
            if t.get("error"):
                print("      error: %s" % str(t["error"])[:200])
            if t.get("sessionId"):
                print("      session: %s turn=%s" % (t["sessionId"], t.get("turn")))
        print("\n匹配：新增 %d 轮 / 期望 %d 片%s"
              % (match["newTurns"], match["expected"],
                 "（完全对应）" if match["exact"] else ""))
        print("快照：%s" % run_dir)
        return rc
    finally:
        _release_locks(locks)


def cmd_read(a) -> int:
    """读某轮全文。必须 3.14（zstd）。"""
    cfg = load_config()
    sid = a.session if a.session.startswith("session-") else "session-" + a.session
    target = None
    for d in sorted(ROOTS.iterdir()) if ROOTS.exists() else []:
        if not d.is_dir():
            continue
        cand = d / sid / "session.v4.jsonl.zstd"
        if cand.exists():
            target = cand
            break
    if target is None:
        print("找不到会话事件流：%s" % sid)
        return 2

    code = r'''
import json, sys
from compression import zstd
p, want = sys.argv[1], (int(sys.argv[2]) if sys.argv[2] else None)
buf = []
for line in zstd.open(p, "rt", encoding="utf-8", errors="replace"):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("type") != "assistant/message":
        continue
    d = e.get("data") or {}
    if want is not None and d.get("turn") != want:
        continue
    parts = [c.get("text", "") for c in (d.get("message") or {}).get("content") or []
             if isinstance(c, dict) and c.get("type") == "text"]
    if parts:
        buf.append({"turn": d.get("turn"), "text": "".join(parts)})
print(json.dumps(buf, ensure_ascii=False))
'''
    rc, out = run_py_code(code, [str(target), str(a.turn or "")], timeout=180)
    if rc != 0:
        print(out[:1500])
        return rc

    try:
        items = json.loads((out or "").strip().splitlines()[-1])
    except Exception:
        print("解析失败：%s" % (out or "")[:600])
        return 3
    if not items:
        print("没有匹配的 assistant 消息（turn=%s）" % a.turn)
        return 4
    for it in items:
        print("--- turn %s ---" % it.get("turn"))
        print(it.get("text", "")[:a.max_chars])
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="DSH 派单子进程桥（需 Python 3.14）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="环境体检").set_defaults(func=cmd_check)

    d = sub.add_parser("dispatch", help="派单到既有会话")
    d.add_argument("--tasks", required=True)
    d.add_argument("--session", required=True, help="既有会话 id（不可省略）")
    d.add_argument("--lanes", type=int, default=1)
    d.add_argument("--timeout-min", type=float, default=40)
    d.add_argument("--lock-wait", type=float, default=90.0,
                   help="等锁秒数。0=拿不到立即失败")
    d.add_argument("--dry-run", action="store_true")
    d.set_defaults(func=cmd_dispatch)

    r = sub.add_parser("read", help="读某轮全文")
    r.add_argument("--session", required=True)
    r.add_argument("--turn", type=int, default=0, help="0=全部")
    r.add_argument("--max-chars", type=int, default=8000)
    r.set_defaults(func=cmd_read)

    a = ap.parse_args()
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
