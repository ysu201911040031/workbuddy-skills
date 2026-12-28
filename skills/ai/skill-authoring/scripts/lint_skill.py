#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill-authoring / lint_skill.py

只做「确定性检查」——形式问题、可机械判定的规则。
不判断内容好坏，那是人的事（见 SKILL.md「不能自动化判定的部分」）。

用法:
    python lint_skill.py <skill-dir>              # 检查单个 skill
    python lint_skill.py <skills-root>            # 检查目录下所有含 SKILL.md 的子目录
    python lint_skill.py <path> --quiet           # 只输出 ERROR
    python lint_skill.py <path> --json            # 机器可读

退出码: 0=无 ERROR, 1=有 ERROR, 2=用法/路径错误

依据: agentskills.io 规范 + Anthropic best practices + 社区实证（见 references/lint-rules.md）
"""

import argparse
import io
import json
import os
import re
import sys

# ---------- 常量 ----------

NAME_MAX = 64
DESC_MAX = 1024
BODY_WARN = 500
BODY_ERROR = 800
DESC_WARN = 500          # 社区实测：84% 的超长描述是常驻成本的主要来源
DESC_TRIGGER_MIN = 300   # 低于这个长度通常触发词不够

TRIGGER_PAT = re.compile(
    r"(当用户|当.*时使用|时使用|时用|用于|触发|Use when|use when|when the user|when working)",
    re.I,
)
NAME_BAD = re.compile(r"[^a-z0-9\-]")
TIME_SENSITIVE = re.compile(r"(20\d{2}\s*年|After\s+\w+\s+20\d{2}|as of 20\d{2}|截至\s*20\d{2})", re.I)
NEGATION = re.compile(r"(不要|禁止|绝对不|千万别|别用|never\b|don't\b|do not\b|avoid\b)", re.I)
# 引述标记：出现这些上下文时，否定词是在讲「别人的坏例子」，不是自己在下指令
QUOTED_CTX = re.compile(r"(「[^」]*」|『[^』]*』|\"[^\"]{0,40}\"|反例|坏例子|误报|示例|例如)", )
BACKSLASH_PATH = re.compile(r"[A-Za-z0-9_\-]+\\[A-Za-z0-9_\-\\]+")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)#]+)\)")
BARE_REF = re.compile(r"(?<![\w/\.])((?:references|scripts|assets)/[\w\-./]+\.[A-Za-z0-9]+)")
FENCE = re.compile(r"^(```|~~~)")


# ---------- 基础解析 ----------

def split_frontmatter(text):
    """返回 (frontmatter_dict, body, 起始行号)。仅支持简单 key: value，无嵌套。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, 0
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, text, 0
    fm = {}
    cur_key = None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw[0] in " \t" and cur_key:
            fm[cur_key] = (fm.get(cur_key, "") + " " + raw.strip()).strip()
            continue
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$", raw)
        if m:
            cur_key = m.group(1)
            fm[cur_key] = m.group(2).strip().strip('"').strip("'")
    body = "\n".join(lines[end + 1:])
    return fm, body, end + 1


def strip_code_blocks(body):
    """去掉围栏代码块内的内容，避免把示例里的反例当成真实违规。"""
    out, in_fence = [], False
    for line in body.splitlines():
        if FENCE.match(line.strip()):
            in_fence = not in_fence
            out.append("")
            continue
        out.append("" if in_fence else line)
    return "\n".join(out)


# ---------- 检查 ----------

