---
name: agent-team-orchestration
tags: agents,orchestration,multi-agent
category: ai
description: "创建、切分、分派、验收多智能体团队协作任务，或挑选该跑哪几个 agent 时使用：15 个身份（需求分析·Qt 开发·测试·审查·归档·主控·接口冻结·故障定位·构建发布·安全·性能·UI 可达·技术文档·本地化·调研）按最小6/标准8/完整15/7 个专项包分组加载，含 brief 模板、打回规则、并发写约束、team.mjs 与 team.py 加载器。Use when starting, splitting, dispatching or reviewing a multi-agent coding task, when deciding which agent roles to run for a Qt/C++ project, or when you need ready-made role prompts for requirements, Qt development, testing, review, handoff or i18n."
---

# 多智能体团队协作任务

一句话：**团队不是把 prompt 复制 N 份，而是把工作切成「每条都能独立验收」的碎片，给每片一个工具边界不重叠的角色，只认证据不认自述。**

完整角色 prompt（可直接粘贴）：同目录 references/roles.md。

## 1. 先判定该不该拆（任一为「是」就单 agent）

1. 任务小到一次读完（<5 文件、<200 行改动）？
2. 需要强一致中间态（同一文件反复改、迁移前后状态耦合）？
3. 结论必须可复现、证据链要简单（宁可串行留痕）？

**唯一判据**：拆开后每条子任务能不能**独立验收**（独立目标 + 独立路径 + 独立命令）？不能，就不拆。

## 2. 开工前固定六件事（缺一项不派活）

1. 目标一句话 + **不做**什么
2. 子任务清单：每条 目标 / 允许改路径 / 验收命令
3. 依赖顺序（写进交接块或任务板，不靠口头）
4. 角色分配（§3 默认身份）
5. 打回条件（派活时就说）
6. 合并人 = 主控；**子 agent 不互相 review**

## 3. 默认身份配置（15 个身份，四档分组加载）

### 3.0 先选档，再派活（选档错了，后面全错）

| 条件 | 档 |
|---|---|
| 单模块、<500 行、无并行写、不发布 | 最小 |
| 出现并行写 / 跨 ≥3 文件 / 缺陷原因不明 | 标准 |
| 跨模块或跨版本、发布前全查、对外交付 | 完整 |
| 命中专项触发词（见下表） | 专项（可叠加，最多 2 个 pack） |

| 档 | 角色数 | 同时在跑 | 组成 |
|---|---|---|---|
| 最小 | 6 | 3 | orchestrator + req-analyst + qt-engineer + qa-engineer + auditor + archivist |
| 标准 | 8 | 4 | 最小 + interface-owner + debugger |
| 完整 | 15 | 5 | 全部（见 references/roles.md §10 索引） |
| 专项 | 6 + pack | 5 | 最小六角色 + 下表对应 pack |

| pack | 触发词 | 加哪几个 |
|---|---|---|
| 发布包 | 出安装包 / windeployqt / 上架 / 发版 | build-release + security-auditor + i18n-l10n + ui-a11y |
| 性能包 | 卡顿 / 启动慢 / 帧率 / 内存峰值 | perf-engineer + debugger |
| 界面包 | 界面改版 / 新窗口 / DPI / 快捷键 | ui-a11y + i18n-l10n |
| 文档包 | 交付文档 / README / API 文档 / 迁移说明 | technical-writer + archivist |
| 调研包 | 选型 / 用哪个库 / 方案对比 | research-analyst + req-analyst |
| 安全包 | 输入校验 / 插件加载 / 更新下载 / 依赖审计 | security-auditor + auditor |
| 迁移包 | Qt5→Qt6 / .pro→CMake / 依赖升级 | build-release + qa-engineer + auditor |

### 3.0.1 加载协议（分组加载，不整份读）

1. **写一行判档结论**：本档 / 角色清单 / 理由。没有这行不许派活。
2. **只读本档对应的节**：references/roles.md 用 grep -n '^## ' 定位标题，再按 offset/limit 取该节；不要整份 356 行读进来。
3. **orchestrator 通常就是你自己**，不必作为子 agent 加载；它只在你需要独立分派者时出现。
4. **活跃 ≤5**（含主控）。角色多不等于并发多，其余排队。
5. **顺序闸门**：interface-owner 必须在并行写之前；debugger 必须在改代码之前；build-release 必须在 qa 全绿之后。

### 3.0.2 升级 / 降级（不用重开会话）

- 升级：出现第二个写者 → +interface-owner；测试红但定位不清 → +debugger；要出包 → +build-release；出现用户可见文案 → +i18n-l10n；卡顿 → +perf-engineer。
- 降级：范围收敛到单文件 → 回最小，把已完成角色的产物归档后卸载。
- 卸载：角色只在其产物被下游消费时保留；下游拿走结论后立即退出，不常驻。

