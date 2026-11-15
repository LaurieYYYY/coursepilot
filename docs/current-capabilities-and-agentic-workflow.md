# CoursePilot 当前功能与技术实现

*An AI Academic Planning Assistant for PolyU Students (Student Project)*

本文记录当前本地提交候选版。CoursePilot 支持英文课程问答、科目级资格判断和单学期选课规划。默认档案为 **Applied Mathematics · 2025/26 intake · 2026/27 Semester 2**，学分上限为 15。页面默认打开 **Chat**，并提供 **Interactive Prerequisite Graph**、**Interactive Semester Planner** 和 **What-if**。侧栏可直接更新已修科目、兴趣、考核偏好和学分上限。 [Streamlit 入口](../app.py)

> CoursePilot combines conversational AI with a versioned academic knowledge base and explicit rules to help students check requirements and build a semester plan.

## 功能与技术贡献

| 功能 | 用户可以做什么 | 技术实现与可展示结果 |
| --- | --- | --- |
| **Basic Feature · English Chat** | 用课号或课名查学分、大纲、考核和开课情况。可以比较科目的考核和兴趣匹配，也可以追问选课资格、剩余先修和学期推荐。 | 模型把英文提问转成结构化动作，Python 解析科目与时间并调用对应服务。答案可展开 **Answer sources**。例如比较 AMA3602 与 AMA3640 时，两门课均为 60% Examination，其余考核项目和来源分别显示。 [对话实现](../src/chat.py) |
| **TC1 · Version-aware Academic Knowledge Base** | 按所问学年查科目。可用已核验旧课号查当前版本，也可查看历史记录。 | 导入脚本校验 JSON 的主键和引用，再生成 SQLite。稳定的 `subject_id` 关联学年版本、改码、考核、规则、开课和来源。查询 AMA1611 时，2024/25 返回历史版本，2026/27 解析为 DSAI1102，两次均为 3 学分并引用相应证据。 [导入脚本](../scripts/import_sqlite.py) · [科目解析](../src/resolver.py) |
| **TC2 · Interactive Prerequisite Graph** | 选择目标科目，查看整体资格、Pre-requisite、Co-requisite 和 Exclusion，切换已修科目后查看条件变化。 | Python 递归计算 AND/OR 条件，生成包含来源的 `proof_trace`。图和资格摘要读取同一次计算。AMA3602 有统计和数学两组先修。确认已修 AMA1751 后，数学组满足，统计组仍需一个替代项。 [规则计算](../src/constraints.py) · [先修图](../src/graph.py) |
| **TC3 · Interactive Semester Planner** | 看目标学期的推荐、展开推荐理由、加课或移除计划项，并查看学分与约束提示。 | 主推荐要求科目未修、资格为 Eligible 且当期有已核验开课记录。排序使用兴趣标签 60%、考核偏好 25%、专业相关性 15%，同分按课号排序。资格或开课有待查项的候选可在 **Subjects to verify** 查看。计划校验逐科检查开课、规则、排除冲突、已修及重复项，并校验总学分。 [推荐实现](../src/recommender.py) · [计划校验](../src/planner.py) |
| **What-if · 档案预览** | 在 What-if 预览加入已修科目或调整学分上限。也可在 Chat 提议新增或纠正已修记录，以及一次调整兴趣、考核偏好和学分上限。 | 程序在档案副本上重算资格、推荐、先修图与计划。Chat 显示简版预览，What-if 显示详细变化。两处共用 **Apply** 和 **Cancel**。若档案或图的目标课已变，第一次 Apply 刷新预览供再次确认。 [预览实现](../src/planner.py) · [界面联动](../app.py) |

## 多轮对话与档案状态

| 示例 | 当前行为 |
| --- | --- |
| `Can I take AMA3602?` → `What else do I need?` | 可以沿用已解析的目标科目，并列出未满足的先修分组和组内替代项。当前问题明确写出的科目优先于历史。 |
| `Can I take AMA3602?` → `I forgot I already completed AMA1751. What else do I need?` | 同一轮可以提议新增已修，并用这次预览计算剩余条件。回答说明使用了预览。点 **Apply** 后，先修图和普通问答才使用更新后的档案。 |
| `Suppose I complete DSAI1102. Can I take AMA3602?` | 以空白档案为例，这次计算满足统计组，并显示数学组仍未满足。假设仅用于本次动作及相关澄清，普通问答继续读取已确认档案。 |
| `What can I take in Semesters 1 and 2?` → `Semester 1, please.` | 当一次推荐要求选定一个学期时，Chat 先请用户选择。后续答复可填入待澄清的学期，保留原任务其余参数。 |
| `Focus on machine learning, avoid final exams if possible, and take no more than 12 credits.` | 三项偏好作为同一份预览，显示变更及排序和计划受影响的部分。若当前学年没有对应主题标签，预览会提示。 |

