# CoursePilot · COMP4431 Final Demo Script

**Version 2.0 · Chat-first narrative + slide design brief**

**Product descriptor:** *An AI Academic Planning Assistant for PolyU Students (Student Project)*

**Central message:** **Students express their needs in natural language; verified academic rules and interactive views turn those requests into explainable planning decisions.**

> **Accuracy boundary.** Current Chat supports subject questions, eligibility and prerequisites, multi-turn corrections, and proposed changes to completed subjects, interests, assessment preferences, and credit limits. Eligibility and prerequisite answers link to the relevant graph. Students use page controls to confirm previews and edit their planned subjects.

## 1. Submission and presentation constraints

- Follow the course brief and the actual Canvas deadlines for the source ZIP and PowerPoint. Include the group details, execution instructions, and Additional Features in the submitted README; do not put private API keys in the package.
- The specification calls for an **English presentation and live demonstration** in approximately **7 minutes**, plus Q&A. This plan uses a **2:40 prerecorded video** and a **25-second deterministic live UI interaction**. If the instructor explicitly permits prerecorded-only product demonstration, the live segment can instead be used for evaluation / technical explanation.
- Show actual product capabilities, not fabricated responses. The verified pilot catalogue is limited; do not claim a university-wide degree audit or real-time registration eligibility.

## 2. Presentation narrative and TC alignment

**Problem → Chat-first Solution → Verifiable Reasoning → Interactive Decisions → Evidence**

| Technical contribution | User-facing evidence | What the audience should remember |
| --- | --- | --- |
| **TC1 · Version-aware Academic Knowledge Base** | A historical subject code resolves to an academic-year-specific current record and sources. | **Find the correct subject, not merely matching text.** |
| **TC2 · Neuro-symbolic Academic Reasoning** | Natural-language follow-up proposes a completed-course correction; the prerequisite graph and eligibility summary update after confirmation. | **LLM interprets; explicit academic rules decide.** |
| **TC3 · Constraint-aware Personalized Planning** | A natural-language preference changes ranking; the Planner validates a credit-cap what-if and preserves the original plan after Cancel. | **Preferences personalize choices; hard rules keep plans feasible.** |

**Cross-cutting user-friendly design (not a fourth TC):** One confirmed student profile; conversation and direct UI controls are complementary; evidence / reasons are visible; impactful changes have Preview / Apply / Cancel.

**Suggested repeated tagline:** *Ask naturally. Verify the rules. Plan visually.*

## 3. Seven-minute run of show (fixed at 7:00)

