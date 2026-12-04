# -*- coding: utf-8 -*-
"""构建本地 RAG 向量索引：切块 -> TF-IDF -> BM25 稀疏统计 -> LSA 稠密向量（纯 numpy）。"""
import os
import re
import json
import time
import hashlib
import math
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import tokenize, normalize_key  # noqa: E402

ROOT = os.environ.get("KB_ROOT") or os.getcwd()
CORPUS = os.environ.get("KB_CORPUS") or os.path.join(ROOT, "corpus")
INDEX = os.environ.get("KB_INDEX") or os.path.join(ROOT, "index")

CHUNK_TARGET = int(os.environ.get("CHUNK_TARGET", 260))   # 目标字符数
CHUNK_MIN = int(os.environ.get("CHUNK_MIN", 120))         # 少于这个长度的段落并入上一块
MAX_VOCAB = int(os.environ.get("MAX_VOCAB", 20000))
LSA_DIM = int(os.environ.get("LSA_DIM", 128))
BM25_K1 = float(os.environ.get("BM25_K1", 1.5))
BM25_B = float(os.environ.get("BM25_B", 0.75))


def split_markdown(path_rel, text):
    """按标题分节切块，保留 文件#小节 锚点。"""
    lines = text.splitlines()
    chunks = []
    section = "(intro)"
    buf = []

    def split_long(p):
        if len(p) <= CHUNK_TARGET * 1.5:
            return [p]
        parts, cur = [], ""
        for line in p.split("\n"):
            if not cur:
                cur = line
            elif len(cur) + len(line) + 1 <= CHUNK_TARGET:
                cur = cur + "\n" + line
            else:
                parts.append(cur)
                cur = line
        if cur:
            parts.append(cur)
        return parts

    def flush():
        nonlocal buf
        if not buf:
            return
        body = "\n".join(buf).strip()
        buf = []
        if not body:
            return
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        expanded = []
        for p in paras:
            expanded.extend(split_long(p))
        cur = ""
        for p in expanded:
            if not cur:
                cur = p
            elif len(cur) + len(p) + 2 <= CHUNK_TARGET:
                cur = cur + "\n\n" + p
            else:
                if len(cur) >= CHUNK_MIN:
                    chunks.append((section, cur))
                    cur = p
                else:
                    cur = cur + "\n\n" + p
        if cur:
            if len(cur) < CHUNK_MIN and chunks and chunks[-1][0] == section:
                chunks[-1] = (section, chunks[-1][1] + "\n\n" + cur)
            else:
                chunks.append((section, cur))

    for ln in lines:
        m = re.match(r"^(#{1,4})\s+(.*)$", ln)
        if m:
            flush()
            section = normalize_key(m.group(2))
            continue
        buf.append(ln)
    flush()

    out = []
    for i, (sec, body) in enumerate(chunks):
        body = body.strip()
        if len(body) < 40:
            continue
        out.append({
            "path": f"{path_rel}#{sec}",
            "file": path_rel,
            "section": sec,
            "text": body,
        })
    return out


def build_matrix(chunks):
    # 标题加权：小节名重复 2 次进 tf，提升"小节主题"命中率
    docs_tokens = [tokenize(c["text"]) + tokenize(c["section"]) * 2 for c in chunks]
    df = {}
    for toks in docs_tokens:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    # 截断词表：按 df 降序
    vocab_terms = sorted(df.keys(), key=lambda t: (-df[t], t))[:MAX_VOCAB]
    vocab = {t: i for i, t in enumerate(vocab_terms)}
    V = len(vocab)
    D = len(chunks)

    tf_matrix = np.zeros((D, V), dtype=np.float64)
    doclen = np.zeros(D, dtype=np.float64)
    for i, toks in enumerate(docs_tokens):
        doclen[i] = len(toks)
        counts = {}
        for t in toks:
            j = vocab.get(t)
            if j is not None:
                counts[j] = counts.get(j, 0) + 1
        for j, c in counts.items():
            tf_matrix[i, j] = c

    n_docs = max(1, D)
    idf = np.zeros(V, dtype=np.float64)
    for t, j in vocab.items():
        idf[j] = math.log((n_docs + 1) / (df[t] + 1)) + 1.0

    # 次线性 tf 的 TF-IDF
    X = np.zeros_like(tf_matrix)
    nz = tf_matrix > 0
    X[nz] = 1.0 + np.log(tf_matrix[nz])
    X *= idf[None, :]
    norms = np.linalg.norm(X, axis=1)
    norms[norms == 0] = 1.0
    Xn = (X / norms[:, None]).astype(np.float32)

    # BM25 需要的稀疏结构（tf 计数）
    indptr = np.zeros(D + 1, dtype=np.int64)
    indices_list, data_list = [], []
    for i in range(D):
        row = tf_matrix[i]
        cols = np.nonzero(row)[0]
        indptr[i + 1] = indptr[i] + len(cols)
        indices_list.append(cols.astype(np.int64))
        data_list.append(row[cols].astype(np.float32))
    indices = np.concatenate(indices_list) if indices_list else np.array([], dtype=np.int64)
    data = np.concatenate(data_list) if data_list else np.array([], dtype=np.float32)

    return Xn, vocab, idf.astype(np.float32), doclen.astype(np.float32), indices, indptr, data, df


