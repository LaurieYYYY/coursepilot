import io
import json
from pathlib import Path
from ssl import SSLCertVerificationError
from urllib.error import HTTPError, URLError

import pytest

from chat_plans import single_action
from scripts.chat import main
from scripts.import_sqlite import build_database
from src import chat
from src.models import ChatMessage, ProfileChange, StudentProfile
from src.planner import simulate_profile_change
from src.repository import open_repository

FIXTURE = Path(__file__).resolve().parents[1] / "data/fixtures/synthetic_prerequisites.json"
CATALOG = "TEST_SOURCE_CATALOG"
ARCHIVE = "TEST_SOURCE_ARCHIVE"


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    payload = json.loads(FIXTURE.read_bytes())
    database = tmp_path / "chat.sqlite3"
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(database))

    for name in ("S1", "S2", "S3", "ASSESSMENT"):
        payload["source_refs"].append({
            **payload["source_refs"][0],
            "source_id": f"TEST_SOURCE_{name}",
            "page_or_section": name,
        })
    for term in ("S1", "S2", "S3"):
        payload["offerings"].append({
            **payload["offerings"][0],
            "subject_id": "SUBJECT_A",
            "semester": term,
            "source_ids": [f"TEST_SOURCE_{term}"],
        })
    payload["assessments"].append({
        **payload["assessments"][0],
        "subject_id": "SUBJECT_B",
        "components": [
            {"type": "exam", "weight_pct": 70},
            {"type": "lab work", "weight_pct": 30},
        ],
        "source_ids": ["TEST_SOURCE_ASSESSMENT"],
    })

    def build():
        source = database.with_suffix(".json")
        source.write_text(json.dumps(payload), encoding="utf-8")
        build_database([source], database, allow_synthetic=True)

    build()
    return payload, build


class FakeLLM:
    def __init__(self):
        self.output = ""
        self.requests = []
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        self.requests.append(messages)
        return self.output

    def route(self, intent, *subjects, **parameters):
        self.output = single_action(intent, *subjects, **parameters)


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(chat, "_llm_client", lambda: fake)
    return fake


@pytest.fixture
def profile(catalog):
    payload, _ = catalog
    return StudentProfile.model_validate(payload["profile"])


def test_remove_prerequisite_simulates_without_editing_the_profile(catalog, profile):
    payload, _ = catalog
    result = simulate_profile_change(
        profile, ProfileChange.model_validate(payload["profile_change"]), graph_subject_id="SUBJECT_X",
    )
    assert profile.completed_subject_ids == ["SUBJECT_A", "SUBJECT_C"]
    assert result.updated_profile.completed_subject_ids == ["SUBJECT_A"]
    assert result.updated_profile.selected_subject_ids == profile.selected_subject_ids == ["SUBJECT_X"]
    delta, = result.eligibility_deltas
    assert (delta.subject_id, delta.before, delta.after) == ("SUBJECT_X", "eligible", "ineligible")
    recommendation = next(delta for delta in result.recommendation_deltas if delta.subject_id == "SUBJECT_X")
    assert recommendation.before_rank is not None
    assert recommendation.after_rank is recommendation.after is None
    assert result.plan_report.status == "invalid"
    assert result.plan_report.per_subject_reports[0].missing_prerequisites == ["SUBJECT_C"]
    graph, = result.graph_deltas
    assert graph.before.node_statuses[graph.before.nodes[0].id] == "satisfied"
    assert graph.after.node_statuses[graph.after.nodes[0].id] == "missing"


def test_eligibility_route_resolves_alias_and_checks_the_exact_year(profile, llm):
    llm.route("eligibility", "TEST-OLD-A")
    answer = chat.run_chat("Can I take TEST-OLD-A?", profile, [])
    assert "TEST-OLD-A resolves to TEST-A in 2026/27" in answer.answer
    assert answer.tool_results[0].subject_id == "SUBJECT_A"
    assert answer.tool_results[0].status == "eligible"
    assert CATALOG in answer.source_ids
    archive = chat.run_chat("Can I take TEST-OLD-A in 2025/26?", profile, [])
    assert "in 2025/26 is **unknown**" in archive.answer
    assert "There is no rule record for the target academic year." in archive.answer
    assert archive.source_ids == [ARCHIVE]
    assert profile.target_term == "2026/27-S2"


