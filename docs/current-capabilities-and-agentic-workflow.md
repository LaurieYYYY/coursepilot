# StudyMate 当前能力与 Agentic Workflow

基于 2026-11-12 的本地工作树。StudyMate 是面向 PolyU 学生的科目查询和单学期规划助手。默认档案为 Applied Mathematics、2025/26 intake、2026/27 Semester 2，学分上限为 15。Streamlit 页面提供科目资格、先修图、Semester Planner、What-if 和英文 Chatbot。 [应用入口](../app.py)

## 已实现功能

| 功能 | 当前行为 |
| --- | --- |
| **TC1 · 按学年查课** | 按当前课号、已核验的旧课号或课名查询指定学年。`AMA1611` 在 2024/25 返回历史版本，在 2026/27 解析到 `DSAI1102`。可查学分、考核权重和开课记录，多义结果列出选项。指定学期时先回答该学期，再补充同学年的其他已核验开课学期。暂定开课与实际注册分别由开课表和 PolyU 注册系统确认。 |
| **TC2 · 资格与先修图** | 用已修科目递归计算 AND/OR 条件，分别处理 Pre-requisite、Co-requisite 和 Exclusion，给出 Eligible、Ineligible 或 Unknown。选择目标课或修改已修列表时，页面按同一份 `proof_trace` 重画先修图并更新资格摘要。对 AMA3602，完成 `AMA1120` 和 `DSAI1102` 可满足两组先修，整体资格因 Co-requisite 待核验仍为 Unknown。 |
| **TC3 · 推荐与选课计划** | 主推荐只列出目标学期已核验开课、资格为 Eligible 且未完成的科目。页面另有 **Subjects to verify**。排序依据兴趣标签、考核偏好和专业相关性，权重分别为 60%、25%、15%。正式库含 `DSAI1102` 与 `AMA1707` 的大纲摘要及标签。选入计划后检查总学分、已修或重复科目、排除冲突、资格和开课证据。 |
| **What-if · 预览与确认** | 默认 **Add a completed subject**，也可调整学分上限。**Preview** 展示资格、排名、先修图和计划的变化，**Cancel** 丢弃预览，**Apply** 更新当前会话档案。档案或目标课发生变化时，Apply 先刷新预览供确认。 |

上述资格是科目级判断。正式数据中的 ProgrammeRule 缺失，因此专业相关性显示 Unknown。`src/retrieval.py` 可从 SQLite 检索指定学年的大纲摘要和标签，Planner 使用这些标签评分。英文 Chatbot 当前的查询意图覆盖学分、考核及其比较、开课、资格、先修缺项、假设资格与选课推荐。 [查课与规划说明](../README.md) · [数据范围](demo-data-review.md)

## Chatbot 的对话水平

当前为**限定在课程任务内的多轮问答**。LLM 理解英文提问、选择意图并提取参数。后续结论、解释措辞和来源引用由 Python 根据工具结果组织。

| 问法 | 当前表现与验证依据 |
| --- | --- |
| `How many credits is AMA1611 in 2024/25?` | 真实 DeepSeek 返回历史版本、3 学分和来源。2026/27 同一课号的改码与 AMA3602 的考核权重也已通过真实试跑。 |
| `What can I take in Semester 1 in 2026/27?` → `What can I take next?` | 真实 DeepSeek 和合成库实测。首问按明确的 S1 查，第二问回到档案的 S2，推荐 TEST-X 并引用来源。 |
| `Can I take AMA3602?` → `Which subjects do I need to take?` | 有限的目标课追问。模型可从近期用户消息补齐省略的课号。自动测试覆盖查缺项路由，正式库配合模拟路由可列出 AMA3602 的两组先修及组内替代项。 |
| `After I take DSAI1102, can I take AMA3602?` | 已实现假设资格路由。以空白已修档案为起点，正式库配合模拟路由返回 AMA3602 仍为 Ineligible，先修只剩数学组。假设完成科目仅用于本次判断。 |
| `I forgot that I had took AMA1751, what else do I need?` | 用户页面实测触发通用澄清。当前结构只允许「假设资格」意图携带 `completed_subjects`，而这句同时报告已修事实并询问缺项。用户在追问里重述 AMA3602 后，页面列出了剩余的统计组，也额外尝试查询 AMA1751 的当年详情。AMA1751 在正式库是可用于先修计算的引用身份，其独立科目详情缺失。 |

