# 案例笔记：三个「qmake 成功、IDE 报错」的真实排查

三个案例来自同一个 Qt 多模块工程（Windows/MinGW + Linux）。已脱敏：不含项目名、路径、业务细节。

---

## 案例一：三重冒号写法被误删导致链接失败

### 现象

`View.pro` 里有三条 IDE「添加库」向导生成的链接行：

```qmake
win32:CONFIG(release, debug|release): LIBS += -L$$OUT_PWD/../LibA/release/ -lLibA
else:win32:CONFIG(debug, debug|release): LIBS += -L$$OUT_PWD/../LibA/debug/ -lLibA
else:unix: LIBS += -L$$OUT_PWD/../LibA/ -lLibA
```

判断它们「指向不存在的目录，纯属冗余」，删除。

### 结果

链接时报大量：

```
undefined reference to `__imp__ZN8XxxClass12ConfigParamsE...`
```

### 真因

**主 `LIBS` 列表里并没有 `-lLibA`**（只有 16 个模块，缺这一个）。那三行是 `LibA` 的唯一链接来源。该库是 DLL，`__imp__` 前缀正是需要导入库的表现。

### 教训

- `__imp__` 前缀 = 需要 DLL 导入库，不是静态库缺失
- **删任何一行前，先 `grep -n "\-l名字" *.pro` 确认别处有替代**
- 只看「列表长度」不够，要 grep 具体的 `-l` 名称
- 三重冒号本身确实会让 IDE 报 `Extra characters`，但**要改条件结构，不能删链接项**

### 正确改法

```qmake
win32 {
    CONFIG(debug, debug|release) {
        LIBS += -L$$MODULE_LIB_DIR -lLibA
    }
}
```

---

## 案例二：子项目目录多一层，导致 IDE 项目树全空

### 现象

`qmake` 成功、能构建，但 **Qt Creator 项目树只有根节点，17 个子项目全部不显示**。

### 排查过程

工程里有 18 个模块，其中 17 个是：

```
ModuleA/ModuleA.pro
ModuleB/ModuleB.pro
```

唯独新增的那个是：

```
libs/ModuleC/ModuleC.pro      ← 多了一层
```

为让它能构建，加了特例：

```qmake
ModuleC.subdir = $$PWD/libs/ModuleC
```

### 真因

**Qt Creator 的 pro 解析器处理不了 `.subdir` 指向的深层路径**，于是整个 SUBDIRS 结构解析失败，项目树只剩根节点。而 `qmake` 命令行完全宽容，一直显示「成功」。

### 连锁代价（每个都是独立故障）

| 加的特例 | 引发的故障 |
|---|---|
| `libs/` 多一层 | `qmake` 把路径算错一级，shadow build 下 `cd ../../libs/` 失败 |
| `.file` / `.subdir` 补救 | 生成双目标、目标名变成超长路径 |
| `DESTDIR` 与引用方查找错配 | 库编到 `lib/`、集成方去 `lib-debug/` 找 → 改了库行为不变 |
| `.subdir` 本身 | **IDE 项目树消失** |

### 正确做法

把目录移到与列表项同名的一层，**不加任何特例**：

```
ModuleC/ModuleC.pro
```

删掉 `.subdir`，同步改所有引用该路径的地方。用 `git mv` 迁移以保留重命名历史。

### 教训

**能靠「和别人长得一样」解决的，不要加特例。** 特例会引出只有它能触发的边界情况，一个接一个。

---

## 案例三：同工程内换行符不一致

### 现象

IDE 报 6 个错误，分布在两个 `.pro`：

```
fileA.pro:  Line 24  Excess closing brace
fileA.pro:  Line 47  Unexpected else
fileB.pro:  Line 22  Excess closing brace
fileB.pro:  Line 228 Unexpected else
```

但报错行全都是**注释行**，列号落在中文里。`qmake` 零错误。

### 排查

先做排除法，全干净：

| 检查项 | 结果 |
|---|---|
| BOM | 无 |
| 换行（报错文件） | **纯 LF** |
| 换行（正常文件） | **纯 CRLF** |
| 尾随空白 / TAB / 控制字符 | 0 |
| 全角 ASCII（U+FF01-FF5E） | 只在注释里 |
| GBK 双字节吞反斜杠 | 0 命中 |
| 花括号（非注释行） | 平衡 |

关键在换行对照：

| 文件 | 磁盘换行 | 是否报错 |
|---|---|---|
| 根 `.pro` | CRLF | 正常 |
| 新增库 `.pro` | CRLF | 正常 |
| **出问题的 `.pro`** | **LF** | **报错** |

### 真因

**同一工程内换行不一致。** 报错的那个 `.pro` 是 LF，其它全是 CRLF。

进一步查 git：

```bash
git check-attr text eol -- <file>       # → eol: crlf
git show HEAD:<file> | <统计字节>        # → blob 里是 LF
```

`.gitattributes` 声明 `*.pro text eol=crlf`，**但仓库 blob 里存的是 LF**。git 每次 checkout 会转成 CRLF，但被外部工具（脚本、编辑器）写成 LF 后就不再是 CRLF 了。

### 修复时的坑（我踩过）

第一次写转换脚本，用了字符级处理，**把注释里 `# ` 的空格吃掉了**（`# ⚠ 部署时` → `#部署时`），破坏了 13 行内容。

正确的字节级写法：

```python
raw = open(path, "rb").read()
norm = raw.replace(b"\r\n", b"\n")
out = norm.replace(b"\n", b"\r\n")
assert out.replace(b"\r\n", b"\n") == norm   # 断言：内容未变
open(path, "wb").write(out)
```

