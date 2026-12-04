# 新增或修改 Skill

本仓库的核心约定只有一条：**分类落在目录上，目录名必须和元数据一致。**
其余都是为了守住这一条。

## 一、目录与命名

```
skills/<category>/<skill-name>/
├── SKILL.md            必需，唯一入口
├── references/         可选，长文档、条款、案例
└── scripts/            可选，可执行脚本
```

| 项 | 规则 |
|---|---|
| `<category>` | 只能是 `dev` `ai` `work` `design` `life` `manage` |
| `<skill-name>` | 小写 + 连字符，如 `qmake-pro-diagnose` |
| 三者一致 | 目录名 == frontmatter `name` == 人们口头叫的名字 |

### 怎么选类别

选**最终产出是什么**，不是选它用了什么技术。

| 场景 | 类别 | 理由 |
|---|---|---|
| Qt 工程多 Agent 协同 | `dev` | 交付物是代码改动 |
| 多 Agent 任务切分方法论 | `ai` | 交付物是 agent 的组织方式，不绑定语言 |
| 公文排版体检 | `work` | 交付物是一份 .docx |
| 技术方案 / 调研报告写作 | `work` | 交付物是一份给人读的文档 |
| 数据报表与图表生成 | `work` | 交付物是报表文件 |
| 报销流程自动化 | 不进本仓库 | 涉及公司业务系统，不上传 |

拿不准就问一句：**这个 skill 跑完，产出的是一个文件，还是一次操作？**
产出文件、且是给人读的 → `work`。产出代码或构建结果 → `dev`。

`work` 的边界要收紧：不能因为「跟工作有关」就放进来，那太宽，会把什么都装进去。
判据是**有没有一份交付物文件**（docx / xlsx / pdf / pptx / md 报告）。

技术栈不塞进类别，写进 `tags`。`qt` `cpp` `ui` 都是 tag，不是类别 ——
否则会出现「一个 Qt + UI 的 skill 该放哪」这种无解的争论。

## 二、SKILL.md 的 frontmatter

```yaml
---
name: qmake-pro-diagnose
category: dev
tags: qt,qmake,cpp,debug
description: >-
  诊断 .pro/.pri 工程文件在 Qt Creator 里报语法错误而 qmake 命令行却成功的矛盾现象。
  当出现「IDE 报错但能编译」「qmake 成功但项目树空」时使用。
---
```

| 字段 | 必需 | 要求 |
|---|---|---|
| `name` | 是 | 与目录名完全一致 |
| `category` | 是 | 与所在类别目录一致，用 `tag_skill.py` 自动写，别手敲 |
| `tags` | 是 | 逗号分隔，3–6 个，用来交叉检索 |
| `description` | 是 | **写触发场景，不写功能概述** |

### description 是唯一的加载依据

宿主靠它判断「这次要不要用这个 skill」。写成功能介绍等于没写。

```yaml
# ✗ 没用：只是复述名字
description: 一个用于诊断 qmake 工程文件的技能。

# ✓ 有用：给出可识别的症状
description: 诊断 .pro/.pri 在 Qt Creator 报语法错误而 qmake 命令行却成功的矛盾现象。
  当出现「IDE 报错但能编译」「qmake 成功但项目树空」「改了 .pro 后 IDE 行为异常」时使用。
```

## 三、打标与自检

```bash
# 单个：类别由目录自动推导，只需给 tags
python tooling/tag_skill.py dev/your-skill-name --tags qt,cpp,debug

# 批量：按 tooling/taxonomy.json 全量刷一遍
python tooling/tag_skill.py --all

# 必须 0 错误
python tooling/check.py
```

`check.py` 拦这些：

1. 类别目录非法（`skills/random/`）
2. `name` / `category` 与目录不一致
3. 缺 `name` / `description` / `category` / `tags`
4. 缺 `SKILL.md`
5. 提交了 `.venv` / `__pycache__` / `*.pyc` / `*.exe` / 日志 / 压缩包
6. 单文件超过 2 MB
7. **脱敏问题**：本机用户目录、密钥形态、手机号、裸 UUID

## 四、脱敏（公开仓库必须过）

会被拦的：

| 类型 | 例 | 改成 |
|---|---|---|
| 本机用户目录 | `C:\Users\alice\proj` | `<HOME>/proj` |
| Linux 家目录 | `/home/alice/proj` | `<HOME>/proj` |
| 密钥 | `ghp_xxxx…` | 删掉，改用环境变量 |
| 手机号 | `13812345678` | `<phone>` |
| 裸 UUID | `550e8400-e29b-…` | `<uuid>` |

**不会**被拦、也**不该**改的：`127.0.0.1`、公开云厂商端点、Qt 官方安装路径、
Windows 系统目录、公开的 GB 国标编号。

脱敏的目的是「不能反推出具体的人和组织」，不是「把所有专有名词都抹掉」。
过度脱敏会让文档失去可操作性 —— 一个跑不起来的 skill 没有价值。

**公司名、内网域名、真实客户名、产品实拍截图，一律不进仓库。** 这类不是正则能全拦的，
提交前自己看一眼。

## 五、提交

```bash
python tooling/check.py                 # 0 错误
git add skills/<category>/<name>
git commit -m "feat(dev): add qmake-pro-diagnose"
```

提交信息用 `feat|fix|docs|chore(<category>): 摘要`。

CI 会跑同一套检查。**故意绕过 CI 不叫效率，叫把问题留给下一个读的人。**

## 六、改已有 skill

- 只改 `SKILL.md` 的正文，不影响分类，直接提交。
- 改 `tags` 或搬类别，记得同步 `tooling/taxonomy.json`，否则下次 `--all` 会刷回旧值。
- 带 `SHA256SUMS` 的 skill 改完要重建，否则 CI 红：

```bash
cd skills/<category>/<name>
python -c "
import hashlib, os
files = sorted(os.path.relpath(os.path.join(r, f), '.')
               for r, d, fs in os.walk('.') for f in fs if f != 'SHA256SUMS')
lines = ['# SHA256SUMS']
for n in files:
    n = n.replace('\\\\', '/')
    lines.append('%s  %s' % (hashlib.sha256(open(n, 'rb').read()).hexdigest(), n))
open('SHA256SUMS', 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')
"
sha256sum -c SHA256SUMS
```

别用 `find ... | xargs sha256sum`：本机实测会报 `xargs: environment is too large for exec`，
而它**退出码不一定是非 0**，生成的空文件看起来像成功了。这种「假通过」比报错更危险。
