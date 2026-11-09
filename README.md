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

可单独构建合成数据库或本地复核数据库。复核模式读取 #2 的 `data/private/review/demo_subjects.draft.json`，保留原草稿的审核状态和字段缺口。

```sh
python -m scripts.import_sqlite --synthetic  # data/generated/studymate.synthetic.sqlite3
python -m scripts.import_sqlite --review     # data/generated/studymate.review.sqlite3
```

三种模式均在校验和写入完成后原子替换各自的目标文件。构建失败时原数据库仍可查询。`data/generated/` 中的数据库由 Git 忽略。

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

开课检索识别 `S1`、`Sem 1`、`Semester 1`、`Summer Term` 等学期写法。指定学期时只返回该学期的开课证据。目标学期无记录时，调用方可将空的开课证据显示为 `unknown`。未指定学期时，每条已有开课记录都保留学期标签。问题中的课号均无匹配时返回空证据。