def build_lsa(Xn, k):
    """文档-文档 Gram 矩阵的核 PCA（LSA 等价），返回 E (D,k) 与 P (V,k)。"""
    D, V = Xn.shape
    k = int(min(k, D - 1, V - 1))
    if k < 2:
        return np.zeros((D, 1), np.float32), np.zeros((V, 1), np.float32), 0
    G = Xn @ Xn.T  # D x D
    G = (G + G.T) / 2.0
    vals, vecs = np.linalg.eigh(G.astype(np.float64))
    order = np.argsort(vals)[::-1][:k]
    vals = np.clip(vals[order], 1e-12, None)
    U = vecs[:, order]                      # D x k
    S = np.sqrt(vals)                       # k
    E = (U * S[None, :]).astype(np.float32)  # D x k
    en = np.linalg.norm(E, axis=1, keepdims=True)
    en[en == 0] = 1.0
    E = E / en
    P = (Xn.T.astype(np.float64) @ (U / S[None, :])).astype(np.float32)  # V x k
    return E, P, k


def main():
    t0 = time.time()
    os.makedirs(INDEX, exist_ok=True)
    files = sorted(f for f in os.listdir(CORPUS) if f.endswith(".md"))
    chunks = []
    for f in files:
        text = open(os.path.join(CORPUS, f), encoding="utf-8").read()
        chunks.extend(split_markdown(f, text))
    chunks = [{"id": i, **c} for i, c in enumerate(chunks)]

    corpus_blob = "\n".join(c["text"] for c in chunks).encode("utf-8")
    corpus_hash = hashlib.sha256(corpus_blob).hexdigest()[:16]

    Xn, vocab, idf, doclen, indices, indptr, data, df = build_matrix(chunks)
    E, P, k = build_lsa(Xn, LSA_DIM)

    np.savez_compressed(
        os.path.join(INDEX, "vectors.npz"),
        E=E, P=P, idf=idf, doclen=doclen,
        indices=indices, indptr=indptr, data=data,
    )
    with open(os.path.join(INDEX, "vocab.json"), "w", encoding="utf-8") as fh:
        json.dump(list(vocab.keys()), fh, ensure_ascii=False)
    with open(os.path.join(INDEX, "chunks.jsonl"), "w", encoding="utf-8") as fh:
        for c in chunks:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")

    meta = {
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "corpus_files": files,
        "corpus_hash": corpus_hash,
        "n_chunks": len(chunks),
        "n_vocab": len(vocab),
        "lsa_dim": k,
        "avgdl": float(doclen.mean()),
        "params": {"chunk_target": CHUNK_TARGET, "chunk_min": CHUNK_MIN,
                   "max_vocab": MAX_VOCAB, "lsa_dim": LSA_DIM,
                   "bm25_k1": BM25_K1, "bm25_b": BM25_B},
        "build_seconds": round(time.time() - t0, 2),
    }
    with open(os.path.join(INDEX, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)

    print(f"[ok] chunks={len(chunks)} vocab={len(vocab)} lsa_dim={k} files={len(files)} "
          f"avgdl={float(doclen.mean()):.1f} hash={corpus_hash} in {meta['build_seconds']}s")


if __name__ == "__main__":
    main()
