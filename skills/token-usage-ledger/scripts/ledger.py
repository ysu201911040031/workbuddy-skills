#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ledger.py —— 从 WorkBuddy 本地日志读取每次请求的真实 token 用量

设计原则：
  1. 只读不写：只解析 ~/.workbuddy/projects/**/*.jsonl，绝不修改原始日志。
  2. 不估算：一律取 providerData.rawUsage / usage，那是平台已落盘的计费口径真值。
  3. 无法记录的不记：没有 usage 的行静默跳过，不猜、不补、不告警刷屏。

用法：
  python ledger.py                    # 汇总全部项目
  python ledger.py --days 1           # 只看最近 1 天
  python ledger.py --session          # 按会话分组
  python ledger.py --json             # 输出 JSON，供其他工具消费
  python ledger.py --csv out.csv      # 导出明细
  python ledger.py --detail           # 打印每一次请求
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

# ---------------------------------------------------------------- 常量

# 列宽：模型名列 + 6 个数字列。数字列要留够宽度，否则十亿级数字会粘连。
NAME_W = 30


def default_projects_dir() -> Path:
    """按平台惯例定位 WorkBuddy 的 projects 目录。"""
    home = Path.home()
    return home / ".workbuddy" / "projects"


# ---------------------------------------------------------------- 解析


def _num(d: Any, *keys: str) -> int:
    """按候选键顺序取第一个能转 int 的值；取不到返回 0。"""
    if not isinstance(d, dict):
        return 0
    for k in keys:
        v = d.get(k)
        if v is None or isinstance(v, bool):
            continue
        try:
            return int(v)
        except (TypeError, ValueError):
            continue
    return 0


def parse_usage(provider_data: Dict[str, Any]) -> Optional[Dict[str, int]]:
    """从一条 providerData 里取出五元组用量。

    优先 rawUsage（原始 OpenAI 字段名），退回 usage（平台的驼峰命名）。
    两者都没有 → 返回 None，调用方直接跳过，这就是「无法记录的不记」。
    """
    raw = provider_data.get("rawUsage")
    if isinstance(raw, dict) and raw:
        prompt = _num(raw, "prompt_tokens", "input_tokens")
        completion = _num(raw, "completion_tokens", "output_tokens")
        cdet = raw.get("completion_tokens_details") or {}
        pdet = raw.get("prompt_tokens_details") or {}
        reasoning = _num(cdet, "reasoning_tokens") or _num(raw, "reasoning_tokens")
        cached = _num(pdet, "cached_tokens") or _num(raw, "cache_read_input_tokens")
        total = _num(raw, "total_tokens") or (prompt + completion)
        if prompt or completion or total:
            return {"prompt": prompt, "completion": completion,
                    "reasoning": reasoning, "cached": cached, "total": total}

    u = provider_data.get("usage")
    if isinstance(u, dict) and u:
        prompt = _num(u, "inputTokens", "prompt_tokens", "input_tokens")
        completion = _num(u, "outputTokens", "completion_tokens", "output_tokens")
        reasoning = 0
        cached = 0
        for item in (u.get("outputTokensDetails") or []):
            reasoning += _num(item, "reasoning_tokens")
        for item in (u.get("inputTokensDetails") or []):
            cached += _num(item, "cached_tokens")
        total = _num(u, "totalTokens", "total_tokens") or (prompt + completion)
        if prompt or completion or total:
            return {"prompt": prompt, "completion": completion,
                    "reasoning": reasoning, "cached": cached, "total": total}

    return None


def _parse_ts(value: Any) -> Optional[datetime]:
    """解析时间戳。

    实测 WorkBuddy 日志里的 timestamp 是**毫秒整数**（如 1794881009597），
    部分老日志可能是 ISO 字符串，两种都要兼容。
    """
    if value is None or isinstance(value, bool):
        return None

    # 情况一：数字 —— 按量级判断是毫秒还是秒
    if isinstance(value, (int, float)):
        v = float(value)
        if v <= 0:
            return None
        if v > 1e11:          # 毫秒（1e11 ≈ 5138 年，秒级时间戳不会这么大）
            v /= 1000.0
        try:
            return datetime.fromtimestamp(v).astimezone()
        except (OverflowError, OSError, ValueError):
            return None

    # 情况二：字符串 —— 可能是纯数字串，也可能是 ISO 格式
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        if s.isdigit():
            return _parse_ts(int(s))
        s = s.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z",
                        "%Y-%m-%d %H:%M:%S"):
                try:
                    dt = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    continue
            else:
                return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone()

    return None


