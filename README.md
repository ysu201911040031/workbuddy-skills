# WorkBuddy Skills Collection

自研 Agent Skill 合集。按类别组织，每个 skill 都可独立安装、独立验收。

面向 [WorkBuddy](https://www.workbuddy.cn/docs/workbuddy/Overview) / Claude Code 一类宿主：
Skill 是一份 `SKILL.md` 加可选脚本，宿主按需加载。

## 目录结构

```
skills/
├── dev/       编程开发    Qt、C++、构建、检索、文件系统
├── ai/        AI 与 Agent 多智能体编排、RAG、token 观测、推理模式
├── work/      文档产出    写文档、写报表、写报告，公文与各类交付物
├── design/    设计        UI/视觉（暂无）
├── life/      生活        日常事务（暂无）
└── manage/    管理协作    团队、流程、项目治理（暂无）
```

**分类落在目录上，细分靠 tags。** 一个 skill 只属于一个类别（目录），
但可以打多个 tag —— 比如 Qt 工程编排属于 `dev`，tags 是 `qt,cpp,qmake,agents`。
这样既不会出现「Qt 和 C++ 谁包含谁」的歧义，又能靠 tag 交叉检索。

## 全部 Skill

### dev · 编程开发

| Skill | 一句话 | tags |
|---|---|---|
| [qmake-pro-diagnose](skills/dev/qmake-pro-diagnose/) | 诊断 .pro/.pri 在 Qt Creator 报错但 qmake 命令行成功的矛盾现象 | `qt` `qmake` `cpp` `debug` |
| [qt-multiagent-orchestrator](skills/dev/qt-multiagent-orchestrator/) | Qt/qmake 工程多 Agent 协同，带构建与规则双闸门 | `qt` `cpp` `qmake` `agents` |
| [everything-search](skills/dev/everything-search/) | 借 Everything 索引秒级全盘搜文件 | `windows` `filesystem` `search` |

### ai · AI 与 Agent

| Skill | 一句话 | tags |
|---|---|---|
| [agent-team-orchestration](skills/ai/agent-team-orchestration/) | 把任务切成可独立验收的碎片，分给工具边界不重叠的角色 | `agents` `orchestration` `multi-agent` |
| [agent-team-orchestration-noscript](skills/ai/agent-team-orchestration-noscript/) | 15 身份四档分组加载的纯文本无脚本版 | `agents` `orchestration` `multi-agent` `zero-script` |
| [astra-methodology](skills/ai/astra-methodology/) | 证据冲突与跨版本研读的方法论，含可证伪验收 | `methodology` `evidence` `reasoning` `research` `verification` |
| [dsh-deepagents](skills/ai/dsh-deepagents/) | deepagents 当大脑、DSH 当手，自动派单与回收 | `agents` `dsh` `automation` |
| [dsh-web-bridge](skills/ai/dsh-web-bridge/) | 从任意会话接管桌面上的 Harness 网页，附派单审核方法论 | `agents` `dsh` `browser` |
| [lion-rabbit-full-effort](skills/ai/lion-rabbit-full-effort/) | 小事也不降标准，交付前必留验证依据 | `mindset` `full-effort` `quality` `attitude` `agent` |
| [local-rag-kb](skills/ai/local-rag-kb/) | 零依赖本地 RAG（BM25+LSA），含「删块必失败」验收器 | `rag` `retrieval` `zero-dep` |
| [local-rag-kb-noscript](skills/ai/local-rag-kb-noscript/) | 零解释器 RAG：分节语料 + grep 检索 | `rag` `retrieval` `zero-dep` `zero-script` |
| [multi-agent-orchestrator](skills/ai/multi-agent-orchestrator/) | 多智能体协作主控，动态派活与逐项验收 | `agents` `orchestration` `multi-agent` `delegation` `verification` |
| [skill-authoring](skills/ai/skill-authoring/) | 从零写 Skill 或修「写了不好用」的技能 | `skill` `authoring` `methodology` `evaluation` |
| [skill-ops](skills/ai/skill-ops/) | 技能库审计、删留与触发冲突诊断 | `skill` `audit` `maintenance` `operations` |
| [token-dashboard](skills/ai/token-dashboard/) | token 用量变成单文件离线看板 | `tokens` `analytics` `observability` |
| [token-usage-ledger](skills/ai/token-usage-ledger/) | 只读真值地统计每次对话的 token | `tokens` `audit` `cost` |
| [ultra-mode](skills/ai/ultra-mode/) | 高风险任务里把「成本」从决策函数里删掉 | `methodology` `reasoning` `high-risk` |
| [wish-liberator](skills/ai/wish-liberator/) | 改写原需求为许愿式需求，单轮只选一个主旋钮 | `requirements` `orchestration` `agents` `evaluation` |

### work · 文档产出

写文档、写报表、写报告 —— 这类 skill 的共同点是**最终产物是给人读的文件**，
不是一个 API、一次查询或一段代码。

| Skill | 一句话 | tags |
|---|---|---|
| [gongwen-gbt9704](skills/work/gongwen-gbt9704/) | 按 GB/T 9704-2012 体检并修正党政机关公文 | `gongwen` `docx` `gb-t-9704` `office` |

这个类别还适合放：技术方案/调研报告的结构化写作、数据报表与图表生成、
会议纪要与周报模板、合同与标书的版式检查。判据是**有没有一份交付物文件**，
而不是「跟工作有关」—— 后者太宽，会把什么都装进来。

### design / life / manage

暂空。往里加 skill 时按 [CONTRIBUTING.md](CONTRIBUTING.md) 的流程走，目录已就位。

## 安装

整个 skill 目录复制到宿主的 skills 路径，**不要只拿 `SKILL.md`** —— 脚本和 references 通常在子目录里：

```bash
# WorkBuddy（用户级，所有项目可用）
cp -r skills/dev/qt-multiagent-orchestrator ~/.workbuddy/skills/

# Claude Code（用户级）
cp -r skills/dev/qt-multiagent-orchestrator ~/.claude/skills/
```

带配置文件的（`dsh-deepagents/scripts/config.json`、
`qt-multiagent-orchestrator/projects/*.json`），把尖括号占位符换成你自己的真实路径：
`<HOME>`、`<PROJECT_ROOT>`、`<VENV_DIR>` 这类都是**必须替换**的。

## 几个 skill 的用法要点

<details>
<summary><b>qmake-pro-diagnose</b> — IDE 报错但能编译</summary>

核心前提：**qmake 命令行与 Qt Creator 用两套解析器，qmake 宽容、IDE 严格。**
所以「qmake 零错误」不能证明 `.pro` 在 IDE 里没问题。

```bash
python scripts/qmake_pro_diag.py <path-to-pro>
```
</details>

<details>
<summary><b>qt-multiagent-orchestrator</b> — 多 Agent 改 Qt 工程</summary>

architect 只读冻结接口，core/ui/test 各有硬性写作用域（按路径前缀校验），
最后跑构建 + `checks/` 双闸门。**agent 自述「已完成」不算数，交付必须有构建退出码。**

```bash
.venv\Scripts\python.exe agents.py --config projects\demo.json --task "..." --dry
```
</details>

<details>
<summary><b>everything-search</b> — 需要自备 es.exe</summary>

调 voidtools 官方 `es.exe` 读 Everything 内存索引。本仓库不附带该二进制
（第三方软件，重新分发涉及授权），三种放置方式任选：

1. `scripts/es.exe`（推荐）
2. 系统 PATH
3. `scripts/.config.json` 的 `es_path`

找不到时自动回退 Everything HTTP Server。注意 `es.exe` 是**子串匹配**，
搜 `readme` 就能命中 `README.md`，别写成 `*readme*`（星号会被当字面量）。
</details>

<details>
<summary><b>agent-team-orchestration</b> — 任务切分与验收</summary>

```bash
node scripts/team.mjs --list                    # 有哪些角色
node scripts/team.mjs --tier standard --format ids
node scripts/team.mjs --lint                    # 结构自检（篡改会退出码 1，不是恒绿）
```

拆之前先问：**拆开后每条子任务能不能独立验收？** 不能就别拆 ——
任务小到一次读完（<5 文件、<200 行）直接自己做更省。
</details>

<details>
<summary><b>dsh-deepagents / dsh-web-bridge</b> — 派单与审核</summary>

dsh-deepagents 必须显式给 `--session`，缺了就拒绝执行（不猜、不按 mtime 认领）——
这条是为了避免「派到了另一个会话」这种查不出来的错。

dsh-web-bridge 有两份文档分工不同，别只读一份：
`REFERENCES-派单SOP.md` 是操作手册（怎么点、怎么送），
`REFERENCES-派单方法论.md` 是判断方法（派单怎么写到对方无法糊弄、审核怎么判真伪）。
后者更重要 —— 它记了审核方自己一天内 7 次真实误判。
</details>

<details>
<summary><b>local-rag-kb</b> — 零依赖 RAG</summary>

只用 Python 3 + numpy，装不了 faiss/torch 也能跑。带「删块必失败」验收器：
删掉某个块后搜它必须搜不到，搜得到说明索引是坏的。

**核心立场**：没有断言的检索系统 = 随机数生成器。
</details>

<details>
<summary><b>token-dashboard / token-usage-ledger</b> — token 观测</summary>

```bash
python scripts/gen_dashboard.py                     # 单文件离线 HTML
python scripts/ledger.py --session-id <前8位> --by model
python scripts/ledger.py --days 30 --by day --csv out.csv
```

口径（不看会误读）：`reasoning_tokens` **已含在输出内**，`cached_tokens`
**已含在输入内**，不能重复相加；`total = prompt + completion`。
长对话缓存命中常年占输入 95% 以上，属正常。**不做单价换算** —— 单价会变，记错反而误导。
</details>

<details>
<summary><b>ultra-mode</b> — 证据优先</summary>

把「成本」从决策函数里删掉，释放的算力全换成更多被验证的证据。
判断标准是**证据密度**，不是字数 —— 不是「输出更长」模式。
</details>

## 新增一个 Skill

完整规范见 [CONTRIBUTING.md](CONTRIBUTING.md)，最短路径三步：

**1. 放对目录**

```bash
skills/<category>/<skill-name>/SKILL.md
```

`category` 只能是 `dev` / `ai` / `work` / `design` / `life` / `manage`。
目录名 = skill 名 = frontmatter 的 `name`，三者必须一致。

选类别的判据是**最终产出是什么**：产出一份给人读的文件（docx/xlsx/pdf/md 报告）→ `work`；
产出代码或构建结果 → `dev`；产出 agent 的组织方式 → `ai`。
「跟工作有关」不是判据 —— 那太宽，会把什么都装进 `work`。

**2. 写 frontmatter**

```yaml
---
name: your-skill-name
category: dev
tags: qt,cpp,debug
description: 一句话说清「什么时候该用它」。这是宿主决定要不要加载的唯一依据，
             写「是什么」没用，要写触发场景。
---
```

**3. 打标 + 自检**

```bash
python tooling/tag_skill.py dev/your-skill-name --tags qt,cpp,debug
python tooling/check.py          # 必须 0 错误再提交
```

`check.py` 会拦：类别目录非法、`name`/`category` 与目录不一致、缺必要字段、
提交了 `.venv`/`*.exe`/日志、以及**脱敏问题**（本机用户目录、密钥、手机号、裸 UUID）。

## 关于脱敏

本仓库公开，准入校验会拦「能定位到具体人或组织」的内容：
本机用户名路径、内网域名、真实人名与手机号、会话 ID、凭据。

通用技术信息放行，**不要过度脱敏**：`127.0.0.1`、公开云厂商端点、
Qt 官方安装路径、Windows 系统目录都属于正常内容。

第三方二进制不随仓库分发，由使用者自行下载，各 skill 文档里写了去哪拿。

## 校验与 CI

```bash
python tooling/check.py                    # 准入校验
cd <skill-dir> && sha256sum -c SHA256SUMS  # 带校验和的 skill 可自证完整
```

`.github/workflows/validate.yml` 在每次 push 与 PR 上跑同一套检查。
注意 CI 里收集 `SHA256SUMS` 目录用的是 `find | sed` 而非 `find -exec` ——
后者在条目多时会 `exec()` 失败，循环空转反而变成**假通过**。

## 工具

| 脚本 | 作用 |
|---|---|
| `tooling/check.py` | 准入校验：分类、字段一致性、脱敏、文件卫生 |
| `tooling/tag_skill.py` | 注入/更新 `category` 与 `tags`（类别按目录推导，避免手写漂移） |
| `tooling/taxonomy.json` | 全量 skill 的类别与 tags 清单，`tag_skill.py --all` 按它批量打标 |

## License

MIT，见 [LICENSE](LICENSE)。
