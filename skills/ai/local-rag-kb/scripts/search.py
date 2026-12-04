# -*- coding: utf-8 -*-
"""检索：BM25（稀疏）+ LSA（稠密）+ RRF 融合。纯 numpy，无第三方依赖。"""
import os
import sys
import json
import math

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import tokenize  # noqa: E402

ROOT = os.environ.get("KB_ROOT") or os.getcwd()
INDEX = os.environ.get("KB_INDEX") or os.path.join(ROOT, "index")
RRF_K = 60
W_BM25 = float(os.environ.get("W_BM25", "1.0"))
W_DENSE = float(os.environ.get("W_DENSE", "1.0"))

# 中英术语同义扩展（只在查询侧生效，避免污染语料）
SYNONYMS = {
    "归档": ["archived", "archive"],
    "匹配预算": ["matched budget"],
    "协调诅咒": ["curse of coordination"],
    "失败模式": ["failure mode", "mast"],
    "协议": ["protocol"],
    "向量库": ["vector", "rag", "lsa", "bm25"],
    "向量": ["vector", "lsa"],
    "编排": ["orchestrat"],
    "选型": ["selection", "decision"],
    "成本": ["cost", "token"],
    "验证": ["validation", "verification"],
    "清单": ["awesome"],
    "框架": ["framework"],
    "多智能体": ["multi-agent", "mas"],
    "多 agent": ["multi-agent", "mas"],
    "单 agent": ["single-agent", "sas"],
    "怎么装": ["安装", "install", "setup"],
    "安装": ["install", "setup"],
    "openhands": ["agent canvas", "acp"],
    "落地": ["安装", "部署", "deploy"],
}


def expand_query(query):
    extra = []
    low = query.lower()
    for k, vs in SYNONYMS.items():
        if k in low:
            extra.extend(vs)
    return extra


