#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自测：造一批带已知缺陷的 .pro，验证 qmake_pro_diag.py 能否逐项检出。
用法：python3 selftest.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DIAG = os.path.join(HERE, "qmake_pro_diag.py")

CASES = {
    # 文件名: (字节内容, 期望检出的 code)
    "ok_crlf.pro": (
        b"TEMPLATE = lib\r\nCONFIG += c++11\r\n# \xe4\xb8\xad\xe6\x96\x87\xe6\xb3\xa8\xe9\x87\x8a\r\n",
        None),
    "mixed_eol.pro": (
        b"TEMPLATE = lib\r\nCONFIG += c++11\nSOURCES += a.cpp\r\n",
        "EOL_MIXED"),
    "utf16_bom.pro": (
        "\ufeffTEMPLATE = lib\r\n".encode("utf-16-le"),   # 仅 LE，无 BOM 头 -> 用下面单独造
        "BOM_UTF16"),
    "utf8_bom.pro": (
        b"\xef\xbb\xbfTEMPLATE = lib\r\n",
        "BOM_UTF8"),
    "gbk_comment.pro": (
        b"TEMPLATE = lib\r\n# \xd6\xd0\xce\xc4\xd7\xa2\xca\xcd\r\n",  # GBK 编码的中文
        "ENC_GBK"),
    "fullwidth_code.pro": (
        # 全角加号（U+FF0B）出现在赋值号位置：必须用真实 UTF-8 编码，不能写 \xef\xbc\x8b
        ("TEMPLATE = lib\r\nCONFIG \uff0b= c++11\r\n").encode("utf-8"),
        "HIDDEN_CHAR"),
    "zero_width.pro": (
        "TEMPLATE = lib\r\nSOURCES += a\u200b.cpp\r\n".encode("utf-8"),
        "HIDDEN_CHAR"),
    "brace_unbalanced.pro": (
        b"TEMPLATE = lib\r\nwin32 {\r\nCONFIG += debug\r\n\r\nLIBS += -lx\r\n",
        "BRACE_UNBALANCED"),
    "triple_colon.pro": (
        b"TEMPLATE = lib\r\nwin32:CONFIG(debug, debug|release): LIBS += -lfoo\r\n",
        "TRIPLE_COLON"),
    "no_final_newline.pro": (
        b"TEMPLATE = lib\r\nCONFIG += c++11",
        "NO_FINAL_NEWLINE"),
}


def write_case(d, name, content):
    p = os.path.join(d, name)
    with open(p, "wb") as f:
        f.write(content)
    return p


def main():
    tmp = tempfile.mkdtemp(prefix="qpd_selftest_")
    ok = fail = 0
    try:
        # 特例：UTF-16 带 BOM 需要真实 BOM 头
        write_case(tmp, "utf16_bom.pro", b"\xff\xfe" + "TEMPLATE = lib\r\n".encode("utf-16-le"))

        for name, (content, expect) in CASES.items():
            if name == "utf16_bom.pro":
                continue  # 上面已单独写
            write_case(tmp, name, content)

        # 逐个文件跑
        for name, (_c, expect) in CASES.items():
            path = os.path.join(tmp, name)
            out = subprocess.run([sys.executable, DIAG, path],
                                 capture_output=True, text=True).stdout

            if expect is None:
                good = "未发现可疑点" in out
                note = "期望无问题"
            else:
                good = expect in out
                note = "期望检出 %s" % expect

            tag = "PASS" if good else "FAIL"
            if good:
                ok += 1
            else:
                fail += 1
            print("[%s] %-24s %s" % (tag, name, note))
            if not good:
                for ln in out.split("\n"):
                    if ln.strip().startswith(("✗", "!")):
                        print("       实际: %s" % ln.strip()[:90])

        # SUBDIRS 特例检测
        d2 = os.path.join(tmp, "subdir_case")
        os.makedirs(d2)
        write_case(d2, "top.pro",
                   b"TEMPLATE = subdirs\r\nSUBDIRS = ModA ModB\r\n"
                   b"ModB.subdir = $$PWD/libs/ModB\r\n")
        os.makedirs(os.path.join(d2, "ModA"))
        write_case(os.path.join(d2, "ModA"), "ModA.pro", b"TEMPLATE = lib\r\n")
        out = subprocess.run([sys.executable, DIAG, os.path.join(d2, "top.pro")],
                             capture_output=True, text=True).stdout
        good = "SUBDIR_SPECIAL" in out and "SUBDIR_NO_MATCH" in out
        print("[%s] %-24s 期望检出 SUBDIR_SPECIAL + SUBDIR_NO_MATCH"
              % ("PASS" if good else "FAIL", "subdir_case"))
        ok, fail = (ok + 1, fail) if good else (ok, fail + 1)

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n%d passed, %d failed" % (ok, fail))
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