def iter_records(projects_dir: Path, since: Optional[datetime] = None) -> Iterator[Dict[str, Any]]:
    """遍历所有会话日志，产出带用量的记录。

    不做全量内存载入：逐文件逐行读，遇到坏行就跳过（日志可能正在写入）。
    """
    if not projects_dir.exists():
        return

    for project in sorted(projects_dir.iterdir()):
        if not project.is_dir():
            continue
        for jf in sorted(project.glob("*.jsonl")):
            # 子代理日志单独归属，这里一并读，用 agent 字段区分
            try:
                with jf.open("r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if not line or '"usage"' not in line and '"rawUsage"' not in line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        pd = obj.get("providerData")
                        if not isinstance(pd, dict):
                            continue
                        counts = parse_usage(pd)
                        if counts is None:
                            continue
                        ts = _parse_ts(obj.get("timestamp"))
                        if since and ts and ts < since:
                            continue
                        yield {
                            "ts": ts,
                            "model": str(pd.get("model") or pd.get("requestModelName") or "unknown"),
                            "session": str(obj.get("sessionId") or ""),
                            "project": project.name,
                            "agent": str(pd.get("agent") or ""),
                            "file": jf.name,
                            **counts,
                        }
            except OSError:
                continue


# ---------------------------------------------------------------- 汇总


def _blank() -> Dict[str, int]:
    return {"calls": 0, "prompt": 0, "completion": 0,
            "reasoning": 0, "cached": 0, "total": 0}


def _add(acc: Dict[str, int], r: Dict[str, Any]) -> None:
    acc["calls"] += 1
    for k in ("prompt", "completion", "reasoning", "cached", "total"):
        acc[k] += int(r.get(k) or 0)


def summarize(records: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    total = _blank()
    by_model: Dict[str, Dict[str, int]] = defaultdict(_blank)
    by_session: Dict[str, Dict[str, int]] = defaultdict(_blank)
    by_day: Dict[str, Dict[str, int]] = defaultdict(_blank)
    by_project: Dict[str, Dict[str, int]] = defaultdict(_blank)

    for r in records:
        _add(total, r)
        _add(by_model[r["model"]], r)
        _add(by_session[(r["session"] or "(未知)")[:8]], r)
        day = r["ts"].strftime("%Y-%m-%d") if r["ts"] else "(无时间)"
        _add(by_day[day], r)
        _add(by_project[r["project"]], r)

    return {
        "total": total,
        "by_model": dict(sorted(by_model.items(), key=lambda kv: -kv[1]["total"])),
        "by_session": dict(sorted(by_session.items(), key=lambda kv: -kv[1]["total"])),
        "by_day": dict(sorted(by_day.items())),
        "by_project": dict(sorted(by_project.items(), key=lambda kv: -kv[1]["total"])),
    }


# ---------------------------------------------------------------- 展示


HEAD = (f"{'':<{NAME_W}}{'请求':>7}{'输入':>15}{'输出':>13}"
        f"{'思考':>12}{'缓存':>15}{'合计':>16}")


def table(title: str, data: Dict[str, Dict[str, int]], label: str) -> str:
    if not data:
        return f"\n{title}\n  (无数据)\n"
    lines = [f"\n{title}", HEAD, "-" * len(HEAD)]
    for key, v in data.items():
        name = str(key)
        if len(name) > NAME_W - 1:
            name = name[:NAME_W - 4] + "..."
        lines.append(
            f"{name:<{NAME_W}}{v['calls']:>7,}{v['prompt']:>15,}"
            f"{v['completion']:>13,}{v['reasoning']:>12,}"
            f"{v['cached']:>15,}{v['total']:>16,}"
        )
    return "\n".join(lines) + "\n"


def print_report(records: List[Dict[str, Any]], by: str = "model", limit: int = 25) -> None:
    s = summarize(records)
    t = s["total"]

    print("\n" + "=" * 106)
    print("  WorkBuddy token 用量台账".ljust(50) + f"共 {t['calls']:,} 次请求")
    print("=" * 106)
    print(f"  输入合计 : {t['prompt']:>14,}")
    print(f"  输出合计 : {t['completion']:>14,}")
    print(f"    其中思考 : {t['reasoning']:>12,}   （已含在输出内，不重复计）")
    print(f"    其中缓存 : {t['cached']:>12,}   （已含在输入内，不重复计）")
    print(f"  总计     : {t['total']:>14,}")
    if t["calls"]:
        print(f"  单次均值 : {t['total'] // t['calls']:>14,}")
    print("=" * 106)

    def _top(d: Dict[str, Dict[str, int]]) -> Dict[str, Dict[str, int]]:
        return dict(list(d.items())[:limit])

    if by in ("model", "all"):
        print(table("按模型", _top(s["by_model"]), "模型"))
    if by in ("session", "all"):
        print(table("按会话", _top(s["by_session"]), "会话"))
    if by in ("day", "all"):
        print(table("按日期", s["by_day"], "日期"))
    if by in ("project", "all"):
        print(table("按工作区", _top(s["by_project"]), "工作区"))
    print()


def print_detail(records: List[Dict[str, Any]], limit: int = 50) -> None:
    rows = sorted(records, key=lambda r: r["ts"] or datetime.min, reverse=True)[:limit]
    print(f"\n最近 {len(rows)} 次请求（新→旧）\n")
    hdr = f"{'时间':<20}{'模型':<28}{'输入':>10}{'输出':>9}{'思考':>8}{'合计':>11}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        ts = r["ts"].strftime("%m-%d %H:%M:%S") if r["ts"] else "-"
        print(f"{ts:<20}{r['model'][:27]:<28}{r['prompt']:>10,}"
              f"{r['completion']:>9,}{r['reasoning']:>8,}{r['total']:>11,}")
    print()


# ---------------------------------------------------------------- 导出


def export_csv(records: List[Dict[str, Any]], out: Path) -> Path:
    cols = ["ts", "model", "session", "project", "agent",
            "prompt", "completion", "reasoning", "cached", "total"]
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in sorted(records, key=lambda x: x["ts"] or datetime.min):
            row = dict(r)
            row["ts"] = r["ts"].isoformat() if r["ts"] else ""
            w.writerow(row)
    return out


# ---------------------------------------------------------------- CLI


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="ledger",
        description="从 WorkBuddy 日志统计每次请求的真实 token 用量（只读、不估算）",
    )
    ap.add_argument("--projects", default=None, help="projects 目录，默认 ~/.workbuddy/projects")
    ap.add_argument("--days", type=float, default=None, help="只看最近 N 天")
    ap.add_argument("--by", choices=["model", "session", "day", "project", "all"],
                    default="model", help="分组维度，默认 model")
    ap.add_argument("--detail", action="store_true", help="打印每次请求明细")
    ap.add_argument("--limit", type=int, default=25, help="分组显示条数上限，默认 25")
    ap.add_argument("--json", action="store_true", help="输出 JSON 而非表格")
    ap.add_argument("--csv", default=None, help="导出明细 CSV 到指定路径")
    ap.add_argument("--session-id", default=None, help="只看某个会话（前缀匹配）")
    args = ap.parse_args(argv)

    projects = Path(args.projects) if args.projects else default_projects_dir()
    if not projects.exists():
        print(f"[error] 找不到日志目录：{projects}", file=sys.stderr)
        print("        本机可能未使用过 WorkBuddy，或用 --projects 指定其他目录。",
              file=sys.stderr)
        return 2

    since = None
    if args.days is not None:
        since = datetime.now().astimezone() - timedelta(days=args.days)

    records = list(iter_records(projects, since))

    if args.session_id:
        records = [r for r in records if r["session"].startswith(args.session_id)]

    if not records:
        print("没有找到带 usage 的记录。可能原因：时间窗口内无调用，或日志尚未落盘。")
        return 0

    if args.json:
        s = summarize(records)
        out = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "window_days": args.days,
            "projects_dir": str(projects),
            "summary": s,
            "records": [
                {**r, "ts": r["ts"].isoformat() if r["ts"] else None} for r in records
            ],
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if args.csv:
        p = export_csv(records, Path(args.csv))
        print(f"已导出 {len(records):,} 条明细 -> {p.resolve()}")

    if args.detail:
        print_detail(records, limit=max(args.limit, 50))
    else:
        print_report(records, by=args.by, limit=args.limit)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