def test_prerequisite_followup_explains_unsatisfied_groups(profile, llm):
    profile.completed_subject_ids = []
    history = [ChatMessage(role="user", content="Can I take TEST-X in 2026/27 S2?")]
    llm.route("prerequisites", "TEST-X")

    response = chat.run_chat("Which subjects I need to take?", profile, history)

    assert "For TEST-X in 2026/27, you still need to satisfy each item below." in response.answer
    assert "- one of (TEST-A, TEST-B)\n- TEST-C" in response.answer
    assert response.source_ids == [CATALOG]


@pytest.mark.parametrize(
    "assumptions, status",
    [(["TEST-A"], "ineligible"), (["TEST-A", "TEST-C"], "eligible")],
)
def test_hypothetical_completion_checks_only_the_target(profile, llm, assumptions, status):
    profile.completed_subject_ids = []
    completed = " and ".join(assumptions)
    llm.route("hypothetical_eligibility", "TEST-X", completed_subjects=assumptions)

    response = chat.run_chat(f"After I take {completed}, can I take TEST-X?", profile, [])

    report, = response.tool_results
    assert (report.subject_id, report.status) == ("SUBJECT_X", status)
    assert "If you complete TEST-A" in response.answer
    assert "one of (TEST-A, TEST-B)" not in response.answer
    assert report.missing_prerequisites == (["SUBJECT_C"] if status == "ineligible" else [])
    assert profile.completed_subject_ids == []
    assert response.source_ids == [CATALOG]


def test_hypothetical_completion_rejects_an_unmentioned_assumption(profile, llm):
    llm.route("hypothetical_eligibility", "TEST-X", completed_subjects=["TEST-B"])
    history = [ChatMessage(role="user", content="Is TEST-B offered this year?")]

    response = chat.run_chat("After I take TEST-C, can I take TEST-X?", profile, history)

    assert response.needs_clarification
    assert response.tool_results is None


def test_hypothetical_completion_can_use_a_rule_only_code_and_a_historical_target(catalog, profile, llm):
    payload, build = catalog
    payload["subject_versions"] = [row for row in payload["subject_versions"] if row["code"] != "TEST-C"]
    next(row for row in payload["subjects"] if row["subject_id"] == "SUBJECT_C")["reference_code"] = "TEST-C"
    build()
    profile.completed_subject_ids = ["SUBJECT_A"]
    llm.route("hypothetical_eligibility", "TEST-X", completed_subjects=["TEST-C"])
    history = [ChatMessage(role="user", content="Can I take TEST-X?")]

    response = chat.run_chat("What if I complete TEST-C first?", profile, history)

    report, = response.tool_results
    assert (report.subject_id, report.status) == ("SUBJECT_X", "eligible")
    assert profile.completed_subject_ids == ["SUBJECT_A"]


def test_recommendations_use_explicit_term_over_profile_and_llm(profile, llm):
    llm.route("recommendation", academic_year="2025/26", semesters=["S2"])
    answer = chat.run_chat("What can I take in Semester 1 in 2026/27?", profile, [])

    assert "Semester 1 in 2026/27" in answer.answer
    assert "TEST-X" not in answer.answer
    assert answer.tool_results == []
    assert answer.source_ids == []
    assert profile.target_term == "2026/27-S2"


@pytest.mark.parametrize(
    "question, term, codes, sources",
    [
        ("What can I take next?", "Semester 2 in 2026/27", {"TEST-A", "TEST-X"}, {CATALOG, "TEST_SOURCE_S2"}),
        ("What can I take in Semester 1?", "Semester 1 in 2026/27", {"TEST-A"}, {CATALOG, "TEST_SOURCE_S1"}),
        ("What can I take in 2025/26?", "Semester 2 in 2025/26", set(), set()),
    ],
)
def test_recommendations_default_unspecified_term_fields(profile, llm, question, term, codes, sources):
    profile.completed_subject_ids = ["SUBJECT_B", "SUBJECT_C"]
    llm.route("recommendation")
    answer = chat.run_chat(question, profile, [])

    assert term in answer.answer
    assert {item.code for item in answer.tool_results} == codes
    assert set(answer.source_ids) == sources
    assert profile.target_term == "2026/27-S2"


def test_recommendations_request_one_semester_when_multiple_are_mentioned(profile, llm):
    llm.route("recommendation", semesters=["S2"])
    answer = chat.run_chat("What can I take in Semesters 1 and 2?", profile, [])

    assert answer.needs_clarification
    assert "one semester" in answer.answer
    assert not answer.tool_results


