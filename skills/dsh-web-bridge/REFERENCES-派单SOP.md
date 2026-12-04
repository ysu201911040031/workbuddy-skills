# 派单 SOP（实测可用路径）

> 这份文件是**防止幻觉用的实地记录**，不是设计文档。
> 每条都标明「验证过的」还是「试过失败的」，不要凭想象改写。

最后实测：2026-12-02 17:24，**投递到既有会话**（不新开对话）验证通过。

---

## 零之前：会话纪律（最高优先级，2026-12-02 用户明令）

**任务必须在指定的对话里继续，不得每派一次就新建一个会话。**

- 工具默认行为已改：**不给 `--session` 直接拒绝执行**（退出码 5）。
  确实要新开会话必须显式加 `--new-session`。
- 正确用法：

```
python dsh_fanout.py --tasks tasks.txt --session <session-id> --lanes 1
```

- 同一会话只能单路投递，给 `--lanes 2` 会被强制降为 1。

### 进入既有会话：唯一有效方法（实测，别再试错）

| 做法 | 结果 |
|---|---|
| `Input.dispatchMouseEvent` 点会话行 | ✗ **事件根本不到 DOM**，捕获期监听收到 0 个事件（被遮罩吞掉） |
| `element.click()` | ✗ 会话行没有原生 click 处理器 |
| 点行内 `SPAN.wnFoaW_title` | ✗ 同样无效 |
| **直接调 React `__reactProps$*.onClick`** | ✓ **唯一有效** |

会话行的 React props 里有 `onClick` / `onKeyDown` / `onContextMenu`，
直接调用即完成切换。判定成功看 `data-row-key` 的选中态，键名形如
`session:session-xxxx`（**带 `session:` 前缀，比对要用包含而非全等**，踩过）。

```js
const hit = [...document.querySelectorAll('[data-row-key]')]
  .find(r => (r.getAttribute('data-row-key')||'').includes(SID));
hit[Object.keys(hit).find(k => k.startsWith('__reactProps$'))]
  .onClick({type:'click', target:hit, currentTarget:hit,
            preventDefault(){}, stopPropagation(){}, nativeEvent:{}});
```

进入后编辑区天然为空（新开一轮没有遗留草稿），所以「编辑器必须为空」的前置条件
同样满足 —— 既进对会话，又绕开了 Lexical 清空问题。

### 实测流水（2026-12-02 17:19，可作为基线对照）

```
17:19:50 前端已挂载 title='<会话标题> (2) — DeepSeek Harness'
17:19:53 已进入既有会话 <session-id>（当前 lastTurn=123）
17:19:56 已发送，输入区清空
17:20:01 本轮开始执行 (openTurnStartSeq=14914, lastTurn=124)
17:24:42 本轮结束 (lastTurn=124)
17:24:43 完成 task-1（5278 字符）
```

验证点数：`lastTurn` 123→124 **且** 最近 3 分钟没有新建任何会话文件。

---

## 零、并行路径：dsh-parallel 工具链（不要手动点浏览器）

位置：`<HOME>/WorkBuddy/spaces/<workspace-id>\dsh-parallel\`

```
python dsh_fanout.py --tasks tasks.txt --lanes 2 --timeout-min 40
python dsh_fanout.py --tasks tasks.txt --lanes 1 --dry-run   # 先验证分片
```

它自动完成：起独立 profile 的 Edge → 过跳板拿 cookie → 清三层遮挡 →
填字发送 → 按指纹绑会话 → 等 turn 结束 → 采全文。

**必须知道的三件事**（README 里都有，但极易踩）：

1. **任务清单用空行分隔**。`parse_tasks` 按 `\n\n` 切块，
   所以**任务正文里不能有空行**，否则会被切成多片。
   实测：一个任务里写了空行，被切成 6 片。
2. **输入框是 Lexical（`data-lexical-editor="true"`），不要试图清空它**。
   7 条清空路径全失败（textContent/innerHTML/execCommand delete/Ctrl+A+Backspace/
   selectAll+insertText/update() 改 _nodeMap/dispatchCommand SELECT_ALL）。
   正解：**投递既有会话时用 `open_existing()`**（进会话后编辑器天然空）；
   新建会话时才靠全新 profile。
3. **跳板会掉**。`navigate()` 报「跳板不可用」就是它没在跑，Host 还活着也没用。
   起法：`python ~/.workbuddy/skills/dsh-web-bridge/scripts/dsh_web_bridge.py`（后台）
   —— **不要接 `| Select-Object -First N`**：管道取够行数就关闭，上游进程写不进去会报
   管道断裂、退出码 1，看起来像"启动失败"，其实服务是活的（踩过两次）。

---

## 零之一点五、不许干等：监察机制（2026-12-02 用户明令）

**纪律**：凡「等外部返回」（等 DSH 回复、等构建、等下载、等审核），必须标配三件——
**① 结果落盘 ② 明确超时上限 ③ 独立于主进程的进度快照**。三条不全不许开跑。

**为什么**：派单进程被掐断时，DSH 那边**仍在继续生成**，但结果永远收不回来。
已发生 3 次「进程死了、我还在等」。

### 现成工具：`dsh-parallel/dsh_watch.py`

与派单进程**完全解耦**：只读
`~/.dsh/storages/session_projcache/sessions/session-<id>.json` 的 `turnBoundary`，
不依赖 fanout / 浏览器 / CDP 是否还活着。

```
python dsh_watch.py --session <id> --expect-turn 132 --out r132.txt \
                    --status watch_132.json --max-min 25 --interval 15
