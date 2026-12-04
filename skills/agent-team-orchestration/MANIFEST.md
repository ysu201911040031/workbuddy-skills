# agent-team-orchestration · 归档清单

- 版本：1.0.0
- 归档日期：2026-12-02
- 来源：本项目自研（原始归档目录已隐去）
- 协作：兼容 DSH / Claude Code 系（frontmatter: name / description / tools / model）

## 它是什么

多智能体团队协作任务的创建、切分、分派、验收技能。核心是「15 个身份 + 四档分组加载 + 只认证据不认自述」。

| 档 | 角色数 | 同时在跑 | 组成 |
|---|---|---|---|
| minimal | 6 | 3 | orchestrator, req-analyst, qt-engineer, qa-engineer, auditor, archivist |
| standard | 8 | 4 | minimal + interface-owner + debugger |
| full | 15 | 5 | 全部（含 build-release / security-auditor / perf-engineer / ui-a11y / technical-writer / i18n-l10n / research-analyst） |
| 专项 | 6 + pack | 5 | 7 个 pack：release / perf / ui / docs / research / security / legacy |

## 构成

| 文件 | 行数 | 字节 | SHA-256（前 16） |
|---|---|---|---|
| SKILL.md | 201 | 12751 | bcbe21e987725405 |
| references/roles.md | 356 | 22473 | 8a8348c37b6d107c |
| scripts/team.mjs | 160 | 7684 | 65aff6c8f7234b9b |
| scripts/team.py | 222 | 8064 | 00c3b404f2cfbe06 |
| MANIFEST.md | - | - | 见 SHA256SUMS |

## 验证记录（A 级，2026-12-02 实跑）

- Node 版（v24 运行时）：--lint → LINT OK 15 身份 / 7 pack；--tier full → 15 人；release → 10 人；--emit → 8 文件 + TEAM.md。
- Python 版（3.12.14）：--lint → LINT OK；--tier full → 15；中文别名「发布包」→ 10；--format prompt → 6 段 5795 字符；非法档位 → 退出码 1。
- 篡改测试：删除 index 里的角色编号后，两版 lint 均退出码 1 并指出漂移（验证器有效，不是恒绿）。

## 用法

    node scripts/team.mjs --list
    node scripts/team.mjs --tier standard --format ids
    node scripts/team.mjs --tier release --format md
    node scripts/team.mjs --tier full --format prompt --out team-prompt.md --brief brief.md
    node scripts/team.mjs --tier standard --emit out/
    node scripts/team.mjs --lint
    python scripts/team.py --lint    # 与 Node 版参数一致

退出码 0/1，可接 CI。--format prompt 产出的文件可直接作为 subagent 的 prompt 投喂。

## 安装到其他机器

    # DSH / Claude Code 技能目录
    复制整个目录到 ~/.agents/skills/agent-team-orchestration/
    # 仅加载技能主体（不需要脚本）
    只放 SKILL.md 与 references/roles.md 即可；scripts/ 是可选的命令行入口

## 已知限制

- --lint 只校验结构（索引 15 行、id 与标题一致、pack 引用存在、prompt 块可提取），不校验 pack 触发词的语义准确性。
- pack 选择是经验判断，未经真实任务数据校准。
- 角色 prompt 的 4 空格缩进是解析约定；改 roles.md 时不要改成制表符或其它缩进。