def test_streamlit_chat_uses_confirmed_profile_through_preview_cancel_and_apply(profile, llm):
    from streamlit.testing.v1 import AppTest

    profile.completed_subject_ids = ["SUBJECT_A"]
    app = AppTest.from_file(str(FIXTURE.parents[2] / "app.py"), default_timeout=15)
    app.session_state.profile = profile
    app.run()
    app.selectbox(key="target_subject_id").set_value("SUBJECT_X").run()
    assert "TEST-A — Synthetic Subject A" not in app.selectbox(key="what_if_subject").options
    app.selectbox(key="what_if_subject").set_value("SUBJECT_C").run()

    def click(label):
        next(button for button in app.button if button.label == label).click().run()
        assert not app.exception

    def ask(intent, question, *subjects):
        llm.route(intent, *subjects)
        app.chat_input(key="chat_question").set_value(question).run()
        assert not app.exception
        answer = app.session_state.chat_turns[-1][1]
        with open_repository() as repository:
            for source in answer.source_ids:
                assert repository.get_source_ref(source).source_id == source
        return answer

    click("Preview")
    assert llm.calls == 0
    assert app.session_state.profile == profile
    assert app.session_state.what_if_preview.result.updated_profile.completed_subject_ids == ["SUBJECT_A", "SUBJECT_C"]
    answer = ask("eligibility", "Can I take TEST-X?", "TEST-X")
    assert "**ineligible**" in answer.answer and "TEST-C" in answer.answer and CATALOG in answer.source_ids
    answer = ask("recommendation", "What can I take next?")
    assert "Semester 2 in 2026/27" in answer.answer
    assert "TEST-X" not in answer.answer

    click("Cancel")
    assert app.session_state.profile == profile
    assert any("unmet prerequisite" in item.value for item in app.error)
    click("Preview")
    app.number_input(key="credit_cap_input").set_value(12.0).run()
    click("Apply")
    assert app.session_state.profile.completed_subject_ids == ["SUBJECT_A"]
    assert app.session_state.what_if_preview.result.plan_report.credit_cap == 12
    assert llm.calls == 4
    click("Apply")
    assert app.session_state.profile.completed_subject_ids == ["SUBJECT_A", "SUBJECT_C"]
    assert app.session_state.profile.selected_subject_ids == ["SUBJECT_X"]
    assert app.session_state.profile.max_credits == 12
    assert not app.error
    assert llm.calls == 4

    answer = ask("eligibility", "Can I take TEST-X?", "TEST-X")
    assert "**eligible**" in answer.answer
    assert CATALOG in answer.source_ids
    assert "TEST-X" in ask("recommendation", "What can I take next?").answer
    assert llm.calls == 8


@pytest.mark.parametrize(
    "question, targeted, supplemental",
    [
        ("Is TEST-A offered in the first semester in 2026/27?", ["S1"], ["S2", "S3"]),
        ("Is TEST-A offered in Semesters 1 and 2 in 2026/27?", ["S1", "S2"], ["S3"]),
    ],
)
def test_explicit_terms_override_llm_parameters(profile, llm, question, targeted, supplemental):
    llm.route("offering", "TEST-A", academic_year="2025/26", semesters=["S3"])
    result = chat.run_chat(question, profile, [])
    lines = result.answer.split("\n\n")
    for term, line in zip(targeted, lines, strict=False):
        assert line == f"Yes. TEST-A is listed for {chat.SEMESTER_NAMES[term]} in 2026/27. [TEST_SOURCE_{term}]"
    for term, line in zip(supplemental, lines[len(targeted):], strict=False):
        assert line == f"Also, TEST-A is listed for {chat.SEMESTER_NAMES[term]} in 2026/27. [TEST_SOURCE_{term}]"
    assert result.source_ids == [f"TEST_SOURCE_{term}" for term in targeted + supplemental]
    assert lines[-1] == "Offering listings are tentative."
    with open_repository() as repository:
        for source in result.source_ids:
            assert repository.get_source_ref(source).source_id == source


def test_missing_semester_precedes_supplementary_listing(profile, llm):
    llm.route("offering", "TEST-X", semesters=["S2"])
    result = chat.run_chat("Is TEST-X offered in S1?", profile, [])
    assert result.answer.split("\n\n") == [
        "I'm using 2026/27, the academic year of your profile's target term.",
        "The offering status for TEST-X in Semester 1 in 2026/27 is unknown.",
        f"Also, TEST-X is listed for Semester 2 in 2026/27. [{CATALOG}]",
        "Offering listings are tentative.",
    ]
    assert result.source_ids == [CATALOG]