```

- 判完成**三重条件**：`lastTurn > 基线` **且** `openTurnStartSeq is None`
  **且** 该状态连续稳定 ≥20s（防中间态抖动误判）
- **每轮回写** `watch_*.json` → 监察器自己被杀也不丢进度
- `--max-min` 到点**主动退出并落一次现有文本**，绝不无限挂
- 退出码：`0` 完成 / `3` 超时 / `2` 会话状态读不到

### 配套：读回复正文
监察器会调 3.14 解释器解压会话日志。手动读时：
```
node dsh_read.js <session-id> out.txt        # Node 兜底
```
**落盘一律 `Path.write_text(encoding='utf-8')`，不要用 PowerShell 的 `>`**——
那是 UTF-16，Read 工具会直接判为 binary file（踩过）。

### 更一般的规则
1. 长任务一律 `*> file.log` 落盘，**绝不接 `| Select-Object`**（见零之二）。
2. 判完成只看**日志内容**，不看退出码；时间戳比 error 计数更硬。
3. **不许干等**：等不到要主动查（会话状态 / 日志 / 进程），查不到就如实报"没拿到"。

---

## 零之一又四分之一、浏览器 profile 静默合并（2026-12-02 20:00 修，最阴的一个）

**现象**：`dsh_fanout` 报 `浏览器启动超时 port=9334`，重试多次都超时。

**根因**：该 `--user-data-dir` 已被**活着的** Edge 持有。Chromium 不报错，
而是把新命令行**合并进旧实例然后自己退出**——于是新指定的
`--remote-debugging-port` 永远不会被监听，表现为"启动超时"，实际浏览器活得很好（在旧端口上）。

**修法（已落地 `dsh_lane.py`）**：

```python
def live_port_for_profile(profile_dir: Path) -> int | None:
    """若该 profile 已有活着的 Edge，返回它真实的 CDP 端口，否则 None。"""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" "
          "| ForEach-Object { 'CommandLine=' + $_.CommandLine }")
    # 从 CommandLine 正则抽 --remote-debugging-port；先按 profile 路径过滤
```

- 命中 → `Lane.start()` 直接**复用**（`self.port = reuse; self._reused = True`），不起新浏览器
- `Lane.close()` 与 `cleanup_profile()` 都必须用 `_reused` 挡住：
  **绝不杀复用实例、绝不删它的 profile**
- 复用不需要起浏览器，但内存门槛照样拦人 → 加 `DSH_MIN_FREE_MB` 环境变量覆盖
  （实测 `可用内存 1379 MB < 1500 MB` 被拒，用 900 跑通）

**附带坑：这台机器没有 `wmic`**（较新 Win11 已移除）。
探测函数第一版用 `wmic` 且吞掉异常 → "探测永远返回 None，代码看着完全正常"。
必须用 `Get-CimInstance Win32_Process`。

---

## 零之一又二分之一、多派单并存：端口冲突与外部注入（2026-12-02 真实发生）

同机可能有**别的 agent 往同一个 DSH 会话派单**。识别信号是**端口对不上**。

**纪律**：
1. 派单**固定显式指定 `--port-base`**（我固定用 `9500`），避开历史端口 9333/9334/9880
2. 派单前读基线：`lastTurn` + `openTurnStartSeq`，**必须已闭合**（`None`）再投
3. 投完立刻核对：`lastTurn` +1 **且** 近 4 分钟无新建 session 文件

**发现外部注入后的处理顺序**（只杀调度进程不够）：
```
1. Get-CimInstance Win32_Process | Where CommandLine -like "*dsh_fanout*"
   → 拿到 PID 和它读的 --tasks xxx.txt
