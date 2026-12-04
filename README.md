# WorkBuddy Skills（自研合集）

一组在真实项目里被反复用过、踩过坑之后才写下来的 Agent Skill。不是「提示词模板」，
每个都带着**可复核的实现、明确的不适用场景、以及踩过的坑**。

面向 [WorkBuddy](https://www.workbuddy.cn/docs/workbuddy/Overview) / Claude Code 一类的
Agent 宿主：Skill 是一份 `SKILL.md` 加可选脚本，宿主按需加载。

## 目录

| Skill | 一句话 | 依赖 |
|---|---|---|
| [agent-team-orchestration](#agent-team-orchestration) | 把任务切成可独立验收的碎片，分给工具边界不重叠的角色 | Node 或 Python |
| [dsh-deepagents](#dsh-deepagents) | deepagents 当大脑、DSH 当手，自动派单与回收 | Python 3.11+ / 3.14 |
| [dsh-web-bridge](#dsh-web-bridge) | 从任意会话接管桌面上的 DeepSeek Harness 网页 | Python 3 |
| [everything-search](#everything-search) | 借 Everything 索引秒级全盘搜文件 | Windows + Everything |
| [gongwen-gbt9704](#gongwen-gbt9704) | 按 GB/T 9704-2012 体检并修正党政机关公文 | Python 3 |
| [local-rag-kb](#local-rag-kb) | 零依赖本地 RAG：BM25 + LSA，带验收器 | Python 3 + numpy |
| [qt-multiagent-orchestrator](#qt-multiagent-orchestrator) | Qt/qmake 工程上的多 Agent 协同与构建闸门 | Python 3 + deepagents |
| [token-dashboard](#token-dashboard) | 把 token 用量变成单文件离线看板 | Python 3 标准库 |
| [token-usage-ledger](#token-usage-ledger) | 只读真值地统计每次对话的 token | Python 3 标准库 |
| [ultra-mode](#ultra-mode) | 高风险任务里把「成本」从决策函数里删掉 | 无 |

## 安装

Skill 目录放到宿主的 skills 路径即可，整个目录复制，不要只拿 `SKILL.md`：

```bash
# WorkBuddy（用户级，所有项目可用）
cp -r <skill-name> ~/.workbuddy/skills/

# Claude Code（用户级）
cp -r <skill-name> ~/.claude/skills/
```

脚本里的路径按需改。带配置文件的（`dsh-deepagents/scripts/config.json`、
`qt-multiagent-orchestrator/projects/*.json`），把占位符换成你自己的机器上的真实路径：
`<HOME>`、`<PROJECT_ROOT>`、`<VENV_DIR>` 这类尖括号占位符都是**必须替换**的。

---

## agent-team-orchestration

**痛点**：多 Agent 协作最常见的失败不是模型不行，而是任务切得验收不了 —— 每个人都在动，
没人能证明自己做对了。

**做法**：15 个身份按 6/8/15 四档分组加载，派活前先固定六件事，只认证据不认自述。
带 `--lint` 校验器（篡改角色编号会退出码 1，不是恒绿）。

```bash
node scripts/team.mjs --list                    # 看有哪些角色
node scripts/team.mjs --tier standard --format ids
node scripts/team.mjs --lint                    # 结构自检
python scripts/team.py --lint                   # 与 Node 版参数一致
```

**不适用**：任务小到一次读完（<5 文件、<200 行）、需要强一致中间态、证据链必须极简。
拆之前先问一句：**拆开后每条子任务能不能独立验收？** 不能就别拆。

## dsh-deepagents

**痛点**：想让模型自己拆任务、派活、判断干完了没，但直接全权交出会失控。

**做法**：deepagents 只负责拆解、派单、判合格、出返工单；真正改代码的是 DSH。
两套解释器不能合并（3.11 读 `compression.zstd` 会**静默返回空**，必须 3.14）。

**硬约束**：必须显式给 `--session`，缺了就拒绝执行 —— 不猜、不按 mtime 认领。
这条是为了避免「派到了另一个会话」这种查不出来的错。

```bash
python scripts/orchestrator.py --check                              # 体检，不花钱
python scripts/orchestrator.py --task "..." --session <id> --dry     # 只拆不派
python scripts/orchestrator.py --task "..." --session <id> --repo <PROJECT_ROOT>
```

**依赖**：`config.json` 里的 `deepagents_venv_python` 需装 deepagents + langchain-openai。
Key 走 `ARK_API_KEY` 环境变量，脚本不存任何凭据。

## dsh-web-bridge

**痛点**：虚拟桌面 / 另一个 Windows 会话里想用桌面上的 DeepSeek Harness，双击没反应；
或者想从脚本往已有的 Harness 会话里派单，但前端是 Lexical 富文本，注入总失败。

**做法**：一条本地 HTTP 跳板，把「取会话列表 / 派单 / 读回复」变成普通请求。
文档里记的是**唯一验证成功的路径**和所有试过失败的坑（浏览器 profile 静默合并、
管道掐死长任务、多帧 zstd、外部注入清空草稿…）。

**两份文档分工不同**，别只读一份：
- `REFERENCES-派单SOP.md` —— 操作手册：怎么点、怎么送
- `REFERENCES-派单方法论.md` —— 判断方法：派单怎么写到对方无法糊弄、审核怎么判真伪

后者更重要。它记了审核方自己一天内 7 次真实误判 —— **审的人错起来比做的人更离谱**。

## everything-search

**痛点**：全盘找文件不想等 `find` 慢慢爬。

**做法**：调 voidtools 官方 `es.exe` 命令行接口读 Everything 内存索引，
`search` / `recent` / `biggest` / `count` / `doctor` 五个子命令，统一 JSON 可管道。

**需要自己准备 `es.exe`**：它随 [Everything 命令行接口](https://www.voidtools.com/downloads/#cli)
单独发布，本仓库不附带（第三方二进制，重新分发涉及授权）。放到以下任一处即可：

1. `scripts/es.exe`（推荐，一次配置长期可用）
2. 系统 PATH
3. `scripts/.config.json` 的 `es_path`

都找不到时自动回退到 Everything 的 HTTP Server（需手动开启）。

**注意**：`es.exe` 是**不区分大小写的子串匹配**，搜 `readme` 就能命中 `README.md`。
别写成 `*readme*` —— 星号会被当字面量，搜不到东西。

## gongwen-gbt9704

**痛点**：公文排版差一处，领导一眼看出来，但人工核对国标条款又慢又容易漏。

**做法**：读 OOXML 属性 → 对照 GB/T 9704-2012 条款 → 出**带条款号**的诊断 → 直接改回规范值。
全部离线，不打开界面、不依赖 WPS COM。

三条命令：`check.py`（体检）/ `fix.py`（修正）/ `gen.py`（从零生成 15 种法定文种）。
参考文献里是条款速查、文种要素矩阵、检查项索引。

**已知边界**：印章位置需打印后目视校准（脚本给的是坐标，不是保证）；缺字体时字形会回退。

## local-rag-kb

**痛点**：资料攒了一堆，每次让 Agent 读全部既慢又烧上下文；但环境装不了 faiss / torch。

**做法**：只用 Python 3 + numpy。语料 → 切块 → BM25 + LSA 混合检索 → 本地服务。
带**验收器**，其中最狠的一条是「删块必失败」：删掉某个块之后，搜它必须搜不到 ——
搜得到说明索引是坏的。

**核心立场**：没有断言的检索系统 = 随机数生成器。先有验收，再谈调参。

**不适用**：需要强语义泛化（大量同义改写）、超大规模（>10^5 块）、多模态。

## qt-multiagent-orchestrator

**痛点**：Qt/qmake 多模块工程想并行改，但几个 agent 各自改签名，最后编不过；
或者 agent 说「改完了」，其实根本没编译。

**做法**：architect 只读做接口冻结与派活，core/ui/test 各有**硬性写作用域**（按路径前缀校验，
同文件不允许多人写），最后跑构建 + `checks/` 双闸门。agent 自述「已完成」不算数，
**交付必须有构建退出码**。

```bash
.venv\Scripts\python.exe agents.py --config projects\demo.json --task "..." --dry
```

`projects/demo.json` 是配置样例（模块划分、构建命令、ignore 规则、role_map）。
照着自己的工程改一份即可。

**实测教训**：宽任务在 3.8 GB 仓库上 10 分钟无输出；收窄到 2 个文件后 90 秒出结果。
任务必须收窄 —— 给文件清单 + 最多 N 次工具调用 + 可判定的验收命令。

## token-dashboard

**痛点**：想知道 token 花在哪了，但日志是一堆 jsonl。

**做法**：扫描本机会话日志，生成**单文件自包含 HTML**（离线可看，无 CDN 依赖）。
KPI / 日历热力图 / 0-24 时模型分布 / 每日模型比例 / 工作空间-会话-请求三级下钻。

```bash
python scripts/gen_dashboard.py                    # 默认 ~/.workbuddy/projects
python scripts/gen_dashboard.py --projects <dir>
```

## token-usage-ledger

**痛点**：同上，但要的是可对账的数字，不是图。

**做法**：只读真值，绝不估算。数据来自日志里已落盘的 `providerData.rawUsage`。

```bash
python scripts/ledger.py --session-id <前8位> --by model
python scripts/ledger.py --days 30 --by day
python scripts/ledger.py --days 7 --by model --limit 10 --csv out.csv
```

**口径**（不看这个会误读数字）：
- `reasoning_tokens`（思考）**已含在输出内**，`cached_tokens` **已含在输入内**，不能重复相加
- `total = prompt + completion`
- 长对话缓存命中常年占输入 95% 以上，属正常

**不做单价换算** —— 单价会变，记错反而误导。

## ultra-mode

**痛点**：高风险、难回滚、错了不会立刻报错的场景里，模型默认的「省成本」是负收益 ——
省下的推理会以返工的形式还回来。

**做法**：把「成本」这一项从决策函数里删掉，释放出的算力全换成**更多被验证的证据**，
而不是更多字数。具体表现为：多跑一轮验证、多列两个边界、把「应该没问题」改成实测输出。

**触发**：用户说「别省 token」「挖到底」「多查几轮再说」，或任务本身属于生产变更、
数据迁移、发布前核查、安全审计、事故复盘。

**注意**：这不是「输出更长」模式。判断标准是**证据密度**，不是字数。
文档里 `references/attribution.md` 记了哪些结论可以归因、哪些不能。

---

## 关于本仓库

这些 Skill 是从个人工作流里沉淀出来的，脱敏后开源：公司名、内网地址、真实工程名、
会话 ID 一律替换为占位符；不含任何凭据。脚本按「换台机器改配置就能跑」写的，
如果哪里还留着你需要自己填的路径，那是有意为之，不是漏改。

`SHA256SUMS` 可以校验文件完整性：

```bash
cd <skill-dir> && sha256sum -c SHA256SUMS
```

## License

MIT，见 [LICENSE](LICENSE)。
