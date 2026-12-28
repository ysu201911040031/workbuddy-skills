#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill-manager / audit.py

审计一个技能库：目录成本、描述质量、触发冲突、腐烂信号、重复内容。
只做能算的东西，不判断「内容好不好」。

用法:
    python audit.py ~/.workbuddy/skills
    python audit.py ~/.workbuddy/skills --json
    python audit.py ~/.workbuddy/skills --top 15       # 只列常驻成本最高的 N 个
    python audit.py ~/.workbuddy/skills --mtime        # 读文件 mtime 当「最后触发」的粗略代理

退出码: 0 = 无严重问题, 1 = 有（冲突/超预算/明显重复）, 2 = 路径错误

设计依据见 references/audit-rules.md
"""

import argparse
import io
import json
import os
import re
import sys
import time
from collections import defaultdict

DESC_WARN = 500
DESC_HARD = 1024
BODY_WARN = 500
LIST_BUDGET_RATIO = 0.01      # 技能列表约按上下文窗口 1% 计
CTX_WINDOW = 200000
STALE_DAYS = 90

TRIGGER_PAT = re.compile(r"(当用户|时使用|时用|用于|触发|Use when|when the user)", re.I)
STOPWORDS = set("""的 了 和 与 及 或 在 是 有 为 对 从 到 把 被 让 使 用 做 一个 这个 那个
使用 用于 时候 时 用户 需要 可以 进行 通过 以及 the a an and or for to of in on with when use used""".split())


def split_frontmatter(text):
    """解析 frontmatter。同时支持多行块（`key: |`）与中文/英文分字段形态
    （description_zh / description_en）——后者是社区里常见但非规范的写法。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return {}
    fm, cur, block = {}, None, False
    for raw in lines[1:end]:
        if not raw.strip():
            continue
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$", raw)
        if m and raw[0] not in " \t":
            cur, val = m.group(1), m.group(2).strip()
            block = val in ("|", ">", "|-", ">-")
            fm[cur] = "" if block else val.strip('"').strip("'")
            continue
        if cur and (block or raw[0] in " \t"):
            fm[cur] = (fm.get(cur, "") + " " + raw.strip()).strip()
    return fm


def pick_desc(fm):
    """优先规范字段；退化到 description_zh / description_en（合起来算常驻成本）。"""
    d = fm.get("description", "")
    if d:
        return d, "description"
    parts = [(k, fm[k]) for k in ("description_zh", "description_en") if fm.get(k)]
    if parts:
        return " ".join(p[1] for p in parts), "+".join(p[0] for p in parts)
    return "", ""