def test_offering_status_uses_each_records_verification(catalog, profile, llm):
    payload, build = catalog
    _, first, second, third = payload["offerings"]
    first.update(status="not_offered")
    second.update(verified=False)
    third.update(status="unknown")
    build()
    llm.route("offering", "TEST-A")
    result = chat.run_chat("Is TEST-A offered in Sem 1, Semester 2 or Summer Term?", profile, [])
    _, s1, s2, s3 = result.answer.split("\n\n")
    assert s1.startswith("No.") and s1.endswith("[TEST_SOURCE_S1]")
    assert "Semester 2" in s2 and "is unknown." in s2 and s2.endswith("[TEST_SOURCE_S2]")
    assert "Summer Term" in s3 and "is unknown." in s3 and s3.endswith("[TEST_SOURCE_S3]")
    assert result.source_ids == ["TEST_SOURCE_S1", "TEST_SOURCE_S2", "TEST_SOURCE_S3"]


def test_without_a_semester_uses_available_records(profile, llm):
    llm.route("offering", "TEST-X")
    result = chat.run_chat("When is TEST-X offered?", profile, [])
    assert "Semester 1" not in result.answer
    assert "Yes. TEST-X is listed for Semester 2" in result.answer


@pytest.mark.parametrize("term", ["Semester 4", "Sem. 0", "S4", "fourth semester", "Semesters 1 and 4"])
def test_invalid_semester_requires_clarification(profile, llm, term):
    llm.route("offering", "TEST-A", semesters=[])
    result = chat.run_chat(f"Is TEST-A offered in {term} in 2026/27?", profile, [])
    assert result.needs_clarification
    assert "Did you mean Semester 1, Semester 2, or Summer Term?" in result.answer
    assert result.source_ids == []


def test_lookup_by_title_uses_default_year_and_database_credits(profile, llm):
    llm.route("credits", "Synthetic Subject A", academic_year="2025/26")
    result = chat.run_chat("How many credits is Synthetic Subject A?", profile, [])
    assert "target term" in result.answer
    assert "TEST-A (Synthetic Subject A) in 2026/27. 3 credits." in result.answer
    assert result.source_ids == [CATALOG]


def test_old_code_maps_to_target_version_and_cites_the_mapping(profile, llm):
    llm.route("lookup", "TEST-OLD-A")
    result = chat.run_chat("Look up TEST-OLD-A in 2026/27.", profile, [])
    assert f"TEST-OLD-A resolves to TEST-A in 2026/27. [{CATALOG}, {ARCHIVE}]" in result.answer
    assert result.source_ids == [CATALOG, ARCHIVE]
    result = chat.run_chat("Look up TEST-OLD-A in 2025/26.", profile, [])
    assert "TEST-OLD-A (Synthetic Subject A) in 2025/26" in result.answer
    assert "resolves to" not in result.answer
    assert result.source_ids == [ARCHIVE]


@pytest.mark.parametrize(
    "intent, subject, year, expected, sources",
    [
        ("lookup", "TEST-X", "2025/26", "2025/26 subject version is missing", [CATALOG]),
        ("assessment", "TEST-A", "2026/27", "Assessment information is missing", [CATALOG]),
        ("lookup", "AMA9999", "2026/27", "couldn't find a subject identity for AMA9999", []),
    ],
)
def test_missing_record_types_are_distinct(profile, llm, intent, subject, year, expected, sources):
    llm.route(intent, subject)
    result = chat.run_chat(f"{intent} for {subject} in {year}?", profile, [])
    assert expected in result.answer
    assert result.source_ids == sources


def test_assessment_comparison_keeps_separate_weights_and_sources(profile, llm):
    llm.route("comparison", "TEST-B", "TEST-X")
    result = chat.run_chat("Compare the assessment schemes of TEST-B and TEST-X in 2026/27.", profile, [])
    first, second = result.answer.split("\n\n")
    assert "TEST-B" in first and "exam 70%, lab work 30%" in first
    assert first.endswith("[TEST_SOURCE_ASSESSMENT]")
    assert "TEST-X" in second and "project 60%, coursework 40%" in second
    assert second.endswith(f"[{CATALOG}]")
    assert result.source_ids == ["TEST_SOURCE_ASSESSMENT", CATALOG]


