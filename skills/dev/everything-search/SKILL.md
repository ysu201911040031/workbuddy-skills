---
name: everything-search
tags: windows,filesystem,search
category: dev
description: 使用本机 Everything 索引秒级搜索本地文件。当用户要按文件名/扩展名/大小/修改时间查找本机文件、找最近改动的文件、找最大的文件、统计某类文件数量，或提到"Everything""全盘搜索""本地文件搜索"时使用。支持 Windows 全盘检索。
---

# Everything 本地文件搜索

基于本机 Everything 的索引做**秒级**全盘文件检索。通过 voidtools 官方的 `es.exe` 命令行接口读索引，**不需要**开启 Everything 的 HTTP Server。

## 何时使用

用户提到以下意图时启用本 skill：

- 按名字/关键词找文件（"帮我找找那个 xxx"）
- 按扩展名/类型找文件（"找一下所有 psd 文件"）
- 找最近修改的文件（"最近三天改过的文档"）
- 找占空间的大文件（"哪个文件最大""清理磁盘"）
- 统计某类文件数量（"有多少个 pdf"）
- 明确提到 Everything、全盘搜索、本地文件检索

## 先决条件

本机需安装并运行 **Everything**（voidtools 出品），并准备 `es.exe` 命令行工具——它随
[Everything 命令行接口](https://www.voidtools.com/downloads/#cli) 单独发布，解压后得到一个
`es.exe`，放到 PATH 里、放进 `scripts/` 目录、或用 `.config.json` 指定路径三者皆可。

判断是否就绪：

```bash
python <skill_dir>/scripts/everything_cli.py doctor
```

若 `channels` 数组非空即可用。若为空，按上面的顺序补一个 `es.exe`，或开启 Everything 的 HTTP Server 走回退通道。

## 核心用法

所有命令统一通过 `scripts/everything_cli.py` 调用（路径按 skill 实际位置替换）：

```bash
SKILL=~/.workbuddy/skills/everything-search
```

### 1. 通用搜索 `search`

```bash
python $SKILL/scripts/everything_cli.py search "关键词" [选项]
```

常用选项：

| 选项 | 说明 | 示例 |
|---|---|---|
| `--path` / `-p` | 限定目录 | `--path "D:\projects"` |
| `--ext` / `-e` | 扩展名过滤，逗号分隔 | `--ext pdf,docx` |
| `--size` | 大小过滤 | `--size ">100mb"` |
| `--sort` / `-s` | 排序：name/path/size/date-modified/date-created | `--sort size` |
| `--max` / `-m` | 最多返回条数（默认 100） | `--max 20` |
| `--json` | 输出 JSON（含 path/size/mtime） | |
| `--names-only` | 只输出路径 | |

示例：

```bash
# 找所有 markdown
python $SKILL/scripts/everything_cli.py search "*.md" --max 20

# 在某目录找 pdf/docx
python $SKILL/scripts/everything_cli.py search "报告" --path "D:\docs" --ext pdf,docx

# 找大文件（>1GB）
python $SKILL/scripts/everything_cli.py search "*" --size ">1gb" --sort size --max 10
```

> **关键词匹配规则**：es.exe 默认是**不区分大小写的子串匹配**。搜 `readme` 就能命中 `README.md`、`readme.txt` 等，**不要把关键词写成 `*readme*`**（星号会被当字面量）。只有需要精确扩展名匹配时才用 `*.ext` 形式。

### 2. 最近修改 `recent`

```bash
python $SKILL/scripts/everything_cli.py recent --days 7 --ext docx --max 30
```

按修改时间倒序返回最近 N 天的文件（日期过滤在脚本内完成，结果准确）。

### 3. 最大文件 `biggest`

```bash
python $SKILL/scripts/everything_cli.py biggest --path "C:\Users" --max 20
```

按文件大小倒序返回，用于磁盘占用分析。

### 4. 统计数量 `count`

```bash
python $SKILL/scripts/everything_cli.py count "*.mp4"
# 输出：{"query": "*.mp4", "count": 1234}
```

### 5. 环境诊断 `doctor`

```bash
python $SKILL/scripts/everything_cli.py doctor
```

输出 Everything 安装目录、es.exe 路径、可用通道。

## 双通道机制

脚本按以下优先级自动选择：

1. **es.exe 通道**（默认）：调用 `es.exe`，直接读 Everything 内存索引，快且无需网络端口。
   查找顺序为 `.config.json` 的 `es_path` → 本 skill 的 `scripts/es.exe` → 常见安装目录 → 系统 PATH。
2. **HTTP 通道**（回退）：本机 es.exe 不可用时，尝试连接 Everything HTTP Server（默认探测 80/8080/8081/8888）。

推荐把 `es.exe` 放进 `scripts/` 目录，一次配置长期可用。HTTP 通道仅作兜底。

## 已知限制

- **仅支持 Windows**（Everything 本身是 Windows 软件）。
- es.exe 1.1.0.38 的 `dm:` 日期过滤器与 `ext:` 组合会失效，因此本 skill 的日期过滤在 Python 侧完成。
- 搜索结果基于 Everything 索引，刚创建/删除的文件可能有短暂延迟。
- 部分结果可能显示 `[-  -]`（文件已不在磁盘但索引未更新），属正常现象。

## 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `未检测到可用通道` | 没找到 es.exe 或 Everything 未运行 | 启动 Everything；把 `es.exe` 放到 `scripts/` 或 PATH；或 `doctor` 查看详情 |
| 中文文件名乱码 | 终端编码 | 脚本已强制 UTF-8，管道中通常正常；文件里加 `--json` 更稳 |
| 结果为空但文件确实存在 | 该路径未被 Everything 索引 | 检查 Everything 的"索引"设置是否排除了该盘 |
| 搜索超时 | 索引过大或磁盘繁忙 | 加 `--max` 限制条数，或缩小 `--path` 范围 |

## 配置覆盖（可选）

在 `scripts/.config.json` 中可自定义：

```json
{
  "es_path": "D:\\path\\to\\es.exe",
  "http_port": 8080
}
```

不配置时全部走自动探测。
