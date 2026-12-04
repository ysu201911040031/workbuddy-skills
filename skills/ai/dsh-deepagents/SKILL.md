---
name: dsh-deepagents
tags: agents,dsh,automation
category: ai
description: 用 deepagents 当大脑、DSH 当手，做自动任务开发。当用户要把一个目标（改功能、修 bug、批量界面核对）拆成多片自动派给 DSH 并回收结果、要「自动指挥 DSH 干活」「让 agent 自己派单盯单验收」「deepagents 接 DSH」时使用。也用于体检这条链路（解释器 / 跳板 / 会话）。注意：它只投递到用户指定的既有会话，绝不新开对话。
---

# deepagents × DSH 自动派单

## 三行摘要

1. **分工**：deepagents 负责拆解、派单、判合格、出返工单；DSH 负责真正改代码。
   WorkBuddy 只下目标、看汇总。**没有任何一环会自己改仓库**。
2. **两个解释器，不能合并**：deepagents 在 py3.11 venv，DSH 工具链必须 py3.14
   （`compression.zstd` 读事件流，3.11 下**静默返回空**）。靠子进程桥接。
3. **必须显式给 `--session`**。缺了就拒绝执行，不猜、不按 mtime 找。

## 什么时候用

- 一个目标能拆成 2–3 个互不依赖的改动单元，想让它自动跑完
- 需要「派单 → 读结果 → 判合格 → 返工」这个闭环，而不是一问一答
- 想先看拆解方案再决定要不要真派（用 `--dry`）

**不要**用它做：单文件小改动（直接派一条更省）、需要人手点界面（那是 `dsh-parallel` 的活）。

## 用法

```bash
PY="<VENV_DIR>/Scripts/python.exe"
SK="<HOME>/.workbuddy/skills/dsh-deepagents/scripts"

# 1) 体检（不调模型、不花钱）
"$PY" "$SK/orchestrator.py" --check

# 2) 只拆解不派单（安全，先看它想怎么切）
"$PY" "$SK/orchestrator.py" --task "目标..." --session <id> --dry

# 3) 真跑：拆片 -> 派单 -> 验收 -> 返工（最多一次）
"$PY" "$SK/orchestrator.py" --task "目标..." --session <id> --repo <PROJECT_ROOT>

# 4) 单独用桥（不经过 deepagents，省一层模型费用）
"$PY314" "$SK/dsh_bridge.py" check
"$PY314" "$SK/dsh_bridge.py" dispatch --tasks t.txt --session <id> --dry-run
"$PY314" "$SK/dsh_bridge.py" read --session <id> --turn 12
```

`PY314 = <HOME>/.workbuddy/binaries/python/versions/3.14.3/python.exe`

## 架构与为什么这样切

```
WorkBuddy（下目标、看汇总）
  └─ orchestrator.py            py3.11 + deepagents   ← 大脑
       ├─ environment_check / probe_repo / list_sessions   （只读）
       ├─ dispatch_to_dsh  ──┐  （唯一有副作用的工具）
       ├─ read_dsh_turn    ──┤
       └─ write_note       ──┘  只能写 runs/
                 │ subprocess（3.11 → 3.14）
                 ▼
       dsh_bridge.py           py3.14
                 │
                 ▼
       dsh_fanout.py → dsh_lane.py → CDP → Edge(独立 profile) → DSH 会话
```

**为什么大脑不直接改代码**：用户的既定分工是「WorkBuddy 指挥，DSH 动手」。
把写权限收在 DSH 一侧，才能保证每一笔改动都有它的提交与台账。

**为什么派单工具不给子代理**：`planner` 只拿只读工具。派单权集中在指挥手里，
否则子代理会各自往同一会话塞任务，轮次互相踩。

## 纪律（写进代码，不靠记性）