class Retriever:
    def __init__(self, index_dir=INDEX):
        self.index_dir = index_dir
        z = np.load(os.path.join(index_dir, "vectors.npz"))
        self.E = z["E"]; self.P = z["P"]; self.idf = z["idf"]; self.doclen = z["doclen"]
        self.indices = z["indices"]; self.indptr = z["indptr"]; self.data = z["data"]
        self.vocab_list = json.load(open(os.path.join(index_dir, "vocab.json"), encoding="utf-8"))
        self.vocab = {t: i for i, t in enumerate(self.vocab_list)}
        self.meta = json.load(open(os.path.join(index_dir, "meta.json"), encoding="utf-8"))
        self.chunks = [json.loads(l) for l in open(os.path.join(index_dir, "chunks.jsonl"), encoding="utf-8")]
        self.avgdl = self.meta["avgdl"]
        self.n_docs = len(self.chunks)
        self.k1 = self.meta["params"].get("bm25_k1", 1.5)
        self.b = self.meta["params"].get("bm25_b", 0.75)
        # doc -> {term_idx: tf}
        self.doc_terms = []
        for i in range(self.n_docs):
            s, e = self.indptr[i], self.indptr[i + 1]
            self.doc_terms.append(dict(zip(self.indices[s:e].tolist(), self.data[s:e].tolist())))

    # ---------- 查询向量 ----------
    def query_weights(self, query, expand=None):
        text = query if not expand else query + " " + " ".join(expand)
        toks = tokenize(text)
        counts = {}
        for t in toks:
            j = self.vocab.get(t)
            if j is not None:
                counts[j] = counts.get(j, 0) + 1
        if not counts:
            return {}
        w = {j: (1.0 + math.log(c)) * float(self.idf[j]) for j, c in counts.items()}
        n = math.sqrt(sum(v * v for v in w.values())) or 1.0
        return {j: v / n for j, v in w.items()}

    # ---------- BM25 ----------
    def bm25(self, qw):
        scores = np.zeros(self.n_docs, dtype=np.float64)
        for j, qnorm in qw.items():
            idf = float(self.idf[j])
            for i, dt in enumerate(self.doc_terms):
                tf = dt.get(j)
                if not tf:
                    continue
                denom = tf + self.k1 * (1 - self.b + self.b * self.doclen[i] / self.avgdl)
                scores[i] += qnorm * idf * (tf * (self.k1 + 1) / denom)
        return scores

    # ---------- LSA 稠密 ----------
    def dense(self, qw):
        if not qw:
            return np.zeros(self.n_docs, dtype=np.float64)
        q = np.zeros(self.P.shape[0], dtype=np.float32)
        for j, v in qw.items():
            q[j] = v
        qv = q @ self.P
        n = np.linalg.norm(qv)
        if n > 0:
            qv = qv / n
        return (self.E @ qv).astype(np.float64)

    # ---------- 融合 ----------
    def search(self, query, mode="hybrid", top=8, expand=None):
        if expand is None:
            expand = expand_query(query)
        qw = self.query_weights(query, expand=expand)
        if not qw:
            return []
        b = self.bm25(qw)
        d = self.dense(qw) if mode in ("dense", "hybrid") else None
        if mode == "sparse":
            order = np.argsort(-b)
            return [{"chunk": self.chunks[i], "score": float(b[i]), "rank": r + 1} for r, i in enumerate(order[:top])]
        if mode == "dense":
            order = np.argsort(-d)
            return [{"chunk": self.chunks[i], "score": float(d[i]), "rank": r + 1} for r, i in enumerate(order[:top])]
        # hybrid RRF
        rb = np.argsort(-b); rd = np.argsort(-d)
        fuse = {}
        for r, i in enumerate(rb):
            fuse[i] = fuse.get(i, 0.0) + W_BM25 / (RRF_K + r + 1)
        for r, i in enumerate(rd):
            fuse[i] = fuse.get(i, 0.0) + W_DENSE / (RRF_K + r + 1)
        order = sorted(fuse, key=lambda i: -fuse[i])[:top]
        return [{"chunk": self.chunks[i], "score": float(fuse[i]), "rank": r + 1,
                 "bm25": float(b[i]), "dense": float(d[i])} for r, i in enumerate(order)]


    # ---------- 抽查验证器支持：删块副本 ----------
    def drop(self, idx):
        r = Retriever.__new__(Retriever)
        r.__dict__.update(self.__dict__)
        r.chunks = [c for i, c in enumerate(self.chunks) if i != idx]
        r.doc_terms = [d for i, d in enumerate(self.doc_terms) if i != idx]
        r.E = np.delete(self.E, idx, axis=0)
        r.doclen = np.delete(self.doclen, idx)
        indptr = np.zeros(len(r.doc_terms) + 1, dtype=np.int64)
        idxs, dat = [], []
        for i, d in enumerate(r.doc_terms):
            indptr[i + 1] = indptr[i] + len(d)
            for j, tf in d.items():
                idxs.append(j); dat.append(tf)
        r.indices = np.array(idxs, dtype=np.int64)
        r.data = np.array(dat, dtype=np.float32)
        r.indptr = indptr
        r.n_docs = len(r.chunks)
        return r


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="多Agent协同资料库检索")
    ap.add_argument("query", nargs="+", help="查询文本")
    ap.add_argument("--mode", default="hybrid", choices=["hybrid", "dense", "sparse"])
    ap.add_argument("--top", type=int, default=6)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    q = " ".join(args.query)
    r = Retriever()
    res = r.search(q, mode=args.mode, top=args.top)
    if args.json:
        print(json.dumps([{"score": x["score"], "path": x["chunk"]["path"],
                           "text": x["chunk"]["text"][:300]} for x in res], ensure_ascii=False, indent=1))
        return
    print(f"# 查询：{q}  ｜ 模式：{args.mode}  ｜ 块库：{r.n_docs} 块 / 词表 {len(r.vocab)} / LSA {r.meta['lsa_dim']} 维 / 哈希 {r.meta['corpus_hash']}")
    for x in res:
        c = x["chunk"]
        snippet = " ".join(c["text"].split())[:220]
        print(f"\n[{x['rank']}] score={x['score']:.4f}  {c['path']}")
        print("    " + snippet)


if __name__ == "__main__":
    main(sys.argv[1:])