def test_ambiguous_title_lists_codes_and_asks_for_clarification(catalog, profile, llm):
    payload, build = catalog
    for version in payload["subject_versions"][1:3]:
        version["title"] = "Shared Title"
    build()
    llm.route("lookup", "Shared Title")
    result = chat.run_chat("Look up Shared Title.", profile, [])
    assert "TEST-A (Shared Title)" in result.answer
    assert "TEST-B (Shared Title)" in result.answer
    assert result.answer.endswith("Which subject code did you mean?")
    assert result.needs_clarification
    assert result.source_ids == [CATALOG]


@pytest.mark.parametrize(
    "output",
    [
        "not json",
        single_action("offering", "TEST-X", semesters=["S4"]),
        single_action("lookup", "TEST-X", academic_year="2026/29"),
        single_action("lookup", "TEST-X", credits=99),
        single_action("mutate", "TEST-X"),
        single_action("lookup", "TEST-A"),
    ],
)
def test_rejects_invalid_or_unmentioned_model_parameters(profile, llm, output):
    llm.output = output
    result = chat.run_chat("Tell me about it.", profile, [])
    assert result.needs_clarification
    assert result.source_ids == []


def test_followup_uses_prior_user_turns_without_sending_profile_or_answers(profile, llm):
    llm.route("assessment", "TEST-X")
    history = [
        ChatMessage(role="user", content="Tell me about TEST-X in 2026/27."),
        ChatMessage(role="assistant", content="Previous sourced answer."),
    ]
    result = chat.run_chat("How is it assessed?", profile, history)
    assert "project 60%" in result.answer
    planning, generation = llm.requests
    assert json.loads(planning[1]["content"]) == {
        "question": "How is it assessed?",
        "earlier_user_turns": [history[0].content],
    }
    assert "Previous sourced answer." not in generation[1]["content"]


def test_current_unknown_code_takes_priority_over_history(profile, llm):
    llm.route("credits", "TEST-B")
    history = [ChatMessage(role="user", content="How many credits is TEST-B?")]
    result = chat.run_chat("How many credits is AMA9999?", profile, history)
    assert "couldn't find a subject identity for AMA9999" in result.answer
    assert "TEST-B" not in result.answer
    assert result.source_ids == []


def test_current_old_code_takes_priority_over_history(profile, llm):
    llm.route("credits", "TEST-B")
    history = [ChatMessage(role="user", content="How many credits is TEST-B?")]
    result = chat.run_chat("How many credits is test-old-a?", profile, history)
    assert "TEST-OLD-A resolves to TEST-A" in result.answer
    assert "TEST-B" not in result.answer
    assert result.source_ids == [CATALOG, ARCHIVE]


@pytest.mark.parametrize(
    "error, message",
    [
        (HTTPError("https://example.com", 402, "private details", {}, None), "HTTP 402"),
        (URLError(SSLCertVerificationError("private details")), "TLS certificate"),
        (TimeoutError("private details"), "timed out"),
        (URLError("private details"), "Could not connect"),
    ],
)
def test_language_service_reports_safe_failure_details(monkeypatch, error, message):
    def fake_urlopen(request, *, timeout):
        raise error

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    client = chat.ChatCompletionsClient("https://example.com", "fake-model", "test-token")
    with pytest.raises(chat.LLMError, match=message) as raised:
        client.complete([])
    assert "private details" not in str(raised.value)
    assert "test-token" not in str(raised.value)


def test_cli_wires_env_configured_client_to_sqlite(profile, monkeypatch, capsys):
    monkeypatch.setenv("STUDYMATE_LLM_URL", "http://localhost:8000/v1/chat/completions")
    monkeypatch.setenv("STUDYMATE_LLM_MODEL", "fake-model")
    monkeypatch.setenv("STUDYMATE_LLM_API_KEY", "test-token")
    question = "Credits for TEST-X?"
    monkeypatch.setattr("sys.argv", ["scripts.chat", question, "--target-term", "2026/27-S1"])

    def fake_urlopen(request, *, timeout):
        assert request.full_url == "http://localhost:8000/v1/chat/completions"
        assert request.get_header("Authorization") == "Bearer test-token"
        body = json.loads(request.data)
        assert body["model"] == "fake-model"
        assert json.loads(body["messages"][1]["content"])["question"] == question
        output = single_action("credits", "TEST-X")
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": output}}]}).encode())

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    main()
    assert f"TEST-X (Synthetic Target X) in 2026/27. 3 credits. [{CATALOG}]" in capsys.readouterr().out