| Clock | Slide / screen | Main message | Suggested narration and visual direction |
| --- | --- | --- | --- |
| **0:00–0:40** | **Slide 1 · The advising problem** | Finding information is not the same as making academic decisions. | “Subject descriptions are available, but students still need to resolve old course codes, understand linked prerequisites, and decide what fits next semester. CoursePilot is a **chat-first academic planning assistant**: students ask in their own words and inspect the results visually.” Use three small problem cards and one large CoursePilot product line. |
| **0:40–1:15** | **Slide 2 · How it works** | One planning engine; two complementary interaction modes. | “The chatbot is the natural-language entrance. DeepSeek turns a request into typed actions; Python validates them and calculates outcomes from versioned data and explicit rules. Proposed changes are previewed before students apply them. The Graph and Planner then reflect the same confirmed profile. Students can also edit supported settings directly.” Show a **real prompt → two typed actions → verified result**; depict direct UI controls as a second path into the same services. |
| **1:15–3:55** | **Slide 3 · CoursePilot in action** | Show TC1 → TC2 → TC3 as one student journey. | Play the **2:40 prerecorded video** with live English voiceover. Use only three unobtrusive phase captions: **TC1 Discover**, **TC2 Verify**, **TC3 Plan & Adapt**. |
| **3:55–4:45** | **Slide 4 · TC1 + TC2 technical detail** | Academic identity and eligibility are verifiable, not generated from scratch. | Left (15s): **old code → stable subject ID → year-specific version → source**. Right (35s): **one mathematics option AND one statistics option** in AMA3602's prerequisite expression. Explain that the AMA1751 follow-up produces **propose completed subject → evaluate remaining prerequisites on preview**. The recursive AND/OR evaluator returns the **same proof trace** to Chat and Graph; separate Co-requisite evidence may still be Unknown. Do **not** claim full forward/backward chaining unless implemented and tested as such. |
| **4:45–5:30** | **Slide 5 · TC3 technical detail** | Personalized recommendation is constrained, ranked, and revisable. | Show three large blocks: **hard eligibility / offering filter → soft preference ranking → plan validation**. The data-visualization interest moves DSAI1102 upward; planning DSAI1102 does **not** mark it completed. A 6-credit plan fails the hypothetical 3-credit cap, but Cancel keeps the confirmed 15-credit cap. End: “Chat and Planner are different ways to interact with one academic state.” |
| **5:30–5:55** | **Live app · Direct UI action** | The same engine also reacts to direct interaction. | In a **separate prepared session**, display AMA3602's Prerequisite Graph with AMA1751 marked completed. Remove AMA1751 via the existing completed-subject control and show the mathematics group becomes unmet; restore AMA1751 and show it becomes satisfied again. **No LLM call.** Narration: “We just made that change directly in the interface. The same rule engine runs whether a change starts in Chat or a page control.” If the exact UI toggle is unreliable, use the already-tested credit-cap What-if path as fallback, but note it repeats the video. |
| **5:55–6:50** | **Slide 6 · Evaluation & limitations** | Reliable within an explicitly bounded, verified pilot. | Present **289/289 automated tests** for the submission build. Label **40/40 simulated turns per metric** and **17/17 real DeepSeek M4 turns per metric** as earlier evaluations with separate test sets. Report the expanded-catalogue rehearsal separately once recorded. Describe the 10-subject pilot for 2026/27, tentative offerings, and the missing cohort-specific ProgrammeRule. Explain that missing Co-requisite evidence yields **Unknown**. |
| **6:50–7:00** | **Slide 6 · Closing** | From flexible language to reliable planning. | “CoursePilot lets students **ask naturally, verify academic rules, and adapt their semester plans**—with the language model for understanding and explicit rules for decisions.” |

## 4. Prerecorded video · 2:40 (voiceover and shots)

**Recording setup:** Start the submission build in a fresh session in **Chat**. Profile: **Applied Mathematics · 2025/26 intake · 2026/27 Semester 2 · 15-credit cap**. Empty completed subjects, interests, and plan. Prepare the Graph target **AMA3602**. Keep prompts exact and use one continuous session. Trim API waiting only where it does not misrepresent actions or outputs.

| Video time | Screen action | Revised spoken English | Visual emphasis |
| --- | --- | --- | --- |
| **0:00–0:08** | Show the CoursePilot Chat and planning term. | “I want to plan next semester and work toward Applied Linear Models.” | The Chat input is the **starting point**, not an accessory. |
| **0:08–0:33** | Ask `How many credits is AMA1611 in 2026/27?`. Show **AMA1611 → DSAI1102**, 3 credits, and expand **Answer sources**. | “I found an old subject code in my notes. CoursePilot resolves it for the year I asked about and shows the verified current record and its sources.” | Short overlay **TC1 · Discover**; zoom or highlight the mapping and source, not only the credit count. |
| **0:33–1:35** | Ask `Can I take AMA3602?`. Show **Ineligible**, click **View prerequisite graph →** under the answer, and point out the two OR groups linked by AND. Return to Chat and ask `I forgot I already completed AMA1751. What else do I need?`. Show the pending preview and the remaining statistics condition. Click **Apply**, then **View prerequisite graph →** under the latest answer. Show AMA1751 as **Completed** and the mathematics group as satisfied. | “The link opens AMA3602's graph directly. I need one subject from each of these two groups. I tell CoursePilot I completed Linear Algebra and ask what's left. It remembers AMA3602 and checks my proposed change. I apply it and reopen the graph from the new answer. The mathematics group is now satisfied, and I still need a statistics option.” | Overlay **TC2 · Verify**. Hold on **Apply → View prerequisite graph → mathematics satisfied**. Point out that Co-requisite status is separately unknown. |
| **1:35–2:15** | In Chat, type `Focus on data visualization.` Show “I prepared a single preview for your requested preference changes. Use Apply or Cancel.” Show the proposed interest and click **Apply**, then **View updated recommendations →**. The link opens **Semester Planner**. Show DSAI1102 first and expand **Why this subject?**. Add DSAI1102 and AMA1707 for a **6-credit** plan. | “I tell CoursePilot what I want to study and confirm the preference. The link takes me straight to the updated recommendations. DSAI1102 ranks first because its syllabus covers data visualization. I add both suggested subjects. That gives me six planned credits, and AMA1751 is still the only subject in my completed list.” | Overlay **TC3 · Plan**. Hold on **Apply → View updated recommendations → DSAI1102 first** and the matching syllabus topic. |
| **2:15–2:35** | Return to **Chat** and type `Set my credit cap to 3 credits.` Show the proposed **15 → 3** and the 6-credit violation, then click **Cancel**. | “I ask for a three-credit cap. The preview warns that my current plan exceeds it. I cancel, so my confirmed limit remains fifteen.” | Highlight the proposed limit, the violation, and **Cancel**. |
| **2:35–2:40** | End on valid Planner with 6 planned credits and confirmed 15-credit cap. | Brief visual hold; transition to technical slide. | End strip: **Ask naturally · Verify the rules · Plan visually**. |

