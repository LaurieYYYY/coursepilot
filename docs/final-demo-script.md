# CoursePilot · COMP4431 Final Demo Script

## Submission checklist

The Group Project Specification (`COMP4431_GroupProject2027-1.pdf`, pp. 2–4) requires one group member to submit a **source ZIP** and a **PowerPoint (.pptx)** via Canvas. The deadline is **18 Nov 2026, 23:59 for Thu Class**, and **19 Nov 2026, 23:59 for Fri Class**. The submission README needs the student IDs and names of all group members, a description of the additional features, and instructions for running the source. Put identifying details in the Canvas package README. Include the runnable code, dependencies, prompts in `src/chat.py` and `src/chat_reply.py`, and both JSON collections in `data/public/`. The GitHub and Streamlit links can accompany the package.

The PDF requires a **live English presentation and demonstration** within **7 minutes (tentative)**, followed by **3 minutes of Q&A**. At least one member presents in class. The plan below pairs a **2:40 prerecorded walkthrough** with a **25-second live interaction**. Confirm the assigned presentation slot separately.

## Presentation run of show

| Time | Slide or screen | What to say or show |
| --- | --- | --- |
| **0:00–0:40** | **1 · The advising problem** | “A student can find a subject description and still have three questions. Which course does this old code refer to? Do I meet the requirements? What can I take next semester?” Introduce CoursePilot as an English chatbot with an **Interactive Prerequisite Graph** and **Interactive Semester Planner**. |
| **0:40–1:15** | **2 · Hybrid AI architecture** | “A student can tell the chatbot what they have completed, what they want to study, or how many credits they can take. DeepSeek turns the request into structured actions. Python validates them and uses the same rules and data as the Graph and Planner. Students confirm changes with Apply or Cancel.” |
| **1:15–3:55** | **3 · Product demonstration** | Play the **2:40** recording below with live English narration. |
| **3:55–4:45** | **4 · TC1 and TC2** | Sketch **old code → stable subject ID → version for the requested year**, then show **AMA3602 = one statistics option AND one mathematics option** for its prerequisite branch. Explain that “I already completed AMA1751. What else do I need?” triggers two linked actions. One proposes a profile change and the other checks the remaining prerequisites against that preview. The recursive AND/OR evaluator produces the proof used by both the eligibility summary and graph. Co-requisite remains a separate check. |
| **4:45–5:30** | **5 · TC3** | Explain the three stages in order. Filter by verified eligibility and term listing, rank by preferences, then validate the selections as a plan. Point to DSAI1102’s changed rank and the credit cap example. The shared profile keeps planned subjects and completed subjects in separate lists, so planning DSAI1102 leaves the AMA3602 statistics group unsatisfied. |
| **5:30–5:55** | **Live app · What-if** | Show the 6-credit plan in a prepared, open session. In **What-if**, choose **Adjust the credit cap**, enter **3**, click **Preview**, point out the credit violation, then click **Cancel**. “The same plan validator powers this preview. The confirmed cap is still 15.” This path runs without calling DeepSeek. |
| **5:55–6:50** | **6 · Evaluation and limits** | Show **289/289 automated tests** and earlier dialogue evaluations, **40/40 simulated turns per metric** and **17/17 M4 DeepSeek turns per metric**. Say which results came from the earlier evaluation fixtures, and report the expanded-catalogue rehearsal separately once recorded. Describe the 10-subject pilot for 2026/27, tentative offerings, and the missing cohort-specific programme rule. Give AMA3602’s unverified Co-requisite as the example of explicit Unknown handling. |
| **6:50–7:00** | **6 · Closing line** | “CoursePilot lets students ask in their own words, check the evidence, and see how a decision changes their semester plan.” |

## Prerecorded walkthrough · 2:40

**Recording setup.** Start the submission build in a fresh session on **Chat**. Use **Applied Mathematics · 2026/27 Semester 2**, a **15-credit cap**, and empty completed subjects, interests, and plan. Set the Graph target to **AMA3602** before recording. Use the same session for the whole clip. Have the five prompts ready and rehearse them with the real DeepSeek configuration.

