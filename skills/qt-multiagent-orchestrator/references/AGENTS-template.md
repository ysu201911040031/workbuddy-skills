# AGENTS.md · Qt 项目多 Agent 契约（模板）

> 复制到你 Qt 项目根目录，按实际改路径。所有 Agent（DSH / deepagents / OpenHands）共读这一份。

## 1. 项目事实
- 构建：Qt 5.12.12 + mingw73_64，qmake 工程
  ```text
  qmake = C:\Qt\Qt5.12.12\5.12.12\mingw73_64\bin\qmake.exe
  make  = C:\Qt\Qt5.12.12\Tools\mingw730_64\bin\mingw32-make.exe
  ```
- 构建产物只进 `build/`，不许提交；源码目录树见 §3。

## 2. 写作用域（硬约束，违反即回滚）
| Agent | 可写目录 | 只读 |
|---|---|---|
| architect | 无（只分析） | 全部 |
| core | `core/` | 全部 |
| ui | `ui/` | 全部 |
| test | `tests/` | 全部 |

## 3. 目录契约
```text
core/     业务与算法，不含任何 QWidget / QML
ui/       窗口、控件、.ui/.qml，只调用 core 的公开接口
tests/    Qt Test 或脚本，覆盖验收点
resources/ 图片/图标/qrc
build/    构建输出（不入库）
```

## 4. 接口冻结（派发前必须完成）
- 信号槽签名、`Q_PROPERTY`、core 的公开类方法签名一次写清，写进 `docs/interface.md`。
- 任何 Agent 想改接口 → 先提出来，由 architect 统一改，不允许各自改。

## 5. 验收（缺一不可）
0. 环境先设好（本机实测必需）：
   ```bat
   set "TMP=%CD%\.tmp" & set "TEMP=%CD%\.tmp"
   set "SHELL=cmd.exe"
   set "QT_QPA_PLATFORM=offscreen"
   set "PATH=C:\Qt\Qt5.12.12\5.12.12\mingw73_64\bin;C:\Qt\Qt5.12.12\Tools\mingw730_64\bin;C:\Windows\system32;C:\Windows"
   ```
1. `qmake && mingw32-make` 退出码 0。
2. `tests/` 里至少一个用例能跑，输出贴真实日志。
3. `git diff` 只包含允许目录的改动。

## 6. 给 Agent 的话
- 不要猜路径：先用 `list_files` 看清结构。
- 不要伪造命令输出：命令没跑就说没跑。
- 一次只改一个模块，改完立刻构建。
