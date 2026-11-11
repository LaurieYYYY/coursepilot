# PolyU StudyMate — Development Blueprint v0.2

**Project:** COMP4431 — Domain-specific Chatbot Development  
**Positioning:** *A version-aware, neuro-symbolic academic planning assistant for PolyU students*  
**Development & delivery:** Codex-assisted Python · Streamlit · SQLite · LLM API · GitHub · Streamlit Community Cloud  
**Architecture principle:** One versioned academic data source, one shared student profile, one deterministic reasoning layer, multiple user-facing experiences.  
**Status:** Development contract; implementation pending. This document describes intended capabilities, not completed results.

## 0. Product narrative and the three contributions

**Problem.** Academic information is fragmented across subject descriptions, programme requirements, and annual offering lists. Historical subject codes and departmental transitions can further complicate searching and planning. An LLM-only advisor may answer fluently while making inconsistent decisions about prerequisites or offerings.

**Core story:** **Discover → Verify → Plan → Adapt.** Combine modern language understanding and retrieval with explicit, testable, knowledge-based reasoning; expose results through an interactive graph and semester planner.

| Technical contribution | User-facing additional feature | Core technology | Demo moment | Evaluation |
|---|---|---|---|---|
| **TC1 — Version-aware Academic Knowledge Base** | **Intelligent Course Discovery & Historical Code Resolution** | Document extraction, normalized temporal records, source provenance, entity resolution, grounded retrieval | Search using an old AMA/COMP/DSAI code; show corresponding current record, academic year and source | Code-resolution accuracy; course-fact correctness |
| **TC2 — Neuro-symbolic Academic Reasoning** | **Explainable Prerequisite Explorer**: eligibility report + **interactive prerequisite graph** | LLM intent/tool routing; deterministic rules; actual goal-directed backward evaluation and fact-driven forward inference; dependency visualization | Select a target, inspect satisfied/missing branches; toggle completed courses and see graph/status update | Eligibility classification; proof/trace validity; unknown handling |
| **TC3 — Constraint-aware Personalized Planning** | **Interactive Semester Planner**: recommendations, preference controls, edit plan, **what-if simulation** | Hard-constraint filtering, interpretable multi-criteria ranking, shared reactive state, plan feasibility recheck | Apply credit/assessment preferences, add/remove a course, recompute plan and explanations | Hard-constraint violations; ranking consistency; recomputation tests |

**Basic chatbot functionality:** Natural-language course questions, course information and assessment comparison, grounded answers with sources, clarification when ambiguous. These are foundations, not the main claimed innovations.

**Cross-cutting reliability design (not a fourth headline contribution):** cite versioned official sources; distinguish *verified true*, *verified false* and *unknown*; never invent restrictions or claim enrolment availability. Evidence display and uncertainty handling support TC1–TC3.

**Claim discipline:** Do not advertise forward/backward chaining merely for calling `all()` / `any()` on a prerequisite. Those names are used in the presentation only if the specific inference algorithms and demonstrable traces are implemented and tested. If not, describe the implemented capability as *recursive rule evaluation*.

## 1. Scope and boundaries

**Intended users:** Students in **one AMA undergraduate programme and one intake cohort**. Working pilot: **BSc (Hons) in Applied Mathematics, 2025/26 intake**. Confirm accessible curriculum rules before freezing the cohort.  
**Planning term:** **2026/27 Semester 2** (subject to verified offerings).  
**Coverage:** Start with **10–15 human-verified subjects** and scale toward 25–40 relevant AMA / DSAI / COMP subjects. Coverage follows programme needs, not department prefix alone.  
**Documents:** Permitted official Subject Description Forms, subject lists / offerings, and programme requirements if accessible. Keep provenance and academic-year applicability.

**MVP includes:** course search/grounded Q&A; documented code-history resolution; course-level prerequisite/exclusion checks; graph highlighting of proof/missing constraints; personalized candidate rankings; interactive semester course selection, aggregate credit checks, and simple what-if re-evaluation.

**Not MVP:** Certified four-year degree audit; live seat/registration availability; timetable clash detection; automatic enrolment; unrestricted cross-cohort equivalence; transcript handling; voice/avatar/fine-tuning; globally optimal semester schedule; fine-grained GPA predictions. If programme-rule coverage is partial, clearly call output *subject planning assistance* rather than degree-completion certification.

## 2. System architecture and ownership