def check_one(skill_dir, is_root_scan=False):
    """返回 (errors, warns, infos) 三个 list。"""
    E, W, I = [], [], []
    name_expected = os.path.basename(os.path.normpath(skill_dir))
    skill_md = os.path.join(skill_dir, "SKILL.md")

    if not os.path.isfile(skill_md):
        E.append("缺少 SKILL.md（这不是一个 skill 目录）")
        return E, W, I

    raw = io.open(skill_md, "r", encoding="utf-8", errors="replace").read()
    fm, body, body_start = split_frontmatter(raw)

    # --- frontmatter ---
    name = fm.get("name", "")
    desc = fm.get("description", "")

    if not name:
        E.append("frontmatter 缺 `name`")
    else:
        if len(name) > NAME_MAX:
            E.append("`name` 超长 %d > %d" % (len(name), NAME_MAX))
        if NAME_BAD.search(name):
            E.append("`name` 含非法字符（只允许小写字母/数字/连字符）：%r" % name)
        if name.startswith("-") or name.endswith("-"):
            E.append("`name` 不能以连字符开头或结尾：%r" % name)
        if "--" in name:
            E.append("`name` 不允许连续连字符：%r" % name)
        if not is_root_scan and name != name_expected:
            E.append("`name`(%r) 与目录名(%r) 不一致" % (name, name_expected))

    if not desc:
        E.append("frontmatter 缺 `description`（这是唯一决定会不会被触发的地方）")
    else:
        if len(desc) > DESC_MAX:
            E.append("`description` 超长 %d > %d 字符" % (len(desc), DESC_MAX))
        elif len(desc) > DESC_WARN:
            W.append("`description` 偏长 %d 字符（>%d）——它是常驻成本，每个字符每轮都在花" % (len(desc), DESC_WARN))
        if len(desc) < DESC_TRIGGER_MIN:
            I.append("`description` 仅 %d 字符，可能缺少具体触发词" % len(desc))
        if not TRIGGER_PAT.search(desc):
            W.append("`description` 看不出触发条件（缺「当用户…时使用」「Use when…」这类句式）——它容易被当成功能简介")
        if desc.count("和") >= 3 or len(re.findall(r"\band\b", desc, re.I)) >= 3:
            I.append("`description` 里「和/and」出现 ≥3 次——一个 skill 可能干了两件事")

    # --- 正文体积 ---
    body_lines = len(body.splitlines())
    if body_lines > BODY_ERROR:
        E.append("正文 %d 行 > %d（硬上限）——必须拆到 references/" % (body_lines, BODY_ERROR))
    elif body_lines > BODY_WARN:
        W.append("正文 %d 行 > %d（建议上限）——检查有没有「删掉不会坏」的段落" % (body_lines, BODY_WARN))
    I.append("正文 %d 行，%d 字符" % (body_lines, len(body)))

    # --- 扫描（去代码块，避免示例误报）---
    scan = strip_code_blocks(body)

    # 反斜杠路径
    for n, line in enumerate(scan.splitlines(), start=body_start + 1):
        if BACKSLASH_PATH.search(line) and "```" not in line:
            W.append("第 %d 行用了反斜杠路径（规范要求正斜杠，跨平台会坏）" % n)
            break

    # 时间敏感信息
    m = TIME_SENSITIVE.search(scan)
    if m:
        W.append("正文含时间敏感信息（%r）——模型升级后会变成过时补丁" % m.group(0))

    # 否定式指令（跳过引述上下文：那是在举证坏例子，不是在下指令）
    negs = []
    for n, line in enumerate(scan.splitlines(), start=body_start + 1):
        if QUOTED_CTX.search(line):
            continue
        for mm in NEGATION.finditer(line):
            negs.append((n, mm.group(0)))
    if negs:
        sample = "、".join(sorted({x[1] for x in negs})[:5])
        W.append("否定式指令 %d 处（%s）——「不要 X」会把 X 拉进注意力中心，优先改成正面的目标行为" %
                 (len(negs), sample))

    # 「不适用」段
    if not re.search(r"(不适用|不该用|何时不要|When NOT|Do not use this when|排除)", scan, re.I):
        W.append("没有「不适用 / 何时不要用」段——这是防误触发性价比最高的两行")

    # 引用深度：SKILL.md -> references/x.md 允许；references 里再指向同目录另一个文件 = 二级链
    refs = set(MD_LINK.findall(body)) | set(BARE_REF.findall(body))
    refs = {r.strip() for r in refs if not r.startswith("http")}
    for r in refs:
        p = os.path.join(skill_dir, r.replace("/", os.sep))
        if not os.path.isfile(p):
            W.append("正文引用了不存在的文件：%s" % r)
            continue
        if r.startswith("references/"):
            try:
                sub = io.open(p, "r", encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            # 深度检查只认 Markdown 链接形态。裸路径（references/x.md）在文档里
            # 大量作为「示例文本」出现，用裸路径判深度会稳定误报。
            deeper = {x.strip() for x in MD_LINK.findall(sub) if not x.startswith("http")}
            deeper = {d for d in deeper if d.startswith("references/") and d != r}
            if deeper:
                E.append("引用链过深：%s 又指向 %s（只允许一层；深层会被部分读取而丢信息）"
                         % (r, sorted(deeper)[0]))

    # 孤儿文件（references/ 存在但没被引用）
    refdir = os.path.join(skill_dir, "references")
    if os.path.isdir(refdir):
        for f in sorted(os.listdir(refdir)):
            if f.lower().endswith(".md") and ("references/" + f) not in refs:
                I.append("references/%s 未被 SKILL.md 引用（渐进式披露打不开它）" % f)

    # 规模统计
    nfiles = sum(len(fs) for _, _, fs in os.walk(skill_dir))
    I.append("目录共 %d 个文件" % nfiles)

    return E, W, I


# ---------- 输出 ----------

def run(path, quiet=False, as_json=False):
    targets = []
    if os.path.isfile(os.path.join(path, "SKILL.md")):
        targets.append((path, False))
    elif os.path.isdir(path):
        for d in sorted(os.listdir(path)):
            sub = os.path.join(path, d)
            if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, "SKILL.md")):
                targets.append((sub, True))
        if not targets:
            sys.stderr.write("在 %s 下没找到任何含 SKILL.md 的子目录\n" % path)
            return 2
    else:
        sys.stderr.write("路径不存在: %s\n" % path)
        return 2

    report, any_error = [], False
    for d, is_root in targets:
        E, W, I = check_one(d, is_root_scan=is_root)
        any_error = any_error or bool(E)
        report.append({"skill": os.path.basename(os.path.normpath(d)),
                       "errors": E, "warns": W, "infos": I})

    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if any_error else 0

    for r in report:
        if not r["errors"] and not r["warns"] and quiet:
            continue
        print("\n=== %s ===" % r["skill"])
        for tag, items in (("ERROR", r["errors"]), ("WARN", r["warns"]), ("INFO", r["infos"])):
            if quiet and tag != "ERROR":
                continue
            for it in items:
                print("  [%-5s] %s" % (tag, it))
        if not r["errors"] and not r["warns"]:
            print("  [OK   ] 形式检查通过")

    tot_e = sum(len(r["errors"]) for r in report)
    tot_w = sum(len(r["warns"]) for r in report)
    print("\n---- 合计: %d 个 skill / %d ERROR / %d WARN ----" % (len(report), tot_e, tot_w))
    if tot_e == 0:
        print("形式检查通过。注意：这只证明「格式合法」，不证明「有用」——见 SKILL.md 第 5 步配对验证。")
    return 1 if any_error else 0


def main():
    ap = argparse.ArgumentParser(description="SKILL.md 形式检查（不判断内容质量）")
    ap.add_argument("path", help="skill 目录，或包含多个 skill 的根目录")
    ap.add_argument("--quiet", action="store_true", help="只输出 ERROR")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    a = ap.parse_args()
    sys.exit(run(a.path, a.quiet, a.json))


if __name__ == "__main__":
    main()