| 纪律 | 落地位置 |
|---|---|
| 不新开会话 | `orchestrator` / `bridge` 都强制 `--session`，缺则 exit=5 |
| 不按 mtime 认会话 | `list_sessions` 只用于**人看**，不参与自动选择 |
| 不重派 | 指纹没命中判失败交人工（复用 `dsh_fanout` 原有逻辑） |
| 不编造结果 | 提示词明令「只看 dispatch_to_dsh 的真实返回」 |
| 不越界写 | deepagents 自带 write 全 deny；`write_note` 限 `runs/` |

## 踩过的坑

1. **不要 `import dsh_lane`**。3.11 下 import 不报错，但读事件流返回空，
   表现为「永远读不到结果」，看起来一切正常。必须子进程 + 3.14。
2. **回环请求不能被代理劫持**。本机 `HTTP_PROXY=127.0.0.1:49322`，
   `NO_PROXY` 不生效，必须 `ProxyHandler({})` 或从子进程环境里删掉代理变量。
3. **必须强制 UTF-8**。控制台 GBK，中文输出乱码进模型上下文会被误判。
4. **`# ` 是分片边界**。派单正文里再出现 `# ` 开头的行会被切成两片。
5. **派单正文缺两句会翻车**：缺「先报方案等我确认」DSH 直接改代码；
   缺「缺证据算未完成」它拿「应该没问题」交差。
6. **结果文件是固定路径**，多次派单会覆盖。归属判定**必须靠指纹**，
   不能用 mtime —— 另一个进程同时派单时，它写的结果也会让 mtime 变化。
7. **`dsh_fanout.py` 没有用 `dsh_lock`**（只有 `dsh_approve.py` 用了）。
   两个流程同时派单会抢 `profiles/lane0-*`、抢 9333 起的 CDP 端口、
   写同一个 `results/results.json`。实测症状：连续生成 `lane0-a1-173053`
   / `173128` / `173330` 三个 profile，空转 6 分钟，一条都没派进去。
   → `dsh_bridge.py` 自己加 `session` + `fanout` 两把租约锁，拿不到就 exit=8。
8. **`PYTHONUTF8` 只能写 `0` 或 `1`**。写成 `"utf-8"` 会让子进程在
   预初始化阶段 `Fatal Python error` 直接退出，表现是「子进程一行输出都没有」。
9. **跳板 401 是正常的**。它给未带 Cookie 的请求回 401 说明服务活着；
   只把「连不上」当死。拿 200 当判据会永远报「跳板不通」。

## 退出码

| 码 | 含义 | 该怎么办 |
|---|---|---|
| 0 | 成功 | — |
| 2 | 任务清单不存在 / 缺 `--task` | 检查路径 |
| 5 | 缺 `--session`（纪律闸门） | 显式指定目标会话 |
| 7 | 会话匹配到但结果文件没更新 | 查 `fanout.log` |
| 8 | 锁忙（有别的流程在派单） | 等它跑完，或调大 `--lock-wait` |
| 9 | **归属判定失败**（单子没进去） | 查 `runs/<ts>/match.json` 里的实际 prompt |

## 已知遗留

- **孤儿 Edge 进程会锁住 profile**：`Stop-Process` 掉派单进程后，它起的 `msedge`
  不跟着退，下次复用同 profile 起不来（症状同坑 7）。清理办法：
  `Get-CimInstance Win32_Process -Filter "Name='msedge.exe'"` 找 `--user-data-dir`
  指向 `dsh-parallel\profiles\` 的，连子进程一起杀。
- `dsh_fanout.py` 仍可能被**别的流程**（不经本 skill）直接调用，从而绕过这两把锁。
  本 skill 只能保证自己不并发；要彻底解决得给 `dsh_fanout.py` 本身加锁——
  那属于 `dsh-parallel` 的改动，需另行授权。

## 产出位置

```
~/.workbuddy/skills/dsh-deepagents/
  scripts/{SKILL.md 同级}  orchestrator.py / dsh_bridge.py / config.json
  runs/<时间戳>/           tasks.txt（派单快照）/ results.json / raw/ / fanout.log
  runs/run-<时间戳>.md     本次汇总
```

换机器或换项目只改 `scripts/config.json`。