```text
Official permitted sources (SDFs / subject lists / programme rules)
                         |
                 ETL + verification
                         |
                Versioned SQLite DB
          + source references / text index
                         |
      +------------------+-------------------+
      |                  |                   |
   TC1 Resolver       TC2 Rule Engine     Retriever
   + Subject API      + Inference traces  + Evidence
      |                  |                   |
      +------------------+-------------------+
                         |
               TC3 Recommendation /
                 Plan Re-evaluator
                         |
              Read-only LLM Router
              (intent -> safe tools ->
                  grounded wording)
                         |
               Streamlit UI / state
          Chat | Graph | Semester Planner
                         |
                GitHub -> Cloud
```

- **Data pipeline** owns extraction/normalization and *verified* records, not user-facing decision logic.
- **Resolver** owns subject identity, version selection, aliases and ambiguity handling. No other module should parse old codes independently.
- **Rule engine** owns prerequisite, exclusion, and co-requisite interpretation; returns machine-readable judgments and traces. It does **not** decide actual seat availability.
- **Recommender / planner** owns candidate filtering, deterministic scores, credit constraints and plan validation. It calls the rule engine rather than duplicating it.
- **LLM orchestration** owns user-intent understanding, tool choice and natural-language explanation; it must not override structured tool output, alter rules, or create source facts.
- **UI** owns display and user-driven state changes; graph and planner are views over shared services and the same profile.

**No workflow framework is required for MVP:** plain Python service orchestration is preferred. LangGraph or vector retrieval can be introduced only if a clear gap appears, without changing shared service contracts.

## 3. Canonical academic data contracts (freeze in Phase 0)

All module boundaries use validated **Pydantic** models. Store authoritative course data in SQLite and synthetic fixtures in JSON. A stable internal `subject_id` is *never* the printed course code.

| Entity | Required content | Important constraint |
|---|---|---|
| `Subject` | `subject_id`, `canonical_title`, optional `reference_code` | Internal ID stable across codes. A printed reference code can label a rule-only identity without establishing a version or alias. |
| `SubjectVersion` | `subject_id`, `academic_year`, `code`, `title`, `offering_department`, `credits`, `source_ids`, `verification_status` | Distinct versions; no silent latest-version fallback |
| `SubjectContent` | `subject_id`, `academic_year`, `summary_en`, `topic_tags`, `source_ids` | Optional record for an exact subject version. Derive the summary and unique lowercase snake_case tags from the official SDF's **Subject Synopsis / Indicative Syllabus** and cite the relevant pages. |
| `SubjectAlias` | `from_code`, `to_subject_id`, `relation_type`, `effective_year`, `source_ids`, `verified` | `previous_code`, `official_equivalence`, and `prerequisite_alternative` must **not** be merged |
| `SubjectRule` | `subject_id`, `academic_year`, `prerequisite_expr`, `exclusion_expr`, `corequisite_expr`, `source_ids`, `verified` | `null` = missing/unverified, **not** no restriction |
| `Assessment` | `subject_id`, `academic_year`, `components: [{type, weight_pct}]`, `source_ids` | Check totals and component semantics |
| `Offering` | `subject_id`, `academic_year`, `semester`, `status`, `source_ids`, `verified` | One record per subject, academic year and semester. `S1` and `S2` denote Semesters 1 and 2, and `S3` denotes Summer Term. `offered` records a tentative official listing, while `not_offered` requires explicit negative evidence. A blank cell, unlisted semester or missing record means `unknown`. Confirm registration and seats through PolyU's registration system. |
| `ProgrammeRule` | `programme_id`, `intake_year`, `requirements`, `source_ids`, `verified` | Apply only to matching programme/cohort. An optional `requirements.relevant_subject_ids` list can record a complete, verified set of relevant subject IDs for ranking. A missing list leaves relevance unknown. |
| `SourceRef` | `source_id`, `url_or_document`, `document_title`, `academic_year`, `page_or_section`, `access_level`, `checked_at` | Retain evidence & permission classification |

Import reviewed `subject_contents` JSON records into SQLite under the matching `(subject_id, academic_year)` version key. `SubjectView.content` is null when the requested year has no supported content, and exposes the content's source IDs when present.

### 3.1 Logical expression contract

Prerequisites are recursive, typed expressions with explicit `AND` / `OR` semantics:

```json
{
  "all": [
    {"any": [{"course": "SUBJECT_A"}, {"course": "SUBJECT_B"}]},
    {"course": "SUBJECT_C"}
  ]
}
```