## Agentic Workflow

```mermaid
flowchart TD
    A["英文提问、会话状态、最多八条先前用户消息"] --> B["DeepSeek 提出 Action Plan"]
    B --> C["Python 校验动作、参数、依赖与档案范围"]
    C --> D["解析科目及学期，调用 SQLite 和规则服务"]
    C --> F["资料或参数不足时，提示缺项或请求澄清"]
    D --> E["程序生成结论、候选段落与来源"]
    E --> G["有可选段落时，模型选择顺序和版式"]
    G --> H["Python 校验选择并渲染答案与引用"]
    E -->|"无需选择或回退"| H
    D --> I["档案提议生成 What-if 预览"]
    I --> J["用户 Apply，Chat、Graph 和 Planner 读取更新后的档案"]
```

1. **规划。** 模型读取问题和结构化 `ConversationState`，输出一个新的有序动作列表，或补充、修订已有任务。每轮可处理多个请求。Python 使用 Pydantic 校验动作及参数，检查动作依赖，按显式输入、可靠上下文和档案默认值确定范围。若多种解释会改变结果，保存待澄清任务。
2. **执行。** 查课按学年解析科目。资格与推荐按各动作选定的已确认档案、待确认预览或临时假设运行。学分、规则结论、排序、学期和引用来自 SQLite 与 Python 服务。计划中的科目保存在独立清单，先修只读取已修科目。
3. **组织答复。** 有可选版式时，第二次模型调用只选段落顺序和版式，例如先给资格结论，或先列剩余先修。程序固定事实和来源，检查段落覆盖后渲染。调用失败或选择无效时显示原有结构化答复。
4. **确认变更。** Chat 可提出修改。**Apply** 更新会话档案，**Cancel** 丢弃提议。侧栏的直接编辑作用于当前会话档案，图与计划由 Python 重算。

例如，上文关于 AMA1751 的追问可以生成这两个动作。第二个动作继承当前目标课 AMA3602，并引用第一个动作创建的预览。

```json
{
  "mode": "new",
  "actions": [
    {"type": "propose_completed", "subject": "AMA1751"},
    {"type": "prerequisites", "profile": {"kind": "action_preview", "action": 1}}
  ]
}
```

[动作与状态定义](../src/models.py) · [路由与执行](../src/chat.py) · [答复校验](../src/chat_reply.py)

## 数据覆盖与解释边界

- 提交候选库合并两份公开 JSON，共 **139 条记录**。包含 **10 门 2026/27 科目**和 **1 个历史学年版本**，以及 20 条暂定开课记录和 50 条来源。2026/27 中有 **9 门**列于 Semester 2。课程目录按学年展示，所以可查课程数和可推荐课程数不同。 [数据核验清单](demo-data-review.md)
- 空白档案在 Semester 2 的主推荐为 **AMA1707、DSAI1102**。两门均满足规则和开课条件，得分同为 0。加入 **Data visualization** 兴趣后，DSAI1102 的得分为 **0.60**，升到第一。当前数据没有对应 cohort 的已核验 `ProgrammeRule`，专业相关性显示 Unknown。推荐属于科目级选课辅助，毕业要求和实时注册状态需查相应官方系统。 [推荐逻辑](../src/recommender.py)
- 学年版本缺失、仅有规则引用身份以及字段缺失各有提示。开课以暂定表为证据。问 AMA1120 的 Semester 1 开课时，先回答 Semester 1，再补充 Semester 2、Summer Term。资格独立计算。即使已完成 AMA1751 和 DSAI1102，AMA3602 的两组先修均满足，整体资格仍因 Co-requisite 未列而为 **Unknown**。先修图展示目标课的先修表达式，Co-requisite 和 Exclusion 的判断显示在资格摘要。 [数据核验清单](demo-data-review.md) · [开课与资格实现](../src/chat.py)

## 验证与演示

| 验证 | 结果 |
| --- | --- |
| 提交候选版自动测试 | 287/287。两份公开 JSON 合并导入 139 条，SQLite 完整性与外键检查通过。 |
| 提交候选版 Streamlit AppTest | 使用合并库与模拟 LLM，跑通改码查询、AMA1751 预览确认和图更新、兴趣排序，以及 6 学分计划预览降至 3 学分上限后触发校验。 |
| 对话评估 | 固定评估库的模拟结果为每项 40/40。M4 的真实 DeepSeek 试跑与其日志重放各为每项 17/17。四项指标为动作规划、上下文解析、状态一致性、证据回答准确性。扩充库的真实 LLM 彩排待完成。 |

三分钟演示可以用同一条路径串起三项技术贡献：**用旧码查 DSAI1102 → 确认已修 AMA1751 并查看 AMA3602 的剩余先修 → 把推荐科目加进计划后预览学分上限**。 [英文 Demo Script](final-demo-script.md) · [完整评估记录](evaluation.md)