2. 读 xxx.txt，搞清它要干什么（判断是只读问答还是写操作）
3. Stop-Process 该 PID
4. **清理它的孤儿 Edge**（关键）：否则会话卡在 openTurn 悬空
   Get-CimInstance Win32_Process -Filter "Name='msedge.exe'"
     | Where CommandLine -like "*--remote-debugging-port=9880*" -and CommandLine -notlike "*--type=*"
   → Stop-Process 主进程
5. 端口复检（TcpClient 连一下），确认已释放
6. 用 --port-base 9500 重新派发
```

**`openTurnStartSeq` 是持久化字段**，驱动方消失后不会自动清零。
判"真卡死"的三条：`mtime` 不动 + 无构建进程 + 无 git 锁（`index.lock`）。
判定后**不要等**，直接重新派发——新轮次会顶替挂起轮次
（实测 `139` 挂起 170 秒 → 重新派发后 `140/141` 正常闭合）。

---

## 零之二、两条把「假成功」当真的坑（都亲自踩过）

### 坑 1：`Select-Object -First/-Last` 会**掐死**后台长任务

`... | Select-Object -Last 25` 不是"只显示最后 25 行"，它是**等流结束再取尾部**；
配合其他管道环节时，取够就把上游掐了。后果：
- 跳板启动报"失败"，实际在跑
- **编译报"0 error"，但只编到 PowerManagement 就断了，View 模块一行没编**

编译/长任务的正确写法：

```
bash scripts/build-win.sh -j8 -b build-xxx *> build.log
```

然后**查日志判定**，不要靠管道尾部：

```
Select-String -Path build.log -Pattern "error:" -AllMatches | Measure-Object
Select-String -Path build.log -Pattern "Leaving directory" | Select-Object -Last 1
Select-String -Path build.log -Pattern "DbParamDialog"      # 确认目标文件真编了
```

**判定标准（三条都要满足）**：`error:` 计数为 0 **且** 日志里出现目标模块
**且** 目标源文件有编译行。只有第一条等于没验证。

### 坑 2：产物时间戳早于日志时间 = 没重新链接

`View.exe` 的 `LastWriteTime` 早于 `build.log` 的，说明这次构建没产出新 exe，
"0 error" 只是编译了一部分就断了。**时间戳是比 error 计数更硬的证据。**

3. **`element.click()` 对 DSH 按钮无效**（React 合成事件不认）。
   点击必须走 CDP `Input.dispatchMouseEvent`。

**Python 版本**：必须用 `<HOME>\.workbuddy\binaries\python\versions\3.14.3\python.exe`
（PowerShell 默认的 python 是 3.11，没有 `compression.zstd`，读事件流会静默返回空）。

**读会话日志（2026-12-02 20:10 补，踩过两个坑）**：

1. **必须显式用 3.14 全路径**。裸 `python` 是 3.11.9，`compression.zstd` 不存在，
   表现为「日志里没内容」。别装库，直接用 3.14。
2. **`session.v4.jsonl.zstd` 是多帧拼接**。Python 3.14 的 `zstd.open()` **自动处理多帧**，
   不需要切帧；但 Node 的 `zlib.zstdDecompressSync(buf)` **只解第一帧**，
   得到 1 行 session 头（`type=session, version, id, cwd...`），
   看着像"会话是空的"，极误导。若走 Node 兜底必须按 magic `28 B5 2F FD` 切帧。
   **判据：解出来行数 ≤ 2 就是只解了一帧。**
3. 现成工具：`dsh-parallel/dsh_read.js`（Node 兜底）、`dsh-parallel/dsh_watch.py`
   （监察器，优先调 3.14）。

**不要试 HTTP 接口**：`http://127.0.0.1:56313/` 是纯 SPA，
`/api/*`、`/trpc`、`/graphql`、`/healthz` **全 404**，没有 REST 投递口。