`SUBJECT_A/B/C` are **synthetic internal IDs**, not PolyU facts. The rule syntax supports `all`, `any`, `course` and the leaf `{"unverified_condition":"or equivalent","source_ids":["SOURCE_ID"]}`. Cite the printed clause at the leaf and include its source IDs in the parent rule. The leaf evaluates to `unknown` and can appear independently in the proof and graph. A documented alternative satisfies its OR group even when another leaf is unknown. Use `{"all":[]}` for an explicit Nil covering the field. Missing fields and clauses whose structure cannot be encoded remain `null`.

**Graph representation:** prerequisite semantics may include OR branches. Do **not** reduce an OR branch to multiple plain mandatory edges. Maintain an expression-tree / AND–OR graph (subject nodes + operator/gate nodes) and derive a visualization from that representation. Validate disconnected nodes, cycles, broken references and duplicate aliases.

### 3.2 Student session profile

```json
{
  "programme_id": "AMA_APPLIED_MATH",
  "intake_year": "2025/26",
  "target_term": "2026/27-S2",
  "completed_subject_ids": ["SUBJECT_A"],
  "selected_subject_ids": [],
  "max_credits": 15,
  "interests": ["machine_learning"],
  "assessment_preferences": {
    "prefer_project_based": true,
    "avoid_final_exam": false
  }
}
```

User-entered display codes are first resolved to stable IDs. The active UI profile is `st.session_state.profile`; all services accept it as a parameter. UI modifications update the profile and trigger service re-evaluation. **Selected** subjects are not silently treated as **completed** subjects.

## 4. Frozen module / API interfaces

```python
# TC1: course knowledge and versions
resolve_subject(query: str, academic_year: str) -> list[ResolvedSubject]
get_subject(subject_id: str, academic_year: str) -> SubjectView
search_knowledge(question: str, subject_ids: list[str] | None) -> EvidenceBundle

# TC2: reasoning and graph
check_eligibility(subject_id: str, profile: StudentProfile) -> EligibilityReport
infer_available_subjects(profile: StudentProfile) -> list[EligibilityReport]
get_prerequisite_graph(subject_id: str, profile: StudentProfile) -> GraphView

# TC3: planning
recommend_subjects(profile: StudentProfile, limit: int = 5) -> list[Recommendation]
validate_plan(profile: StudentProfile) -> PlanReport
simulate_profile_change(
    profile: StudentProfile, change: ProfileChange, *, graph_subject_id: str | None = None
) -> SimulationResult

# Chat layer, consuming the above services
run_chat(message: str, profile: StudentProfile, history: list[ChatMessage]) -> ChatResponse
```

**Required output semantics:**

| Model | Minimal fields |
|---|---|
| `ResolvedSubject` | `subject_id`, `matched_value`, `match_type`, `display_code`, `academic_year`, `is_ambiguous`, `source_ids` |
| `SubjectView` | Versioned course details, assessments, structured rules, syllabus content, `source_ids`, explicit nulls |
| `EvidenceBundle` | Grounded snippets/facts with source IDs |
| `EligibilityReport` | `subject_id`, `status: eligible/ineligible/unknown`, `reason_codes`, `missing_prerequisites`, `conflicts`, `proof_trace`, `source_ids` |
| `ProofStep` | `rule_or_node_id`, `operation`, `inputs`, `result`, `evidence_subject_ids`, `source_ids`, optional `condition_text` |
| `GraphView` | `nodes`, `edges`, `node_statuses`, `operator_nodes`, `legend`, `academic_year`, `source_ids` — serializable, UI-library independent |
| `Recommendation` | `subject_id`, `code`, `eligibility`, `offering_status`, `score`, `score_breakdown`, `reasons`, `source_ids` |
| `PlanReport` | `selected_subject_ids`, `total_credits`, `credit_cap`, `status`, `violations`, `warnings`, `per_subject_reports`, `source_ids` (eligibility and verified target-term offerings, defaults to an empty list for older reports) |
| `ProfileChange` | Typed update to completed courses, selected courses, preferences or credit cap; never an unvalidated raw prompt |
| `SimulationResult` | `updated_profile`, `eligibility_deltas`, `recommendation_deltas` with one-based `before_rank` and `after_rank` in the displayed primary list, `plan_report`, optional `graph_deltas` for the requested graph subject |
| `ChatResponse` | `answer`, `source_ids`, optional typed `tool_results` and `needs_clarification` |