def tokens(text):
    """粗分词：中文按 2-gram，英文按单词。够用来找重复，不追求精确。"""
    out = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_\-]{2,}", text.lower()):
        if w not in STOPWORDS:
            out.add(w)
    han = re.findall(r"[\u4e00-\u9fff]+", text)
    for seg in han:
        for i in range(len(seg) - 1):
            g = seg[i:i + 2]
            if g not in STOPWORDS:
                out.add(g)
    return out


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def collect(root):
    items = []
    for d in sorted(os.listdir(root)):
        sub = os.path.join(root, d)
        if not os.path.isdir(sub):
            continue
        p = os.path.join(sub, "SKILL.md")
        if not os.path.isfile(p):
            continue
        try:
            raw = io.open(p, "r", encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        fm = split_frontmatter(raw)
        desc, desc_src = pick_desc(fm)
        body = raw
        stat = os.stat(p)
        items.append({
            "name": d,
            "declared": fm.get("name", ""),
            "desc": desc,
            "desc_src": desc_src,
            "desc_len": len(desc),
            "body_lines": len(raw.splitlines()),
            "has_trigger": bool(TRIGGER_PAT.search(desc)),
            "mtime": stat.st_mtime,
            "mtime_str": time.strftime("%Y-%m-%d", time.localtime(stat.st_mtime)),
            "dir_cost": len(d) + len(desc),
            "tok": tokens(desc + " " + d.replace("-", " ")),
            "nfiles": sum(len(fs) for _, _, fs in os.walk(sub)),
        })
    return items


def audit(root, top=None, use_mtime=False):
    items = collect(root)
    if not items:
        sys.stderr.write("在 %s 下没找到含 SKILL.md 的子目录\n" % root)
        return 2

    E, W, I = [], [], []
    n = len(items)
    total_dir_cost = sum(i["dir_cost"] for i in items)
    budget = int(CTX_WINDOW * LIST_BUDGET_RATIO * 1.5)   # 粗估字符预算（1 token≈1.5 字符）

    # ---- 1. 目录成本 ----
    I.append("技能数 %d，常驻描述合计 %d 字符（占位估算，非精确 token）"
             % (n, total_dir_cost))
    if total_dir_cost > budget:
        W.append("目录成本超估算预算：%d > 约 %d 字符。技能列表按上下文窗口约 1%% 分配，"
                 "超了会从最少用的开始丢 description（那些 skill 就再也无法自动触发）。"
                 "⚠ 预算是 B 级估算（1%% 比例来自文档解读，非官方承诺），按数量级看待"
                 % (total_dir_cost, budget))
    elif total_dir_cost > budget * 0.7:
        W.append("目录成本接近预算：%d / 约 %d 字符。删几个低频的最划算" % (total_dir_cost, budget))

    top_desc = sorted(items, key=lambda x: -x["desc_len"])[:5]
    if top_desc and top_desc[0]["desc_len"] > DESC_WARN:
        W.append("描述最长的 5 个占 %d 字符（共 %d）：%s"
                 % (sum(i["desc_len"] for i in top_desc), total_dir_cost,
                    "、".join("%s(%d)" % (i["name"], i["desc_len"]) for i in top_desc)))

    # ---- 2. 描述质量 ----
    over = [i for i in items if i["desc_len"] > DESC_HARD]
    for i in over:
        E.append("%s: description %d > %d 硬上限（加载会被拒）" % (i["name"], i["desc_len"], DESC_HARD))
    soft = [i for i in items if DESC_WARN < i["desc_len"] <= DESC_HARD]
    if soft:
        W.append("description 超 %d 字符的有 %d 个：%s"
                 % (DESC_WARN, len(soft), "、".join(i["name"] for i in soft[:8])))

    no_trigger = [i for i in items if not i["has_trigger"]]
    if no_trigger:
        W.append("%d 个 description 看不出触发条件：%s"
                 % (len(no_trigger), "、".join(i["name"] for i in no_trigger[:8])))
    empty = [i for i in items if i["desc_len"] < 20]
    for i in empty:
        E.append("%s: 没有可用的 description（这个 skill 永远不会被自动触发）" % i["name"])

    # ---- 3. 巨大正文 ----
    big = [i for i in items if i["body_lines"] > BODY_WARN]
    if big:
        W.append("正文超 %d 行的 %d 个：%s（每次触发全量进上下文）"
                 % (BODY_WARN, len(big), "、".join("%s(%d行)" % (i["name"], i["body_lines"]) for i in big[:8])))

    # ---- 4. 触发冲突（描述相似度）----
    pairs = []
    for a in range(n):
        for b in range(a + 1, n):
            s = jaccard(items[a]["tok"], items[b]["tok"])
            if s >= 0.35:
                pairs.append((round(s, 2), items[a]["name"], items[b]["name"]))
    pairs.sort(reverse=True)
    if pairs:
        W.append("疑似触发冲突 %d 对（description 词汇重叠 >=0.35）：%s"
                 % (len(pairs), "；".join("%s↔%s(%.2f)" % (x, y, s) for s, x, y in pairs[:6])))
        if pairs[0][0] >= 0.6:
            E.append("高度重叠：%s 与 %s（%.2f）——这两个 skill 会抢同一个开关，合并或重写描述"
                     % (pairs[0][1], pairs[0][2], pairs[0][0]))

    # ---- 5. 命名一致性 ----
    mismatch = [i for i in items if i["declared"] and i["declared"] != i["name"]]
    for i in mismatch:
        W.append("%s: frontmatter name(%s) 与目录名不一致" % (i["name"], i["declared"]))

    # ---- 6. 腐烂信号 ----
    now = time.time()
    if use_mtime:
        stale = [i for i in items if (now - i["mtime"]) / 86400 > STALE_DAYS]
        if stale:
            I.append("超过 %d 天没改过的 %d 个（mtime 只是「改过」的代理，不等于「触发过」）：%s"
                     % (STALE_DAYS, len(stale),
                        "、".join("%s(%s)" % (i["name"], i["mtime_str"]) for i in stale[:8])))
    else:
        I.append("未启用 --mtime。真正的「多久没被触发」只能从 harness 的调用日志取，"
                 "mtime 只能看「有没有人改」，容易和「在用」混淆")

    # ---- 7. 重复实现（同目录成本 + 相似词） ----
    dup_names = defaultdict(list)
    for i in items:
        base = re.sub(r"(-noscript|-lite|-v\d+|-\d+)$", "", i["name"])
        dup_names[base].append(i["name"])
    for base, names in dup_names.items():
        if len(names) > 1:
            I.append("同源变体：%s —— 确认是否真的需要同时存在" % "、".join(names))

    return {"root": root, "n": n, "dir_cost": total_dir_cost, "budget": budget,
            "errors": E, "warns": W, "infos": I,
            "items": sorted(items, key=lambda x: -x["desc_len"])[:top] if top else None}


def main():
    ap = argparse.ArgumentParser(description="技能库审计（目录成本/描述质量/触发冲突/腐烂）")
    ap.add_argument("root", help="技能库根目录（其下有多个含 SKILL.md 的子目录）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--top", type=int, default=0, help="额外列出常驻成本最高的 N 个")
    ap.add_argument("--mtime", action="store_true", help="用文件 mtime 当「最后活动」的粗略代理")
    a = ap.parse_args()

    if not os.path.isdir(a.root):
        sys.stderr.write("路径不存在: %s\n" % a.root)
        sys.exit(2)
    r = audit(a.root, a.top or None, a.mtime)
    if r == 2:
        sys.exit(2)

    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(1 if r["errors"] else 0)

    print("\n=== 技能库审计: %s ===" % r["root"])
    print("技能数 %d ｜ 常驻描述合计 %d 字符 ｜ 预算约 %d" % (r["n"], r["dir_cost"], r["budget"]))
    for tag, items in (("ERROR", r["errors"]), ("WARN", r["warns"]), ("INFO", r["infos"])):
        for it in items:
            print("  [%-5s] %s" % (tag, it))
    if r["items"]:
        print("\n-- 常驻成本最高的 %d 个 --" % len(r["items"]))
        print("%-34s %6s %6s %6s  %s" % ("skill", "desc", "body", "files", "最后修改"))
        for i in r["items"]:
            print("%-34s %6d %6d %6d  %s" % (i["name"], i["desc_len"], i["body_lines"],
                                             i["nfiles"], i["mtime_str"]))
    print("\n---- %d ERROR / %d WARN ----" % (len(r["errors"]), len(r["warns"])))
    if not r["errors"]:
        print("结构健康。但「有没有用」要看调用日志和配对验证，审计查不出来。")
    sys.exit(1 if r["errors"] else 0)


if __name__ == "__main__":
    main()