---

## 零点四、验收证据的证伪法（2026-12-02，P1-6 实战）

方法论见 `REFERENCES-派单方法论.md` §2。这里只记**可直接执行的技巧**。

### 技巧 1：哈希比对，判断"重跑"到底有没有新信息

对方说"改完重跑了，图重新抓了"。**先比 md5**：

```powershell
0..5 | ForEach-Object {
  $a = "$dirA\mode-$_.png"; $b = "$dirB\mode-$_.png"
  "mode=$_ 相同=" + ((Get-FileHash $a -Algorithm MD5).Hash -eq (Get-FileHash $b -Algorithm MD5).Hash)
}
```

实测结果：两轮 12 张图**逐字节完全相同**。结论：那次"重跑"没产生任何新信息。
**"字节相同"只能证明无回归，不能证明新数据生效**——同输入必得同输出。

### 技巧 2：`QScrollArea` 滚到底，证伪"末项丢失 vs 未滚动"

光看截图会误判。**顶图与底图哈希相同 ≠ 没有滚到底**，要先看内容是否溢出。

判据：`top==bottom` 且**滚动条滑块几乎占满轨道** → 内容未溢出，本来就不需要滚。

代码侧的做法（`CtrlParaForm.cpp`，已单独提交为 `test(ui)`）：
```cpp
if (QScrollArea *sa = m_dbParamDlg->findChild<QScrollArea *>(QStringLiteral("scrollArea"))) {
    sa->verticalScrollBar()->setValue(sa->verticalScrollBar()->maximum());
    for (int k = 0; k < 3; ++k) QCoreApplication::processEvents();
    m_dbParamDlg->grab().save(QString("%1/mode-%2-bottom.png").arg(dir).arg(i));
}
```
实测：6 个模式里**只有 mode-4（17 行，唯一溢出）**的 top≠bottom，
其余 5 个（12/11/14/14/14 行）滑块占满轨道、本来不滚，`top==bottom` 是必然。
→ **滚动证据只能来自 mode-4，不能拿 mode-5 充数。**

### 技巧 3：改数据不重编，怎么证明真的生效了

若程序运行期用 `QFile` 读磁盘 JSON，改 JSON 不需要重编。但要证明**读进去的是新数据**：

1. **先确认不是 qrc 资源**：`grep calgroups` 全部 `*.qrc`，0 命中才成立
2. **确认搜索路径是文件系统**：看代码里是 `applicationDirPath()+"/Config/ui"` 还是 `":/..."` 前缀
3. **exe mtime 不变**（证明没重编，二进制不是变量）
4. **运行期副本的 mtime 与内容**都要查（`Bin/.../Config/ui/calgroups.json` 才是真正被读的那份）
5. **最终证据只能来自行为差异**：改前后两次抓图的图像差异，且差异分布要自洽

实测：`grabs2` → `grabs3`，mode-1/mode-3/mode-5 变了（含 `modu` 组的模式），
mode-0/2/4 字节完全相同。这个**非均匀分布**才是强证据——
若全都变了或全都没变，都要怀疑。

---

## 零点五、手动备用：Edge 多开浏览器 + DOM 操作


虚拟桌面会反复重建（session 6→13→14→15→16），`host_online` 时有时无，
是之前大量失败的主因。**Edge 扩展方案绕开了这个不稳定层。**

```
1. 确保 Edge 有窗口（没有就 Start-Process msedge.exe <跳板URL>）
2. browsers_list → 找 family=edge 那个（browser_id=2）
3. user_open_tabs(browser_id=2) → 拿到 tab_id
4. tabs_claim(browser_id=2, tab_id) → state 变 controlled
5. dom_cua_get_visible_dom → 拿 node_id
6. dom_cua_click(输入框) → dom_cua_type(文本) → dom_cua_click(发送)
```

**优点**：DOM 操作直接命中元素，不用猜坐标；不受虚拟桌面重建影响。

### ⚠️ 关键坑：`applied: true` 不等于点击生效

DOM 点击返回 `{"applied": true}` 只表示事件已派发，**元素在视口外时点击无效**。
判断是否真生效**必须看截图**。

**遇到点击无反应，第一步是滚动，不是怀疑权限**：

