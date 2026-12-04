---
name: dsh-web-bridge
tags: agents,dsh,browser
category: ai
description: 让虚拟桌面/其他会话的浏览器接入真实桌面的 DeepSeek Harness，并向 Harness 派单、监控、审核。当用户提到虚拟桌面打不开 Harness、想在隔离桌面里用 Harness、多桌面共用同一份会话、Harness 跨会话访问、dsh web 连接、launch token 取不到、Cookie 401 认证失败、派任务给 Harness、让 Harness 干活我审核时使用。
---

# DSH Web 跳板

> **动手前必读两份文件，分工不同：**
>
> - **`REFERENCES-派单SOP.md`** —— **操作手册**：唯一验证成功的路径、命令怎么写、
>   所有试过失败的坑（浏览器 profile 静默合并、管道掐死长任务、多帧 zstd、外部注入派单…）
> - **`REFERENCES-派单方法论.md`** —— **判断方法**：派单怎么写到对方无法糊弄、
>   审核怎么判断真伪、以及**审核方自己会错得比对方法还离谱**（附一天内 7 次真实误判）
>
> 前者教「怎么点、怎么送」，后者教「怎么想、怎么验」。只读前者会重复踩判断类的坑。

## 什么时候用

- 用户想在**虚拟桌面 / 另一个 Windows 会话**里使用 DeepSeek Harness，但双击启动没反应
- 已经有一个 Harness 在跑，想**再开一个窗口**看同一份会话
- 遇到 `401 dsh web authentication required`，或拿不到 launch token

**不要**尝试"再启动一个 Harness 实例"——那条路走不通，原因见下。

## 为什么第二个实例起不来

Harness 桌面版分层：

```
Electron 主进程 (DeepSeek Harness.exe)
  └─ Host 子进程 (同一 exe，--expose-internals 起 dsh-desktop-host)
       └─ Web 界面（HTTP + WebSocket，监听回环端口）
```

Host 通过 IPC 的 `ready` 消息把 `{url, injections}` 交给主进程。
**url 里的 launch token 由 `randomBytes` 生成，只存在进程内存的 WeakMap，
不落盘、不进日志、无法推导。** 所以第二个实例拿不到入口。

正确做法：**让浏览器连到已有的 Host**。

## 鉴权怎么破

浏览器 Cookie 用的**不是** launch token，而是持久化密钥签名：

```
~/.dsh/.credentials.yaml
  records:
    client-connection/browser-session:
      payload:
        secret: <32 字节 base64url>
```

Cookie 结构：

```
v1.<base64url(JSON payload)>.<base64url(HMAC-SHA256(secret, body))>
payload  = {version:1, authority:"127.0.0.1:<port>", issuedAt, expiresAt}
cookie 名 = "dsh-auth-" + base64url(SHA256(authority))
```

拿到 secret 就能自己签一个合法 Cookie。但它 **HttpOnly**，JS 写不了，
浏览器也不接受 Authorization 头，所以必须服务端 `Set-Cookie` —— 这就是跳板的作用。

## 用法

```bash
# 体检（推荐先跑）
python ~/.workbuddy/skills/dsh-web-bridge/scripts/dsh_web_bridge.py --check

# 起服务
python ~/.workbuddy/skills/dsh-web-bridge/scripts/dsh_web_bridge.py

# 端口/监听自定义
python .../dsh_web_bridge.py --port 54197 --listen 54200
```

浏览器打开 **http://127.0.0.1:54200/** 即可。

`--check` 会依次验证：密钥可读 → 枚举端口 → 识别 Host → 签 Cookie → 带 Cookie 访问返回 200。

## 端口识别规则

脚本自动探测，不写死端口（**Harness 每次重启端口都会变**）：

1. 用 PowerShell 列出 `DeepSeek Harness` 进程的所有回环监听端口
2. 排除 `8326`（OpenAI 兼容网关，返回 `invalid_api_key`）和 `9230`（inspector）
3. 对剩下每个端口发一次无 Cookie 请求
4. 命中 `401` + `dsh web authentication required` 的就是 Host

**踩坑提醒**：`8326` 最容易误认，它是网关不是界面。`9230` 是调试端口，访问会返回 `404 not found`。

## 常驻

已装到登录启动项：

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DSH-Web-Bridge.cmd
```

- 用 `pythonw` 静默运行，无控制台窗口
- 已在监听则跳过，不会起重复实例
- 日志：`%LOCALAPPDATA%\DshWebBridge\bridge.log`

**注意**：`schtasks` 在本机被安全策略禁止，所以用启动文件夹而不是计划任务。

**服务只是跳板**：真实桌面的 Harness 必须开着，它才是 Host。

## 关于"同步"

不需要同步工具。两边共享的是同一份数据：

- 会话历史：`~/.dsh/sessions`
- 存储：`~/.dsh/storages`
- 项目文件：`<PROJECT_ROOT>`

**绝对不要**用双向文件同步去镜像 `~/.dsh` —— SQLite / LevelDB / JSONL 会被写坏。

## 排错

| 现象 | 原因 / 处理 |
|---|---|
| `没找到 Harness Web 端口` | Harness 没开，或端口不在候选里；用 `--port` 手工指定 |
| 浏览器白屏 | 前端静态资源没加载；检查 `base href` 与反代路径 |
| `401` 反复出现 | Cookie 过期（默认 7 天）；重新访问跳板即可续签 |
| 跳板起了但访问 503 | Host 已退出；重启 Harness 后跳板会重新探测 |
| 页面能开但操作报错 | 不是鉴权问题，去查 Host 日志 |

## 安全

- 只监听 `127.0.0.1`，不对外网开放
- secret 从凭据文件读，**不写死在脚本里**
- 不要把 `~/.dsh/.credentials.yaml` 或含 secret 的副本提交到仓库
