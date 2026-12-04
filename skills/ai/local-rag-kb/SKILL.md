---
name: local-rag-kb
tags: rag,retrieval,zero-dep
category: ai
description: 零依赖本地 RAG 知识库：语料→切块→BM25+LSA→检索/服务/验收（含删块必失败验证器）
---

# 本地 RAG 知识库（零依赖）

## 什么时候用
- 有一批 markdown/文本资料（调研笔记、规范、日志），希望 Agent 以后**按需检索**而不是每次全读。
- 环境装不了 faiss / sentence-transformers / torch，甚至没有外网（本技能只用 Python 3 + numpy）。
- 想要**可复现、可验收**：语料哈希、构建参数、检索结果都能落盘回查。

不适合：需要强语义泛化（大量同义改写）的场景、超大规模（>10^5 块）、多模态。

## 核心原则
1. **语料是持久物，Agent 是一次性的**（arXiv 2607.19592）：把结论沉淀进 corpus，下次任何 Agent 直接检索，不必重读对话。
2. **每条结论标证据等级** A 实测 / B 强推断 / C 文档 / D 猜测；禁止用 C 的语气冒充 A。
3. **没有断言的检索系统 = 随机数生成器**：先有验收（含"删块必失败"的抽查验证器），再谈调参。

## 五步流程
1. **建语料**：`corpus/*.md`，每篇一个主题，用 `##`/`###` 分小节（切块依赖标题），事实后面跟来源 URL 与证据等级。
2. **建索引**：`python scripts/build_index.py` → `index/{vectors.npz,vocab.json,chunks.jsonl,meta.json}`，打印块数/词表/LSA 维/语料哈希。
3. **检索**：`python scripts/search.py "问句" --top 5 [--mode hybrid|dense|sparse] [--json]`。
4. **验收**：`python scripts/tests/smoke_test.py`（通用：自动选独特短语 → 断言命中 → 删块后必须失败）。
5. **维护**：新增语料后重跑 build（0.2 s 级）；外部事实定期重抓（语料里写抓取时间与方法）。

## 脚本（相对本技能目录）
- `scripts/common.py` 分词：英文词 + 中文 2-gram + 年份；无第三方依赖。
- `scripts/build_index.py` 切块 → TF-IDF → BM25 稀疏 → LSA（Gram 矩阵 eigh，等价 LSA，避开大矩阵 SVD）。
- `scripts/search.py` Retriever + CLI（含同义扩展、`drop(idx)` 供验证器用）。
- `scripts/serve.py` 标准库 HTTP：`/health`、`/search?q=&mode=&top=`。
- `scripts/tests/smoke_test.py` 通用冒烟 + 抽查验证器。

环境变量：`KB_ROOT`（默认 cwd）、`KB_CORPUS`、`KB_INDEX`；调参 `CHUNK_TARGET/CHUNK_MIN/MAX_VOCAB/LSA_DIM/BM25_K1/BM25_B`。

## 参数与实测结论（12 篇语料 / 138 块的真实对照）
| 配置 | hit@3 | 结论 |
|---|---|---|
| chunk=520（长段不切） | 10/12 | 长列表不切分 → 块过大 |
| chunk=380 | 10/12 | 略好但 MRR 抖动 |
| **chunk=260（推荐起点）** | **12/12** | 块数 138、LSA 128 维 |
| chunk=200 | 9/12 | 太碎，上下文不足 |
| BM25 b=0.40 | 9/12 | 长度归一化调低反而更差 |
| 仅 BM25 | 12/12 | **单路已等于融合** |
| 仅 LSA | 10/12 | 词袋语义弱，别当主力 |
| RRF 权重 0.5 / 1.5 | 12/12 | 对结果无影响（排序稳定） |

**结论**：先上 BM25，LSA 作为接口预留；融合不劣化但不保证增益。别指望调 RRF 权重救效果，问题通常在切块与语料。

## 坑（全部踩过）
| 现象 | 真因 | 做法 |
|---|---|---|
| 中文召回差 | 依赖 jieba 但装不上 | 字符 2-gram，术语召回更稳 |
| 检索全命中同一块 | LSA 维度过低（块少） | k=min(128, D-1)，块数 <129 时维度随之降 |
| 长列表只切一刀 | 按段落切，不拆长段 | 单段 >1.5×CHUNK_TARGET 时按行再切 |
| 期望文件排不进 top5 | 缺同义术语 | 查询侧同义词表（归档↔archived、多智能体↔multi-agent） |
| 测试永远通过 | 断言恒真 | 抽查验证器：删掉目标块后查询必须失败 |
| Windows 控制台乱码 | GBK 输出 | `PYTHONIOENCODING=utf-8` |
| `raw.githubusercontent.com` 抓不到 | 本机 fetch/DNS 限制 | 改 `api.github.com/repos/{o}/{r}/readme` 取 base64 |
| 检索结果与"最佳实践"不符 | 语料太小，LSA 无优势 | 如实记录，不硬套论文结论 |

## 验收（缺一不可）
```
python scripts/build_index.py            # 打印 chunks / vocab / lsa_dim / hash
python scripts/tests/smoke_test.py       # PASS + 抽查验证器
```
交付时贴：命令、输出、语料哈希、参数。

## 反模式
- 把整篇 HTML 直接入库（导航/Cookie 噪声污染检索）。
- 只给相似度不给出处（`path#小节` 必须回传，便于人工复核）。
- 用 star / 热度代替质量判断（真实反例：★0 的清单质量最高）。
- 语料里写"最新/目前"却不写抓取时间。
