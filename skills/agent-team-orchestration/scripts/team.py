#!/usr/bin/env python3
"""team.py — 多智能体四档角色加载器与索引校验器（零依赖，仅标准库）。

用法:
  python team.py --list
  python team.py --tier minimal
  python team.py --tier standard --format md
  python team.py --tier release --format prompt --out team-prompt.md
  python team.py --tier full --emit out/
  python team.py --lint

退出码: 0 成功 / 1 lint 失败或档位非法
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MINIMAL = ["orchestrator", "req-analyst", "qt-engineer", "qa-engineer", "auditor", "archivist"]
STANDARD = MINIMAL + ["interface-owner", "debugger"]
PACKS = {
    "release": ["build-release", "security-auditor", "i18n-l10n", "ui-a11y"],
    "perf": ["perf-engineer", "debugger"],
    "ui": ["ui-a11y", "i18n-l10n"],
    "docs": ["technical-writer", "archivist"],
    "research": ["research-analyst", "req-analyst"],
    "security": ["security-auditor", "auditor"],
    "legacy": ["build-release", "qa-engineer", "auditor"],
}
PACK_ALIAS = {
    "发布包": "release", "性能包": "perf", "界面包": "ui", "文档包": "docs",
    "调研包": "research", "安全包": "security", "迁移包": "legacy",
}

HEAD = re.compile(r"^(#{2,3})\s+(\d+(?:\.\d+)*)\.?\s+([a-z0-9][a-z0-9-]*)\s*(.*)$")
ROW = re.compile(r"^\|\s*(\d+)\s*\|\s*([a-z0-9-]+)\s*\|\s*([^|]+?)\s*\|.*?\|\s*(§[0-9.]+)\s*\|\s*$")


def repo_root(explicit):
    if explicit:
        return Path(explicit).resolve()
    return Path(__file__).resolve().parent.parent


def read(p):
    return Path(p).read_text(encoding="utf-8")


def parse_roles(text):
    """解析 roles.md，返回 {id: {num, section, title, prompt}}。"""
    out = {}
    cur = None
    buf = []
    for line in text.splitlines():
        m = HEAD.match(line)
        if m:
            if cur:
                cur["prompt"] = "\n".join(buf).strip("\n")
            level, num, rid, title = m.group(1), m.group(2), m.group(3), m.group(4).strip()
            cur = {"num": num, "section": "§" + num, "title": title, "prompt": ""}
            out[rid] = cur
            buf = []
            continue
        if cur is not None:
            if not line.startswith("    ") and line.strip() == "---":
                cur["prompt"] = "\n".join(buf).strip("\n")
                cur = None
                buf = []
                continue
            if line.startswith("    "):
                buf.append(line[4:])
            elif not line.strip() and buf:
                buf.append("")
    if cur:
        cur["prompt"] = "\n".join(buf).strip("\n")
    return out


def parse_index(roles_text):
    """索引表在 roles.md 的 §10，取该节之后的表格行。"""
    body = roles_text.split("## 10. 角色索引", 1)[-1]
    rows = []
    for line in body.splitlines():
        m = ROW.match(line)
        if m:
            rows.append({"n": int(m.group(1)), "id": m.group(2), "tier": m.group(3).strip(), "section": m.group(4)})
    return rows


def cmd_lint(root):
    roles_text = read(root / "references" / "roles.md")
    roles = parse_roles(roles_text)
    rows = parse_index(roles_text)
    errs = []
    if len(rows) != 15:
        errs.append("索引应有 15 行，实际 %d 行" % len(rows))
    seen = set()
    for r in rows:
        if r["id"] in seen:
            errs.append("索引重复 id: " + r["id"])
        seen.add(r["id"])
        if r["id"] not in roles:
            errs.append("索引里的 %s 在 roles.md 找不到对应节" % r["id"])
            continue
        if roles[r["id"]]["section"] != r["section"]:
            errs.append("%s: 索引写 %s，正文是 %s" % (r["id"], r["section"], roles[r["id"]]["section"]))
        if not roles[r["id"]]["prompt"]:
            errs.append("%s: 正文没有可提取的 prompt 块（需 4 空格缩进）" % r["id"])
    for pid, members in PACKS.items():
        for mid in members:
            if mid not in roles:
                errs.append("pack %s 引用了不存在的角色 %s" % (pid, mid))
    for mid in STANDARD:
        if mid not in roles:
            errs.append("标准档引用了不存在的角色 " + mid)
    if errs:
        print("LINT FAILED")
        for e in errs:
            print(" - " + e)
        return 1
    print("LINT OK: %d 个身份, %d 个 pack, 索引与正文一致" % (len(roles), len(PACKS)))
    return 0


def resolve_tier(name, roles):
    key = name.strip().lower()
    key = PACK_ALIAS.get(key, key)
    if key == "minimal":
        return list(MINIMAL)
    if key == "standard":
        return list(STANDARD)
    if key == "full":
        return list(roles.keys())
    if key in PACKS:
        return MINIMAL + [r for r in PACKS[key] if r not in MINIMAL]
    raise KeyError(key)


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--root")
    ap.add_argument("--tier")
    ap.add_argument("--format", choices=["ids", "md", "prompt", "json"], default="ids")
    ap.add_argument("--out")
    ap.add_argument("--emit")
    ap.add_argument("--brief")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--lint", action="store_true")
    a = ap.parse_args(argv)

    root = repo_root(a.root)
    try:
        if a.lint:
            return cmd_lint(root)
        roles = parse_roles(read(root / "references" / "roles.md"))
        if a.list:
            print("档位:")
            print("  minimal  = " + ", ".join(MINIMAL))
            print("  standard = minimal + " + ", ".join(STANDARD[len(MINIMAL):]))
            print("  full     = %d 个身份" % len(roles))
            print("pack:")
            for k, v in PACKS.items():
                print("  %-9s= %s" % (k, ", ".join(v)))
            return 0
        if not a.tier:
            ap.print_help()
            return 1
        ids = resolve_tier(a.tier, roles)
        brief = read(a.brief) if a.brief else ""
        if a.format == "ids":
            print(",".join(ids))
        elif a.format == "md":
            print("| # | id | 节 | 触发/职责 |")
            print("|---|---|---|---|")
            for i, rid in enumerate(ids, 1):
                r = roles.get(rid, {})
                print("| %d | %s | %s | %s |" % (i, rid, r.get("section", "?"), r.get("title", "(缺)")))
        elif a.format == "json":
            payload = {
                "tier": a.tier,
                "count": len(ids),
                "roles": [
                    {"id": r, "section": roles.get(r, {}).get("section"), "chars": len(roles.get(r, {}).get("prompt", ""))}
                    for r in ids
                ],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            parts = []
            for rid in ids:
                pr = roles.get(rid, {}).get("prompt", "")
                if not pr:
                    raise SystemExit("角色 %s 没有 prompt 块" % rid)
                parts.append("<!-- role: %s -->\n%s" % (rid, pr))
            text = "\n\n---\n\n".join(parts)
            if brief:
                text += "\n\n---\n\n## 本次任务 brief\n\n" + brief
            if a.out:
                Path(a.out).write_text(text + "\n", encoding="utf-8")
                print("written %s (%d chars, %d roles)" % (a.out, len(text), len(ids)))
            else:
                print(text)
        if a.emit:
            d = Path(a.emit)
            d.mkdir(parents=True, exist_ok=True)
            for rid in ids:
                (d / (rid + ".md")).write_text(roles[rid]["prompt"] + "\n", encoding="utf-8")
            (d / "TEAM.md").write_text("# 本档角色\n\n" + "\n".join("- " + r for r in ids) + "\n", encoding="utf-8")
            print("emitted %d files to %s" % (len(ids), d))
        return 0
    except KeyError as e:
        print("未知档位: %s（用 --list 看可用值）" % (e.args[0],))
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
