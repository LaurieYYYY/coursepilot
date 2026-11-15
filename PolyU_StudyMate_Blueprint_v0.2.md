# CoursePilot — Development Blueprint v0.2

**Project:** COMP4431 — Domain-specific Chatbot Development  
**Positioning:** *An AI Academic Planning Assistant for PolyU Students (Student Project)*\
**Development & delivery:** Codex-assisted Python · Streamlit · SQLite · LLM API · GitHub · Streamlit Community Cloud  
**Architecture principle:** One versioned academic data source, one shared student profile, one deterministic reasoning layer, multiple user-facing experiences.  
**Status:** Product and technical contract. See the [evaluation record](docs/evaluation.md) for verified behaviour.

## 0. Product narrative and the three contributions

**Problem.** Academic information is fragmented across subject descriptions, programme requirements, and annual offering lists. Historical subject codes and departmental transitions can further complicate searching and planning. An LLM-only advisor may answer fluently while making inconsistent decisions about prerequisites or offerings.

**Core story:** **Discover → Verify → Plan → Adapt.** CoursePilot combines conversational AI with knowledge-based reasoning to help students navigate academic requirements and build personalized study plans. The Interactive Prerequisite Graph explains eligibility, and the Interactive Semester Planner checks course selections.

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
**Coverage:** The submission catalogue has **10 subject versions for 2026/27** and a historical AMA1611 version. Coverage starts with introductory statistics, calculus and linear algebra, then follows their links to AMA3602 and AMA3640. Verified term listings and eligibility determine what appears in recommendations.\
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
               DeepSeek Action Plan
                         |
             Python validation and execution
                   (TC1–TC3 tools)
                         |
           Per-action evidence + template answer
                         |
              DeepSeek reply organization
                         |
           Python validation, sourced rendering
                 and template fallback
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
- **DeepSeek** translates the current turn and typed conversation context into one ordered Action Plan. **Python** validates the action types, inputs, subject identities and dependencies, then executes the plan against TC1–TC3. A second call receives the current question and compact per-action evidence. It selects the order and approved English wording of the academic sections. Python renders facts and citations from the executed results and keeps the M2 template for fallback.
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

Each Streamlit session stores a typed `ConversationState` with resolved targets, academic year, semester, task and latest tool-result summary. Resolve parameters from the current message first, then from reliable conversation context, then from profile defaults. Independent actions read the context at the start of the turn. An action can inherit subject and term values from its declared dependencies. An explicit reference to the profile's target term supplies both fields when the intended action is clear. Conflicting term or profile instructions require clarification before calculation. A completion proposal keeps the preceding subject context. A comparison can reuse a previously resolved pair.

A `PendingTask` retains the action type, verified subject identities, year, semester information, temporary profile input and fields requiring clarification. The plan selects `new`, `continue`, or `revise`. A continuation fills missing fields and can restate unchanged values. A revision updates the explicitly changed fields. A distinct task starts with its own profile choice. Hypothetical completions and removals are scoped to a single calculation, including its clarification turns.

`ProfilePreview` stores one typed change separately from the confirmed profile, with its base profile, graph target, simulation result and unique ID. Chat completion proposals can add or remove a stable subject ID and replace a related pending addition. A task can explicitly use the preview present at turn start or the snapshot produced by a named earlier action. When no preview exists at turn start and exactly one earlier action proposes a preview, an otherwise unresolved pending-preview reference binds to that action and follows its dependency. A clarification binds the exact preview ID. Cancel, replacement and refresh invalidate the old reference and trigger a profile-choice question on resumption. Chat and What-if can each confirm the current proposal.

## 4. Frozen module / API interfaces

```python
# TC1: course knowledge and versions
resolve_subject(query: str, academic_year: str) -> list[ResolvedSubject]
resolve_subject_identity(query: str, academic_year: str) -> list[SubjectIdentityMatch]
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
run_chat(
    message: str, profile: StudentProfile, history: list[ChatMessage], *,
    conversation: ConversationState | None = None,
    pending_preview: ProfilePreview | None = None,
    graph_subject_id: str | None = None,
) -> ChatResponse
```

**Required output semantics:**