**Tri-state contract:** `eligible` means *the modeled, verified course-level rules are satisfied*, not necessarily that a student can register. `ineligible` requires a known violated rule. `unknown` means critical information is missing or unverified. Evaluate `Offering.status = offered/not_offered/unknown` **separately** from eligibility. Where a required programme-level rule is unverified, do not claim full programme eligibility.

**Compatibility:** Function signatures and returned meanings are shared contracts. Refactor internals freely; a change to fields/status semantics requires coordinated edits to schemas, fixtures, tests, UI and docs.

## 5. TC1 — Version-aware Academic Knowledge Base

**User value:** Search by historical code, current code or name; compare assessment schemes; know which academic year a record belongs to.

**Implementation path:**
1. Extract public/permitted SDF text and subject-list metadata; normalize codes, versions, departmental ownership and assessments.
2. Maintain `SubjectAlias` with verified mapping type and source. Never infer course equivalence merely from similar titles or migration.
3. Support exact code matches first, then verified alias resolution, then title/text search; handle ambiguous results explicitly.
4. Use SQLite structured queries for precise fields; add SQLite FTS for descriptive Q&A. Embeddings are optional only if keyword retrieval proves inadequate.
5. Return citations, version labels and explicit missing-data notices on answers.

**Demo:** A documented historical course code resolves to the appropriate subject version; the UI shows old→new mapping and assessment information with authoritative source links.

**Tests:** Ambiguous aliases; same code across academic years; absent versions; erroneous equivalence attempts; accurate assessment extraction; source traceability.

## 6. TC2 — Neuro-symbolic Reasoning + Interactive Prerequisite Graph

**User value:** Ask “Can I take X?” or “What am I missing?” and visually inspect the reasoning. Also ask “Given my completed subjects, what prerequisites are satisfied?”

**Implementation path:**
1. Evaluate sourced prerequisite, exclusion and co-requisite expressions from verified rule records. Preserve unresolved conditions as sourced unknown leaves inside documented AND/OR branches.
2. Implement goal-directed **backward evaluation** of a target course: recursively establish whether each required condition is proven from `completed_subject_ids`; produce a proof/missing-subgoal trace. Detect cycles and unsupported rules.
3. Implement fact-driven **forward inference** over the finite course-rule base to identify subjects whose **prerequisite conditions** follow from verified completed-course facts; then independently check exclusions and other restrictions. Crucially, inferred eligibility for a **future** course must not be used as if that course were *completed now* to unlock additional courses in the same semester.
4. Derive the graph from the exact AND/OR expression model; color subject and operator nodes by `satisfied`, `missing`, `unknown` (and `completed` where appropriate). Clicking a node may focus details; toggling completed courses re-runs inference and redraws the graph.
5. Show sources and a clear `eligible / ineligible / unknown` report; graph colors must always reflect the report, not a duplicate UI-only calculation.

**Demo:** Select a target with a mixed AND/OR prerequisite; show why it is blocked; tick a missing completed course, then show proof trace, graph and status update. Show a second “What can I take next?” forward-inference query.

**Tests:** AND/OR truth cases, nested expressions, missing verified data, unknown propagation, exclusions, cycles, alias use, proof correctness and graph/result consistency. Keep small **synthetic** inference fixtures even when the official course dataset lacks every edge case.

## 7. TC3 — Constraint-aware Personalized Planning + What-if

**User value:** Receive course recommendations and assemble an editable, explainable plan for one term; adjust assessment/interest preferences, credit limit or past completed subjects to see the consequences.

**Implementation path:**
1. Build candidate pool for the target term; remove previously completed subjects. Only subjects with verified course-level eligibility **and** recorded `offered` status enter the primary ranked candidate list. Separate `unknown` / “verify first” subjects.
2. Rank feasible individual subjects with fixed, normalized weights over interest match, assessment match and programme relevance. Match normalized `StudentProfile.interests` against the requested year's `SubjectContent.topic_tags`. Include the matched topics and their `source_ids` in the recommendation reasons. Mark missing or unverified content as `unknown` for interest matching. Persist the score breakdown and reasons, and use the LLM only to phrase those reasons.
3. The **Planner** supports add/remove from `selected_subject_ids`, checks total credits against `max_credits`, duplicate/completed entries, individual eligibility, and available offering information. Clearly distinguish candidate ranking from **validating the selected bundle**; do not claim an optimal schedule.
4. Implement `simulate_profile_change` as a pure function (does not mutate the input profile), returning the new profile and the delta in recommendations, eligibility and plan validity. The UI commits a change only after user action and then reuses this result.
5. Keep planner table/cards, prerequisite graph and chat synchronized through the same `StudentProfile`; invalid/unknown items remain visible with explanations rather than being silently erased.