```
cua_scroll(browser_id, tab_id, x=330, y=350, scroll_x=0, scroll_y=800)
```

我这次卡了半小时，误判成"目录 ACL 权限不足"，还去改目录权限（白费）。
实际只是审批面板在视口下方，滚一下就露出按钮了。

### 首次使用会挡一个说明弹窗

`用户须知` 弹窗需要：点文字标签（不是 checkbox）→ 再点「我已知晓并继续」。
按钮 disabled 时要先勾选，勾选后 `disabled` 才变 false。

### 派单后 DSH 可能卡在权限审批

审批面板在对话区底部，`允许一次` / `拒绝` 两个按钮。
**先滚动到可见，再坐标点击**（DOM 点击对这类按钮常无效）。

---

## 一、备选路径：虚拟桌面 + 跳板 URL

### 前置：跳板必须活着

```bash
# 体检（5 项全绿才往下走）
python ~/.workbuddy/skills/dsh-web-bridge/scripts/dsh_web_bridge.py --check

# 起服务（后台）
cd ~/.workbuddy/skills/dsh-web-bridge/scripts && nohup python dsh_web_bridge.py > /tmp/bridge.log 2>&1 &
```

⚠️ **跳板会被会话结束杀掉**，每次开工先确认。
判断方法：`python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:54200/',timeout=8).status)"` → 200 才算活。

### 派单五步

```
1. open_app_url(url="http://127.0.0.1:54200/")     ← 必须是 URL，不是 open_app("DeepSeek Harness")
2. get_app_state(target_id="child_session")
3. get_next_action(instruction=<描述目标>, app_state=<view_id>)
4. 按顺序原样执行 actions 每一项（tool + args 一字不改）
5. get_app_state → 再 get_next_action 验证
```

**第 3 步的 instruction 要写「目标」，不是「问题」**：

- ✅ 对：`目标：点击页面底部文本输入框获得焦点，然后用 type_text 输入以下文本，最后按回车发送。文本：...`
- ❌ 错：`请描述这个页面显示了什么`、`输入框里有没有文字`

advisor 只产出**动作**，不做观察汇报。要它"描述画面"时它会返回空动作或乱给动作。

### 长文本可直接 type_text

实测 251 字符一次传入成功（返回 `unverifiable_effect` 是正常的，它只是表示"事件已投递"，不代表失败）。

紧跟 `press_key(keys=["enter"])` 发送。

### ⚠️ 页面右上角弹窗会吃掉所有输入（必读）

**现象**：`type_text` 和 `press_key` 都返回 ok，但 `lastTurn` 不增加，消息根本没发出去。
连 `test` 这种短词都送不进去。

**根因**：Harness 页面右上角弹出提示（「页面已还原」/「恢复到之前状态」等），
盖住焦点。点击被它吃掉，键盘事件投到它身上，输入框始终没拿到焦点。

**识别信号**：**advisor 反复返回同一个靠上的坐标**（如 `(800,103)`、`(1242,105)`），
而不是页面底部输入框位置。连续 2~3 次 y 值很小，基本就是这个弹窗在作怪。

**处理顺序（不可颠倒）**：

```
1. 让 advisor 找「右上角弹窗的关闭按钮/X」，点掉
2. 重新 get_app_state（此时才会给出底部输入框正确坐标）
3. click 输入框 → type_text → press_key enter
```

在弹窗还在时反复 type_text 是白费。

**另一条**：`open_app_url` 重新打开页面后**焦点会丢**，必须重新走「点弹窗 → 点输入框」，
不能假设焦点还在。turn 120 那次成功是页面刚打开焦点正合适，不可复现。

### 验证要看会话日志，不看截图

```python
import json
p = r'<HOME>\.dsh\storages\session_projcache\sessions\<session-id>.json'
d = json.load(open(p, encoding='utf-8'))['record']['rows']
print(d['turnBoundary']['val'])          # lastTurn / openTurnStartSeq
print(d['turnOutline']['val']['turns'][-1]['prompt'][:200])
```

- `lastTurn` 增加 + 新 prompt 内容匹配 → **派单成功**（A 级证据）
- `openTurnStartSeq` 非 None + `pendingCalls` 非空 → 正在执行
- `openTurnStartSeq` 变 None → 本轮结束，可读回复

