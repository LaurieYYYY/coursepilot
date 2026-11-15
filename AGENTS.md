# CoursePilot 项目 Guidance

开始开发前阅读 [CoursePilot Blueprint](PolyU_StudyMate_Blueprint_v0.2.md)。Blueprint 定义产品范围和技术契约，本文件记录项目的工作协议。

## 产品名称与界面

- 页面、Chat 和提交材料使用 **CoursePilot**。副标题使用 *An AI Academic Planning Assistant for PolyU Students (Student Project)*。部署继续使用现有的 `STUDYMATE_*` 环境变量。
- Chat 是默认标签页。**Interactive Prerequisite Graph**、**Interactive Semester Planner** 和 What-if 有各自入口，共用已确认档案。默认视图优先显示结论和操作，用户可以展开依据、来源和详细预览。
- Chat 的科目目录展示目标学年有版本记录的科目。Semester Planner 按目标学期和已核验的资格独立决定推荐。
- Chat 的资格和先修答复为目标学年中已解析的科目提供 **View prerequisite graph →**。入口在同一个会话内打开对应科目的图，并用已确认档案计算。基于预览或假设的答复注明图使用已确认档案。打开图本身不确认任何修改。
- 偏好预览成功应用后，Chat 显示 **View updated recommendations →**。入口在同一个会话内切到 Semester Planner，使用已确认档案。Cancel 或待再次确认的刷新预览不显示新确认提示。

## COMP4431 提交与演示

- 提交版保留 Applied Mathematics、2025/26 intake、2026/27 Semester 2 的试点档案。科目目录包含 10 门 2026/27 科目，扩充批次为 AMA1110、AMA1120、AMA1501、AMA1602、AMA1751、AMA3640。空白或未列的规则字段继续保留为 Unknown。
- Canvas 交源码 ZIP 和 PPTX。提交 ZIP 中的 README 记录组员姓名和学号、功能及运行方式。GitHub 和 Streamlit 链接可用于访问。三分钟录屏用于彩排或备份，现场按课程要求用英语展示。具体操作与本地课程说明见 [Demo Script](docs/final-demo-script.md)。
- 源码 ZIP 包含英文 `README.md`、`app.py`、`src/`、`scripts/`、`requirements.txt`、`.streamlit/config.toml`、`data/public/`、`tests/` 和 `data/fixtures/`。开发说明留在仓库。组员姓名和学号只填在交 Canvas 的副本。用解压后的目录复验建库和测试。

## Git 版本管理 SOP

项目采用单人、本地优先的工作流。`main` 保持可运行，提交以可独立验收的改动为单位。涉及共享接口、数据迁移或较大重构时，先开短期任务分支，例如 `task/versioned-import`，验收通过后再合入 `main`。如已配置 private remote，收工前推送已验收的提交作为备份。

### 初始化与文件范围

首次提交前先设置 `.gitignore`，再检查准备纳入版本控制的文件。

| 纳入版本控制 | 保留在本地或部署环境 |
| --- | --- |
| 源码、测试、依赖配置、README、blueprint 和项目 guidance | 虚拟环境、Python 缓存、pytest 缓存 |
| 合成 fixtures、已核验且允许分发的 JSON、来源清单 | 原始资料 PDF、受限 Programme Requirement Document、个人资料 |
| SQLite 导入脚本和数据库重建说明 | 可从受版本控制的数据重建的 SQLite 文件、`.env`、Streamlit Secrets 和 API keys |

### 每张任务卡的交付流程

1. 开工前用 `git status --short` 检查工作区，把任务范围和验收条件交给 agent。
2. 交付后运行相关测试，并用 `git diff` 检查改动。真实课程数据变动时，核对修改的字段和官方来源。
3. 按文件暂存，用 `git diff --cached` 审查即将提交的内容。共享模型、受影响的 fixtures、调用方和测试随同一项变更提交。提交信息描述实际改动，例如 `Add shared data models and synthetic fixtures`。
4. 已推送的提交需要撤销时，用 `git revert` 创建一条可追踪的撤销记录。

### 里程碑

- `demo-ready` 标记通过彩排的版本。
- `submission` 标记实际用于生成和验证提交包的 commit。
- 打标签前从干净目录按 README 验证项目。当 SQLite 导入流程就绪后，里程碑版本应能用同版本的 JSON 和导入脚本重建 SQLite、运行测试并启动应用。

## 开课记录与检索

- 用 `subject_id`、`academic_year` 和 `semester` 唯一标识一条 `Offering`。统一用 `S1`、`S2`、`S3` 表示 Semester 1、Semester 2 和 Summer Term。官方表格列出多个学期时，每个学期各存一条记录，引用同一表格行。
- `offered` 表示科目列于该学期的官方开课表，并保留表格的暂定性质。`not_offered` 需要明确的否定证据。表格空白、未列出的学期及数据库缺失记录均视为 `unknown`。实际注册和席位状态由 PolyU 的注册系统确认。
- 用户指定学期时，按科目、学年和学期精确筛选。目标学期缺记录时，显示该学期的状态未知。用户未指定学期时，可以返回该学年已有的开课记录，每条注明学期。
- Chatbot 先回答每个被问到的学期，再补充同一科目、同一学年其他已核验的开课学期。目标学期的判断只依据该学期的记录。英文回答用 `is listed for` 描述暂定开课安排，并附相应来源。
- 原始开课表截图和提取草稿留在本地。核验时记录官方页面 URL、适用学年、表格行和查阅日期。人工签核并确认允许分发后，正式记录进入 `data/public/`。

