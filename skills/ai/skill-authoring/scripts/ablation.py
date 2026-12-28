#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill-authoring / ablation.py

配对验证台账：记录「无 skill」与「有 skill」两组同任务结果，算增益、找负增益任务、给结论。
这是唯一能回答「这个 skill 到底有没有用」的方法（SkillsBench 的做法：同任务、同环境、配对比较、确定性判定）。

用法:
    # 1) 建任务清单（一次）
    python ablation.py init ./ablation.json --tasks "修类型错误,加表单校验,重构工具函数"

    # 2) 记录结果（每个任务，每组至少 3 次）
    python ablation.py record ./ablation.json --task "修类型错误" --arm baseline --pass
    python ablation.py record ./ablation.json --task "修类型错误" --arm skill    --pass
    python ablation.py record ./ablation.json --task "修类型错误" --arm baseline --fail --note "编不过"

    # 3) 出报告
    python ablation.py report ./ablation.json
    python ablation.py report ./ablation.json --csv ./ablation.csv

判定规则（写死在代码里，避免事后给自己放水）:
    * 每个任务每组的通过率 = pass / n
    * 配对增益 delta = pass_rate(skill) - pass_rate(baseline)
    * 一个任务两组都要 >= MIN_N 次才纳入统计，不足则标 insufficient
    * 结论：
        KEEP     至少 2 个任务 delta >= +0.20，且没有任务 delta <= -0.20
        WEAK     最大 delta 在 (0, +0.20)，或只有 1 个任务达标
        DROP     所有 delta <= 0
        HARM     存在任务 delta <= -0.20  （装了反而更差，这是必须处理的）
        NEED_MORE 有效任务数 < MIN_TASKS
