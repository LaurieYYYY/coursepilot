# Demo 数据签核清单

正式 demo 数据包含 **139 条记录**。原 64 条记录保留，提交版新增 75 条科目事实及其关联记录。合并后有 10 门 2026/27 科目与 1 个历史版本。

## 提交版扩充

按用户选定范围加入 AMA1110、AMA1120、AMA1501、AMA1602、AMA1751、AMA3640 的 2026/27 科目版本、大纲摘要及标签、考核、已核验规则和开课记录。复核 PolyU AMA 的当期表与所链接的 Subject Description Forms，扩充批次收录结构化事实及公开来源元数据。五门沿用已有引用身份。AMA3640 新增稳定身份，其余六个新增身份用于显示规则中的科目代码与名称。 [扩充 JSON](../data/public/demo_subjects_expansion.json) · [PolyU AMA Subject Library](https://www.polyu.edu.hk/ama/study/subject-library/)

| 科目 | 2026/27 暂定开课 | 规则核验结果 |
| --- | --- | --- |
| AMA1110 | S1、S2 | Pre-requisite 明示 Nil，保留 Exclusion。Co-requisite 未列。 |
| AMA1120 | S1、S2、S3 | Pre-requisite 为 AMA1110。Co-requisite 和 Exclusion 未列。 |
| AMA1501、AMA1602 | S1、S2 | Co-requisite 明示 Nil，保留两门课之间及各自对 AMA1502 的 Exclusion。Pre-requisite 未列。 |
| AMA1751 | S1、S2 | Pre-requisite 明示 Nil，保留 AMA1007、AMA10071、AMA1120 的 Exclusion。Co-requisite 未列。 |
| AMA3640 | S1、S2 | 两组 Pre-requisite 都须满足。统计组的 `or equivalent` 保留为待确认条件，Exclusion 为 AMA364。Co-requisite 未列。 |

规则缺项继续返回 Unknown。AMA3602 的 Co-requisite 在当期 SDF 中仍未列。两个先修分组都满足时，资格仍可能因这个缺项返回 Unknown。

## 首批 64 条记录的签核

2026-11-12，项目用户在验收对话中批准这 64 条记录及其来源元数据用于部署，范围包括从 Programme Requirement Document 核实的历史学年与改码生效学年，以及公开链接和页码。获准记录已放入 [正式 JSON](../data/public/demo_subjects.json)。

| 记录集合 | 数量 | 签核范围 |
| --- | ---: | --- |
| `subject_versions` | 5 | AMA1611（2024/25，3 学分）；DSAI1102、AMA3602、AMA1707（2026/27，各 3 学分）；AMA1100（2026/27，2 学分）。AMA1611 与 DSAI1102 共用 `sm-003`。 |
| `subject_aliases` | 1 | AMA1611 → DSAI1102，`previous_code`，生效学年 2025/26。分别依据 DSAI 表的 Previous Subject Code 和 ME PRD 的生效年。 |
| `subject_rules` | 4 | 2026/27 的 DSAI1102、AMA3602、AMA1707、AMA1100。保留 AMA3602 完整的两组 OR 先修、排除条件和并修 `null`。保留 AMA1707 完整排除列表。 |
| `subject_contents` | 2 | 2026/27 的 DSAI1102 和 AMA1707 大纲摘要及标签，分别支持 `data_visualization` 与 `differential_calculus` 排序。 |
| `assessments` | 1 | AMA3602 2026/27 的 Computer Assignments 20%、Test 20%、Examination 60%。 |
| `offerings` | 7 | 2026/27 的 DSAI1102、AMA3602、AMA1707 各 S1、S2，AMA1100 仅 S1 有明确列出记录。其余学期保持未知。 |
| `subjects` | 25 | 4 个带版本的身份，以及下列 21 个规则引用身份，保留稳定 ID。为仅有身份记录的科目填写 `reference_code`，以便先修图和已修选择显示课号。 |
| `source_refs` | 19 | 见下表。每条记录的引用均在集合内。DSAI1102 当前版本使用官方 SDF 与开课表。 |

规则引用身份为 AMA1120、AMA1501、AMA1602、AMA1616、DSAI1103、AMA2634、AMA1007、AMA1751、AMA2111、AMA2131、AMA2512、AMA290、AMA2631、AMA2631A、AMA2602、AMA1110、AMA1131、AMA1500、AMA1702、AMA10071、AMA1130。规则引用身份只提供图与档案所需的名称和代码。ProgrammeRule 维持缺失，专业相关性显示未知。

## 官方来源回查（2026-11-11）

| 来源 ID | 核对位置与结果 |
| --- | --- |
| `SDF_AMA1611`、`ME_SDF_AMA1611_2024_25`、`ME_RECODE_AMA1611_2025_26` | 旧 SDF p. 1 的代码和学分可查。2024/25 cohort 的 Part B B-26–B-28（PDF pp. 102–104）提供学年证据。AIDA 补编 PDF p. 69 明列 2025/26 改码。[旧 SDF](https://www.polyu.edu.hk/ama/information/undergraduate/AMA1611.pdf) · [历史版本](https://www.polyu.edu.hk/me/-/media/department/me/content/study/programme-documents/43499-beng-hons-scheme-in-mechanical-engineering/43499-prd-2024ver2-2026apr.pdf?hash=EFC7A6A4E42FC5CD3820C71D3F2B39E4&rev=21116ea466154f51a5a0d305b0457498#page=102) · [改码补编](https://www.polyu.edu.hk/me/-/media/department/me/content/study/programme-documents/43499-beng-hons-scheme-in-mechanical-engineering/43499-prd-2024ver2-2026apr.pdf?hash=EFC7A6A4E42FC5CD3820C71D3F2B39E4&rev=21116ea466154f51a5a0d305b0457498#page=69) |
| `DSAI_PREVIOUS_AMA1611`、`DSAI_OFFER_DSAI1102` | 2026/27 表第 2 条数据行，旧码 AMA1611，S1/S2 为 Yes，S3 空白。[DSAI 开课表](https://www.polyu.edu.hk/dsai/study/subjects-on-offer/) |
| `SDF_DSAI1102`、`SDF_RULE_DSAI1102`、`SDF_CONTENT_DSAI1102` | PDF 直链返回 HTTP 200，文件与本地复核件 SHA-256 一致（`f4181731c74c2f5a002f4eda7f020ed335f6a58a1498661641059998717248fd`）。p. 1 提供学分、三项 Nil 和大纲。[DSAI1102 SDF](https://www.polyu.edu.hk/dsai/-/media/department/dsai/programme/sdfs/dsai1102.pdf?rev=e2f47963151b406cadaf0c4351bee146&hash=AE0EB55D02EC25386BBE91A965211C9C) |
| `SDF_AMA3602`、`SDF_RULE_AMA3602`、`SDF_ASSESS_AMA3602`、`AMA_OFFER_AMA3602` | SDF p. 1 的学分、两组先修与排除，p. 3 的考核表。AMA 2026/27 Level 3 第 8 条数据行列出 S1、S2。[AMA3602 SDF](https://www.polyu.edu.hk/ama/information/undergraduate/AMA3602.pdf) · [AMA 开课表](https://www.polyu.edu.hk/ama/study/subject-library/) |
| `SDF_AMA1707`、`SDF_RULE_AMA1707`、`SDF_CONTENT_AMA1707`、`AMA_OFFER_AMA1707` | SDF p. 1 的学分、规则及 pp. 1–2 的大纲。AMA 2026/27 Level 1 第 13 条数据行列出 S1、S2。[AMA1707 SDF](https://www.polyu.edu.hk/ama/information/undergraduate/AMA1707.pdf) · [AMA 开课表](https://www.polyu.edu.hk/ama/study/subject-library/) |
| `SDF_AMA1100`、`SDF_RULE_AMA1100`、`AMA_OFFER_AMA1100` | SDF p. 1 的学分与三项 Nil。AMA 2026/27 Level 1 第 1 条数据行列出 S1，适合核对 Chatbot 的明确学期筛选。[AMA1100 SDF](https://www.polyu.edu.hk/ama/information/undergraduate/AMA1100.pdf) · [AMA 开课表](https://www.polyu.edu.hk/ama/study/subject-library/) |

本地 `data/private/review/demo_subjects.review.md` 保存逐字段复核记录。正式来源元数据保留 URL、页码或表格行、适用学年和查阅日期。原始 PDF、受限 PRD、截图、用户提供的 Subject Details 摘录和本地文件路径留在本地。
