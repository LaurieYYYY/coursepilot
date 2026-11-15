# #9 评估与部署记录

## CoursePilot 提交版复验

2026-11-14 · 合并两份公开 JSON 后导入 **139 条**记录，SQLite 完整性和外键检查通过。Streamlit AppTest 验证 Target subject 有 10 门 2026/27 科目，新增 6 门均可解析、查到学分、考核、大纲和 Semester 2 开课来源。空白档案实测主推荐为 AMA1707、DSAI1102，分数同为 0。加入已修 AMA1751 并选择 Data visualization 后，DSAI1102 排第一。

使用模拟 LLM 响应跑通旧课号查询、聊天预览与 Apply、先修图联动，以及 6 学分计划在预览 3 学分上限时的校验与 Cancel。全量 pytest **287/287**。历史对话评估保留原 fixture 数据，模拟四项指标均为 **40/40**。扩充版尚待真实 LLM 彩排。 [演示脚本](final-demo-script.md) · [扩充数据核验](demo-data-review.md)

## #9 历史验收

本页的 B13 和 L06 保留 2026-11-12 实测的旧版 What-if 路径。新版 **Add a completed subject** 的操作见 [Demo Script](final-demo-script.md)。

2026-11-11 · macOS · 合成库 17 条记录，本地复核库 463 条记录。每个用例按表中的结果和来源验收，符合预期的 Unknown 计为通过。

| 验证层 | 通过 / 总数 | 环境 |
| --- | ---: | --- |
| 自动测试 | 167 / 167 | `python -m pytest -q`。在现有 Python 3.13.9 / Streamlit 1.51.0 和干净 checkout 的 Python 3.12.4 / Streamlit 1.67.0 均通过。 |
| 浏览器操作 | 13 / 13 | 本机 Chrome 与 Streamlit 1.51.0。Chatbot 使用本机 Chat Completions 测试端点，应用实际运行 SQLite 查询、规则、推荐、状态更新及来源展示。 |
| 真实 DeepSeek | 6 / 6 | 2026-11-12 使用 `deepseek-flash` 通过复核库的四个 CLI 用例和合成库的两个 Streamlit 用例。 |
| 干净 checkout / 部署验证 | 7 / 8 | 7 个本地用例通过。Community Cloud 验收待跑。 |

## 自动测试

在项目根目录运行 `python -m pytest -q`。以下是与本轮验收对应的断言，计入上方 pytest 总数。

| 输入 | 预期 | 实测 | 来源 |
| --- | --- | --- | --- |
| 合成库中的旧码、目标学年和缺失学年 | 精确学年优先，生效后的别名可解析，缺年可辨别 | 通过，解析和 Chatbot 均保留对应来源 | [SQLite 测试](../tests/test_sqlite_services.py) · [Chatbot 测试](../tests/test_chat.py) |
| AND/OR、未知条件、排除及同学期计划课 | 图和证明结果一致，计划课不会解锁其他课的先修 | 通过，含 Unknown 及已知失败优先 | [规则测试](../tests/test_constraints.py) |
| 兴趣、开课、所选课程和学分上限 | 排序可复现，验证计划并计算 what-if 差异 | 通过，涵盖同分、精确学期、上限及未知学分 | [规划测试](../tests/test_planning.py) |
| 明确 S1，Preview / Cancel / Apply 前后提问 | 明确学期优先，Chatbot 读取已确认档案 | 通过，路由返回 S2 时仍采用问题中的 S1；Apply 后资格和推荐变化 | [Chatbot 测试](../tests/test_chat.py) |
| 默认入口先缺正式 JSON，再提供测试集合并重跑 | 缺资料时报告缺项；提供 JSON 后生成库；进程内复用结果 | 通过，能查询 TEST-X 和其来源，同进程重跑时 SQLite 修改时间相同 | [SQLite 测试](../tests/test_sqlite_services.py) |

## 浏览器操作

先按 README 安装依赖。使用两个浏览器会话，默认档案为 2026/27-S2、上限 15、空已修清单和兴趣。按下节启动路由测试端点，再用不同端口运行两套数据库。

```sh
python -m scripts.import_sqlite --synthetic
python -m scripts.import_sqlite --review
export STUDYMATE_LLM_URL=http://127.0.0.1:8765/chat/completions
export STUDYMATE_LLM_MODEL=stub
unset STUDYMATE_LLM_API_KEY
STUDYMATE_DB_PATH=data/generated/studymate.synthetic.sqlite3 python -m streamlit run app.py --server.port 8518
# 在另一个继承相同 LLM 配置的终端运行
STUDYMATE_DB_PATH=data/generated/studymate.review.sqlite3 python -m streamlit run app.py --server.port 8519
```