| Model | Minimal fields |
|---|---|
| `ResolvedSubject` | `subject_id`, `matched_value`, `match_type`, `display_code`, `academic_year`, `is_ambiguous`, `source_ids` |
| `SubjectIdentityMatch` | Resolution fields for the requested year, plus `title` and `coverage` (`version_available`, `version_missing`, `rule_reference_only`). An empty candidate list indicates an unknown identity. |
| `SubjectView` | Versioned course details, assessments, structured rules, syllabus content, `source_ids`, explicit nulls |
| `EvidenceBundle` | Grounded snippets/facts with source IDs |
| `EligibilityReport` | `subject_id`, `status: eligible/ineligible/unknown`, `reason_codes`, `missing_prerequisites`, `conflicts`, `proof_trace`, `source_ids` |
| `ProofStep` | `rule_or_node_id`, `operation`, `inputs`, `result`, `evidence_subject_ids`, `source_ids`, optional `condition_text` |
| `GraphView` | `nodes`, `edges`, `node_statuses`, `operator_nodes`, `legend`, `academic_year`, `source_ids` — serializable, UI-library independent |
| `Recommendation` | `subject_id`, `code`, `eligibility`, `offering_status`, `score`, `score_breakdown`, `reasons`, `source_ids` |
| `PlanReport` | `selected_subject_ids`, `total_credits`, `credit_cap`, `status`, `violations`, `warnings`, `per_subject_reports`, `source_ids` (eligibility and verified target-term offerings, defaults to an empty list for older reports) |
| `ProfileChange` | Typed update to completed courses, selected courses, preferences or credit cap; never an unvalidated raw prompt |
| `UpdatePreferences` | One partial update to `interests`, `prefer_project_based`, `avoid_final_exam` and `max_credits`. Supplied fields are validated together and omitted fields inherit from the base profile. |
| `SimulationResult` | `updated_profile`, `eligibility_deltas`, `recommendation_deltas` with one-based `before_rank` and `after_rank` in the displayed primary list, `plan_report`, optional `graph_deltas` for the requested graph subject |
| `ActionPlan` | A discriminated Pydantic model. `new` carries ordered actions with type-specific parameters and optional one-based dependencies. `continue` and `revise` carry typed updates for an existing task. |
| `ActionResult` | Action position, type, outcome, effective year, semesters, stable subject IDs, profile source and effective profile when applicable, preview ID when produced or used, typed tool results, sources and any issue |
| `ConversationState` | Resolved `targets`, `academic_year`, `semester`, `task`, latest result summary, pending task for clarification, and last completed task for revision |
| `ProfilePreview` | `preview_id`, `base_profile`, `change`, `graph_subject_id`, `result`, refresh flag and optional chat proposal identity and target. Preference previews include the original plan report and requested tags absent from verified syllabuses. |
| `ReplyPlan` | Ordered sections, each with a turn-local `evidence_id` and an approved `layout`. Each selectable action must appear once. |
| `ChatResponse` | `answer`, `source_ids`, optional typed `tool_results`, `needs_clarification`, plan and per-action results, a conversation update, a pending-preview replacement or clear signal, and optional `reply_generation` with status, the template answer and any fallback reason |

**Execution.** The action whitelist covers lookup, credits, syllabus, assessment, comparison, offering, eligibility, remaining prerequisites, recommendation, completion proposals and preference proposals. `propose_preferences` carries a single typed update or identifies fields that need clarification. Eligibility and recommendation accept the confirmed profile, a preview reference or an action-local hypothesis. Interest comparisons read the confirmed preferences and report verified assessment and topic-tag coverage for each subject. A dependency can refer only to an earlier action. Failed or unresolved prerequisites skip dependent actions. A required preview that produced no snapshot or is no longer available requires an explicit profile choice before calculation. Action execution can return a preview for confirmation through Chat or What-if.

**Reply generation.** Evidence binds each action's target, effective year and term, relevant profile inputs, conclusions and source IDs. Eligibility wording follows the proof trace and preserves AND/OR groups, satisfied subjects, missing conditions and unverified rules. Reply sections keep their own scope and citations when reordered. Equivalent eligibility and prerequisite sections with identical effective inputs and proof share one explanation. The reply schema rejects model-authored prose, invalid fields, duplicate or missing IDs, and layouts outside the available evidence. Python preserves clarification, dependency and preview notices. A turn containing only fixed notices is rendered directly. A service or validation failure returns the template from the same execution. Reply generation changes the displayed answer and its generation metadata. The action results, conversation and profile preview come from the completed execution.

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

**Identity and coverage.** Use `resolve_subject_identity` when an answer or a hypothetical completion needs a stable ID even if the requested year has no version. The repository distinguishes an exact-year version, a known identity missing that year's version, a rule-only identity with a reference code and no catalogued version, and an unknown ID. An exact-year code takes precedence over a verified previous-code mapping effective in that year. Preserve ambiguity, including alias candidates without a version. Keep previous-code mappings and prerequisite alternatives distinct. Cite the rule sources for a rule reference and the mapping sources for a recode. Those sources establish identity. A unique identity can be used as a completed subject in a temporary profile.

**Field coverage.** Read credits, assessment, syllabus and each rule field from the requested academic year. Report a missing version separately from a missing or unverified field on an existing version. A verified explicit Nil records an empty rule, while a missing rule or clause remains Unknown. Check offerings against the exact subject, year and requested semester. Report each requested semester first, using Unknown when its evidence is absent or unverified. Any additional tentative listings must come from verified records for the same subject and academic year. Retrieval returns available evidence for the requested year and fields.

