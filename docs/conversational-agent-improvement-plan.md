# StudyMate 下一轮改进任务卡

目标是让 Chatbot 能理解连续追问、组合已有的 TC1–TC3 工具，并把用户提出的档案变更带入 What-if 预览。最终流程为 **用户消息与会话状态 → DeepSeek 规划动作 → Python 校验并执行 → 根据工具结果回答 → 用户确认档案变更**。现有实现和失败案例见 [当前能力与 Agentic Workflow](current-capabilities-and-agentic-workflow.md)。工作协议见 [AGENTS.md](../AGENTS.md#conversational-academic-agent-改进协议)。

## 交付顺序

| 卡号 | 交付 | 依赖 |
| --- | --- | --- |
| M0 | 建立多轮对话基线和可重跑验收样例 | 当前工作树 |
| K1 | 区分科目身份、学年版本和字段覆盖 | M0 |
| M1 | 结构化会话状态与已修科目提议 | M0、K1 |
| M2 | 有序 Action Plan 与受控工具执行 | M1 |
| M3 | 基于工具证据的自然语言回复 | M2 |
| M4 | Chat、Graph、Planner 联动与真实服务验收 | M2、M3 |

首批交付到 **M2**。在原对话案例、临时档案和多动作顺序通过验收后，再进入 M3、M4。每次只领取一张卡，开工前检查 `git status --short`，沿用已有本地改动和 Git SOP。每张卡提交改动摘要、实际测试结果及剩余待验收项。运行 `python -m pytest -q`，保留当前 172 项回归覆盖。共享契约需要调整时，同步模型、调用方、测试和 Blueprint。

## M0 · 建立对话基线

**交付** 一组固定初始档案、输入消息、期望动作及结果的多轮脚本。注明数据集、学年、学期和每轮的已确认档案。首批基线场景见下表。

| 场景 | 基线要观察的结果 |
| --- | --- |
| `Can I take AMA3602?` → `I forgot that I had took AMA1751, what else do I need?` | 记录当前解析和实际答复。新版期望沿用 AMA3602 并提出 AMA1751 的已修变更。 |
| `Can I take AMA3602?` → `And what about its assessment?` | 记录目标及学年是否正确继承。 |
| `What can I take in Semester 1 in 2026/27?` → `What can I take next?` | 记录当前答复采用的学期。保留 #9 历史结果，供新版歧义处理对照。 |
| `How many credits is AMA1611 in 2024/25?` → `What about 2026/27?` | 记录旧码、当前码、学年和引用。 |
| `How many credits is AMA9999?` | 记录未知课号及引用行为。 |

**验收** 保存可重跑的测试输入与预期。使用模拟路由和正式 SQLite 锁定本地行为。在已配置密钥的终端运行相同的核心脚本，记录实际 DeepSeek 输出、解析结果和校验失败所在步骤。密钥暂不可用时，将真实服务基线标记为待跑，并继续可本地验证的卡。只使用合成或已获准的对话样例。现有基线入口见 [评估记录](evaluation.md)。

## K1 · 资料覆盖感知

**交付** 从 [resolver](../src/resolver.py) 和 [repository](../src/repository.py) 区分当年有版本、已知身份缺当年版本、仅有规则引用身份及未知课号四种结果。考核、大纲、规则和指定学期开课按字段分别判断覆盖。复用稳定 `subject_id` 解析用户陈述的已修课。

**验收** 正式库的 AMA1751 可作为已修身份参与 AMA3602 数学组判断。直接查 AMA1751 的 2026/27 学分时，说明当年详情缺失。AMA1611 在 2025/26 返回缺学年版本，AMA9999 返回未知课号。指定学期开课缺记录时保留 Unknown。每条结论能回查现有资料或明确指出缺失字段。

## M1 · 会话状态与已修科目提议

**交付** 新增类型化会话状态，保存已解析的目标科目、学年、学期、当前任务和必要的工具结果摘要。`StudentProfile` 保存已确认事实，待确认提议独立保存。上下文按「当前消息明确指定 → 可可靠继承的对话上下文 → 档案默认值」解析。复用 `ProfileChange`、`simulate_profile_change` 及现有 What-if 的 Apply / Cancel，让 Chat 可以提出添加或纠正已修课。

**验收**

- 从空白已修档案开始，按 `Can I take AMA3602?` → `I already took AMA1751.` → `What else do I need?` 提问。第二问生成添加 AMA1751 的预览，第三问沿用 AMA3602，并明确以该预览计算。数学组满足，统计组仍待完成，Co-requisite 仍待核验。
- Apply 前侧栏和普通资格查询使用已确认档案。Cancel 后提议被清除。Apply 后侧栏已修列表才包含 AMA1751。更改档案或图的目标后，旧预览须刷新供确认。相同课号重复补充时只保留一个稳定 ID。
- `Actually, I meant AMA1120` 能纠正当前相关提议。已确认 AMA1751 后，`I was wrong, I haven't completed AMA1751` 提出移除预览，Apply 后才更新已修列表。
- `What about its assessment?` 继承目标。明确切换课号时按新目标查。若 `What can I take next?` 在上下文里可能指继续查 S1 或切换学期，且结果会变，提出针对学期的澄清。

## M2 · 多动作规划与工具执行

**交付** 把每轮意图扩展为有序、类型化的 `ActionPlan`。使用 Python 白名单和 Pydantic 校验动作、参数、科目身份及前后依赖。复用查课、考核对比、资格、开课、推荐和预览服务。普通查询读已确认档案。需要使用临时档案的动作明确引用当前提议或前序动作生成的快照。

下例展示 `I've already taken AMA1751. What else do I need for AMA3602?` 的预期动作顺序。

```json
{
  "actions": [
    {"type": "profile.propose_add_completed", "subjects": ["AMA1751"]},
    {"type": "eligibility.check", "subject": "AMA3602", "focus": "remaining_prerequisites", "use_proposed_profile": true}
  ]
}
```

由 Python 判断提议是否需要确认。模型计划可安排工具调用，已确认档案的写入仍走显式确认。

**验收**

- 原始 `I forgot that I had took AMA1751, what else do I need?` 能从对话补齐 AMA3602，依次创建提议和查询缺项。回答仅将 AMA3602 作为资格目标。
- 一句话可提出添加 AMA1751、检查 AMA3602，再查看目标学期的推荐。输出中能看出每项结果基于哪个档案。`Compare these two and tell me which suits my interests` 能继承前两门科目，比较已核验考核和兴趣匹配，逐项标明缺少的证据。
- `Suppose I haven't taken DSAI1102` 在临时档案中计算移除后的影响，正式档案保持原值。非法动作、无效参数或缺少依赖时，返回针对缺项的澄清或失败信息。工具失败后跳过依赖该结果的动作，确认档案保持原值。
- 单项查询仍可从 CLI 和 Streamlit 原入口运行。旧课号、明确学期、资格 Unknown 和引用行为继续通过回归。

## M3 · 基于工具证据生成回复

**交付** 第一次 DeepSeek 调用负责规划，Python 执行后，把经过筛选的工具结果交给第二次调用组织回复。资格、AND/OR 分组、适用学年和学期、开课状态、引用等关键字段以工具结果为准，由程序校验并绑定。无法核实的生成内容回退到现有结构化答复。分别记录规划和回复生成的耗时。

**验收** 模型可自然回答「还缺什么」、说明 Co-requisite 的不确定性，并组织多动作结果。加入模拟生成回归，覆盖把 Unknown 改为 Eligible、把 OR 说成 AND、写错学期、添加未经证实的课程或来源，以及 API 失败。校验失败时仍返回可回查的工具结果。用真实 DeepSeek 对照同一组问题的生成结果和现有模板。

## M4 · UI 联动与整体验收

**交付** 在聊天区域展示当前提议的变化和共享的 Apply / Cancel 操作。支持把兴趣、考核偏好、学分上限组成一次待确认的更新。Apply 后由同一份已确认档案驱动 Graph、Planner 和下一轮 Chat。完善 30–40 条对话验收脚本及记录。

**验收**

- 输入 `I want to focus on machine learning, avoid final exams if possible, and take no more than 12 credits.`，预览显示 `machine_learning`、现有 `avoid_final_exam` 偏好和 12 学分上限。确认后整组生效，Cancel 丢弃整组。兴趣或考核偏好改变排名，学分上限更新计划校验，先修状态保持与已修档案一致。用具有匹配标签的 fixture 验证实际重排。
- 确认加入已修科目后，Chat、Graph 和 Planner 对相同目标使用同一份档案。对照 Preview、Cancel、Apply 三个时点的状态与来源。涉及未知资料的回复按 Unknown 显示。
- 验收集覆盖改写、上下文、纠正、多动作、What-if、歧义和资料缺失。分别报告 **Action Plan Accuracy**（动作与顺序）、**Context Resolution Accuracy**（目标和时间继承）、**State Consistency**（已确认与临时档案）、**Grounded Answer Accuracy**（回复忠实度与来源）的实际通过数、分母及失败用例。模拟和真实服务结果分别汇报。

## Blueprint 同步位置

- M1 更新 §3.2 和 §8 的会话状态、档案写入与预览契约。K1 更新 §5 的资料覆盖与缺失语义。
- M2、M3 更新 §2、§4 的动作校验、工具执行和回复证据契约。接口改动与受影响的调用方一起交付。
- M4 更新 §7–§8 的界面联动和 §11 的评估指标。演示和技术贡献表述以实测结果为准。