**Important scope:** The video proves chat-based subject lookup, multi-action completed-subject correction, interest changes, and credit-cap preview. The graph target selector, direct plan add/remove controls, and Apply/Cancel are shown as UI actions; **do not describe these as already chat-executable**.

## 5. Slide design brief (for whoever builds the PPT)

**General style**

- **16:9**, neutral white or off-white background, deep navy text, one restrained accent per TC: **TC1 blue**, **TC2 teal**, **TC3 violet**. Reserve green/amber/red for confirmed/satisfied, unknown/warning, and invalid states.
- Use **large, firm, claim-based headlines** (not generic headings like “Technical Contributions”). Keep **one central idea per slide**; maximum three supporting labels and little body text. Full sentences belong in spoken narration, not slide body.
- Prefer **real product screenshots** from the verified build and simple vector arrows / nodes. Avoid generic AI stock photos and decorative architecture graphics that imply nonexistent functionality.
- Every TC uses the same color and label in video caption, technical slide, and evaluation or Q&A notes.
- Use visual callouts only where the audience needs to see an otherwise small UI fact (historical code mapping; two prerequisite groups; changed ranking; Preview vs Apply).

### Slide 1 — **Academic planning is more than course lookup**

**Layout:** large left-aligned headline top; middle horizontal cards: **Changing subject codes**, **Linked academic rules**, **Personal study preferences**. Bottom: CoursePilot wordmark/label and subtitle **“A chat-first academic planning assistant.”**

**Do not put** tool names or the detailed architecture here. The slide sets up the student's problem.

### Slide 2 — **Chat-first. Rule-grounded. Visually inspectable.**

**Layout:** two input lanes converging on a shared backend.

- **Left lane — Natural language:** a chat bubble with the real example: *“I forgot I completed AMA1751. What else do I need?”* → **DeepSeek: typed action plan** (`propose_completed` + `prerequisites` on action preview).
- **Right lane — Direct UI:** small screenshot / icon of completed-subject selector → **Python validated state change**.
- **Shared center:** **Versioned knowledge (TC1)** + **Rule engine (TC2)** + **Planner (TC3)**; distinguish **pending preview** from **confirmed profile**.
- **Bottom outputs:** **Chat Answer + Sources**, **Prerequisite Graph**, **Semester Planner**.
- **Bottom takeaway (bold):** **“LLM understands and plans. Python verifies. Students confirm.”**

Keep it conceptually accurate: the LLM does **not** directly change the official student state; Apply makes a proposed modification effective.

### Slide 3 — **CoursePilot in action**

**Layout:** nearly full-slide embedded 1080p video. No competing text. Small phase caption only: `TC1 Discover`, `TC2 Verify`, `TC3 Plan & Adapt`. In narration repeatedly connect **natural-language input → verified result → visible interface**.

### Slide 4 — **TC1 + TC2 | Resolve identity. Verify eligibility.**

