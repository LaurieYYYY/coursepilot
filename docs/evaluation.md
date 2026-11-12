# #9 评估与部署记录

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

完成 [数据签核](demo-data-review.md) 后，在干净 checkout 运行 `python -m scripts.import_sqlite` 和 `python -m streamlit run app.py`。按 [README](../README.md#从干净-checkout-启动与部署) 配置 GitHub remote、推送 `main`、创建 Cloud 应用并填写 Secrets。在部署地址逐步核对：

1. **旧课号查询**。按 B01–B02 提问，核对历史版本、改码和来源。
2. **先修图**。按 B09 选择 AMA3602 与两门已修课，核对图和 Unknown 原因。
3. **Planner**。清空已修，按 B10 切换兴趣并加入两科。此时也可问 B12 的两句学期问题。拟发布最小库应在 S1 的主推荐中出现 AMA1100，默认 S2 中不出现。
4. **What-if**。按 B11 验证 15 → 3、Cancel、Apply 和超额提示。

记录部署 URL、实际回答、来源及每步的通过情况。用 Cloud 重启应用后再打开页面并复查旧课号查询。
