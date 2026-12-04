#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qmake_pro_diag.py —— .pro / .pri 文件体检

用途：当 Qt Creator（IDE）报语法错误，而 qmake 命令行却成功时，
      用本脚本一次性查明编码/换行/隐藏字符/括号/续行/特例写法等可疑点。

用法：
    python3 qmake_pro_diag.py <文件或目录> [更多路径...]
    python3 qmake_pro_diag.py .            # 递归检查当前目录下所有 .pro/.pri
    python3 qmake_pro_diag.py a.pro --json  # 机器可读输出

退出码：
    0 = 未发现问题
    1 = 发现至少一个问题
    2 = 参数/读取错误

设计原则：只读，不改任何文件。所有结论都给出可复核的字节级证据。
"""

import argparse
import json
import os
import re
import sys

PRO_EXT = (".pro", ".pri", ".prf")

# GBK/GB18030 双字节的尾字节范围包含 0x7B('{') 与 0x7D('}')。
# 若文件是 UTF-8 但被按 GBK 解码，中文可能被切成假的花括号 → 解析器报括号不平衡。
GBK_TAIL_LO, GBK_TAIL_HI = 0x40, 0xFE


# 默认跳过的目录：回收站/版本库/构建产物/备份。这些目录里的 .pro 不参与构建，
# 纳入统计会制造跨文件换行不一致的假阳性（真遇到过：.Trash-0/files/*.pro 是纯 LF）。
SKIP_DIRS = {".git", ".svn", ".hg", ".trash-0", "$recycle.bin", "node_modules"}


def collect_files(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                # 原地过滤，os.walk 就不会再进这些目录
                dirs[:] = [d for d in dirs
                           if d.lower() not in SKIP_DIRS
                           and not d.lower().startswith("build-")
                           and not d.lower().startswith("build_")]
                for f in files:
                    if f.lower().endswith(PRO_EXT):
                        out.append(os.path.join(root, f))
        elif os.path.isfile(p):
            out.append(p)
    # 去重并排序，保证输出稳定
    return sorted(set(out))


def check_file(path):
    """返回 (issues, info)。issues 里每项是 dict(level, code, line, msg, evidence)。"""
    issues = []
    info = {}

    def add(level, code, msg, line=None, evidence=None):
        issues.append({"level": level, "code": code, "line": line,
                       "msg": msg, "evidence": evidence})

    try:
        raw = open(path, "rb").read()
    except OSError as e:
        add("error", "READ_FAIL", "无法读取文件: %s" % e)
        return issues, info

    # ---------- 1. BOM ----------
    bom = None
    if raw.startswith(b"\xef\xbb\xbf"):
        bom = "UTF-8"
    elif raw.startswith(b"\xff\xfe"):
        bom = "UTF-16LE"
    elif raw.startswith(b"\xfe\xff"):
        bom = "UTF-16BE"
    info["bom"] = bom
    if bom and bom != "UTF-8":
        add("error", "BOM_UTF16",
            "文件带 %s BOM。qmake 与多数 IDE 解析器按单字节读取，UTF-16 会整体乱码。" % bom)
    elif bom == "UTF-8":
        add("warn", "BOM_UTF8",
            "文件带 UTF-8 BOM。部分旧版 Qt Creator 会把 BOM 当作内容，导致首行解析异常。"
            "建议存成「无 BOM 的 UTF-8」。")

    # ---------- 2. 编码可解性 ----------
    try:
        text = raw.decode("utf-8")
        info["encoding"] = "UTF-8"
        utf8_ok = True
    except UnicodeDecodeError as e:
        utf8_ok = False
        info["encoding"] = "非 UTF-8"
        # 试试 GBK
        try:
            raw.decode("gbk")
            add("error", "ENC_GBK",
                "文件不是 UTF-8，但可用 GBK 解码 —— 大概率是 GBK/ANSI 保存的中文注释。"
                "Qt Creator 若按 UTF-8 读会得到乱码并可能误判语法。",
                line=e.start is not None and raw[:e.start].count(b"\n") + 1 or None,
                evidence="首个非法字节偏移 %d" % e.start)
            text = raw.decode("gbk", errors="replace")
        except UnicodeDecodeError:
            add("error", "ENC_UNKNOWN", "既非 UTF-8 也非 GBK，编码未知。")
            text = raw.decode("utf-8", errors="replace")

    # ---------- 3. 换行符 ----------
    crlf = raw.count(b"\r\n")
    lone_lf = raw.count(b"\n") - crlf
    lone_cr = raw.count(b"\r") - crlf
    info["eol"] = {"crlf": crlf, "lf": lone_lf, "cr": lone_cr}

    if crlf and lone_lf:
        add("warn", "EOL_MIXED",
            "换行符混合：CRLF=%d / 单独LF=%d。混合换行会让按行计数的解析器行号错位，"
            "报错行号与真实内容对不上。" % (crlf, lone_lf))
    if lone_cr:
        add("error", "EOL_LONE_CR",
            "存在单独 CR（旧 Mac 换行）%d 个。多数解析器不识别，会把它当普通字符。" % lone_cr)
    if crlf and lone_cr:
        add("error", "EOL_CR_CRLF", "同时存在 CRLF 与单独 CR，可能是多次转换叠加（CRCRLF）。")
    if not raw.endswith(b"\n"):
        add("warn", "NO_FINAL_NEWLINE", "文件末尾没有换行。个别解析器会丢掉最后一行或报错。")

    # ---------- 4. 隐藏字符（非注释行 + 注释行分别看） ----------
    lines = text.split("\n")
    # 去掉行尾的 \r 以便判断
    lines = [ln[:-1] if ln.endswith("\r") else ln for ln in lines]

    weird = []
    for idx, ln in enumerate(lines, 1):
        stripped = ln.lstrip()
        is_comment = stripped.startswith("#")
        for col, ch in enumerate(ln):
            o = ord(ch)
            kind = None
            # 全角 ASCII（U+FF01-U+FF5E）
            if 0xFF01 <= o <= 0xFF5E:
                kind = "全角ASCII"
            elif o == 0x3000:
                kind = "全角空格"
            elif o in (0x200B, 0x200C, 0x200D, 0xFEFF, 0x00A0, 0x2028, 0x2029):
                kind = "零宽/不间断字符"
            elif o < 0x20 and ch != "\t":
                kind = "控制字符"
            if kind:
                # 注释行：全角标点/中文标点完全正常，不算问题；
                # 但零宽字符/控制字符即使在注释里也可能被解析器当分隔符，仍要报。
                benign_in_comment = kind in ("全角ASCII", "全角空格")
                if is_comment and benign_in_comment:
                    continue
                weird.append((idx, col, ch, o, kind, is_comment))
                break

    info["weird_chars"] = len(weird)
    if weird:
        for idx, col, ch, o, kind, is_comment in weird[:8]:
            where = "注释行" if is_comment else "非注释行"
            add("error", "HIDDEN_CHAR",
                "第 %d 行第 %d 列（%s）有%s U+%04X（%r）。"
                % (idx, col, where, kind, o, ch),
                line=idx, evidence=repr(lines[idx - 1][:60]))

    # ---------- 5. 尾随空白 / TAB ----------
    trailing = [i for i, ln in enumerate(lines, 1) if ln != ln.rstrip()]
    tabs = [i for i, ln in enumerate(lines, 1) if "\t" in ln]
    info["trailing_ws_lines"] = len(trailing)
    if trailing:
        add("warn", "TRAILING_WS",
            "%d 行有尾随空白（首个在第 %d 行）。反斜杠续行后若跟空格，续行会失效。"
            % (len(trailing), trailing[0]), line=trailing[0])
    if tabs:
        add("warn", "TAB_CHAR", "%d 行含 TAB。qmake 对缩进不敏感，但部分 IDE 解析器会误判块结构。"
            % len(tabs), line=tabs[0])

    # ---------- 6. 反斜杠续行 ----------
    # 正确写法：反斜杠是行末最后一个非空白字符（如 "SUBDIRS = \"）。
    # 反斜杠前面有空格是**正常**的（赋值号与续行符之间的分隔）。
    # 真正有问题的是：反斜杠后面还有内容 → 续行不成立，后面的内容被当下一行。
    bs_lines = []
    for i, ln in enumerate(lines, 1):
        if "\\" not in ln:
            continue
        s = ln.rstrip()
        if s.endswith("\\"):
            # 排除转义引号结尾的假象，如 -Wl,-rpath,\'\$$ORIGIN\'
            if s.endswith("\\\\") or s.endswith("\\'"):
                pass
            else:
                bs_lines.append(i)
                continue
        # 行内反斜杠：可能是 qmake 转义（\' \" \\ $$），也可能是 Windows 路径。
        # 只在「明显是续行位置却没生效」时才提示——即反斜杠后紧跟空格再跟内容。
        for m in re.finditer(r"\\(?=[ \t]+\S)", ln):
            tail = ln[m.end():].strip()
            add("warn", "CONT_MID_LINE",
                "第 %d 行反斜杠后跟空白再跟内容 %r —— 若本意是续行，续行不成立。"
                % (i, tail[:20]), line=i)
            break
    info["continuation_lines"] = len(bs_lines)

    # ---------- 7. 花括号平衡（全文 / 非注释） ----------
    all_o = text.count("{"); all_c = text.count("}")
    code_o = code_c = 0
    comment_with_brace = []
    for i, ln in enumerate(lines, 1):
        s = ln.lstrip()
        if s.startswith("#"):
            if "{" in ln or "}" in ln:
                comment_with_brace.append(i)
            continue
        code_o += ln.count("{"); code_c += ln.count("}")

    info["braces_all"] = [all_o, all_c]
    info["braces_code"] = [code_o, code_c]

    if code_o != code_c:
        add("error", "BRACE_UNBALANCED",
            "非注释行花括号不平衡：{=%d }=%d（差 %d）。会触发 "
            "'Excess closing brace' / 'Unexpected else' 一类报错。"
            % (code_o, code_c, code_c - code_o))

    # ---------- 8. GBK 误解码产生假花括号 ----------
    # 若文件是 UTF-8，却可能被按 GBK 解读：检查解码后的括号是否凭空增多
    if utf8_ok:
        fake = []
        for i, ln in enumerate(lines, 1):
            b = ln.encode("utf-8")
            try:
                mis = b.decode("gbk")
            except UnicodeDecodeError:
                continue
            # 原文没有、误解码后出现
            if mis.count("{") > ln.count("{") or mis.count("}") > ln.count("}"):
                fake.append(i)
        if fake:
            info["fake_brace_lines"] = len(fake)
            add("warn", "GBK_FAKE_BRACE",
                "%d 行的中文注释在「按 GBK 误解码」时会凭空产生花括号（首个第 %d 行）。"
                "若 IDE 用系统 ANSI 代码页读 UTF-8 文件，就会出现"
                "'括号不平衡/多余 else' 而 qmake 却成功。" % (len(fake), fake[0]),
                line=fake[0], evidence="例：第 %d 行" % fake[0])

    triple = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if s.startswith("#"):
            continue
        # cond1:cond2: 动作   —— Qt Creator 的 pro 解析器会报 extra characters
        if re.match(r"^[!\w.$()]+\s*:[^:]*:[^:=]", s):
            triple.append(i)
    if triple:
        add("warn", "TRIPLE_COLON",
            "%d 行是「三重冒号」条件写法（如 win32:CONFIG(debug): LIBS += ...）。"
            "qmake 接受，但 Qt Creator 的解析器会报 'Extra characters after test expression'。"
            "可改写为嵌套块：win32 { CONFIG(debug, debug|release) { ... } }"
            % len(triple), line=triple[0])

    # ---------- 10. 子项目目录层级与 .subdir 特例 ----------
    base = os.path.basename(path)
    if all(k in text for k in ("TEMPLATE", "subdirs")):
        has_subdir = bool(re.search(r"^\s*\w+\.subdir\s*=", text, re.M))
        has_file = bool(re.search(r"^\s*\w+\.file\s*=", text, re.M))
        if has_subdir or has_file:
            add("warn", "SUBDIR_SPECIAL",
                "本文件对子项目用了 .subdir / .file 特例。若子项目目录层级与列表项名不一致，"
                "Qt Creator 可能只显示根节点、子项目全部消失（qmake 却成功）。"
                "最稳做法：让每个子项目满足 <名字>/<名字>.pro 一层结构，不加任何特例。",
                evidence="subdir=%s file=%s" % (has_subdir, has_file))

        # 检查每个 SUBDIRS 项是否有对应的 <名>/<名>.pro
        dir_root = os.path.dirname(os.path.abspath(path))
        # 逐行收集 SUBDIRS 的值，正确处理反斜杠续行
        sub_lines = []
        in_subdirs = False
        for ln in text.split("\n"):
            ln = ln.rstrip("\r")
            stripped = ln.strip()
            if not in_subdirs:
                m0 = re.match(r"^\s*SUBDIRS\s*[+:]?=\s*(.*)$", ln)
                if not m0:
                    continue
                in_subdirs = True
                val = m0.group(1)
            else:
                val = stripped
            val = val.split("#", 1)[0].rstrip()
            cont = val.endswith("\\")
            if cont:
                val = val[:-1]
            sub_lines.extend(val.split())
            if not cont:
                break

        names = [t for t in sub_lines if t and not t.startswith("$") and "." not in t]
        missing = []
        for n in names:
            cand = os.path.join(dir_root, n, n + ".pro")
            if not os.path.isfile(cand):
                missing.append(n)
        if missing:
            add("warn", "SUBDIR_NO_MATCH",
                "以下 SUBDIRS 项没有对应的 <名字>/<名字>.pro：%s。"
                "若靠 .subdir 指到别处，IDE 可能无法解析出子项目。"
                % ", ".join(missing[:5]),
                evidence="查过目录 %s，共检查 %d 项" % (dir_root, len(names)))

    return issues, info


def main():
    ap = argparse.ArgumentParser(description="检查 .pro/.pri 文件的编码/格式问题")
    ap.add_argument("paths", nargs="+", help="文件或目录")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    files = collect_files(args.paths)
    if not files:
        print("未找到 .pro / .pri 文件", file=sys.stderr)
        print("", file=sys.stderr)
        print("若你的符号类报错实际来自 .cpp/.h（如 Excess closing brace / Unexpected else），", file=sys.stderr)
        print("该错误不在本脚本范围内。下一步：", file=sys.stderr)
        print("  1) 确认该源码所属 .pro/.pri 的换行与编码是否与同工程其它文件一致", file=sys.stderr)
        print("     （不一致的换行同样会让 IDE 把源码切错行，报出假的符号错误）", file=sys.stderr)
        print("  2) 再按「符号看着正常但报错」的思路查括号/字符串/宏展开", file=sys.stderr)
        return 2

    results = []
    total_issues = 0
    for f in files:
        issues, info = check_file(f)
        total_issues += len([i for i in issues if i["level"] == "error"])
        total_issues += len([i for i in issues if i["level"] == "warn"])
        results.append({"file": f, "issues": issues, "info": info})

    # ---------- 跨文件换行一致性（本脚本最重要的检查之一） ----------
    # 单文件检查只能发现「文件内部混用 CRLF/LF」，发现不了「整个文件是纯 LF，
    # 而同工程其它文件是纯 CRLF」——后者正是最高频的真因，且单文件看完全干净。
    eol_kinds = []
    for r in results:
        e = r["info"].get("eol") or {}
        crlf, lf, cr = e.get("crlf", 0), e.get("lf", 0), e.get("cr", 0)
        total = crlf + lf + cr
        if total == 0:
            continue
        # 取主导换行类型（占 >80% 视为纯）
        if crlf >= total * 0.8:
            kind = "CRLF"
        elif lf >= total * 0.8:
            kind = "LF"
        elif cr >= total * 0.8:
            kind = "CR"
        else:
            kind = "MIXED"
        eol_kinds.append((r["file"], kind, crlf, lf))

    kinds = set(k for _, k, _, _ in eol_kinds if k != "MIXED")
    cross_issue = len(kinds) > 1
    if cross_issue:
        # 找出少数派
        from collections import Counter
        cnt = Counter(k for _, k, _, _ in eol_kinds if k != "MIXED")
        major = cnt.most_common(1)[0][0]
        minority = [(f, k, crlf, lf) for f, k, crlf, lf in eol_kinds
                    if k != "MIXED" and k != major]
        total_issues += len(minority)

    if args.json:
        payload = {"files": results}
        if cross_issue:
            payload["cross_eol"] = {
                "level": "error",
                "code": "EOL_CROSS_INCONSISTENT",
                "major": major,
                "minority": [{"file": f, "eol": k, "crlf": c, "lf": l}
                             for f, k, c, l in minority],
            }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if total_issues == 0 else 1

    # 人类可读输出
    for r in results:
        print("=" * 72)
        print(r["file"])
        inf = r["info"]
        if inf:
            print("  BOM=%s  编码=%s  换行(CRLF/LF/CR)=%s/%s/%s  续行=%s  括号(非注释)=%s/%s"
                  % (inf.get("bom") or "无", inf.get("encoding", "?"),
                     inf.get("eol", {}).get("crlf", "?"),
                     inf.get("eol", {}).get("lf", "?"),
                     inf.get("eol", {}).get("cr", "?"),
                     inf.get("continuation_lines", "?"),
                     inf.get("braces_code", ["?", "?"])[0],
                     inf.get("braces_code", ["?", "?"])[1]))
        if not r["issues"]:
            print("  ✓ 未发现可疑点")
            continue
        for it in r["issues"]:
            mark = "✗" if it["level"] == "error" else "!"
            loc = ("  行%s" % it["line"]) if it.get("line") else ""
            print("  %s [%s]%s %s" % (mark, it["code"], loc, it["msg"]))
            if it.get("evidence"):
                print("        证据: %s" % it["evidence"])

    # 跨文件换行不一致单独成段（这是最高频真因，不能被单文件 ✓ 淹没）
    if cross_issue:
        print("=" * 72)
        print("✗ [EOL_CROSS_INCONSISTENT] 同工程内换行不一致（最高频真因）")
        print("  多数派=%s；以下文件是少数派，单文件看完全干净，但会让解析器行号错位：" % major)
        for f, k, c, l in minority:
            print("    %-40s %s (CRLF=%d / 单独LF=%d)" % (f, k, c, l))
        print("  处置：统一成 %s（通常跟随工程多数派）。只改行尾字节："
              % (major))
        print("    raw = open(p,'rb').read(); norm = raw.replace(b'\\r\\n', b'\\n');")
        print("    out = norm.replace(b'\\n', b'\\r\\n'); assert out.replace(b'\\r\\n', b'\\n') == norm")
        print("  判据：git ls-files --eol <file> 的 w/ 前缀应全部为同一类型。")

    print("=" * 72)
    print("共 %d 个文件，发现 %d 个问题" % (len(files), total_issues))
    if total_issues:
        print("\n提示：本脚本只读不改。修复顺序建议：编码 → 换行 → 隐藏字符 → 括号/续行 → 特例写法。")
    return 0 if total_issues == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
