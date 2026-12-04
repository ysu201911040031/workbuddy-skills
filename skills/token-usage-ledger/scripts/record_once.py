#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
record_once.py —— 给 WorkBuddy 之外的 API 调用记一笔 token

WorkBuddy 自己的对话用量平台已自动落盘，由 ledger.py 统计，不需要这个脚本。
本脚本用于：你在自己写的程序 / 脚本 / curl 里调外部模型（如火山方舟 ep- 接入点），
想把那些用量也记下来时使用。

原则：只取响应里的 usage，绝不估算。没有 usage 就报错退出，不编数字。

用法：
  # 1) 从完整响应 JSON 记账（最常用）
  python record_once.py -f response.json -s "2026-11-17-豆包试用"

  # 2) 从标准输入
  curl ... | python record_once.py -s "curl测试"

  # 3) 只有裸 usage 对象时，必须指定模型名
  python record_once.py --usage-only -m "ep-20260408153419-qvz6p" < usage.json

存储：同目录 token_ledger.jsonl，一行一条，可与 WorkBuddy 日志分开统计。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_DB = Path(__file__).resolve().with_name("token_ledger.jsonl")


def _as_dict(obj: Any) -> Dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    for attr in ("model_dump", "to_dict", "dict"):
        fn = getattr(obj, attr, None)
        if callable(fn):
            try:
                return fn()
            except Exception:
                pass
    return dict(getattr(obj, "__dict__", {}) or {})


def _num(d: Any, *keys: str) -> int:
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


def parse_usage(usage: Any) -> Dict[str, int]:
    """把任意厂商的 usage 归一成五个数字。reasoning/cached 是明细，不重复计入 total。"""
    u = _as_dict(usage)
    prompt = _num(u, "prompt_tokens", "input_tokens", "inputTokens")
    completion = _num(u, "completion_tokens", "output_tokens", "outputTokens")

    cdet = _as_dict(u.get("completion_tokens_details") or {})
    pdet = _as_dict(u.get("prompt_tokens_details") or {})
    reasoning = _num(cdet, "reasoning_tokens") or _num(u, "reasoning_tokens")
    cached = _num(pdet, "cached_tokens") or _num(u, "cached_tokens", "cache_read_input_tokens")

    total = _num(u, "total_tokens", "totalTokens")
    if not total:
        total = prompt + completion
    return {"prompt": prompt, "completion": completion,
            "reasoning": reasoning, "cached": cached, "total": total}


def record(db: Path, model: str, usage: Any, session: str = "", note: str = "") -> Dict[str, Any]:
    counts = parse_usage(usage)
    entry = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "model": (model or "unknown").strip(),
        "session": session or "",
        **counts,
        "note": note or "",
    }
    db.parent.mkdir(parents=True, exist_ok=True)
    with db.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load(db: Path) -> List[Dict[str, Any]]:
    if not db.exists():
        return []
    rows = []
    with db.open("r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"[warn] 第 {lineno} 行损坏已跳过: {e}", file=sys.stderr)
    return rows


def report(db: Path, by: str = "model") -> None:
    rows = load(db)
    if not rows:
        print("台账还是空的。先用 record 模式记一笔。")
        return
    total = {"calls": 0, "prompt": 0, "completion": 0, "reasoning": 0, "cached": 0, "total": 0}
    groups: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"calls": 0, "prompt": 0, "completion": 0,
                 "reasoning": 0, "cached": 0, "total": 0})

    for r in rows:
        for target in (total, groups[r.get(by) or "(未标)"]):
            target["calls"] += 1
            for k in ("prompt", "completion", "reasoning", "cached", "total"):
                target[k] += int(r.get(k) or 0)

    print("\n" + "=" * 90)
    print(f"  外部调用 token 台账   {db}")
    print("=" * 90)
    print(f"  请求数   : {total['calls']:,}")
    print(f"  输入     : {total['prompt']:,}")
    print(f"  输出     : {total['completion']:,}   (其中思考 {total['reasoning']:,})")
    print(f"  总计     : {total['total']:,}")
    print("=" * 90)

    head = f"{'':<30}{'请求':>7}{'输入':>14}{'输出':>12}{'合计':>15}"
    print(f"\n按{'模型' if by == 'model' else '会话'}")
    print(head)
    print("-" * len(head))
    for k, v in sorted(groups.items(), key=lambda kv: -kv[1]["total"]):
        name = k if len(k) <= 29 else k[:26] + "..."
        print(f"{name:<30}{v['calls']:>7,}{v['prompt']:>14,}"
              f"{v['completion']:>12,}{v['total']:>15,}")
    print()


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="record_once", description="给外部 API 调用记 token（零依赖）")
    ap.add_argument("-d", "--db", default=None, help="台账路径，默认同目录 token_ledger.jsonl")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("record", help="记一笔")
    p.add_argument("-f", "--file", default="-", help="JSON 文件，- 表示 stdin")
    p.add_argument("-m", "--model", default="", help="模型名")
    p.add_argument("-s", "--session", default="", help="会话标签")
    p.add_argument("-n", "--note", default="", help="备注")
    p.add_argument("--usage-only", action="store_true", help="输入是裸 usage 对象")

    ps = sub.add_parser("stats", help="查看汇总")
    ps.add_argument("--by", choices=["model", "session"], default="model")

    pe = sub.add_parser("export", help="导出 CSV")
    pe.add_argument("out")

    args = ap.parse_args(argv)
    db = Path(args.db) if args.db else DEFAULT_DB

    if args.cmd == "record":
        raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        if not raw.strip():
            print("[error] 没有输入。用 -f 指定文件，或从 stdin 管道输入。", file=sys.stderr)
            return 2
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as e:
            print(f"[error] 输入不是合法 JSON: {e}", file=sys.stderr)
            return 2

        if args.usage_only:
            if not args.model:
                print("[error] --usage-only 必须配 -m 指定模型名。", file=sys.stderr)
                return 2
            entry = record(db, args.model, payload, args.session, args.note)
        else:
            d = _as_dict(payload)
            if "usage" not in d:
                print("[error] 响应里没有 usage 字段，无法记账。", file=sys.stderr)
                return 2
            model = args.model or d.get("model") or "unknown"
            entry = record(db, str(model), d["usage"], args.session, args.note)

        print(f"已记录 model={entry['model']} prompt={entry['prompt']} "
              f"completion={entry['completion']} reasoning={entry['reasoning']} "
              f"total={entry['total']}")
        return 0

    if args.cmd == "stats" or args.cmd is None:
        report(db, getattr(args, "by", "model"))
        return 0

    if args.cmd == "export":
        rows = load(db)
        cols = ["ts", "model", "session", "prompt", "completion",
                "reasoning", "cached", "total", "note"]
        out = Path(args.out)
        with out.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print(f"已导出 {len(rows):,} 条 -> {out.resolve()}")
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
