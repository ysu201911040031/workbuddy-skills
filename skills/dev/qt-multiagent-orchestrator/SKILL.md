---
name: qt-multiagent-orchestrator
tags: qt,cpp,qmake,agents
category: dev
description: 用 deepagents 在 Qt/qmake 项目上跑多 Agent 协同（architect 只读派活 + core/ui/test 写作用域隔离 + 构建/checks 双闸门），支持项目 JSON 配置（build_dir/verify_cmd/ignore/role_map）。当用户要求「Qt 项目多 Agent 开发」「按模块分给几个 agent」「deepagents 编排 Qt 工程」「DEMO 多代理」或需要带构建闸门的 agent 流水线时使用。
---

# Qt 多 Agent 编排（deepagents）

用 **deepagents 0.7.43 + LangChain ChatOpenAI** 在 Qt 项目上做 orchestrator-worker：主 agent 只读做契约与派活，三个子 agent 各有工具边界与写作用域，最后跑构建与规则校验当闸门。模型可指向任意 OpenAI 兼容端点（本机默认火山方舟 `deepseek-v4-1-flash-261017`）。

## 什么时候用
- Qt/qmake 工程（含 subdirs 多模块）要**并行改多个模块**，且改动可分别验收。
- 需要一个**只读架构 agent** 先冻结接口，避免各 agent 各自改签名。
- 需要**机器可判定的闸门**：编译退出码 / `checks/*.sh`。

不适用：单文件小改（<5 文件直接自己做）、需要强一致中间态的任务（串行更省）。

## 三条硬规矩
1. **任务必须收窄**：给文件清单 + 最多 N 次工具调用 + 可判定的验收命令。实测：宽任务在 3.8 GB 仓库上 10 分钟无输出；收窄到 2 个文件后 90 秒出结果。
2. **写作用域互斥**：`role_map` 里的路径是硬的（脚本里按前缀校验），同文件不允许多人写。
3. **只认证据**：交付必须有构建退出码或 checks 输出；agent 自述"已完成"不算。

## 首次准备
```powershell
cd <技能目录>\scripts
powershell -ExecutionPolicy Bypass -File setup.ps1      # 建 .venv 并装 deepagents + langchain-openai
$env:ARK_API_KEY="..."                                  # 或让脚本从 ~/.dsh/.credentials.yaml 读
.venv\Scripts\python.exe check_env.py                  # 依赖 / 模型连通 / Qt 工具链 / API 签名
```

## 跑
```powershell
# 项目配置放 projects/<name>.json，参照 projects/demo.json
.venv\Scripts\python.exe agents.py --config projects\demo.json --task "<具体任务>" --dry     # 只读勘察
.venv\Scripts\python.exe agents.py --config projects\demo.json --task "<具体任务>" --no-gate # 派活不构建
.venv\Scripts\python.exe agents.py --config projects\demo.json --task "<具体任务>"          # 派活 + 闸门
```

配置字段：`project` / `build_dir` / `build_cmd` / `verify_cmd` / `ignore` / `role_map` / `extra_prompt`。
`role_map` 支持数组（一个角色多个可写目录），`null` = 只读。

## 角色
| 角色 | 工具 | 写作用域 | 产出 |
|---|---|---|---|
| architect（主 agent） | list/read/run_shell | 无（`permissions` 里 deny write） | 接口契约、改动清单、派活 |
| core / ui / test（subagents） | list/read/run_shell/write_file | 各自 `role_map` | 白名单内 diff + 自证 |

deepagents 的 subagents 是 TypedDict：`{name, description, system_prompt, tools, model}`；主 agent 用 `task` 工具派活。

## 坑（全部踩过）
| 现象 | 真因 | 做法 |
|---|---|---|
| g++ `Cannot create temporary file` | Temp 无写权限 | `TMP/TEMP` 指到项目 `.tmp`（脚本已做） |
| make 崩 `NtCreateDirectoryObject 0xC0000022` | PATH 里 Git 的 `sh.exe` | `SHELL=cmd.exe` + PATH 收缩到 Qt/Windows |
| `WinError 5` 建 `.tmp` 失败 | Windows 并发建目录 | try/except 兜底；失败重跑一次 |
| 子目录跑 qmake 生成 Makefile | agent 乱跑构建 | 只在 `build_dir` 构建，脚本拒绝子目录 qmake |
| 中文目录 moc 警告 | 路径编码 | 无害；Makefile 用相对路径 |
| 3.8 GB 仓库探索 10 分钟没输出 | 没给文件清单 | 收窄任务 + 限制工具调用次数 |
| result 解码崩 `UnicodeDecodeError: gbk` | Windows 默认编码 | `subprocess(..., encoding="utf-8", errors="replace")` |
| 直接 `skill_manage create` 找不到技能 | 只写 pending 队列 | 把 `SKILL.md` 放进 `~/.dsh/skills/<name>/` |

## 验收
1. `check_env.py` 输出 `RESULT: OK`（含模型回复）。
2. `agents.py --dry` 在 2–3 分钟内给出契约（否则任务没收窄）。
3. 真跑后：构建退出码 0 + `verify_cmd` 退出码 0。

## 参考
- `references/AGENTS-template.md`：项目契约模板（目录、写作用域、接口冻结、验收命令）
- `references/T-001-example.md`：收窄任务卡样例（DEMO 真实任务）
- `projects/demo.json`：真实项目配置样例（21 模块 subdirs + checks 闸门）