**Demo:** Change preference checkboxes, observe deterministic re-ranking; add subjects and show credit total; raise/lower cap; remove a completed prerequisite and immediately see affected recommendations and graph status.

**Tests:** Never include known-ineligible candidates in primary recommendations; no score drift on same inputs; credit calculations; stale state; no accidental treatment of planned subjects as completed; simulation diff correctness; recoverable invalid plans. For otherwise equally ranked subjects with different verified topic tags, changing the student's interests should change their order and produce a cited explanation. Test missing content as `unknown`.

## 8. Streamlit interface contract

A **single-page Streamlit app with three coordinated areas** is sufficient:

- **Left sidebar — Student Profile:** programme/cohort/term (pilot preset), completed-subject multi-select, interest/assessment checkboxes, maximum credits.
- **Main — Chat / Course Explorer:** natural language input, grounded course cards, documented old/new codes, eligibility report, citations.
- **Main — Prerequisite Graph + Semester Planner:** switchable tabs or stacked panels; an AND/OR graph with legend and status; ranked recommendations and editable selected-course basket with credit/violation indicators.

All views call the same services. Streamlit reruns after state changes, but avoids unnecessary LLM calls: checking a box should invoke Python inference/recommendation, not generative reasoning. A reusable `profile_revision`/signature may help with caching. Choose a graph renderer that supports the required interactivity; **static graph rendering is a fallback only** and must not be presented as clickable if not implemented.

What-if previews use a snapshot of the confirmed profile. If the profile or graph target changes, Apply refreshes the preview and asks the user to confirm the refreshed result. Cancel discards the preview. Chatbot submissions use the confirmed profile in the current session.

## 9. Phased build plan: deliverables, dependencies, exit gates

| Phase | Primary work | Dependencies | Exit gate / tangible output |
|---|---|---|---|
| **P0 — Freeze scope/contracts** | Confirm cohort, term, data permissions; create repo/models/fixtures; define statuses, graph, plan and simulation contracts | None | Schemas validated; synthetic end-to-end fixture; CI/pytest runs |
| **P1 — Versioned data & TC1** | Collect/verify 10–15 subjects, build SQLite, aliases, assessment data, pilot syllabus summaries and topic tags, citation metadata, retrieval | P0 | Old/new search + versioned course facts reproducibly correct |
| **P2 — Inference & TC2 backend** | AND/OR rule parser, backward proofs, forward eligibility inference, tri-state reports, graph payload | P1 | Unit tests pass; proof trace and graph agree with eligibility |
| **P3 — Planner & TC3 backend** | Hard filters, ranking, selected-bundle validation, pure what-if simulator | P2 and verified pilot `SubjectContent` | Deterministic interest-based rankings with cited topic matches; credits/violations correctly updated |
| **P4 — User-facing interactivity** | Streamlit course explorer, profile controls, graph visualization, planner and synchronized state | P1–P3 | One complete interactive journey works without calling an LLM on each UI change |
| **P5 — LLM chat integration** | Grounded retrieval, intent/tool router, read-only service tools, citations and uncertainty wording | P1–P4 (can partly run in parallel) | Chat asks / resolves / checks / recommends via shared engines |
| **P6 — Evaluation & deployment** | Public GitHub repo, Cloud secrets/deployment, tests, results, README, PPT, 7-min walkthrough | Working end-to-end | Public URL, source zip, repeatable scripted live demo |

**Time-box rule:** Make the pipeline and deterministic engines work before visual polish. If time becomes tight, keep TC1–TC3 service behavior and a basic functioning graph/planner view; reduce visual sophistication before sacrificing verified data, testing, or deployment. A minimal grounded chatbot must still be present to meet the basic project requirements.

## 10. Repository structure

```text
polyu-studymate/
├── app.py                          # Streamlit composition + session state
├── src/
│   ├── models.py                   # shared typed schemas
│   ├── repository.py               # versioned SQLite access
│   ├── resolver.py                 # TC1 identity/version resolution
│   ├── retrieval.py                # TC1 grounded Q&A evidence
│   ├── constraints.py              # TC2 rules + forward/backward traces
│   ├── graph.py                    # TC2 graph payload from same rules
│   ├── recommender.py              # TC3 hard filter + preference score
│   ├── planner.py                  # TC3 selected plan + what-if simulator
│   └── chat.py                     # LLM orchestrator, read-only tools
├── ui/
│   ├── course_explorer.py
│   ├── prerequisite_graph.py
│   └── semester_planner.py
├── scripts/
│   ├── extract_sdfs.py
│   └── validate_records.py
├── data/
│   ├── public/                     # only redistributable records
│   └── fixtures/                   # synthetic rule graphs / profiles
├── tests/
│   ├── test_resolver.py
│   ├── test_inference.py
│   ├── test_graph.py
│   ├── test_planner.py
│   └── test_end_to_end.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
└── BLUEPRINT.md
```