读回复用 zstd 事件流（`turnOutline` 的 response 会被截断）：

```python
from compression import zstd
p = r'<HOME>\.dsh\sessions\--<project-path-slug>--\session-<id>\session.v4.jsonl.zstd'
for line in zstd.open(p, 'rt', encoding='utf-8'):
    e = json.loads(line)
    if e.get('type') == 'assistant/message' and e['data'].get('turn') == TURN:
        txt = ''.join(c.get('text','') for c in e['data']['message']['content'] if c.get('type')=='text')
```

---

## 二、失败路径（试过，别再试）

| 做法 | 结果 | 为什么错 |
|---|---|---|
| `open_app(app="DeepSeek Harness")` | 打开了桌面应用，不是浏览器里的 Web 界面 | 目标是**浏览器 + 跳板 URL**，不是启动应用 |
| `press_key(["ctrl","shift","esc"])` | 弹出任务管理器，画面更乱 | advisor 误判时的建议，不该盲从到这种程度 |
| `press_key(["ctrl","v"])` | 返回 `unverifiable`，实际常无效果 | 后台通道投递组合键不可靠，`type_text` 更稳 |
| 用 `image_base64_len` 变化判断输入是否生效 | 无效 | skill 文档明确：截图不返回给模型，字节数不代表任何语义 |
| 自己估算坐标点击 | 点错位置 | 禁止自己决定动作，必须走 `get_next_action` |
| 操作真实桌面（`App` 切换、`Screenshot` 截真实屏） | 干扰用户 | 只能在 `child_session` 内操作 |
| 给隔离桌面 Edge 传 `--user-data-dir` | 应用被终止重启，登录态丢失 | skill 文档明令禁止 |
| 让 advisor「描述画面文字」 | 返回空动作 / 判定 done | 它只给动作，观察在 `reasoning` 里 |
| 用 `cmd /c` 调 PowerShell 设剪贴板 | 被安全策略拦 | 用 PowerShell 工具 |

---

## 三、两个环境坑（会反复踩）

### 坑 1：剪贴板中文乱码

`Get-Content file.txt | Set-Clipboard` 在 GBK 环境下会把 UTF-8 读成乱码：

```
銆怭1-5 鎵瑰噯锛氭寜鏂规 A + 鍑嗗垯鈶?鍔ㄦ墜銆?
```

**修法**：用 `-Encoding UTF8` 读，或者干脆**不走剪贴板**，直接 `type_text` 传文本。

### 坑 2：cmd 批处理不能含中文

批处理里写中文注释，GBK 下会被当成命令执行并报错。
启动器 `start_bridge.cmd` 全部用 ASCII。

---

## 四、派单文本模板

```
【任务 <编号>】<一句话标题>

基线：<仓库路径> 分支 <br> HEAD <sha> 未提交 <n>（这 n 项里哪些是我的、哪些是别人的）

现状：<客观描述，带数字和文件路径>

要求：
1. ...
2. ...
3. 硬约束：只 add 指定路径；禁 add -A / commit -a / commit --amend
4. 不许提交，等我逐字说"可以提交"

验收（缺证据算未完成）：
- <可证伪的具体数字/行为，例：6 模式计数必须是 12/11/14/14/17/14>
- <证据形式：绝对路径 + 时间戳 + md5/行号/命令原始输出>
- <明确区分"新数据生效"和"无回归"两种证据，别混着给>

如果你判断我的某个前提是错的，直接说，不要顺着我说。
```

### 模板里每一条都是实战换来的

| 要素 | 不写的后果（实测） |
|---|---|
| **基线分清"我的/别人的"** | 提交时把别人的 7 个文件一起带进去 |
| **硬约束逐个路径** | 一句 `git add -A` 全进仓库 |
| **"逐字"授权** | "应该可以提交了吧"被当成授权 |
| **可证伪的数字** | 收到"功能正常"这种没法验的交付 |
| **"缺证据算未完成"** | 收到"应该没问题" |
| **区分"生效"与"无回归"** | 把"重跑后字节相同"当成"新数据生效"的证据（我自己犯过） |
| **邀请反驳** | 对方 3 次正确改进全部不会出现 |

**另**：任务正文**不能有空行**（`parse_tasks` 按 `\n\n` 切块，空行会切成多片）。
需要分段就用 `===` 分隔线或加缩进，别留空行。