## #4 真实 LLM 联调

- 已验证的本地联调配置是 DeepSeek Chat Completions，`STUDYMATE_LLM_URL` 为 `https://api.deepseek.com/chat/completions`，`STUDYMATE_LLM_MODEL` 为 `deepseek-flash`。客户端使用 JSON object 响应模式。
- 用户在本地设置 `STUDYMATE_LLM_API_KEY`。在继承这些变量的同一终端运行 Chatbot。如果配置写在被 Git 忽略的 `.env`，启动前显式加载。联调记录只写密钥是否已配置。
- 先跑 `python -m pytest -q`，再用真实服务和本地复核库试跑。复核库缺失时，从本地草稿运行 `python -m scripts.import_sqlite --review` 重建。

```sh
export STUDYMATE_DB_PATH=data/generated/studymate.review.sqlite3
python -m scripts.chat 'Is AMA1120 offered in the first semester in 2026/27?'
python -m scripts.chat 'How many credits is AMA9999?'
python -m scripts.chat 'Compare the assessments of AMA3602 and AMA3640 in 2026/27.'
```

三条验收用例应分别先确认 Semester 1 再补充 Semester 2 和 Summer Term、明确报告未知科目、分别列出两门科目的考核权重和来源。记录实际回答及来源检查结果，将自动测试和真实 API 联调分开汇报。

## 已交付的对话追问与 What-if

- 在资格问题后，`Which subjects I need to take?` 之类的追问延续目标科目，列出未满足的 Pre-requisite 分组与组内替代项。`What can I take next?` 询问目标学期的推荐。两种回答均保留来源和未核验条件。
- `After I take X, can I take Y?` 是只读假设。LLM 从当前问题提取假设已修的 X 与目标 Y，用现有规则和一份档案副本判断 Y。只有页面 What-if 的 Apply 可以将预览写入当前会话档案。
- What-if 默认操作为 **Add a completed subject**。用已修 TEST-A、目标 TEST-X、预览加入 TEST-C 验证。预览中和 Cancel 后 Chatbot 按已确认档案回答 Ineligible，Apply 后回答 Eligible。学分上限预览继续可用。

## Conversational Academic Agent 改进协议

按[下一轮改进任务卡](docs/conversational-agent-improvement-plan.md)交付。先完成会话状态和多动作执行，再接基于证据的回复生成和 UI 联动。使用现有 DeepSeek 配置、Python、Pydantic 和 Streamlit，复用 TC1–TC3 的服务与测试。每张卡独立验收，共享契约变更随受影响的调用方、测试及 Blueprint 一起交付。

- **职责与执行权限。** LLM 提出有序的类型化 Action Plan。Python 校验动作白名单、参数、科目身份和动作依赖，再调用现有服务。SQLite 及规则、推荐、计划服务决定课程事实、资格、排名和来源。动作计划中的档案修改只生成预览。
- **会话状态。** `StudentProfile` 是当前会话唯一的已确认档案。对话状态记录当前目标课、学年、学期、任务和所需的工具结果摘要。待确认修改使用独立状态。显式信息优先，其次使用可可靠继承的对话上下文，最后使用档案默认值。多种解释会改变结果时，询问具体的目标科目或学期。
- **澄清续接。** Action Plan 表达用户是在补充待澄清的字段、改动原问题，还是开始新任务。Python 按会话中待续接的任务校验补充项，并保留其余已确认的输入，包括目标、学年和临时档案条件。续接所需的预览已失效时，明确说明并请用户确认采用哪份档案。固定句式用于回归测试。运行时依赖结构化动作和会话状态识别自然语言改写。验收比较有效工具输入、规则结果、来源和档案状态，并用真实 DeepSeek 验证改写。
- **档案修改与假设。** 「我已修 X」「我刚才说错了」可提出已修记录的新增或纠正。后续动作可明确使用同一预览的临时档案，回答要注明。`Suppose…` 一类假设只在对应计算中生效。普通问答、Graph 和 Planner 使用已确认档案。显式 **Apply** 走共享的 What-if 确认路径，**Cancel** 丢弃提议。档案或目标变化后先刷新预览，再接受确认。
- **资料覆盖与解释。** 区分当年有版本、已知科目缺当年版本、仅有规则引用身份、未知课号，以及具体字段缺失。规则引用身份可参与先修判断。资格与开课独立判断，保留 Unknown、AND/OR 分组和来源。第二次 LLM 调用只解释工具证据，引用由程序绑定。生成失败或校验失败时使用现有结构化回答。
- **联动与验收。** Graph、Planner 和 Chat 从同一已确认档案重新计算。已修变更影响资格及其下游，兴趣和考核偏好用于排序，学分上限用于计划校验。保留当前 172 项回归覆盖，新增多轮脚本。分别记录模拟路由和真实 DeepSeek 的结果、通过数及分母。用合成或获准使用的样例记录评估，密钥和私人对话留在本地。

## 记录新的工作协议

每次和用户敲定一条可复用的项目协议后，提醒用户把它写进本 guidance，并指出建议记录的具体约定。涉及产品范围或技术契约的决定，同时指出 blueprint 中需要同步的章节。
