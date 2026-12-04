# -*- coding: utf-8 -*-
"""通用冒烟验收：不需要人工维护期望，自动挑独特短语并做"删块必失败"验证。

用法：在知识库根目录（或 KB_ROOT 指定目录）执行
    python scripts/tests/smoke_test.py
"""
import os
import sys
import random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from search import Retriever  # noqa: E402


def pick_probe(r, min_len=8, tries=400):
    """挑一个只在一个块里出现的短语（中文片段），返回 (idx, phrase) 或 (None, None)。"""
    rnd = random.Random(20261201)
    all_texts = [c["text"] for c in r.chunks]
    joined = "\n".join(all_texts)
    idxs = list(range(len(all_texts)))
    rnd.shuffle(idxs)
    for i in idxs[:tries]:
        t = all_texts[i]
        if len(t) < min_len + 2:
            continue
        for _ in range(6):
            start = rnd.randint(0, len(t) - min_len)
            ph = t[start:start + min_len]
            if "\n" in ph or "|" in ph or ph.strip() != ph:
                continue
            if joined.count(ph) == 1:
                return i, ph
    return None, None


def main():
    r = Retriever()
    print(f"index: {r.n_docs} chunks / {len(r.vocab)} terms / lsa {r.meta['lsa_dim']}d / hash {r.meta['corpus_hash']}")
    if r.n_docs < 3:
        print("FAIL: 语料块数不足（<3），无法做有效验收")
        return 1
    fails = []

    # 1) 健康检查：随便问一句，必须返回结果且有正分
    res = r.search("这个知识库讲什么", top=3)
    ok = bool(res) and res[0]["score"] > 0
    print(f"[{'PASS' if ok else 'FAIL'}] 基础检索返回非空（top1 score={res[0]['score'] if res else 0:.4f}）")
    if not ok:
        fails.append("basic")

    # 2) 唯一短语召回
    idx, phrase = pick_probe(r)
    if not phrase:
        print("[SKIP] 找不到唯一短语（语料重复度高）")
    else:
        res = r.search(phrase, top=5)
        hit = any(x["chunk"]["id"] == r.chunks[idx]["id"] for x in res)
        print(f"[{'PASS' if hit else 'FAIL'}] 独特短语召回: {phrase!r} → top5 内含目标块={hit}")
        if not hit:
            fails.append("recall")

        # 3) 抽查验证器：删掉目标块后必须不再命中
        rd = r.drop(idx)
        res2 = rd.search(phrase, top=5)
        still = any(x["chunk"]["id"] == r.chunks[idx]["id"] for x in res2)
        print(f"[{'PASS' if not still else 'FAIL'}] 抽查验证器: 删块后仍命中={still}")
        if still:
            fails.append("probe")

    # 4) 三路模式都能跑
    for mode in ("sparse", "dense", "hybrid"):
        try:
            out = r.search("多 Agent 协调 成本", top=3, mode=mode)
            ok = isinstance(out, list)
        except Exception as e:  # noqa: BLE001
            out, ok = [], False
            print("   err:", e)
        print(f"[{'PASS' if ok else 'FAIL'}] mode={mode} 可执行（返回 {len(out)} 条）")
        if not ok:
            fails.append(mode)

    print("\nRESULT:", "ALL PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