| Time in video | Screen and action | Spoken script |
| --- | --- | --- |
| **0:00–0:08** | Show CoursePilot **Chat** and the planning term. | “I’m planning Semester Two and want to work toward Applied Linear Models.” |
| **0:08–0:33** | In Chat, ask `How many credits is AMA1611 in 2026/27?` Show **AMA1611 → DSAI1102** and the **3 credits** result. Expand **Answer sources** and pause on the official evidence for the code change and current record. | “My notes have an old code. CoursePilot resolves it to Data Analytics Fundamentals for the year I asked about. Here are the sources for the code change and the current three-credit subject.” |
| **0:33–1:35** | Ask `Can I take AMA3602?`. Show **Ineligible**, click **View prerequisite graph →**, and point out the two OR groups linked by AND. Return to Chat and ask `I forgot I already completed AMA1751. What else do I need?`. Show the pending preview and the remaining statistics requirement. Click **Apply** and use **View prerequisite graph →** under the latest answer to show AMA1751 as **Completed** and the mathematics group as satisfied. | “The link opens AMA3602's graph directly. I need one subject from each of these two groups. I tell CoursePilot I completed Linear Algebra and ask what's left. It remembers AMA3602 and checks my proposed change. I apply it and reopen the graph from the new answer. The mathematics group is now satisfied, and I still need a statistics option.” |
| **1:35–2:15** | In Chat, type `Focus on data visualization.` Show the interest preview and click **Apply**, then **View updated recommendations →**. The link opens **Semester Planner**. Show DSAI1102 first and expand **Why this subject?**. Click **Add DSAI1102** and **Add AMA1707** to show a **6-credit** plan. | “I confirm my interest in data visualization and open the updated recommendations from Chat. DSAI1102 ranks first because its syllabus covers data visualization. I add both suggested subjects. The plan now has six credits, and my completed-subject list still contains just AMA1751.” |
| **2:15–2:35** | Back in Chat, say `Set my credit cap to 3 credits.` Show the pending change **15 → 3** and the 6-credit violation. Click **Cancel**. | “I ask to try a three-credit limit. The preview shows that my six-credit plan would exceed it. I cancel, so my original cap and course selections stay in place.” |
| **2:35–2:40** | End on **Semester Planner** with the valid 6-credit plan and the 15-credit cap. | Pause on the final state before returning to the slides. |

**Chat and page controls.** The clip shows that students can ask questions and propose changes to completed subjects, interests, and credit limits in natural language. Chat also accepts assessment preferences, such as `Avoid final exams if possible.` DeepSeek proposes typed actions. Python computes the results and builds previews. The page controls handle Apply and Cancel, the graph target selector, and adding or removing planned subjects.

## Rehearsal and recording checks

- **Sources and rules.** Confirm the AMA1611 lookup cites the code mapping and 2026/27 record. Before Apply, the completion is pending. After Apply, AMA1751 is completed and AMA3602 stays **Ineligible** because the statistics group is unmet. If both groups later become satisfied, overall eligibility remains **Unknown** until Co-requisite evidence is available.
- **Ranking and plan.** With no interests, AMA1707 appears before DSAI1102. After Apply, the matched syllabus tag takes DSAI1102 to first place with a score of **0.600**. Both selections total **6 credits**. The Chat preview for **3 credits** reports an invalid plan. Cancel leaves the plan valid under the confirmed **15-credit** cap.
- **If a prompt needs clarification.** For the AMA1751 follow-up, try `I already completed AMA1751. Using that preview, what else do I need for AMA3602?`. Confirm the result before recording the take. In Q&A, an optional extra prompt is `Compare the assessments of AMA3602 and AMA3640 in 2026/27.` Both list a 60% examination, with different continuous assessment components.
- **Playback.** Record at 1080p in 16:9, embed the MP4 in the PPTX, and rehearse playback with the spoken script. Trim API waits within the same session while preserving the sequence of prompts, answers, previews, and confirmations. Prepare a separate browser session for the live What-if step and check the 6-credit plan before presenting.

The walkthrough and live What-if path passed a local AppTest rehearsal with the expanded catalogue and simulated model plans. Rehearse the five recording prompts with real DeepSeek before capturing the final clip.

[CoursePilot capabilities](current-capabilities-and-agentic-workflow.md) · [Evaluation record](evaluation.md)