### 3.1 常驻六角色（最小档基线）

| id | 中文 | 工具白名单 | 产物 | 打回点 |
|---|---|---|---|---|
| orchestrator | 主控 | R/G/写/Bash + subagent/send_message/wait_agent | 子任务清单、验收结论、合并 diff | 未逐条验收 / 自述当证据 |
| req-analyst | 需求分析 + 方案生成 | R/Glob/Grep/WebFetch/WebSearch（**只读**） | 需求条目表 + ≥2 方案对比 + 切片 + 未决问题 | 需求无验收标准 / 只有一个方案 / 不可切片 |
| qt-engineer | Qt 开发工程师 | R/写/编辑/Bash/Glob/Grep | 白名单内 diff + 构建闸门 exit 0 + 自证 | 未构建 / 改了白名单外 / 无命令输出 |
| qa-engineer | 测试 | R/写/编辑/Bash（写仅限 tests/） | Qt Test 用例 + 原始输出 + 失败最小复现 + 覆盖缺口 | 无输出 / 只测 happy path / 为绿跳过断言 |
| auditor | 审查核对 | R/Glob/Grep/Bash（**只读**） | P0-P3 表（文件:行号）+ 需求逐条核对 + 结论 | 无位置 / 无「会坏成什么样」 |
| archivist | 归档总结 | R/写/编辑/Glob/Grep | 交接块 + 日志 + 索引 + provenance | 编造进展 / 计划写成完成 / 丢未验证项 |

### 3.2 角色路由（用户这句话派谁）

- 「出方案 / 需求分析 / 可行性 / 拆任务」→ req-analyst
- 「实现 / 改 bug / 加功能 / 写界面 / Qt 报错」→ qt-engineer
- 「写测试 / 跑测试 / 覆盖率 / 复现」→ qa-engineer
- 「review / 审一下 / 核对需求 / 有没有漏」→ auditor
- 「总结 / 归档 / 交接 / 写日志 / 更新状态」→ archivist
- 「选型 / 用哪个库 / 方案对比」→ research-analyst
- 「出包 / windeployqt / 迁移 Qt6」→ build-release
- 「开团队 / 分给几个 agent / 并行」→ orchestrator 先切，再按上面路由

### 3.3 Qt 项目默认流水线（本机实测，A 级）

    req-analyst            → 需求条目 + 方案 + 切片
    ↓ 冻结接口             docs/interface.md 变更后必须 auditor 复核
    qt-engineer(core) ∥ qt-engineer(ui)   写作用域不相交才并行
    ↓ 构建闸门             qmake && mingw32-make  退出码 0
    qa-engineer            Qt Test / QSignalSpy / QTRY_COMPARE
    auditor                P0-P3 + 需求逐条
    archivist              交接块 + docs/log/YYYY-MM-DD.md

要出包时在 qa 全绿后接 build-release；发布前挂 发布包（§3.0 表）。

工具链与三坑（TEMP 只读致 g++ 失败、PATH 里 Git sh.exe 致 moc 崩、中文路径 moc 警告）写在 references/roles.md 的 qt-engineer 段，派活时一并附上。

### 3.4 另外 9 个身份（标准 / 完整 / 专项才加载）

另外 9 个身份（interface-owner、debugger、build-release、security-auditor、perf-engineer、ui-a11y、technical-writer、i18n-l10n、research-analyst）的完整 prompt 在 references/roles.md §8，索引在 §10。
档位与触发词见 references/roles.md §10 的索引表（15 行，含每节的定位与适用条件）。

### 3.5 通用角色模板（自定义角色时照这个写）

身份 → 边界（能用 / 不能用 / 不许声称 / 被挡住怎么办）→ 输入契约 → 输出契约。四段缺一段就会失控；工具白名单必须互不重叠。

## 4. 输出契约（缺字段 = 未完成，直接打回）

    1. 结论（<=3 句）
    2. 读了什么（文件:行号）
    3. 改了什么（文件 + 摘要 + 行数，或「未改动」）
    4. 凭什么说对（命令 + 关键输出 / 测试结果）
    5. 未做 / 未验证（明确列）
    6. 风险：这东西最可能怎么坏

第 4 条是打回的唯一机械依据。「已完成」「应该能过」「我检查过了」一律不算证据。

