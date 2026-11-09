# StudyMate 项目 Guidance

开始开发前阅读 [StudyMate Blueprint](PolyU_StudyMate_Blueprint_v0.2.md)。Blueprint 定义产品范围和技术契约，本文件记录项目的工作协议。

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

## 记录新的工作协议

每次和用户敲定一条可复用的项目协议后，提醒用户把它写进本 guidance，并指出建议记录的具体约定。涉及产品范围或技术契约的决定，同时指出 blueprint 中需要同步的章节。
