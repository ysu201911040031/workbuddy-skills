# -*- coding: utf-8 -*-
"""公共分词与工具：中文2-gram + 英文词 + 版本号，不依赖任何第三方分词器。"""
import re

CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
EN_RE = re.compile(r"[a-z0-9][a-z0-9_+.#\-]*")

STOP_EN = set("""a an the and or of to in on for with without is are was were be been being this that these those
it its as at by from into over under about than then so such not no nor but if while which who whom whose what
when where why how all any both each few more most other some own same very can will just should now i you he she
they we them us our your their my me him her do does did done have has had having also only into upon per via
""".split())

STOP_ZH = set(["的了和与及或是在有对把被从为以及", "研究", "可以", "如果", "因为", "所以", "但是", "这个", "那个", "一个", "我们", "他们", "自己", "以及"])


def tokenize(text):
    """返回词元列表（保留重复，供统计 tf）。"""
    toks = []
    low = text.lower()
    for m in EN_RE.finditer(low):
        t = m.group(0).strip("._-")
        if len(t) >= 2 and t not in STOP_EN and not t.isdigit():
            toks.append(t)
        elif t.isdigit() and len(t) == 4:
            toks.append(t)  # 年份
    for m in CJK_RE.finditer(text):
        s = m.group(0)
        if len(s) == 1:
            toks.append(s)
            continue
        for i in range(len(s) - 1):
            bg = s[i:i + 2]
            if bg in STOP_ZH:
                continue
            toks.append(bg)
    return toks


def normalize_key(s):
    return re.sub(r"\s+", " ", s.strip())