"""

import argparse
import csv
import json
import os
import sys

MIN_N = 3            # 每组最少重复次数（SkillsBench: 每配置每任务 3 次）
MIN_TASKS = 2        # 至少几个任务才算「有证据」
KEEP_DELTA = 0.20
HARM_DELTA = -0.20


def load(path):
    if not os.path.isfile(path):
        sys.stderr.write("台账不存在: %s（先跑 init）\n" % path)
        sys.exit(2)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def save(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def cmd_init(a):
    tasks = [t.strip() for t in a.tasks.replace("，", ",").split(",") if t.strip()]
    if not tasks:
        sys.stderr.write("--tasks 不能为空\n")
        sys.exit(2)
    data = {"skill": a.skill or os.path.basename(os.getcwd()),
            "created": a.today, "tasks": [{"name": t, "runs": []} for t in tasks]}
    save(a.file, data)
    print("建好台账：%d 个任务 -> %s" % (len(tasks), a.file))
    print("下一步：对每个任务，baseline 和 skill 各记 >= %d 次。" % MIN_N)


def cmd_record(a):
    data = load(a.file)
    task = next((t for t in data["tasks"] if t["name"] == a.task), None)
    if task is None:
        sys.stderr.write("台账里没有任务 %r（现有：%s）\n"
                         % (a.task, "、".join(t["name"] for t in data["tasks"])))
        sys.exit(2)
    task["runs"].append({"arm": a.arm, "pass": bool(a.pass_), "note": a.note or ""})
    save(a.file, data)
    n_b = sum(1 for r in task["runs"] if r["arm"] == "baseline")
    n_s = sum(1 for r in task["runs"] if r["arm"] == "skill")
    print("已记：%s / %s -> %s   （baseline %d 次，skill %d 次）"
          % (a.task, a.arm, "PASS" if a.pass_ else "FAIL", n_b, n_s))


def compute(data):
    rows = []
    for t in data["tasks"]:
        b = [r for r in t["runs"] if r["arm"] == "baseline"]
        s = [r for r in t["runs"] if r["arm"] == "skill"]
        if len(b) < MIN_N or len(s) < MIN_N:
            rows.append({"task": t["name"], "status": "insufficient",
                         "n_b": len(b), "n_s": len(s),
                         "pb": (sum(1 for r in b if r["pass"]) / len(b)) if b else None,
                         "ps": (sum(1 for r in s if r["pass"]) / len(s)) if s else None,
                         "delta": None})
            continue
        pb = sum(1 for r in b if r["pass"]) / len(b)
        ps = sum(1 for r in s if r["pass"]) / len(s)
        rows.append({"task": t["name"], "status": "ok", "n_b": len(b), "n_s": len(s),
                     "pb": pb, "ps": ps, "delta": ps - pb})

    ok = [r for r in rows if r["status"] == "ok"]
    deltas = [r["delta"] for r in ok]
    if len(ok) < MIN_TASKS:
        verdict, why = "NEED_MORE", "有效任务只有 %d 个（需 >= %d），现在下结论是在猜" % (len(ok), MIN_TASKS)
    elif any(d <= HARM_DELTA for d in deltas):
        verdict = "HARM"
        why = "有任务 delta <= %.2f，装了反而更差——先查是不是「规定了笨重流程」或「取代了更强的默认策略」" % HARM_DELTA
    elif all(d <= 0 for d in deltas):
        verdict, why = "DROP", "所有任务都没改善，这个 skill 大概率是 no-op"
    elif sum(1 for d in deltas if d >= KEEP_DELTA) >= 2 and max(deltas) >= KEEP_DELTA:
        verdict, why = "KEEP", "至少 2 个任务 delta >= +%.2f 且无负增益" % KEEP_DELTA
    else:
        verdict, why = "WEAK", "有改善但不够硬（最大 delta %.2f）——要么加强触发词，要么它只在少数场景有效" % max(deltas)
    return rows, verdict, why


def cmd_report(a):
    data = load(a.file)
    rows, verdict, why = compute(data)

    print("\n=== %s ===" % data.get("skill", "?"))
    hdr = "%-24s %8s %8s %9s %6s" % ("task", "no-skill", "w/ skill", "delta", "n")
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        if r["status"] != "ok":
            print("%-24s %8s %8s %9s %6s" % (r["task"], "-", "-", "-",
                                             "%d/%d" % (r["n_b"], r["n_s"])))
            continue
        print("%-24s %7.0f%% %7.0f%% %+8.0f%% %6s"
              % (r["task"], r["pb"] * 100, r["ps"] * 100, r["delta"] * 100,
                 "%d/%d" % (r["n_b"], r["n_s"])))
    print("-" * len(hdr))
    print("结论: %s —— %s" % (verdict, why))
    if any(r["status"] != "ok" for r in rows):
        print("注意: 有任务次数不足 %d，未纳入统计（不要用它们下结论）" % MIN_N)

    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["task", "pass_baseline", "pass_skill", "delta", "n_baseline", "n_skill", "status"])
            for r in rows:
                w.writerow([r["task"],
                            "" if r["pb"] is None else round(r["pb"], 4),
                            "" if r["ps"] is None else round(r["ps"], 4),
                            "" if r["delta"] is None else round(r["delta"], 4),
                            r["n_b"], r["n_s"], r["status"]])
        print("CSV: %s" % a.csv)

    return 0 if verdict in ("KEEP", "WEAK", "DROP", "HARM") else 3


def main():
    ap = argparse.ArgumentParser(description="skill 配对验证台账（无 skill vs 有 skill）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("init", help="建任务清单")
    p1.add_argument("file")
    p1.add_argument("--tasks", required=True, help="逗号分隔的任务名")
    p1.add_argument("--skill", default="")
    p1.add_argument("--today", default="")
    p1.set_defaults(fn=cmd_init)

    p2 = sub.add_parser("record", help="记一次结果")
    p2.add_argument("file")
    p2.add_argument("--task", required=True)
    p2.add_argument("--arm", required=True, choices=["baseline", "skill"])
    grp = p2.add_mutually_exclusive_group(required=True)
    grp.add_argument("--pass", dest="pass_", action="store_true")
    grp.add_argument("--fail", dest="pass_", action="store_false")
    p2.add_argument("--note", default="")
    p2.set_defaults(fn=cmd_record)

    p3 = sub.add_parser("report", help="出报告")
    p3.add_argument("file")
    p3.add_argument("--csv", default="")
    p3.set_defaults(fn=cmd_report)

    a = ap.parse_args()
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()
