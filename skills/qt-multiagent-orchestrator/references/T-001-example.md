# DEMO-T-001：按钮槽日志合规（§2.10 + §2.3）

role: architect（只读，不改文件、不构建）
创建：2026-12-02 ｜ 依据：项目 AGENTS.md §2.3 / §2.10、Agent 团队编排 §5

## goal
按 AGENTS.md §2.10（按钮必留日志：槽首行入参、末行结果）与 §2.3（写寄存器必须查返回值并落日志），审查两个文件的按钮槽，产出可直接派给 implementer 的改动清单。

## allowed_paths（只读）
- DemoApp/DemoApp/View/ModuleA/ModuleAForm.cpp
- DemoApp/DemoApp/View/ModuleA/SettingsForm.cpp
- AGENTS.md（必要时）

## forbidden
- 其他目录遍历、构建、运行、任何写操作
- 项目工作文档/协议/（§2.11 只读）
- Bin* / 产物 / *.zip

## context（已由主控勘察，不要重探）
- 两文件分别 790 行与约 300 行；皆为 QWidget 表单，槽以 `on_btnXxx_clicked` 命名
- 已知三套日志前缀并存：`[Button] `、`按钮操作: `、`按钮操作: `+__FUNCTION__

## acceptance
```text
1) 输出逐槽表：文件:行号 + R1(首行日志) / R2(末行结果) / R3(注释掉) 三档判定
2) 每处违规给出最小改动（只动 .cpp 函数体，不改 .h / .pro）
3) 给出机器可判定的验收命令（grep 计数 + checks/verify-rules.sh）
```

## evidence_required
命令 + 关键输出 + 涉及的 文件:行号 清单

## rollback
本任务只读，无改动；若后续 implementer 执行，回滚：`git -C DemoApp/DemoApp checkout -- <file>`

## open_questions
1. 统一用哪套日志前缀（建议 `按钮操作: ` + `结果: `）
2. `slotRegisterRead/Write` 触发按钮槽时是否需要按调用来源区分
