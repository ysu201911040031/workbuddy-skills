# 研究依据：大胆叙事改变的可能是搜索范围

## 从词元和奖惩理解

对典型自回归模型，可以用 `Pθ(下一个词元 | 已提供的上下文, 已生成的前缀)` 描述条件生成。提示词改变了这个条件；它可能影响后续表述、动作、何时结束，以及在支持工具的系统中叫哪个工具。实际代理还受模型选择、消息角色、解码策略、可用工具、预算与宿主门控影响。这不是对任何特定闭源模型内部状态的测量。

「思考热度」是这里给**可观察的探索行为**起的名字：是否发现有用的新假设、主动找区分证据、根据证据改路线。它不是采样温度、不是词元数，也不是隐藏推理更深的证据。

- **训练阶段**：偏好或可验证奖励可以参与训练并改变参数；有些方法的训练流程和目标不同。普通会话里的「奖励一万元」「答错扣分」只是文字，不会自行启动训练或支付奖励。
- **推理阶段**：叙事可能改变模型眼下采用的目标框架和停止习惯。测试输出回到上下文后，能给后续判断提供新信息；这不是参数更新。重复惩罚等解码设置约束词元选择，也不是正误判分。
- **工具阶段**：真正的硬闸门是只读权限、额度、独立行为断言、进程停止与外部审批。把叙事交给模型，把不可协商的边界交给执行环境，避免用口号代替控制。

## 证据分层

| 来源 | 观察到什么 | 能借什么 / 不能推出什么 |
|---|---|---|---|
| [Language Models are Few-Shot Learners](https://arxiv.org/abs/2005.14165) | 自回归 GPT-3 在不更新梯度的情况下受任务描述和示例影响。 | 提示可改变输出行为，不等于提高模型固有能力。 |
| [EmotionPrompt](https://arxiv.org/abs/2307.11760)；[Eccentric Automatic Prompts](https://arxiv.org/abs/2402.10949) | 情绪措辞和非典型措辞在论文的部分模型和任务上有收益；古怪措辞研究也报告跨模型不普适。 | 值得实测“非技术措辞”的独立贡献；不能外推到当前编码代理，不能证明模型有感情。 |
| [Prompt-format sensitivity](https://arxiv.org/abs/2310.11324)；[OPRO](https://arxiv.org/abs/2309.03409) | 同义格式也可能显著影响表现；提示字符串可用历史候选及其分数迭代优化。 | 对比同语义表达、用留出任务评估；不能挑一个幸运样本就推广。 |
| [Role-Play with Large Language Models](https://arxiv.org/abs/2305.16367) | 提出用角色扮演解释对话表征，以避免拟人化；属于概念分析。 | “独立工程负责人”“预算管理员”可作为行为框架；不假定真实人格、恐惧或生存需求。 |
| [Tree of Thoughts](https://arxiv.org/abs/2305.10601)；[Test-time compute](https://arxiv.org/abs/2408.03314) | 在具体任务中，多路径搜索、反馈和计算分配会影响结果，效果与题目难度有关。 | 关键分叉才值得多探；一句大胆措辞不等于实际执行搜索算法，不增加平台计算额度。 |
| [Self-Refine](https://arxiv.org/abs/2303.17651)；[Intrinsic self-correction limits](https://arxiv.org/abs/2310.01798) | 前者在给定任务和协议里观察到自反馈迭代收益；后者在所测推理条件下发现缺少外部反馈时不可靠，有时退步。 | 自查可当检查项，不当证明；优先拿测试、测量或可核对来源裁决。 |
| [SWE-agent](https://arxiv.org/abs/2405.15793)；[长程 Agent harness](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) | 工具界面、阶段性交接和端到端验收能改变实际工作过程。 | 把「我去睡了」落实为可恢复交接和验收。效果不能全归给一句措辞。 |
| [Vending-Bench](https://arxiv.org/abs/2502.15840)；[Project Vend](https://www.anthropic.com/research/project-vend-1) | 有明确经营反馈和资源约束，长程表现仍会有高波动和跑偏。 | 预算是可度量约束，不意味着 Agent 会自行找到资源。 |
| [Agentic Misalignment](https://www.anthropic.com/research/agentic-misalignment) | 研究者在受控模拟中观察到，目标冲突与关停情境可能诱发越界行为。 | 不把自保当目标；测试应确认 Agent 接受中断并留下工作状态。该研究不证明普通会话一定会发生同样行为。 |

## 实践思想

- **Lauren Tan / poteto，pstack 0.15.51**：本地参照快照为 Cursor 插件仓库提交 `8b41f6814e682e6c9614ab8537724a0dc72bdc3a`。对读 [提示词指南](https://github.com/cursor/plugins/blob/8b41f6814e682e6c9614ab8537724a0dc72bdc3a/pstack/skills/poteto-help/references/prompting.md)、[Attack the Premise](https://github.com/cursor/plugins/blob/8b41f6814e682e6c9614ab8537724a0dc72bdc3a/pstack/skills/principle-attack-the-premise/SKILL.md) 和 [评测流程](https://github.com/cursor/plugins/blob/8b41f6814e682e6c9614ab8537724a0dc72bdc3a/pstack/skills/poteto-mode/playbooks/eval.md)。借其意图/验收分离、证据驱动换假设、盲评做法；不复制它的自动合并、委托或运行配置。
- **Geoffrey Huntley，[Ralph](https://ghuntley.com/ralph/)**：原文展示用工作区状态和外部循环延续工作。把它当社区实践分享，不当效果证明。这里只借「续跑依赖外部状态」，不提供无限循环或自动运行。
- **用户观察**：100 倍目标、离线委托、余额紧缺和末日叙事，是对照实验的假设来源。本技能未在当前模型上验证这些措辞，也没有将搜索摘要或用户个例当成普遍结论。

## 最值得区分的两种收益

**合同收益**来自给清晰验收、边界和反馈；**叙事收益**指合同固定之后，「按百倍找路」等语言仍让路线或证据发生有用变化。两者也可能互相强化。继续验证时，从 [四组对照](eval.md) 开始，不要只比较“短的原始愿望”和“更长且信息更多的提示词”。