## 5. 任务 brief 模板（派活时原样发出）

    task_id: T-001
    role: qt-engineer            # 六类默认身份之一
    goal: <一句话，可验收>
    allowed_paths: [src/core/, tests/]
    forbidden: [package.json, .github/**, docs/interface.md]
    context: <已读文件清单；不要让它重新探索全仓>
    acceptance:
      - cmd: qmake && mingw32-make
        expect: 退出码 0
      - cmd: ./tests/tst_calcadapter.exe
        expect: 全绿，含新增边界用例
    evidence_required: [命令, 关键输出, diff 文件清单]
    rollback: <一行回滚命令>
    open_questions: [<需要人决定的事>]

brief 里的 allowed_paths 是硬的，不是建议。

## 6. 分派（DSH 具体怎么调）

- 独立上下文：subagent({ name, description, prompt })；需继承本对话已完成轮次：subagent_fork({ description, prompt })。
- 每个子 agent 的 brief 加一句：先读 skill 目录与本轮可用 MCP/CLI，按任务匹配的先用，没有再用 shell。
- 状态：list_agents 看名与状态；send_message 追加指令或纠偏；wait_agent 只在真被阻塞时等，不要轮询。
- 并发上限：只读 ≤3 路；写操作按不相交文件切分，同文件多人写一律串行。
- 主控只读最终回报，不接管中间步骤；合并与最终 diff 由主控做。

## 7. 收口五项（缺一项不算完成）

1. 合并后 diff 摘要（文件清单 + 行数）
2. 每条子任务验收结果：通过 / 打回 + 证据
3. **有效性抽查**：故意改坏一处关键逻辑，确认测试变红（不变红 = 测试没断言）
4. 未验证项 + 残余风险
5. 一句话失败模式

## 8. 坑（都踩过）

- description 写成「负责后端开发」→ 路由不到。要写 Use when ... 的触发条件。
- 给只读角色配 Write → 审查者顺手改代码，证据链断。
- 没有诚实条款 → 子 agent 编吞吐/覆盖率/耗时数字。写死：没实测就写未测。
- reviewer 兼 verifier → 自己验自己，测试恒绿。
- 两个 agent 写同一文件 → 后写覆盖前写，无冲突检测。
- Qt：TEMP 指向只读目录 → g++ cannot create temporary file；中文路径 → moc 报 moc_predefs.h 警告（无害）。
- Qt：在非 GUI 线程操作 QWidget → 随机崩溃，且本地常常复现不出来。
- 把「已完成」当交付 → 必须回到 §4 第 4 条要命令输出。

## 9. 检查清单

派活前：□ 每条能独立验收 □ 路径白名单互不相交 □ 角色有工具边界 □ 验收命令可判真假 □ 打回条件已告知 □ 合并人明确

收工前：□ 每份报告有第 4 条证据 □ 抽查验证器变红 □ diff 已复核 □ 未验证项已写 □ 失败模式已写 □ 归档块已写进仓库

## 10. 参考

- 完整六角色 prompt：references/roles.md（同目录）
- Qt 官方能力包：https://github.com/TheQtCompanyRnD/agent-skills （★579，agents/cpp-review-agent.md、qml-review-agent.md，skills 含 qt-cpp-review / qt-qml-review / qt-qml-test / qt-qml-test-run / qt-cmake-project）
- 角色写法来源：https://github.com/VoltAgent/awesome-claude-code-subagents （cpp-pro / test-automator / code-reviewer / knowledge-synthesizer / business-analyst）
- 本项目长版模板与仓库清单：资料库/15-Agent编程分工Prompt汇编.md（路径随项目，换项目忽略）

## 11. 工具：把四档变成命令

scripts/team.mjs（Node 18+）与 scripts/team.py（Python 3.8+）同构，参数一致，零依赖：

    node scripts/team.mjs --list                       # 看档位与 7 个 pack
    node scripts/team.mjs --tier standard --format ids # 输出角色 id，逗号分隔
    node scripts/team.mjs --tier release --format md   # 表格，贴进报告
    node scripts/team.mjs --tier full --format prompt --out team-prompt.md --brief brief.md
    node scripts/team.mjs --tier standard --emit out/  # 每角色一个 md + TEAM.md
    node scripts/team.mjs --lint                       # 改完 roles.md 必跑

- --format prompt 会把本档所有角色段落拼成一份可直接投喂 subagent 的文件；加 --brief 把任务 brief 接在末尾。
- --lint 校验：索引 15 行、id 与正文节标题一致、每个 pack 引用的角色存在、每个角色有 4 空格缩进的 prompt 块。
- 退出码：0 通过 / 1 失败（可接 CI）。

实测（A 级，2026-12-02）：lint 报 15 个身份 / 7 个 pack 一致；full 档 15 个角色 prompt 293-1705 字符；release 档 10 人；把 interface-owner 的标题编号删掉后 lint 退出码 1 并指出两处漂移。
