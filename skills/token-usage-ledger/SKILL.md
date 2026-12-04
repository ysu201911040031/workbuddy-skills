---
name: token-usage-ledger
description: 统计和审计 WorkBuddy 每次对话、每个模型、每个会话的真实 token 消耗。当用户问"这次对话用了多少 token""我的 token 用量""哪些模型最费 token""生成本月 token 报表""token 消耗明细"时使用。数据直接来自本机日志里已落盘的真实 usage，不估算、不推算。
agent_created: true
---

# Token 用量台账

从 WorkBuddy 本机日志读取**每次请求的真实 token 用量**并汇总。核心立场：**只读真值，绝不估算。**

## 何时使用

- 用户问某次对话 / 今天 / 本月用了多少 token
- 用户想知道哪些模型、哪些会话最费 token
- 用户要对账、审计、导出 token 明细
- 用户提到 "token 消耗""token 用量""用量统计""token 报表"

**不适用**：算钱（本技能不做单价换算，见文末说明）。

## 关键前提（决定了实现方式）

WorkBuddy 会把每次模型调用的真实用量自动写进日志，无需额外记录、无需插件：

```
~/.workbuddy/projects/<项目>/<会话>.jsonl
```

每条 `providerData` 里都有 `rawUsage`（OpenAI 原始字段）或 `usage`（驼峰字段），
包含 `prompt_tokens` / `completion_tokens` / `reasoning_tokens` / `cached_tokens`。

**这是权威计费口径，比自己重新分词估算准得多。** 所以本技能不引入 tiktoken、不估算字符数。

## 执行步骤

### 1. 选择 Python

优先用系统 `python`（Windows）或 `python3`。脚本**只用标准库**，无任何依赖，3.8+ 均可。

### 2. 运行统计脚本

脚本与本 SKILL.md 同级，位于 `scripts/`。用**绝对路径**调用：

```bash
python <skill目录>/scripts/ledger.py
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--days N` | 只看最近 N 天（支持小数，如 `--days 0.5`） |
| `--by model\|session\|day\|project\|all` | 分组维度，默认 `model` |
| `--detail` | 打印每次请求明细（新→旧） |
| `--limit N` | 分组显示条数，默认 25 |
| `--json` | 输出 JSON，供其他工具消费 |
| `--csv <路径>` | 导出明细 CSV |
| `--session-id <前缀>` | 只看某个会话 |
| `--projects <目录>` | 换日志目录 |

**没有指定时间窗口时不要直接跑**——会统计全部历史（本机已有 2.5 万次请求、46 亿 token），
容易吓到用户且没意义。先跟用户确认时间范围，或默认加 `--days 1`。

### 3. 汇报

读完脚本输出后，向用户复述关键数字：**总请求数、输入/输出、思考 token、总计、TOP 模型**。
必要时用 `--by all` 展示多维度，或 `--detail` 给单次明细。

如果用户要文件，用 `--csv` 导出并展示。

## 口径说明（必须如实转达给用户）

### 1. reasoning 与 cached 是明细，不重复计

```
total = prompt + completion
```

- `reasoning_tokens`（思考）**已包含在** `completion` 里
- `cached_tokens`（缓存命中）**已包含在** `prompt` 里

举例：某次 `31 输入 + 46 输出 = 77`，其中 22 是思考 token。**不能加成 99。**

### 2. 缓存命中率高是正常的

本机实测缓存常占总输入的 95% 以上（长对话反复带历史上下文所致）。
汇报时说明这点，否则用户会误以为输入 token 暴涨。

### 3. 无法记录的不记

日志里没有 `usage` 的行直接跳过，**不猜、不补、不告警刷屏**。这是设计选择：
宁可少记一条，也不产生一个假数字。

## 外部 API 调用（WorkBuddy 之外）

如果用户在**自己写的程序**里调外部模型（如火山方舟 `ep-` 接入点），那些用量不在 WorkBuddy 日志里。
此时用 `scripts/record_once.py` 手动记账：

```bash
# 从完整响应记账
curl -s ... -o resp.json
python <skill目录>/scripts/record_once.py record -f resp.json -s "项目A"

# 或者直接管道
curl -s ... | python <skill目录>/scripts/record_once.py record -s "项目A"

# 只有裸 usage 对象时，必须给模型名
python <skill目录>/scripts/record_once.py record --usage-only -m "ep-xxx" < usage.json

# 查看外部调用汇总
python <skill目录>/scripts/record_once.py stats
```

数据落在 `scripts/token_ledger.jsonl`（JSONL，可手工编辑、可 git）。

**重要提醒**：流式调用默认不返回 usage，必须在请求里加
`stream_options={"include_usage": True}`，否则记不到数字。

## 不做的事

- **不算钱。** 单价会变、不同渠道价不同，记错反而误导。用户若要金额，需自备单价表。
- **不预测、不估算。** 没有 usage 就是没有。
- **不修改原始日志。** 全程只读。
- **不主动清理台账。** 那是用户的数据，删除必须显式确认。

## 自测记录

2026-11-17 于本机实测（Python 3.14.3，25352 条历史记录）：

| 测试项 | 结果 |
|---|---|
| 毫秒时间戳解析 | ✅ 25352/25352 全部解析成功，覆盖 2026-09-29 至今 |
| `--days 1` 时间过滤 | ✅ 正确收敛到 1,411 次（未过滤时 25,302 次） |
| `rawUsage` 优先、`usage` 兜底 | ✅ 两条路径都能取到数 |
| 思考 token 不重复计入总数 | ✅ 输入+输出=总计，未重复累加 |
| `--by` 四种分组 | ✅ model / session / day / project 均正确 |
| `--json` / `--csv` / `--detail` | ✅ 三种输出均正常 |
| record_once 完整响应 / 裸 usage / 缺字段报错 | ✅ 三种情况符合预期 |