**Security and permission:** API keys only in Streamlit Secrets or environment variables; `.env` and secrets excluded from Git. Never publish private transcripts, internal-only PRDs, or redistributed restricted PDFs. A source URL/metadata reference is preferable to bundling a document with unclear reuse permission. Public app usage may incur LLM API costs; add reasonable safeguards.

## 11. Evaluation, presentation and claims

**Evaluation set:** Human-verified course facts; historical-code mappings; synthetic nested prerequisite proof cases; real verified eligibility examples; recommendation/plan constraint cases. Track outcomes with denominators and actual results, not invented percentages.

| Contribution | Suggested primary metrics |
|---|---|
| TC1 | Old-code resolution accuracy; fact/assessment answer correctness; proportion of answers with valid sources |
| TC2 | Eligibility accuracy including `unknown`; proof-trace correctness; graph/result agreement; no invalid same-term prerequisite propagation |
| TC3 | Constraint violation count; recommendation reproducibility; plan credit-cap detection; what-if delta correctness |

**Optional lightweight ablation:** Compare LLM-only/RAG reasoning with tool-grounded symbolic decisions on a held-out set of complex rules. Report measured results; do not assume the baseline fails.

**7-minute narrative (target timings):**

1. **0:00–0:45 — Problem and one-slide architecture:** fragmented records + limitations of unconstrained LLM decisions.
2. **0:45–1:45 — TC1 / Discover:** search historical code, verify version and source.
3. **1:45–3:15 — TC2 / Verify:** backward proof, highlighted AND/OR prerequisite graph, missing rule; forward eligible candidates.
4. **3:15–4:45 — TC3 / Plan:** preference ranking, edit selected plan and credit total.
5. **4:45–5:30 — Adapt / What-if:** change completed subject, watch graph, eligibility and planner update together.
6. **5:30–7:00 — Contributions, test evidence and limits:** what is AI-based, what is deterministic, uncertainty/permissions, genuine measurements.

**Presentation tagline:** *From course lookup to verifiable academic decisions.*  
**One-sentence thesis:** *We use LLMs to understand students and course text, but knowledge-based inference to verify rules, and constraint-aware planning to turn those verified facts into actionable recommendations.*

## 12. Change control and Codex implementation policy

**Fixed decisions:** one programme/cohort; typed versioned records; stable `subject_id`; three contributions; explicit AND/OR rule structure; shared `StudentProfile`; tri-state eligibility; source citations; one set of service APIs; Streamlit + Python + GitHub deployment.

**Flexible details:** LLM provider, UI graph library, retrieval index type, scoring weights (configurable and tested), UI colors, which verified courses enter the pilot. Changes cannot silently alter contract semantics.

**Codex work protocol:**

1. Read `BLUEPRINT.md` at the start of each development task.
2. Implement **one phase / module family** per change. Define Pydantic models and synthetic fixtures **before** building UI around a model.
3. Add or update unit tests for every backend behavior; run `pytest` after each implementation stage.
4. Keep LLM prompts in config/templated code, not in rules; treat the engine as authoritative for academic decisions.
5. If interface changes are necessary, update models, callers, tests and this blueprint together; call out the breaking change.
6. Do not claim a capability in README/demo unless it is implemented and testable. Missing data or inconclusive results must remain visible.

**Definition of done:** A user can search a documented historical course code; inspect verified information; ask a target-course eligibility question with a faithful graph/proof; receive filtered recommendations; edit a semester plan and completed history; observe deterministic state changes across graph and planner; see provenance and unknown statuses; and run the same workflow on the public deployment.

---

**Revision history**
- **v0.1:** Course knowledge, constraint engine, and personalized recommendation foundations.
- **v0.2:** Reframed around **TC1/TC2/TC3**; made the interactive prerequisite graph and editable semester planner part of the target MVP; added explicit forward/backward inference standards, proof and graph contracts, plan validation, what-if simulation contracts, and contribution-linked evaluation and demo gates.