**只对 `\r` `\n` 做字节替换，不碰任何其它字节。**

### 教训

- 同工程内换行必须统一，这是最容易被忽略的一项
- 用文本模式（`open(..., "w")`、`io.open(..., newline=...)`）转换行会二次翻译，可能产生 `\r\r\n`
- **任何换行转换后都要断言「转回原格式后逐字节相等」**

---

## 案例四：因为「先猜报错来源」而漏诊（2026-12-04，本技能自身的一次事故）

### 现象

Qt Creator「问题」面板三条报错：

```
Excess closing brace.
Unexpected 'else'.
Excess closing brace.
```

同时 `qmake` 构建日志**零 error**、`View.exe` 链接成功、源码时间戳全部早于产物。

### 我当时的错误判断

看到报错文本，断定「这是 clang 代码模型的错，不是 qmake 的错，不该用 qmake-pro-diagnose」，**直接跳过本技能**，转去逐个文件数花括号。

用 `tr -cd '{' | wc -c` 数了全仓括号，发现三个文件不配平，其中两个是第三方库（`qcustomplot.h`、`Search.cpp`）的历史存量，只有 `BdFlowLib.cpp` 是近期改动——**但那个不配平是字符串里的字面量 `"}"` 造成的假阳性**（`lines.at(j) == QString::fromUtf8("}")`），源码本身完全正常。

于是「符号看着都正常」这个真正该警觉的信号被我用错了方向：我以为是 clang 误报，实际是**符号错位**。

### 真因

事后用二进制检索才发现判断错在哪：

```bash
grep -c "Excess closing brace" /c/Qt/.../bin/qmake.exe   → 1
grep -c "Unexpected 'else'"    /c/Qt/.../bin/qmake.exe   → 1
```

**这两条字符串就在 `qmake.exe` 里**，是 qmake 解析 `.pro` 的原生报错。跑本技能脚本后一次命中：

| 文件 | CRLF | 孤立LF | 判定 |
|---|---|---|---|
| `View/View.pro` | 0 | **314** | 纯 LF，报错 |
| `WBand/WBand.pro` | 0 | **57** | 纯 LF，报错 |
| 其余 23 个 `.pro` | 全 CRLF | 0 | 正常 |

`git ls-files --eol` 确认 `w/lf` 而 `attr/text eol=crlf`——工作区被外部工具写成 LF 后没重新 checkout。与案例三完全同型。

### 教训（已写进 SKILL.md）

1. **判据要选形态，不要选来源。** 「这错是谁报的」需要猜解析器实现，猜错就漏诊；「这个符号看着对不对」一眼可观测。
2. **「符号上下看着没问题」恰恰是要跑脚本的信号，不是排除脚本的理由。** 符号合法而报错，说明是字节层面被切错位——那正是本脚本的检测范围。
3. **不要在 `.cpp` 里手动数括号来替代脚本。** 字符串字面量里的 `"{"` `"}"` 会制造假阳性，我因此浪费了一整轮。
4. 顺带发现：`0332c61` 提交信息写「统一换行为 CRLF」，实际只改了 2 个文件的内容，**换行并没有真正统一**（`View.pro` 至今仍是 LF）。**提交信息会骗人，`git ls-files --eol` 不会。**

---

## 贯穿三个案例的通用教训

### 1. 「qmake 零错误」是无效判据

曾用一个故意写错的 `.pro` 测试：里面既有三重冒号又有语法垃圾，`qmake` 返回 `EXIT=0`，一声不吭。

**先证明检测手段能抓到已知错误，再用它判定文件干净。** 这一步不做，后续所有「验证通过」都是空的。

### 2. 改动面失控是最贵的错误

一次只想「加一个库」，结果顺手改了三处：

- `SUBDIRS` 和依赖列表的续行格式改成单行
- 删掉了一段「未参与构建的模块」注释
- 改写了三条链接行

然后项目树消失了。**根本无法判断是哪一处引起的**，只能全部回退重来。

后来用户建议「先还原到旧版再从旧版做增量」，回到最后已知可用版本，只加 2 行，问题立刻解决。

**先还原，再增量。`git diff` 确认差异只有预期的那几行。**

### 3. 测试位置会改变结论

在临时目录（工程外）`qmake` 某个 `.pro`，发现 `-lLibA` 消失，一度以为改坏了。

做了对照实验才发现：**旧版 `.pro` 在同样位置也是 0 引用**。原因是那三行用 `$$OUT_PWD/../LibA/`，只在「构建目录与源码同层」时成立。

**测 `.pro` 要在真实构建目录。** 换位置测出来的结果没有可比性。

### 4. 「Permission denied」不是配置错误

链接报 `cannot open output file xxx.exe: Permission denied`，第一反应是配置问题。

实际是 **exe 正被自己启动的实例占用**。构建前先关掉运行中的程序。

### 5. 凭什么证据可以宣布"修好了"

- 「编译通过 + 进程不崩」**不能**证明新代码生效
- 必须查 `nm` 符号 + 文件时间戳，两者对不上就是没部署
- 「qmake 成功」**不能**证明 IDE 里没问题
- 只有「在 IDE 里重新打开、报错消失、项目树完整」才算数

### 6. 无法复现时怎么说

有一次 IDE 报错，但无论怎么查，文件在字节层面都干净，`qmake` 也正常。

正确做法是如实列出：

- 已查实的（逐项给数值）
- 无法复现的（明确说「我没能复现」）
- 下一步操作（谁做什么、看什么现象）

**不要**用「应该是缓存问题，你重启一下」搪塞。如果真是缓存，也应该给出可验证的操作步骤和预期现象。
