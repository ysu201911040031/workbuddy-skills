# agent-team-orchestration · 无脚本版 v1.0.0

- 归档日期：2026-12-04
- 基线来源：`<ARCHIVE_ROOT>/agent-team-orchestration`（v1.0.0，2026-12-02）
- 兼容：DSH / Claude Code 系（frontmatter: name / description）

## 它是什么

多智能体团队协作任务的**创建、切分、分派、验收**技能，**不含任何可执行脚本**。

原版靠 `scripts/team.mjs`（Node 18+）与 `scripts/team.py`（Python 3.8+）提供四项能力。本版把这些全部改写成**文档内的手工流程**（SKILL.md §11），一个能读文件、能按标题搜索的 Agent 就能完成，不需要 Node、Python 或任何解释器。

## 与原版的差异（唯一差异）

| 能力 | 原版 | 本版 |
|---|---|---|
| `--list` 列档位与 pack | `node scripts/team.mjs --list` | §11.1 查 §3.0 三张表 |
| `--tier X --format ids` | 脚本输出 | §11.1 查表抄 id |
| `--tier X --format prompt` | 脚本拼装 prompt 文件 | §11.2 按节取 → §11.3 摘录拼装 |
| `--emit DIR` | 每角色一个 md | 不需要，prompt 直接内联进 subagent 参数 |
| `--lint` 结构校验 | 脚本退出码 0/1 | §11.4 六条人工校验 |
| `--brief FILE` | 拼到 prompt 末尾 | 把 §5 brief 模板接在末尾 |

**SKILL.md 正文（§1-§10）内容与原版一致，只改了三处**：frontmatter 的 `name`/`description`、开头加一段「与脚本版的差别」、§10 之后新增 §11 手工流程。

## 构成

| 文件 | 行数 | 字节 | SHA-256（前 16） |
|---|---|---|---|
| SKILL.md | 305 | 19488 | 9288c060d6281539 |
| references/roles.md | 356 | 22473 | 8a8348c37b6d107c |

`roles.md` 与原版 `agent-team-orchestration/references/roles.md` **逐字节相同**（sha256 `8a8348c37b6d107c…`），15 个角色 prompt 一个字没动。

## 验证记录（A 级，2026-12-04 实跑）

- §11.4 六条校验在原版 roles.md 上跑：**6/6 PASS**，正确识别 15 个角色节。
- 三种篡改均被捕获、退出码 1：
  1. `## 3.` → `## 3.0` → 命中第 3 条（节号漂移）。
  2. 索引表真实新增第 16 行幽灵角色 → 命中第 1、2 条。
  3. `qa-engineer` 节前 8 处 4 空格改 Tab → 命中第 6 条。
- §11.2 的 15 个节起始行号已用 `grep -nE '^(##|###) '` 逐条核对，全部正确。

**做校验时踩到的三个坑**（都会假 PASS，已写进 SKILL.md §11.4）：改序号不等于加行；标题正则漏掉中文全角括号会导致「0 个角色节却全 PASS」；空变量比较会假通过。

## 用法

1. 把整个目录复制到技能目录（如 `~/.agents/skills/agent-team-orchestration-noscript/`）。
2. 派活前按 SKILL.md §3.0 判档，写一行判档结论。
3. 按 §11.1 抄角色 id，按 §11.2 取需要的节，按 §11.3 摘 prompt。
4. 改过 `roles.md` 后按 §11.4 走一遍六条校验。

## 什么时候该用原版

需要**机器判定、可接 CI、结果可复现**时用带脚本的原版：本版没有机器校验，六条靠人打勾，且 prompt 摘录依赖「恰好 4 空格缩进」这个约定，改 `roles.md` 时容易破。

## 已知限制

- 六条校验只查结构，不查 pack 触发词的语义准确性。
- §11.2 行号表是**快照**：改动 `roles.md` 后必须重新搜索标题行号，不要照抄旧表。
- 摘 prompt 时必须保留 4 空格缩进；编辑器做「空格转 Tab」会静默丢段落边界。
