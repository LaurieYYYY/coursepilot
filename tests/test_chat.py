import io
import json
from pathlib import Path
from ssl import SSLCertVerificationError
from urllib.error import HTTPError, URLError

import pytest

from scripts.chat import main
from scripts.import_sqlite import build_database
from src import chat
from src.models import ChatMessage, StudentProfile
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
        self.messages = []

    def complete(self, messages):
        self.messages = messages
        return self.output

    def route(self, intent, *subjects, **parameters):
        self.output = json.dumps({"intent": intent, "subjects": subjects, **parameters})


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(chat, "_llm_client", lambda: fake)
    return fake


@pytest.fixture
def profile(catalog):
    payload, _ = catalog
    return StudentProfile.model_validate(payload["profile"])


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
        ("lookup", "AMA9999", "2026/27", "couldn't find any subject information for AMA9999", []),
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
        '{"intent":"offering","subjects":["TEST-X"],"semesters":["S4"]}',
        '{"intent":"lookup","subjects":["TEST-X"],"academic_year":"2026/29"}',
        '{"intent":"lookup","subjects":["TEST-X"],"credits":99}',
        '{"intent":"mutate","subjects":["TEST-X"]}',
        '{"intent":"lookup","subjects":["TEST-A"]}',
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
    assert json.loads(llm.messages[1]["content"]) == {
        "question": "How is it assessed?",
        "earlier_user_turns": [history[0].content],
    }


def test_current_unknown_code_takes_priority_over_history(profile, llm):
    llm.route("credits", "TEST-B")
    history = [ChatMessage(role="user", content="How many credits is TEST-B?")]
    result = chat.run_chat("How many credits is AMA9999?", profile, history)
    assert "couldn't find any subject information for AMA9999" in result.answer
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
        output = json.dumps({"intent": "credits", "subjects": ["TEST-X"]})
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": output}}]}).encode())

    monkeypatch.setattr(chat, "urlopen", fake_urlopen)
    main()
    assert f"TEST-X (Synthetic Target X) in 2026/27. 3 credits. [{CATALOG}]" in capsys.readouterr().out