Chatbot 的上下文来自最近八条用户消息和服务端当前确认的档案。它支持基于历史文本的指代解析。聊天中的已修陈述尚无跨轮写入或纠错流程。侧栏编辑与 What-if 的 Apply 是会话档案的写入入口，普通问答读取已确认档案。 [对话实现](../src/chat.py) · [对话回归测试](../tests/test_chat.py) · [真实试跑记录](evaluation.md#真实-llm-试跑)

## Agentic Workflow

当前每条有效提问使用一次 LLM 路由调用，随后由 Python 执行对应的只读工具流程。Streamlit 的档案编辑、先修图刷新和 What-if 走同一套 Python 服务。

```mermaid
flowchart TD
    A[英文问题和近期用户消息] --> B[检查明确写出的学年和学期]
    B --> C[调用 DeepSeek 提取意图和参数]
    C --> D{ChatIntent 校验}
    D -->|参数有效| E[按意图选择只读工具]
    D -->|参数不符| F[返回澄清]
    E --> G[读取 SQLite 并计算所需结果]
    G --> H[用工具结果组织答案和来源 ID]
    H --> I[Streamlit 展示答案与 Answer sources]
```

1. **接收输入。** `app.py` 取当前问题、`StudentProfile` 和用户消息历史，调用 `run_chat(message, profile, history)`。CLI 则创建默认档案并处理单条问题。 [应用入口](../app.py#L318) · [CLI](../scripts/chat.py)
2. **解析意图。** 程序先解析明确写出的学年和学期，格式无效时直接澄清。模型收到当前问题及最多八条先前用户消息。返回的 JSON 由 Pydantic 校验，字段包括 `intent`、`subjects`、`completed_subjects`、`academic_year` 和 `semesters`。明确写出的日期参数优先。常规查课保留当前消息中的显式课号，追问省略课号时才尝试从历史补全。 [路由与校验](../src/chat.py#L304)
3. **执行工具。** 查课按目标学年解析稳定科目 ID，再读课程版本、考核或开课记录。资格与查缺项读取规则并生成 `EligibilityReport`。假设资格先把明确提到的已修假设应用到档案副本，再计算目标课。推荐把请求学期交给 `recommend_subjects`，按资格、开课和固定评分返回主推荐。 [科目解析](../src/resolver.py) · [规则计算](../src/constraints.py) · [推荐计算](../src/recommender.py)
4. **返回和展示。** Python 将查询结果、未满足的先修分组和待核验条件格式化为 `ChatResponse`，携带 `answer`、`source_ids`、可选的 `tool_results` 和 `needs_clarification`。页面将来源 ID 展开为文档、页码或表格行、适用学年和链接。 [返回结构](../src/models.py#L357) · [来源展示](../app.py#L127)

例如，`After I take DSAI1102, can I take AMA3602?` 对应的有效路由为：

```json
{
  "intent": "hypothetical_eligibility",
  "subjects": ["AMA3602"],
  "completed_subjects": ["DSAI1102"],
  "academic_year": null,
  "semesters": []
}
```

以默认档案为例，Python 使用 2026/27 规则，把 `DSAI1102` 加入本次计算的已修清单。统计组满足、数学组未满足，报告返回 Ineligible 并保留 Co-requisite 待核验提示，回答引用 `SDF_RULE_AMA3602` 和 `AMA_OFFER_AMA3602`。

## 数据与验证范围

- **正式库** 由已签核的 64 条 JSON 记录构建，含 5 个学年版本、21 个仅供规则引用的科目身份、7 条开课记录和 19 条来源。5 个版本为 AMA1611（2024/25）以及 AMA1100、AMA1707、AMA3602、DSAI1102（2026/27）。本地复核库含 463 条记录，合成库含 17 条测试记录。 [正式 JSON](../data/public/demo_subjects.json) · [数据签核](demo-data-review.md)
- **当前自动测试** `python -m pytest -q` 通过 172 项。#9 的 6/6 真实 DeepSeek 验收属于当时的六个用例。新增的假设资格和新版 What-if 已有自动测试与本地回查记录，上表单独标出用户最新的真实对话结果。 [评估记录](evaluation.md)
