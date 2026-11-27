# CoursePilot

*An AI Academic Planning Assistant for PolyU Students (Student Project)*

COMP4431 Artificial Intelligence · Domain-specific Chatbot Development · 2026/27

CoursePilot answers questions about subjects, explains prerequisite decisions, and helps students build a semester plan.

## Team Members

| Full name | Student ID |
| --- | --- |
| | |

## Project Links

- [GitHub repository](https://github.com/LaurieYYYY/coursepilot)
- [Streamlit demo](https://coursepilot.streamlit.app/)
- [Live demo prompts](demonstration_prompts.txt)

## Basic and Additional Features

- **Basic feature · English course chatbot.** Look up credits, syllabus topics, assessments and offerings. Compare subjects, ask follow-up questions about eligibility, and open **Answer sources** to see the supporting documents.
- **Version-aware Academic Knowledge Base.** SQLite stores subject records by academic year and links verified course-code changes to a stable subject identity. For example, “How many credits is AMA1611 in 2026/27?” resolves the old code to DSAI1102 and returns 3 credits with sources.
- **Interactive Prerequisite Graph.** Select **View prerequisite graph →** in a Chat eligibility or prerequisite answer to open the subject's graph for the planning academic year. The graph uses the confirmed profile. Python evaluates AND/OR prerequisite groups and reports co-requisites and exclusions separately. For AMA3602, recording AMA1751 as completed satisfies the mathematics group, while a statistics option is still needed.
- **Interactive Semester Planner and What-if.** The planner filters for unfinished subjects with verified eligibility and a listing in the target term. It ranks them using syllabus topics, assessment preferences and any verified programme relevance data. The selected plan checks credits and subject conflicts. What-if can preview a completed subject or a different credit cap. **Apply** confirms the change. **Cancel** discards the preview. After applying a preference in Chat, select **View updated recommendations →** to open the Planner in the same session.

The language model proposes structured actions for each question. Python validates the actions, queries the knowledge base, computes rule and planning results, and attaches source references. A second model call can select the order and layout of evidence-backed sections.

## Run Locally

Install **Python 3.12**. From the extracted project directory, create a virtual environment and install the dependencies.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell.

To enable Chat, create `.streamlit/secrets.toml` on your machine with the following settings. Replace the placeholder with your own DeepSeek API key. The application also accepts these values as environment variables. The graph, planner and automated tests can run without a provider key.

```toml
STUDYMATE_LLM_URL = "https://api.deepseek.com/chat/completions"
STUDYMATE_LLM_MODEL = "deepseek-flash"
STUDYMATE_LLM_API_KEY = "<your DeepSeek API key>"
```

Build the database and start the app on the URL printed by Streamlit.

```sh
python -m scripts.import_sqlite
python -m streamlit run app.py
```

The importer builds `data/generated/studymate.sqlite3` from both bundled JSON files. Streamlit can also build it at startup. On Streamlit Community Cloud, use `app.py` as the entry point and add the same three settings under **App settings → Secrets**.

In a fresh session, choose **AMA3602** in the Prerequisite Graph and add **AMA1751** to **Completed subjects** to see the mathematics group change. In the Semester Planner, add **DSAI1102** and **AMA1707** for a total of 6 credits. In What-if, preview a 3-credit cap to see the plan exceed the limit.

Run the test suite from the project root.

```sh
python -m pytest -q
```

The submission build passed 289 tests, including database import, course-code resolution, rule evaluation, chat and planner interactions.

## Prompts and Knowledge Base

| Item | Location |
| --- | --- |
| Action planning prompt | [src/chat.py](src/chat.py) (`ROUTER_PROMPT`) |
| Reply layout prompt | [src/chat_reply.py](src/chat_reply.py) (`REPLY_PROMPT`) |
| Base knowledge records and source metadata | [data/public/demo_subjects.json](data/public/demo_subjects.json) |
| Six additional subjects and supporting records | [data/public/demo_subjects_expansion.json](data/public/demo_subjects_expansion.json) |
| Evaluation inputs and synthetic data | [data/fixtures/](data/fixtures/) |

The pilot uses the Applied Mathematics profile for the 2025/26 intake and plans for 2026/27 Semester 2. The bundled knowledge base contains **139 records**, including **10 subject versions for 2026/27** and one historical AMA1611 version. Subject offerings are tentative. Missing or unverified rule fields appear as **Unknown**, and the planner assesses subject-level eligibility. Consult PolyU for live registration and programme requirements.