**Demo:** A documented historical course code resolves to the appropriate subject version; the UI shows old→new mapping and assessment information with authoritative source links.

**Tests:** Ambiguous aliases; same code across academic years; absent versions; erroneous equivalence attempts; accurate assessment extraction; source traceability.

## 6. TC2 — Neuro-symbolic Reasoning + Interactive Prerequisite Graph

**User value:** Ask “Can I take X?” and follow up with “What am I missing?” to see the remaining prerequisite groups and their alternatives. Ask “After I take X, can I take Y?” to check a hypothetical completion against Y's rules in a temporary copy of the profile.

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
4. `simulate_profile_change` builds a profile copy and computes eligibility, recommendation, plan and graph changes from it. One preference proposal can replace the interest list, set either assessment preference and change the credit cap together. Python checks the proposed fields against the current request and clarifies any missing, conflicting or unsupported value before previewing the group. The preview lists the supplied fields before and after, ranked recommendation deltas and plan validity. Missing verified topic tags are visible in the preview. Confirming a credit cap keeps the selected subjects and reports excess credits through plan validation.
5. Keep planner table/cards, prerequisite graph and chat synchronized through the same `StudentProfile`; invalid/unknown items remain visible with explanations rather than being silently erased.

**Demo:** Change preference checkboxes, observe re-ranking, add subjects and show the credit total, then adjust the credit cap. Preview completing a missing prerequisite to see how the graph and recommendations would change. Apply the completion to update the confirmed profile.

**Tests:** Never include known-ineligible candidates in primary recommendations; no score drift on same inputs; credit calculations; stale state; no accidental treatment of planned subjects as completed; simulation diff correctness; recoverable invalid plans. For otherwise equally ranked subjects with different verified topic tags, changing the student's interests should change their order and produce a cited explanation. Test missing content as `unknown`.

## 8. Streamlit interface contract

The single-page Streamlit workspace uses a shared student profile and four tabs.

- **Sidebar — Your profile.** Pilot programme, intake and term, a completed-subject picker, and expandable planning preferences.
- **Chat.** The default tab includes natural language input, documented old and new codes, evidence-backed answers and expandable sources. The catalogue shows subjects with a version in the profile's target academic year.
- **Prerequisite Graph.** A target subject picker, eligibility summary, AND/OR graph and expandable details and sources. Eligibility and prerequisite answers link to the resolved subject's graph in the planning academic year. The link selects the target in the same session. The graph uses the confirmed profile.
- **Semester Planner.** Ranked recommendations with expandable reasons, an editable selected plan, credit totals and violations.
- **What-if.** A full impact preview with eligibility, ranking, graph and plan changes. Chat shows a compact preview and uses the same confirmation actions. Applying a preference preview gives Chat a link that opens the Planner in the same session.

All views call the same services. Streamlit reruns after state changes, but avoids unnecessary LLM calls: checking a box should invoke Python inference/recommendation, not generative reasoning. A reusable `profile_revision`/signature may help with caching. Choose a graph renderer that supports the required interactivity; **static graph rendering is a fallback only** and must not be presented as clickable if not implemented.

What-if opens with **Add a completed subject** and also supports adjusting the credit cap. Chat and What-if show the same current `ProfilePreview`. Both sets of Apply and Cancel buttons bind to the preview ID and use the same callbacks. Historical chat messages retain their answers, sources and applicable graph links. If the profile or graph target changes, the first Apply refreshes the preview with a new ID and a second Apply confirms it. Cancel discards the preview. The sidebar, Graph, Planner and ordinary chat queries read the confirmed profile. A follow-up about remaining requirements can use the preceding chat proposal when the plan references it. The answer identifies the profile used. A missing required preview prompts the user to choose a profile. An instruction to ignore the preview uses the confirmed profile for that answer and keeps the preview available for Apply or Cancel. A chat hypothesis is scoped to its action and any clarification turns.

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
coursepilot/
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

**Conversational evaluation.** `scripts.evaluate_chat` scores each fixture question turn on four dimensions. A conversation can contain several turns. Apply and Cancel are tested as session events between turns and through Streamlit AppTest. Report simulated completions, new live completions and saved-output replay separately.

| Metric | Turn passes when |
|---|---|
| Action Plan Accuracy | The plan mode, action order, outcomes and specified effective tool inputs match the reference. |
| Context Resolution Accuracy | The resolved target, academic year, term and specified clarification or continuation match the reference. |
| State Consistency | The confirmed profile, pending preview and effective temporary profile match the expected state at that turn. |
| Grounded Answer Accuracy | The displayed answer expresses the expected conclusions and unknown fields, and its citations resolve to the executed evidence. The checks allow equivalent wording specified by the fixture. |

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