**Layout:** **25% width** for TC1, **75% width** for TC2.

- **TC1:** `AMA1611 (old)` → `stable subject ID` → `DSAI1102 (2026/27)` → `source`. One line: *“Versioned records prevent code confusion.”*
- **TC2:** large simplified `AND` node connecting **Math OR group** and **Statistics OR group**. Show state **after AMA1751 is applied**: math group satisfied, statistics group missing. Add small callout **“Same proof trace → Chat + Graph.”**
- A thin separate footer note: **“Prerequisites satisfied ≠ overall eligible when Co-requisite evidence is Unknown.”**

**Terminology guardrail:** The documented implementation is a recursive Boolean AND/OR evaluator with proof traces. Use *knowledge-based / goal-directed rule evaluation*. Name **Forward and Backward Chaining** only if corresponding algorithms are separately implemented and validated.

### Slide 5 — **TC3 | From eligible subjects to feasible plans**

**Layout:** left-to-right three panels with one screenshot each where possible:

1. **Hard filter:** verified semester offering + subject eligibility + not already completed.
2. **Soft rank:** interest / assessment / available programme relevance; show **Data visualization → DSAI1102 first** with `Why this subject?` evidence.
3. **Validate & adapt:** **6 planned credits** versus proposed **3-credit cap → invalid**, then **Cancel retains 15**.

**Bottom takeaway:** **“The same student profile powers Chat, Graph and Planner.”** Add in small type **“Planned ≠ completed.”**

### Slide 6 — **Evaluated behaviour, with explicit limits**

**Layout:** Use three large numbers at the top. Show `289/289 automated tests` for the submission build, then `40/40 simulated turns per metric` and `17/17 real DeepSeek M4 turns per metric` with their earlier evaluation scope. Bottom split into **What we can verify** and **What we cannot yet claim**.

- **Reliable design:** deterministic eligibility and plan validation, cited answers, Unknown when evidence incomplete.
- **Limitations:** pilot catalogue, tentative offerings, missing cohort-specific ProgrammeRule, no real-time enrolment guarantee.
- **New expanded-catalogue real-LLM rehearsal:** add only after testing; never imply the older 17/17 covers the current expanded catalogue.

**Closing line on bottom:** *“Ask naturally. Verify the rules. Plan visually.”*

## 6. Rehearsal / capture acceptance checks

- [ ] **Real DeepSeek:** each recorded Chat prompt succeeds in the pinned expanded-catalogue build; no contradictory or fabricated answers.
- [ ] **TC1:** AMA1611 correctly resolves to DSAI1102 for 2026/27, 3 credits, with source records visible.
- [ ] **TC2.** The initial and follow-up Chat answers link to AMA3602's graph. Initially both groups are missing. After applying the AMA1751 preview, the latest link opens the same graph with mathematics satisfied and statistics still missing. Co-requisite status is separately unknown.
- [ ] **TC3.** Applying the data visualization interest shows **View updated recommendations →** in Chat. The link opens the Planner in the same session. DSAI1102 ranks first with evidence, and adding both suggested subjects gives 6 planned credits.
- [ ] **Chat-first demonstration:** visible chat messages perform more than Q&A: **profile correction**, **interest update**, **credit-cap proposal**.
- [ ] **Human control:** no modification is silently committed; Preview, Apply and Cancel work, including 15 → proposed 3 → Cancel.
- [ ] **Live fallback:** prepared graph session with AMA1751 completed; removing and restoring it via UI visibly updates the same prerequisite proof without using DeepSeek. If unreliable, use the verified credit-cap What-if instead.
- [ ] **Evaluation:** test figures and their dataset scope are labelled truthfully; expanded-catalogue real model rehearsal is reported only if actually run.
- [ ] **Playback:** embedded local MP4, 1080p/16:9, readable typography, no online playback dependency, English narration rehearsed to exactly 7 minutes.

## 7. Optional future capability — *not yet a demo claim*

To strengthen the “all major workflows are chat-controllable” direction **after** this submission, add verified actions for `plan.add_subject`, `plan.remove_subject`, and `graph.set_target` through the same typed action / permission / preview pipeline. Until those actions are implemented and tested, do not show them as existing chat capabilities.
