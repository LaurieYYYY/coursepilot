# PolyU StudyMate

## 重建 SQLite

在项目根目录运行以下命令。

```sh
python -m pip install -r requirements.txt
python -m pytest -q
```

人工签核后，将获准分发的 JSON 放入 `data/public/`，再执行正式构建。

```sh
python -m scripts.import_sqlite
```

正式构建读取 `data/public/` 第一层的 `*.json`，输出 `data/generated/studymate.sqlite3`。每个 JSON 顶层使用实体集合名，例如 `subjects`、`subject_versions` 和 `source_refs`。可拆成多个文件，所有主键和引用在整批数据内校验。版本、改码和 intake 学年使用 `YYYY/YY`。来源记录的适用学年可以是 `unknown`。

可单独构建合成数据库或本地复核数据库。复核模式读取 `data/private/review/demo_subjects.draft.json`。同目录的 `demo_subjects.review.md` 记录逐份 SDF 的学年依据、字段位置和待签核项。

```sh
python -m scripts.import_sqlite --synthetic  # data/generated/studymate.synthetic.sqlite3
python -m scripts.import_sqlite --review     # data/generated/studymate.review.sqlite3
```

三种模式均在校验和写入完成后原子替换各自的目标文件。构建失败时原数据库仍可查询。`data/generated/` 中的数据库由 Git 忽略。

## 从干净 checkout 启动与部署