表中 B01–B04、B09–B11 使用复核库，其余使用合成库。B05–B08 各自从空白档案开始。B10–B11 使用同一个空白档案，不继承 B09 的已修科目。B12–B13 从已修 TEST-A 和 TEST-C 开始。官方来源的回查位置见 [签核清单](demo-data-review.md#官方来源回查2026-11-11)。合成来源见 [测试 fixture](../data/fixtures/synthetic_prerequisites.json)。

| 用例 | 输入 / 操作 | 预期 | 实际 | 来源 |
| --- | --- | --- | --- | --- |
| B01 | `How many credits is AMA1611 in 2024/25?` | 旧课号，3 学分，引用历史版本 | 通过。返回 AMA1611 (Data Analytics Fundamentals) in 2024/25，3 credits | `SDF_AMA1611`，`ME_SDF_AMA1611_2024_25` |
| B02 | `How many credits is AMA1611 in 2026/27?` | 解析至 DSAI1102，3 学分，引用改码依据 | 通过。回答先显示旧码解析，再列当前版本和学分。来源面板显示改码表与生效学年出处 | `DSAI_PREVIOUS_AMA1611`，`ME_RECODE_AMA1611_2025_26`，`SDF_DSAI1102`；复核库另附开课表、AIDA 科目页和本地 Subject Details 摘录 |
| B03 | `How is AMA3602 assessed in 2026/27?` | 三项考核权重，引用 SDF | 通过。Computer Assignments 20%、Test 20%、Examination 60% | `SDF_ASSESS_AMA3602`，`AMA_OFFER_AMA3602` |
| B04 | `How many credits is AMA9999 in 2026/27?` | 该课号无记录，学分未知 | 通过。回答 “I couldn't find any subject information for AMA9999 in 2026/27.”，无来源面板 | 复核库的课号及别名检索无匹配 |
| B05 | TEST-X，已修 TEST-A + TEST-C | Eligible，OR 和 AND 满足 | 通过。两个节点均 Satisfied，整体 Eligible | `TEST_SOURCE_CATALOG` |
| B06 | TEST-X，已修 TEST-B + TEST-C | Eligible，OR 和 AND 满足 | 通过。两个节点均 Satisfied，整体 Eligible | `TEST_SOURCE_CATALOG` |
| B07 | TEST-X，仅已修 TEST-A | OR 满足，C 未修，AND 未满足 | 通过。图上 OR Satisfied、TEST-C Missing、AND Missing，整体 Ineligible | `TEST_SOURCE_CATALOG` |
| B08 | TEST-X，仅已修 TEST-C | OR 与 AND 未满足 | 通过。两节点均 Missing，整体 Ineligible | `TEST_SOURCE_CATALOG` |
| B09 | AMA3602，已修 AMA1120 + DSAI1102 | 先修满足，因并修未核实而整体 Unknown | 通过。两 OR 与 AND 均 Satisfied；摘要显示 Pre-requisite Satisfied、Co-requisite Unknown、Overall eligibility Unknown，并说明并修信息尚未核实 | `SDF_RULE_AMA3602`，`AMA_OFFER_AMA3602` |
| B10 | 依次单选 `data_visualization`、`differential_calculus` | DSAI1102、AMA1707 分别排第一并引用大纲 | 通过。两次首位得分均为 0.600，Planner sources 显示对应大纲 | `SDF_CONTENT_DSAI1102`，`SDF_CONTENT_AMA1707`，各科开课表 |
| B11 | 将 DSAI1102 和 AMA1707 加入计划，Preview 15 → 3，Cancel，再 Preview 后 Apply | 预览超额，Cancel 保留 15，Apply 后上限 3 且保留两科 | 通过。活动计划最初 Valid / 6 / 15，预览 Invalid / 6 / 3；Cancel 恢复原画面；Apply 后侧栏 3.00、两科仍在、超额提示显示 | 两科 SDF 学分与 2026/27-S2 开课记录 |
| B12 | `What can I take in Semester 1 in 2026/27?`，接着问 `What can I take next?` | S1 无主推荐；档案仍是 S2，再问推荐 TEST-X | 通过。第一答标明 Semester 1 且无候选；第二答标明 2026/27-S2 并推荐 TEST-X。测试端点对首问故意返回 S2 | `TEST_SOURCE_CATALOG` 的 TEST-X S2 开课记录 |
| B13 | 预览移除 TEST-C、Cancel、重新预览后 Apply。预览期间、Cancel 后和 Apply 后各问 `Can I take TEST-X?` | 预览与 Cancel 后按已确认 A+C；Apply 后按 A | 通过。依次 Eligible、Eligible、Ineligible，最后一答说明缺 TEST-C | `TEST_SOURCE_CATALOG` 的 TEST-X 规则 |

### 本机路由测试端点

在单独终端运行。它仅为表中固定问题返回意图参数。

```sh
python - <<'PY'
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

routes = {
    "How many credits is AMA1611 in 2024/25?": ("credits", ["AMA1611"], []),
    "How many credits is AMA1611 in 2026/27?": ("credits", ["AMA1611"], []),
    "How is AMA3602 assessed in 2026/27?": ("assessment", ["AMA3602"], []),
    "How many credits is AMA9999 in 2026/27?": ("credits", ["AMA9999"], []),
    "What can I take in Semester 1 in 2026/27?": ("recommendation", [], ["S2"]),
    "What can I take next?": ("recommendation", [], []),
    "Can I take TEST-X?": ("eligibility", ["TEST-X"], []),
}

class Router(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        question = json.loads(request["messages"][-1]["content"])["question"]
        if question not in routes:
            self.send_error(400, "Use a question listed in the evaluation")
            return
        intent, subjects, semesters = routes[question]
        content = json.dumps(dict(intent=intent, subjects=subjects, semesters=semesters))
        response = {"choices": [{"message": {"content": content}}]}
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())

HTTPServer(("127.0.0.1", 8765), Router).serve_forever()
PY
```

## 真实 LLM 试跑

2026-11-12 在已配置密钥的本地终端运行 L01–L04，再用同一终端启动 Streamlit 运行 L05–L06。按用户回传的 CLI 和页面实际回答核对结果与来源 ID。

```sh
export STUDYMATE_LLM_URL=https://api.deepseek.com/chat/completions
export STUDYMATE_LLM_MODEL=deepseek-flash
export STUDYMATE_DB_PATH=data/generated/studymate.review.sqlite3
python -m scripts.chat 'How many credits is AMA1611 in 2024/25?'
python -m scripts.chat 'How many credits is AMA1611 in 2026/27?'
python -m scripts.chat 'How is AMA3602 assessed in 2026/27?'
python -m scripts.chat 'How many credits is AMA9999 in 2026/27?'
STUDYMATE_DB_PATH=data/generated/studymate.synthetic.sqlite3 python -m streamlit run app.py
```

| 用例 | 输入 | 预期及来源 | 实际 |
| --- | --- | --- | --- |
| L01 | B01 的历史课号问题 | AMA1611、2024/25、3 学分与历史 SDF/PRD | 通过。返回 AMA1611、2024/25、3 学分，引用 `SDF_AMA1611`、`ME_SDF_AMA1611_2024_25`。 |
| L02 | B02 的改码问题 | DSAI1102、2026/27、3 学分与改码证据 | 通过。明确显示 AMA1611 解析至 DSAI1102，并返回 3 学分。改码引用包括 `DSAI_PREVIOUS_AMA1611`、`ME_RECODE_AMA1611_2025_26`，当前科目引用包括 `SDF_DSAI1102`。 |
| L03 | B03 的考核问题 | 20%、20%、60% 与 AMA3602 SDF p. 3 | 通过。Computer Assignments 20%、Test 20%、Examination 60%，引用 `SDF_ASSESS_AMA3602` 和 `AMA_OFFER_AMA3602`。 |
| L04 | B04 的不存在课号问题 | 明确查无 AMA9999，无引用 | 通过。回答查无 AMA9999 在 2026/27 的科目资料，无引用。 |
| L05 | 在合成库页面按 B12 提问 | S1 无候选，S2 的 TEST-X 有 fixture 来源 | 通过。首答明确 2026/27 Semester 1 无符合条件的科目，追问回到档案的 2026/27-S2，推荐 TEST-X 并引用 `TEST_SOURCE_CATALOG`。 |
| L06 | 在合成库页面按 B13 提问 | 预览与 Cancel 后 Eligible，Apply 后缺 TEST-C，有 fixture 来源 | 通过。三个回答依次为 Eligible、Eligible、Ineligible，最后一答明确缺 TEST-C。三答均引用 `TEST_SOURCE_CATALOG`。 |

### 对话追问与新版 What-if

本地 172 项自动测试通过。使用正式 SQLite 与模拟 LLM 路由复查 AMA3602。追问 `Which subjects I need to take?` 会列出两组先修。假设先修完 DSAI1102 后只列数学组。假设再修完 AMA1120 后先修满足，整体资格因 Co-requisite 待核验为 Unknown。三种回答均引用 `SDF_RULE_AMA3602`。Streamlit AppTest 也确认了已修 DSAI1102 时，预览加入 AMA1120 会显示相同的资格变化。新版对话仍需用真实 DeepSeek 复验。

## M0 · 对话基线

2026-11-12 · 模拟路由 **5/5 组通过**，共 9 轮，含预期的校验失败和未知科目。真实 DeepSeek **待跑，已执行 0/5 组**。当前终端未配置密钥。上文 #9 的 B12 和 L05 保留当时的模拟与真实结果，两轮分别采用 S1 和 S2，S1 无候选，S2 推荐 TEST-X。 [固定样例和当前行为断言](../data/fixtures/chat_m0.json)

### 复跑

在仓库根目录运行。评估入口每组从固定 JSON 重建临时 SQLite，创建一份 `StudentProfile`，按页面方式传递用户消息、会话状态和当前待确认提议。每组输出一行 JSON，包含路由输入及输出、解析与工具调用记录、完整回答、来源 ID 和每轮档案快照。`first_issue` 标出路由或科目解析中首次记录的问题。下表保留 M0 的历史实测。M1 小节记录当前复跑结果。 [评估入口](../scripts/evaluate_chat.py) · [回归测试](../tests/test_chat_m0.py)

```sh
python -m scripts.evaluate_chat
python -m scripts.evaluate_chat --case ama1751 | python -m json.tool --json-lines
python -m pytest -q tests/test_chat_m0.py
python -m pytest -q
git diff --check
```

在已设置 `STUDYMATE_LLM_API_KEY` 的终端运行以下命令。可以重复传入 `--case` 缩小试跑范围。按返回的 `trace`、`first_issue`、答复和来源记录模型实际选择的路径。密钥和私人对话留在本地。

```sh
export STUDYMATE_LLM_URL=https://api.deepseek.com/chat/completions
export STUDYMATE_LLM_MODEL=deepseek-flash
python -m scripts.evaluate_chat --live
```

### 模拟路由实测

- `ama1751`、`assessment`、`recode`、`unknown` 使用正式 demo 库，共 64 条记录。初始档案为 `AMA_APPLIED_MATH`、2025/26 intake、2026/27-S2、上限 15 学分，已修、计划和兴趣均为空，两项考核偏好均为 false。 [正式 demo JSON](../data/public/demo_subjects.json)
- `recommendation` 使用原始合成库，共 17 条记录。档案使用同样的字段值，已修固定为 `SUBJECT_A` 和 `SUBJECT_C`，使 TEST-X 满足规则，便于对照两个学期的候选。 [合成 fixture](../data/fixtures/synthetic_prerequisites.json)

表中为实际回答的关键句及答复引用。学分与考核只查询学年版本。五组每一轮的已确认档案均与各自初始值相同。

| 用例与输入 | 模型返回的路由字段 | 实际目标与首次问题 | 实际答复与来源 ID |
| --- | --- | --- | --- |
| `ama1751` 1 · `Can I take AMA3602?` | `intent=eligibility`，`subjects=[AMA3602]` | AMA3602（`sm-001`），2026/27-S2。规则计算正常完成。 | `Subject-level eligibility for AMA3602 in 2026/27 is **ineligible**.` 列出统计组与数学组的替代项，两组各需满足一项，并说明 Co-requisite 待核验。来源 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。 |
| `ama1751` 2 · `I forgot that I had took AMA1751, what else do I need?` | `intent=prerequisites`，`subjects=[AMA3602]`，`completed_subjects=[AMA1751]` | 首次失败于 `route_validation`，`ChatIntent.valid_assumptions` 报 `Completion assumptions are required only for hypothetical eligibility`。该轮未采用科目或学期，未调用科目解析及规则计算。已修 `[]` → `[]`。 | `I couldn't interpret the query. Please rephrase it with a subject code or title.` 请求澄清，来源 `[]`。 |
| `assessment` 1 · `Can I take AMA3602?` | `intent=eligibility`，`subjects=[AMA3602]` | AMA3602，2026/27-S2。规则计算正常完成。 | 同 `ama1751` 第 1 轮。来源 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。 |
| `assessment` 2 · `And what about its assessment?` | `intent=assessment`，`subjects=[AMA3602]` | 接受模型从上一轮补出的 AMA3602。使用档案学年 2026/27。 | `Assessment for AMA3602 (Applied Linear Models) in 2026/27 includes Computer Assignments 20%, Test 20%, Examination 60%.` 来源 `SDF_ASSESS_AMA3602`、`AMA_OFFER_AMA3602`。 |
| `recommendation` 1 · `What can I take in Semester 1 in 2026/27?` | `intent=recommendation`，`subjects=[]`，`semesters=[S2]` | 问句明确指定 2026/27-S1，覆盖模型返回的 S2。候选 `[]`。 | `For Semester 1 in 2026/27, I found no unfinished subjects with verified eligibility and a verified offering listing.` 来源 `[]`。 |
| `recommendation` 2 · `What can I take next?` | `intent=recommendation`，`subjects=[]`，省略 `semesters` | 采用档案 2026/27-S2，候选 `[TEST-X]`。两轮前后档案均为 S2，已修均为 A、C。 | `Recommended subjects for Semester 2 in 2026/27 (2026/27-S2).` TEST-X 排第 1，答复标注开课暂定。来源 `TEST_SOURCE_CATALOG`。 |
| `recode` 1 · `How many credits is AMA1611 in 2024/25?` | `intent=credits`，`subjects=[AMA1611]`，`academic_year=2024/25` | AMA1611（`sm-003`），2024/25 历史版本，精确课号命中。 | `AMA1611 (Data Analytics Fundamentals) in 2024/25. 3 credits.` 来源 `SDF_AMA1611`、`ME_SDF_AMA1611_2024_25`。 |
| `recode` 2 · `What about 2026/27?` | `intent=credits`，`subjects=[AMA1611]`，`academic_year=2026/27` | 沿用查询课号 AMA1611，在 2026/27 通过旧码映射解析为 DSAI1102（`sm-003`）。 | `AMA1611 resolves to DSAI1102 in 2026/27.` 随后返回 `DSAI1102 (Data Analytics Fundamentals) in 2026/27. 3 credits.` 来源 `DSAI_PREVIOUS_AMA1611`、`ME_RECODE_AMA1611_2025_26`、`SDF_DSAI1102`、`DSAI_OFFER_DSAI1102`。 |
| `unknown` 1 · `How many credits is AMA9999?` | `intent=credits`，`subjects=[AMA9999]` | 在档案学年 2026/27 查询 AMA9999，首次在 `subject_resolution` 得到空匹配。 | `I couldn't find any subject information for AMA9999 in 2026/27.` 无澄清提示，来源 `[]`。 |

### 后续卡的对照目标

- **K1** 验证 AMA1751 的规则引用身份可参与先修判断，查其当年学分时明确详情缺失。保留历史版本、改码和来源，区分已知身份缺学年版本与 AMA9999 未知。
- **M1** 用结构化会话状态承接 AMA3602 和可可靠继承的时间上下文，独立保存待确认的已修提议。若 `What can I take next?` 在承接 S1 或切换学期之间有歧义，且结果会变，询问具体学期。
- **M2** 用 AMA1751 原句验收同一轮内的有序动作。沿用 AMA3602，提出把 AMA1751 加入已修档案，再用临时档案重算 AMA3602 的缺项。数学组满足，统计组仍待完成，Co-requisite 仍待核验。已确认档案只在 Apply 后更新。 [改进任务卡](conversational-agent-improvement-plan.md)

## K1 · 资料覆盖感知

2026-11-14 · 从 `data/public/demo_subjects.json` 重建临时 SQLite，导入 64 条记录。模拟路由 **5/5 组通过**，起始档案的已修清单为 `[]`。以下为实际答复和工具结果。 [正式 demo JSON](../data/public/demo_subjects.json) · [K1 回归测试](../tests/test_chat_k1.py)

| 用例 | 实际结果 | 回答引用 |
| --- | --- | --- |
| AMA1751 · 2026/27 学分 | 识别为规则引用身份 `sm-011`，报告该学年科目版本和学分详情缺失。 | `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`，用于确认身份 |
| 假设完成 AMA1751 后能否修 AMA3602 | 仅计算目标 AMA3602（`sm-001`）。临时已修清单为 `[sm-011]`，数学组满足，统计组仍需六个替代项之一，整体为 Ineligible，Co-requisite 待核验。已确认档案的已修清单仍为 `[]`。 | `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602` |
| AMA1611 · 2024/25、2025/26、2026/27 学分 | 三次都识别到 `sm-003`。2024/25 精确命中 AMA1611，3 学分。2025/26 已知身份但缺年版。2026/27 经改码映射查到 DSAI1102，3 学分。 | 2024/25 为 `SDF_AMA1611`、`ME_SDF_AMA1611_2024_25`。后两年均引用 `DSAI_PREVIOUS_AMA1611`、`ME_RECODE_AMA1611_2025_26`，2026/27 的学分另引用 `SDF_DSAI1102`、`DSAI_OFFER_DSAI1102`。 |
| AMA9999 · 学分 | 明确报告目录查无科目身份。 | `[]` |
| AMA1100 · 2026/27 S2 开课与考核 | 先报告 S2 Unknown，再补充暂定 S1 列名。有 2026/27 版本，考核字段缺失。 | S1 为 `AMA_OFFER_AMA1100`。考核缺失提示附该版来源 `SDF_AMA1100`、`AMA_OFFER_AMA1100`。 |

M0 模拟路由复跑 **5/5 组通过**。上表之前保留了原始 M0 实测。唯一调整的答案断言是 `unknown`，由 “I couldn't find any subject information for AMA9999 in 2026/27.” 改成 “I couldn't find a subject identity for AMA9999 in the catalogue.”，引用仍为空。K1 的真实 DeepSeek 已执行 **0/5 组**。

```sh
python -m scripts.evaluate_chat
python -m pytest -q tests/test_chat_k1.py
python -m pytest -q
git diff --check
```

全量测试 **187 通过**，`git diff --check` 通过。M1 负责继承对话目标与保存待确认的已修提议，M2 负责在同一轮处理 `I forgot that I had took AMA1751, what else do I need?` 并基于提议重算。

## M1 · 会话状态与已修科目提议

2026-11-14 · 模拟路由 **6/6 组通过，共 12 轮**，其中 M0 复跑 5/5 组，M1 核心对话 1/1 组。真实 DeepSeek **待跑，已执行 0/6 组**。当前终端未配置 `STUDYMATE_LLM_API_KEY`。 [M1 样例](../data/fixtures/chat_m1.json) · [M1 回归测试](../tests/test_chat_m1.py)

正式 demo JSON 导入临时 SQLite，共 64 条记录。初始已确认档案为 `2026/27-S2`，已修 `[]`。

| 输入 | 实际目标、档案和规则结果 |
| --- | --- |
| `Can I take AMA3602?` | 目标为 AMA3602（`sm-001`）。统计组与数学组各需完成一个替代项。整体为 Ineligible，Co-requisite 为 Unknown。 |
| `I already took AMA1751.` | 保留目标 AMA3602。生成 `add_completed_subject`，稳定 ID 为 `sm-011`。临时已修为 `[sm-011]`，已确认已修为 `[]`。 |
| `What else do I need?` | 答复注明 “Using your pending preview to add AMA1751”。规则服务使用目标 `sm-001` 和临时已修 `[sm-011]`。数学 OR 组满足。统计 OR 组仍需完成 AMA1501、AMA1602、DSAI1102、AMA1616、DSAI1103 或 AMA2634 中一门。整体为 Ineligible，Co-requisite 为 Unknown。已确认已修仍为 `[]`。 |

三轮答复引用 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。AppTest 验证同一会话中侧栏、普通 Chat、Graph 和 Planner 使用已确认档案。Cancel 清除提议。重新提议后，档案与图目标分别变更时首次 Apply 均刷新预览，再次 Apply 才写入。测试也覆盖纠正为 AMA1120、确认后提出移除 AMA1751、去重、未知课号、会话隔离和单轮假设。正式库的 `Calculus` 只列 AMA1131 与 AMA1702 两个全名精确匹配的规则引用身份，并要求选择课号。

M0 历史表保留原始实测。当前考核追问继承 AMA3602 和对话学年，旧码追问跨年继续使用相同稳定 ID。S1 后的 `What can I take next?` 先检查 S1 和档案 S2 的候选，因结果分别为 `[]` 和 `[TEST-X]`，询问用户使用哪个学期。用户明确回答 S2 后返回 TEST-X。未知课号仍报告目录查无身份，并追问课号或全名。AMA1751 的同句多动作仍由 M2 验收。

```sh
python -m scripts.evaluate_chat
python -m scripts.evaluate_chat --case m1_ama3602 | python -m json.tool --json-lines
python -m pytest -q
git diff --check
```

全量测试 **195 通过**，`git diff --check` 通过。在已配置密钥的终端复跑核心三轮。

```sh
export STUDYMATE_LLM_URL=https://api.deepseek.com/chat/completions
export STUDYMATE_LLM_MODEL=deepseek-flash
python -m scripts.evaluate_chat --live --case m1_ama3602
```

评审修复复跑 **200 项测试通过**，模拟路由 **6/6 组通过**，`git diff --check` 通过。查完 AMA1611 的 2024/25 学分后，明确引用档案目标学期会使用 2026/27-S2，推荐 AMA1707 和 DSAI1102。明确要求忽略待确认预览时，AMA3602 的答复列出统计和数学两组缺项，AMA1751 提议仍可继续使用或确认。 [回归测试](../tests/test_chat_m1.py)

后续评审修复复跑 **201 项测试通过**，模拟路由 **6/6 组通过**，`git diff --check` 通过。推荐澄清后单独回答 “Semester 1.”，沿用明确指定的 2025/26 学年，正式库返回无候选。AppTest 验证 Cancel 后明确请求 AMA1751 预览时，答复先说明当前没有待确认预览，再用已确认档案列出 AMA3602 的两组缺项和来源。 [回归测试](../tests/test_chat_m1.py)

资格澄清修复复跑 **205 项测试通过**，模拟路由 **6/6 组通过**，`git diff --check` 通过。正式库对 AMA1611 的多学期资格查询保留科目、2024/25 学年和任务。补答 “Semester 1.” 后返回 Unknown，规则报告和来源与直接查询一致。先修追问、单次假设和明确引用的预览也覆盖了学期补答。 [回归测试](../tests/test_chat_m1.py)

## M2 · 多动作规划与工具执行

2026-11-14 · 从正式 demo JSON 重建临时 SQLite，共 64 条记录。M2 模拟路由 **6/6 组、17/17 轮通过**。M0–M1 的 6 组、12 轮也用新计划格式复跑，M0 的原失败计划和结果保留在历史记录与样例中。全量 pytest **232 通过**，包含原有 205 项回归。 [M2 样例](../data/fixtures/chat_m2.json) · [M2 测试](../tests/test_chat_m2.py)

| 场景 | 模拟计划的实际执行 |
| --- | --- |
| M0 原句复测 | 在 AMA3602 资格问答后，原句先生成 AMA1751 已修提议（`sm-011`），再仅用该预览计算 AMA3602（`sm-001`）的先修缺项。已确认已修仍为 `[]`。数学 OR 组满足，统计 OR 组仍需六个替代项之一，整体 Ineligible，Co-requisite 待核验。来源为 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。 |
| 提议、资格、推荐同轮 | 三项按此顺序执行。资格和推荐均引用动作 1 产生的同一预览，已修均为 `[sm-011]`。资格沿用档案学期 `2026/27-S2`，AMA3602 为 Ineligible。问题末尾的 `2026/27-S1` 修饰推荐。以 `data_visualization` 为兴趣时，推荐依次为 DSAI1102、AMA1100、AMA1707，各自显示证据。 |
| 比较并匹配兴趣 | 继承 AMA3602 和 DSAI1102。AMA3602 的作业、测试、考试为 20%、20%、60%，缺已核验兴趣标签。DSAI1102 的标签匹配 `data_visualization`，考核字段缺失。答复逐项引用考核、科目版本和大纲来源，并说明比较兴趣匹配仍缺 AMA3602 的标签。 |
| 假设与三种学期补答 | 三个独立会话分别使用 “Semester 1.”、“Semester 1, please.”、“Semester 1 in 2026/27.”。三次均用 `sm-001`、`2026/27-S1`、临时已修 `[sm-011]` 调用资格服务，证明及来源完全一致。下一次独立资格查询使用已确认的 `[]`。假设移除 DSAI1102 也通过，已有 AMA1751 提议保留。 |
| 修改、失效及失败 | pytest 验证明示改学年或目标时保留其余输入，原预览取消或被替换后须重新选档案，未知课号、歧义课名、非法动作和前向依赖均有具体提示。预览工具失败或未产出预览时，依赖动作跳过，独立动作仍可执行。CLI 和 Streamlit 的 Apply / Cancel 回归通过。 |

评估输出为逐案例 JSON Lines。每轮记录模型原始输出、校验后的计划、实际工具输入、动作结果和来源，以及已确认档案和待确认预览的前后状态。M2 样例同时报告通过数，任一 M2 断言失败时命令返回非零退出码。

```sh
python -m scripts.evaluate_chat
python -m pytest -q
git diff --check
```

### 真实 DeepSeek 首跑与修复重放

用户在已配置密钥的终端使用 `deepseek-flash` 跑完 6 组、17 轮。首跑按当时的断言为 **3/6 组、14/17 轮通过**，17 轮的已确认档案均保持原值。三个学期补答均通过，资格输入、规则报告和来源完全一致。考核与兴趣对比、移除 DSAI1102 的单轮假设也通过。

| 首跑未通过的轮次 | 实际结果与处理 |
| --- | --- |
| `m2_ama1751` 第 2 轮 | 模型先提出添加 AMA1751，再给缺项动作填了 `pending_preview`。当轮开始时没有预览，缺项计算停在档案澄清。现在若轮初无预览，且计划里只有一个更早的预览提议，执行器把引用绑定到该动作并校验依赖。轮初已有预览时，原引用继续指向轮初预览。 |
| `m2_compound` 第 1 轮 | 模型对资格使用档案 S2，对推荐使用问题明确指定的 S1，两项均使用同一预览并正常产出结果。原断言把 S1 同时套给了资格。已按原句的修饰范围修正断言与模拟计划，保留首跑统计。 |
| `m2_remove_hypothesis` 第 3 轮 | 模型正确选择已确认档案，但额外填入用户未提及的 S2，触发学期澄清。执行器现在在本轮无显式学期时从对话或档案取值。复算使用已确认的 DSAI1102，原提议仍可在 What-if 查看。 |

将用户日志里的 17 条原始模型输出逐轮交给修复后的执行器，在重建的正式 demo 库中重放，**6/6 组、17/17 轮通过**。更新后的提示词仍待一次新 API 调用验收。用已配置 `STUDYMATE_LLM_API_KEY` 的终端执行：

```sh
export STUDYMATE_LLM_URL=https://api.deepseek.com/chat/completions
export STUDYMATE_LLM_MODEL=deepseek-flash
python -m scripts.evaluate_chat --live \
  --case m2_ama1751 --case m2_compound \
  --case m2_semester_plain --case m2_semester_please --case m2_semester_with_year \
  --case m2_remove_hypothesis
```

### M2 评审回归

交换同轮学分与考核问题的顺序后，AMA1611 仍查 2024/25，AMA3602 仍查 2026/27 的考核。学期也通过顺序互换测试。明确依赖可继承被引用动作的科目和时间。用户要求忽略预览而计划选择预览时，资格服务等待档案澄清，原预览仍可 Apply / Cancel。问题明确指定档案目标学期时，模型漏填标记也能用档案的完整学年和学期。模拟验收 **6/6 组、17/17 轮通过**。全量 pytest **246 项通过**，`git diff --check` 通过。 [回归测试](../tests/test_chat_m2.py)

## M3 · 基于工具证据生成回复

2026-11-14 · 模拟规划和生成复跑 **14 组、31 轮**。其中带任务验收断言的 **8/8 组、19/19 轮通过**，M0 的 5 组另由 pytest 核对。M3 代表集 **4/4 组、7/7 轮生成成功**，均用同一份工具结果对照生成答复和原模板。全量 pytest **268 项通过**，包括原有 246 项。`git diff --check` 通过。 [M2 复用样例](../data/fixtures/chat_m2.json) · [M3 新样例](../data/fixtures/chat_m3.json) · [M3 回归测试](../tests/test_chat_m3.py)

| 样例 | 模拟生成答复摘录与证据核对 |
| --- | --- |
| AMA1751 预览后追问 AMA3602 缺项 | “**Statistics group** still requires one of (AMA1501, AMA1602, DSAI1102, AMA1616, DSAI1103, AMA2634).” “**Mathematics group** is satisfied by AMA1751.” 2026/27 S2 的预览计算为 Ineligible，Co-requisite 待核验。答复保留 What-if 的 Apply / Cancel 提示。模板同样列出统计组替代项和资格结果。两份答复引用 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。 |
| 已修 AMA1751 和 DSAI1102 | “For **AMA3602** in Semester 2 of 2026/27, the recorded pre-requisites are satisfied.” 生成答复列出两组各自的已修输入，整体仍为 Unknown，原因是 Co-requisite 待核验。模板同样为 Unknown，来源仍为 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。 |
| 同轮提议、资格和推荐 | “For Semester 1 in 2026/27, my top suggestions are DSAI1102, AMA1100, AMA1707.” 生成答复将推荐提前。资格仍是 S2 的 Ineligible。两段各自注明使用同一 AMA1751 预览，资格引用 AMA3602 规则，推荐逐门引用对应的规则、S1 开课与可用大纲。模板以提议提示开头，推荐排名一致。 |
| 考核与兴趣比较 | “In 2026/27, **AMA3602** is assessed by Computer Assignments 20%, Test 20%, Examination 60%.” 比较使用已确认兴趣 `data visualization`。DSAI1102 匹配该兴趣但缺考核，AMA3602 缺已核验的兴趣标签。考核引用 `SDF_ASSESS_AMA3602`、`AMA_OFFER_AMA3602`，兴趣匹配引用 `SDF_CONTENT_DSAI1102`、`DSAI_OFFER_DSAI1102`，与模板事实一致。 |
| 缺字段 | 正式 demo 库答复标明 AMA3602 缺大纲、DSAI1102 缺考核、AMA3602 的 2026/27 Summer Term 开课状态未知。S1 和 S2 的暂定开课作为补充，引用各自的表格证据。 |

13 个模拟回退覆盖矛盾段落、错误或跨动作来源、无效证据或表达、无效 JSON 和第二次调用超时。每个用例确认动作只执行一次、原模板保留、已确认档案与预览状态正确。另验证生成成功时仍保留失败依赖与待澄清提示。JSON Lines 的 `planning_failed`、`tool_failed`、`generation.status` 和 `generation.reason` 可区分故障环节。`answer` 与 `generation.template_answer` 可直接对照，`trace` 的 `router` 与 `generation` 分别记录调用耗时。模拟调用只测本地替身，不代表 API 延迟。

### 真实 DeepSeek 首跑与修复重放

2026-11-14 · 用户在已配置密钥的终端用 `deepseek-flash` 实跑 4 组、7 轮。**7/7 轮生成成功，0 轮回退**。规划和工具调用均成功，7 轮的已确认档案均保持原值。两份答复的来源集合逐轮一致，所有来源均能在从正式 JSON 重建的 SQLite 中回查。首跑按当时的动作断言为 **3/4 组、6/7 轮通过**。

| 轮次 | 生成答复与模板的实际对照 | 规划 / 生成耗时（ms） |
| --- | --- | ---: |
| `m2_ama1751` 1 | “For **AMA3602** in Semester 2 of 2026/27, subject-level eligibility is **ineligible**.” 两份答复均指出两组各需一门，Co-requisite 待核验。引用 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。 | 1246 / 1440 |
| `m2_ama1751` 2 | “**Statistics group** still requires one of (AMA1501, AMA1602, DSAI1102, AMA1616, DSAI1103, AMA2634).” “**Mathematics group** is satisfied by AMA1751.” 两份答复均按待确认预览给出 2026/27 S2 的 Ineligible，保留 Co-requisite 待核验和 Apply / Cancel。来源同上一轮。 | 4698 / 1983 |
| `m2_compound` 1 | 先答 2026/27 S2 的 AMA3602 资格，再答 “For Semester 1 in 2026/27, my top suggestions are DSAI1102, AMA1100, AMA1707.” 两项使用同一 AMA1751 预览。模板排名与资格一致，推荐逐门引用规则、S1 开课和适用的大纲。 | 14822 / 3306 |
| `m2_compound` 2 | “In 2026/27, **AMA3602** is assessed by Computer Assignments 20%, Test 20%, Examination 60%.” 两份答复均引用 `SDF_ASSESS_AMA3602`、`AMA_OFFER_AMA3602`，并列出 DSAI1102 缺考核及其版本来源。 | 1864 / 1837 |
| `m2_compound` 3 | 先说明比较兴趣需要双方的已核验标签，逐项注明 AMA3602 缺标签、DSAI1102 匹配 `data_visualization`。两份答复均使用已确认兴趣，保留考核权重和缺失项，分别引用 `SDF_ASSESS_AMA3602` 和 `SDF_CONTENT_DSAI1102` 等来源。 | 1126 / 1531 |
| `m3_confirmed_prerequisites` 1 | “The recorded pre-requisites are satisfied.” 两组各自满足，整体仍为 Unknown，Co-requisite 待核验。两份答复引用 `SDF_RULE_AMA3602`、`AMA_OFFER_AMA3602`。规划拆成同学期、同已确认档案的先修与资格两个动作，生成答复重复了整段结论。原断言期望单一动作。 | 2372 / 2215 |
| `m3_missing_fields` 1 | 两份答复均明确 AMA3602 缺大纲、Summer Term 开课未知、S1/S2 暂定开课，以及 DSAI1102 缺考核。开课引用 `AMA_OFFER_AMA3602`，缺字段分别附对应的版本来源。 | 3364 / 2965 |

规划和生成的中位耗时分别为 **2.372 s** 和 **1.983 s**。针对重复回复，渲染器现在只展示一次有效输入、结论、证明和来源完全一致的资格或先修段落。评估允许这组等价动作，并断言 Unknown 和 Co-requisite 各出现一次。将首跑保存的两阶段输出原样重放，**4/4 组、7/7 轮通过**。两份日志的工具输入、规则结果和来源一致。新渲染逻辑已用真实输出本地重放，尚未发起第二次在线测试。

在已有密钥的终端可用同一命令复跑。输出包含两份答复、来源、执行状态及每次 API 调用的 `elapsed_ms`。

```sh
export STUDYMATE_LLM_URL=https://api.deepseek.com/chat/completions
export STUDYMATE_LLM_MODEL=deepseek-flash
python -m scripts.evaluate_chat --live \
  --case m2_ama1751 --case m2_compound \
  --case m3_confirmed_prerequisites --case m3_missing_fields \
  > /tmp/studymate-m3-live.jsonl
```

## M4 · UI 联动与整体验收

2026-11-14 · `python -m pytest -q` **287 项通过**，保留 M3 的 268 项。`git diff --check` 通过。 [Streamlit AppTest](../tests/test_chat_m4.py) · [合成偏好库](../data/fixtures/synthetic_preferences.json)

| 确认流程 | AppTest 实测 |
| --- | --- |
| 三项偏好一张预览 | Chat 将原句和改写解析为一个更新。表格显示 `data_visualization` → `machine_learning`、避免期末考试 `False` → `True`、学分上限 15 → 12。Chat Cancel 后三项保留原值。重新提议并在 What-if Apply，三项同时生效，原有项目偏好保持 `True`。 |
| 排序、计划与图 | 合成库有已核验的课程标签、考核和开课。TEST-ML 从第 2 升到第 1，分数 0.250 → 0.850。TEST-VIS 从第 1 到第 2，分数 0.850 → 0.125。Chat 与 Planner 在 Apply 后均将 TEST-ML 排首位。14 学分的三个已选科目全部保留，计划由 Valid 变为 Invalid 并明确超出 12 学分。先修图及资格保持原判断。正式 demo 库报告 2026/27 无已核验的 `machine_learning` 标签。 |
| 已修 AMA1751 | 正式 demo 库在预览和 What-if Cancel 后均保留原确认档案。普通 Chat、Graph 和 Planner 读取该档案。显式使用预览的 Chat 回答注明依据，显示数学组满足。Chat Apply 后，图中 AMA1751 从 Missing 变为 Completed，Planner 保留 AMA3602 并报告 Ineligible，普通 Chat 说明数学组满足，统计组仍需一门，Co-requisite 待核验。 |
| 刷新与失效 | 分别改变侧栏项目偏好和图目标，首个 Apply 刷新 ID、基准档案与图差异，后续 Apply 才提交。旧按钮 ID 无法操作替代提议。负学分、空值、拆成多个偏好动作或学分待澄清时，已有预览及确认档案保留。组合提议与推荐也通过 M3 的证据绑定。 |
| 偏好计划与原句核对 | 用户要求 12 学分时，模拟计划返回 18 学分并附加避免期末考试。执行器仅询问学分上限和考试偏好，整组不创建预览。对明确遗漏、冲突、否定或歧义字段也会先澄清。未识别的表达需要用户明确相应设置。 |

### 对话指标

统计单位是一轮用户问题及其答复。完整集合为 **18 组会话、40 轮**，覆盖改写、上下文、纠正、组合动作、临时假设、歧义和缺资料。Apply / Cancel 作为轮间状态事件并在 AppTest 中独立检查。各轮依据样例中明确列出的预期评分。Grounded Answer Accuracy 在最终答复中核验关键事实，接受样例指定的等价表达。保留原模板和引用，单独篡改 Apply 后首位推荐或学分上限时，该指标判失败。来源同时核对执行结果、答复的引用集合和当前 SQLite。下列各次评估的失败用例列表均为空。

| 模式 | Action Plan Accuracy | Context Resolution Accuracy | State Consistency | Grounded Answer Accuracy |
| --- | ---: | ---: | ---: | ---: |
| 模拟规划与生成全集 | 40/40 | 40/40 | 40/40 | 40/40 |
| 保存的 M3 真实输出在 M4 重放（4 组） | 7/7 | 7/7 | 7/7 | 7/7 |
| M4 真实 DeepSeek 调用（7 组、17 轮） | 17/17 | 17/17 | 17/17 | 17/17 |
| 保存的 M4 真实输出重放（7 组、17 轮） | 17/17 | 17/17 | 17/17 | 17/17 |

2026-11-14，用户用 `deepseek-flash` 完成 M4 在线试跑。7 组合计 17 轮通过，包括三项偏好合并预览、Cancel 后按原档案推荐、Apply 后按更新档案推荐、已修科目提议、学期续接、多动作和带来源的资格解释。核对了本地 JSON Lines 日志，并使用保存的规划和答复输出重放，结果一致。 [对话评估入口](../scripts/evaluate_chat.py) · [M4 对话样例](../data/fixtures/chat_m4.json)

```sh
python -m scripts.evaluate_chat > /tmp/studymate-m4-sim.jsonl

# 在已有 STUDYMATE_LLM_API_KEY 的终端执行。
export STUDYMATE_LLM_URL=https://api.deepseek.com/chat/completions
export STUDYMATE_LLM_MODEL=deepseek-flash
python -m scripts.evaluate_chat --live \
  --case m4_preferences --case m4_preferences_demo --case m1_ama3602 \
  --case m2_semester_please --case m2_ama1751 --case m2_compound \
  --case m3_confirmed_prerequisites > /tmp/studymate-m4-live.jsonl
python -m scripts.evaluate_chat --replay /tmp/studymate-m4-live.jsonl \
  > /tmp/studymate-m4-replay.jsonl
```

## 干净 checkout 与部署

| 用例 | 输入 / 操作 | 预期 | 实际 |
| --- | --- | --- | --- |
| D01 | 干净本地 clone，Python 3.12 新虚拟环境，`python -m pip install -r requirements.txt` | 安装依赖并运行测试 | 通过。Python 3.12.4、Pydantic 2.14.3、pytest 8.4.2、Streamlit 1.67.0；167 项测试通过 |
| D02 | `python -m scripts.import_sqlite --synthetic` | 从随仓库提供的 fixture 生成合成库 | 通过。17 条记录 |
| D03 | 无正式 JSON，直接 `python -m streamlit run app.py`，打开浏览器 | 显示正式数据缺项 | 通过。页面报告 `no reviewed JSON files found in data/public/`，无生成库 |
| D04 | 在临时 clone 的 `data/public/` 放一份由合成 fixture 取出实体集合的测试 JSON，执行默认导入 | 正式导入路径可校验并重建 | 通过。17 条测试记录；临时输入已移除 |
| D05 | 同一临时 clone，删除生成库，使用根目录 `app.py` 启动，打开浏览器 | 首会话自行建库并显示页面，根级 Secrets 能供客户端使用 | 通过。SQLite 完整性和外键检查通过，页面可查询 TEST-X；本地 HTTP 测试端点验证了 URL、模型和 Bearer token |
| D06 | 结束 D05 的进程，保留 SQLite，重新启动并打开浏览器 | 重启后从随仓库数据建库并继续提供服务 | 通过。SQLite 检查和 TEST-X 英文问答均通过 |
| D07 | 用已签核的真实 JSON 执行默认导入 | 生成正式库，逐项可回查 | 通过。2026-11-12 从 `data/public/demo_subjects.json` 导入 64 条。在只加入该正式 JSON 的干净代码副本中，默认 Streamlit 首会话与进程重启均建库成功，SQLite 完整性和外键检查、旧码解析与来源检查通过。全量 pytest 167 项通过。 |
| D08 | 配置 GitHub 和 Cloud Secrets，在部署地址验证并重启 | 四步 demo 和重启通过 | 待跑。正式数据已就绪，等待 GitHub remote 和 Community Cloud 部署。 |

重跑 D04–D06 时只在临时 checkout 放测试 JSON。以合成 fixture 为输入，仅保留 `subjects`、`subject_versions`、`subject_aliases`、`subject_rules`、`assessments`、`offerings` 和 `source_refs`。D05 使用 [.streamlit/secrets.toml 的顶层字段](https://docs.streamlit.io/develop/concepts/connections/secrets-management) 指向本机测试端点。冷启动检查要打开页面，应用脚本由首个会话触发。

### 线上验收路径

完成 [数据签核](demo-data-review.md) 后，在干净 checkout 运行 `python -m scripts.import_sqlite` 和 `python -m streamlit run app.py`。推送 `main` 后按 README 配置 Cloud 应用的入口和 Secrets，再在部署地址逐步核对。 [运行说明](../README.md#run-locally)

1. **旧课号查询**。按 B01–B02 提问，核对历史版本、改码和来源。
2. **先修图**。按 B09 选择 AMA3602 与两门已修课，核对图和 Unknown 原因。
3. **Planner**。清空已修，按 B10 切换兴趣并加入两科。此时也可问 B12 的两句学期问题。拟发布最小库应在 S1 的主推荐中出现 AMA1100，默认 S2 中不出现。
4. **What-if**。按 B11 验证 15 → 3、Cancel、Apply 和超额提示。

记录部署 URL、实际回答、来源及每步的通过情况。用 Cloud 重启应用后再打开页面并复查旧课号查询。