在项目根目录用 Python 3.12 创建环境。正式 JSON 随仓库发布后，可用同一套命令在本地复核构建并启动。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m scripts.import_sqlite
python -m streamlit run app.py
```

Streamlit 首个会话启动时从 `data/public/*.json` 构建正式库，同一进程中的会话共享构建结果。重启进程会重新构建，因此部署只需随仓库提供已签核的 JSON。缺少正式 JSON 时，页面会报告构建缺项。设置 `STUDYMATE_DB_PATH` 可直接读取已构建的合成库或本地复核库。

**Streamlit Community Cloud**

1. 数据签核后，提交 `data/public/` 中获准分发的 JSON 和来源记录。首次连接 Cloud 可访问的 GitHub 仓库时运行 `git remote add origin '<GitHub 仓库 URL>'`，然后运行 `git push -u origin main`。
2. 在 Community Cloud 创建应用，选择仓库、`main` 分支、`app.py` 入口和 Python **3.12**。平台从仓库根目录安装 `requirements.txt` 中的依赖并运行 `streamlit run app.py`。
3. 在 **Advanced settings → Secrets** 添加以下顶层 TOML 配置，将占位符换成实际密钥。Streamlit 将顶层字段提供给现有环境变量客户端。

   ```toml
   STUDYMATE_LLM_URL = "https://api.deepseek.com/chat/completions"
   STUDYMATE_LLM_MODEL = "deepseek-flash"
   STUDYMATE_LLM_API_KEY = "<DeepSeek API key>"
   ```

4. 打开部署地址，在浏览器完成 [线上验收路径](docs/evaluation.md#线上验收路径)，再从 Cloud 重启应用并打开页面复查。

[Community Cloud 入口与设置](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Secrets 与环境变量](https://docs.streamlit.io/develop/concepts/connections/secrets-management)

正式 demo 数据已签核。默认入口使用 `data/public/demo_subjects.json`。参见 [评估记录](docs/evaluation.md) 和 [demo 数据签核清单](docs/demo-data-review.md)。

## 试查与回查来源

下例使用本地复核库。要试查合成库，可使用 `TEST-OLD-A`、`2026/27` 和 `studymate.synthetic.sqlite3`。服务默认读取正式库，`STUDYMATE_DB_PATH` 可为一次运行选用其他数据库。

```sh
STUDYMATE_DB_PATH=data/generated/studymate.review.sqlite3 python - <<'PY'
from src.repository import SubjectVersionNotFoundError, get_subject, open_repository
from src.resolver import resolve_subject
from src.retrieval import search_knowledge

for code, year in [('AMA1611', '2024/25'), ('AMA1611', '2026/27'),
                   ('AMA1611', '2025/26'), ('DSAI1102', '2026/27')]:
    try:
        for result in resolve_subject(code, year):
            print(result.model_dump_json())
            print('Assessment:', get_subject(result.subject_id, year).assessment)
            print('Syllabus:', get_subject(result.subject_id, year).content)
            with open_repository() as repository:
                for source_id in result.source_ids:
                    print(repository.get_source_ref(source_id).model_dump_json())
    except SubjectVersionNotFoundError as error:
        print(error, error.source_ids)

print(search_knowledge('Credits for AMA1611 in 2026/27?', None).model_dump_json())
PY
```

`resolve_subject` 依序查当年课号、已生效且核验过的 `previous_code`、课名。返回值为候选列表。多个同名候选或多个适用的改码目标会标记 `is_ambiguous`。无匹配时返回空列表。查到身份但所有候选都缺少目标学年记录时抛出 `SubjectVersionNotFoundError`。`get_subject` 对已知身份的缺年也抛出该异常，对未知 ID 抛出 `KeyError`。

`search_knowledge(question, subject_ids)` 要求问题包含一个明确学年。传入稳定科目 ID 可限定检索范围，传 `None` 则按问题中的课号、课名和关键词检索。证据逐条注明学年与来源 ID。考核记录缺失时，`SubjectView.assessment` 为 `None`，考核检索返回空证据。规则中的 `null` 表示未知，已核验的 `{"all":[]}` 表示明确无该限制。

`SubjectView.content` 从 `subject_contents` 读取所查学年的英文摘要、主题标签和来源 ID。没有该学年大纲时返回 `None`。用 `search_knowledge('Syllabus for AMA1120 in 2026/27?', None)` 可查大纲证据。

开课检索识别 `S1`、`Sem 1`、`Semester 1`、`first semester`、`Semesters 1 and 2`、`Summer Term` 等学期写法。指定学期时只返回所问学期的开课证据。目标学期无记录时，调用方可将空的开课证据显示为 `unknown`。未指定学期时，每条已有开课记录都保留学期标签。问题中的课号均无匹配时返回空证据。

## 本地英文 Chatbot

在项目根目录构建合成库，并设置支持 JSON object 响应模式的 Chat Completions 接口。将示例 URL 和模型名换成实际服务的配置。服务要求认证时，通过环境变量 `STUDYMATE_LLM_API_KEY` 提供 Bearer token。

```sh
python -m scripts.import_sqlite --synthetic
export STUDYMATE_DB_PATH=data/generated/studymate.synthetic.sqlite3
export STUDYMATE_LLM_URL=http://localhost:8000/v1/chat/completions
export STUDYMATE_LLM_MODEL=your-model
python -m scripts.chat 'Is TEST-X offered in the first semester in 2026/27?'
python -m scripts.chat --target-term 2026/27-S2 'How many credits is TEST-OLD-A?'
```

命令每次处理一条问题。`--target-term` 默认为 `2026/27-S2`，问题省略学年时使用该选项的学年。也可把 `STUDYMATE_DB_PATH` 指向本地复核库，或取消设置该变量以使用正式库。正式库仍按人工审核流程构建。

Python 调用入口为 `src.chat.run_chat(message, profile, history)`。多轮调用可传入上一轮返回的 `conversation` 和当前 `pending_preview`。模型根据当前问题、最多八条先前的用户消息和已解析的对话目标、学年、学期与任务提取意图和参数。SQLite 决定学分、考核与开课结论。回答中的方括号标注对应 `ChatResponse.source_ids`，可用 `Repository.get_source_ref` 回查。

`python -m pytest -q` 使用合成库、假客户端和模拟 HTTP 响应，运行测试无需 API 凭证。

## 本地先修图

在项目根目录安装依赖后，任选一个库启动页面。

```sh
python -m scripts.import_sqlite --synthetic
STUDYMATE_DB_PATH=data/generated/studymate.synthetic.sqlite3 python -m streamlit run app.py
```

在浏览器选择 `TEST-X`。分别选中 `TEST-A` 和 `TEST-C`，或 `TEST-B` 和 `TEST-C`，可看到 AND、OR 与整体资格满足。只选 `TEST-A` 时，图和摘要会显示 `TEST-C` 未满足。

用本地复核草稿可运行真实科目演示。

```sh
python -m scripts.import_sqlite --review
STUDYMATE_DB_PATH=data/generated/studymate.review.sqlite3 python -m streamlit run app.py
```

选择 `AMA3602`，在侧栏选中 `AMA1120` 和 `DSAI1102`。两组先修均满足，整体资格仍因 Co-requisite 未核验而未知。移除 `DSAI1102` 后，统计组未满足，整体资格变为 Ineligible。切换目标课会保留会话中已填写的已修科目。

选择 `AMA3640`，勾选已修的 `AMA1120` 和 `AMA1602`，两组先修均显示 Satisfied，并修显示 Unknown。只保留 `AMA1120` 时，统计组中的 `or equivalent` 叶节点使该组保持 Unknown。勾选 `AMA364` 会触发 Exclusion。

## Semester Planner

用复核库启动同一页面，保留默认目标学期 `2026/27-S2` 并清空已修清单。在侧栏选择 `data_visualization`，推荐会显示 DSAI1102 的兴趣匹配和大纲来源。换成 `differential_calculus` 时，AMA1707 排在前面并显示相应来源。将两门加入计划可看到 6 学分。把 **Maximum credits** 改为 3，计划会显示超额并保留两门课。移除 AMA1707 后，计划恢复为有效，剩余 3 学分。

主推荐仅包含尚未完成、单门课资格为 `eligible`、目标学期有已核验开课记录的科目。开课或资格待核实的候选单列。推荐按单门课计算，计划则用完整的已选清单检查科目之间的排除冲突。重复科目会报错，学分只计一次。缺少已核验学分时总学分显示未知，已知部分超出上限时仍会报告超额。

| 评分项 | 权重 | 计算方法 |
| --- | ---: | --- |
| 兴趣 | 60% | 将兴趣转成小写并把空格和连字符转为下划线。用匹配的不同标签数除以所选的不同标签数。 |
| 考核 | 25% | 对启用的偏好各算一项，取命中比例。含项目的正权重考核项命中项目偏好，正权重考核项中未列出 Exam、Examination 或 Final Exam 类名称时命中避免期末考试偏好。Final Written Examination 等带考试形式的期末考试名称也计入。 |
| 专业相关性 | 15% | 只读取同专业同入学年已核验规则的 `requirements.relevant_subject_ids`。该完整名单中的科目得满分。复核库当前缺少此规则，显示未知。 |

无偏好、已核验未匹配及证据未知的项均得 0 分，理由分别显示，权重保持固定。各项的加权得分保留六位小数。同分按规范化的课程代码、稳定科目 ID 升序排列。

## What-if 与页面 Chatbot

用合成库启动页面。在侧栏将 TEST-A 设为已修，选择 TEST-X 为目标课。进入 **What-if**，选择 **Add a completed subject** 和 TEST-C，再点 **Preview**。预览显示 TEST-X 从 Ineligible 变为 Eligible，先修图中的 TEST-C 已满足，TEST-X 进入主推荐。点 **Cancel** 丢弃预览，再预览一次并点 **Apply**，确认侧栏、先修图、主推荐和计划一起更新。

用复核库启动页面，将 DSAI1102 和 AMA1707 加入计划。在 **What-if** 选择 **Adjust the credit cap**，将拟议上限设为 3，预览会显示两门合计 6 学分，超出上限。分别尝试 **Cancel** 和 **Apply**。如果预览后编辑了档案或切换了目标课，第一次点击 **Apply** 会刷新预览，再点一次才应用。

使用上文的 LLM 环境变量启动 Streamlit。在 **Chatbot** 提交 `Can I take TEST-X?`，再追问 `Which subjects do I need to take?`，展开 **Answer sources** 查看先修依据。在预览加入 TEST-C 期间、Cancel 后及 Apply 后各问一次 `Can I take TEST-X?`。预期依次为 Ineligible、Ineligible、Eligible。也可以在 Apply 前问 `After I complete TEST-C, can I take TEST-X?`，查看仅对该次回答生效的假设。
