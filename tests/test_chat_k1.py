"""Coverage regressions against a fresh import of the reviewed demo data."""

import pytest

from chat_plans import single_action
from scripts.evaluate_chat import FIXTURE
from scripts.import_sqlite import build_database
from src import chat
from src.models import StudentProfile
from src.repository import PROJECT_ROOT, open_repository
from src.resolver import resolve_subject_identity
from src.retrieval import search_knowledge

YEAR = "2026/27"
RULE_SOURCES = ["SDF_RULE_AMA3602", "AMA_OFFER_AMA3602"]
HISTORICAL_SOURCES = ["SDF_AMA1611", "ME_SDF_AMA1611_2024_25"]
RECODE_SOURCES = ["DSAI_PREVIOUS_AMA1611", "ME_RECODE_AMA1611_2025_26"]
CURRENT_SOURCES = ["SDF_DSAI1102", "DSAI_OFFER_DSAI1102"]


@pytest.fixture
def ask(tmp_path, monkeypatch):
    database = tmp_path / "demo.sqlite3"
    build_database([PROJECT_ROOT / "data/public/demo_subjects.json"], database)
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(database))
    monkeypatch.setenv("STUDYMATE_LLM_URL", "https://example.invalid")
    monkeypatch.setenv("STUDYMATE_LLM_MODEL", "simulated")

    def run(question, intent, *subjects, profile=None, **params):
        route = single_action(intent, *subjects, **params)
        monkeypatch.setattr(chat.ChatCompletionsClient, "complete", lambda *_: route)
        profile = profile if profile is not None else StudentProfile.model_validate(FIXTURE["profile"])
        return chat.run_chat(question, profile, [])

    return run


def test_rule_reference_identity_has_no_credit_details(ask):
    result = ask("How many credits is AMA1751 in 2026/27?", "credits", "AMA1751")
    assert "AMA1751 appears only as a rule reference in the catalogue." in result.answer
    assert "Its 2026/27 subject version is missing. Credit information is unavailable for 2026/27." in result.answer
    assert result.source_ids == RULE_SOURCES
    assert not result.needs_clarification

    match, = resolve_subject_identity(" ama1751 ", YEAR)
    assert (match.subject_id, match.coverage, match.source_ids) == ("sm-011", "rule_reference_only", RULE_SOURCES)
    assert search_knowledge(f"Credits for AMA1751 in {YEAR}", None).snippets == []
    assert search_knowledge(f"Credits in {YEAR}", [match.subject_id]).snippets == []


def test_exact_rule_reference_titles_precede_partial_version_titles(ask):
    matches = resolve_subject_identity("Calculus", YEAR)
    assert [(match.display_code, match.coverage) for match in matches] == [
        ("AMA1131", "rule_reference_only"), ("AMA1702", "rule_reference_only"),
    ]
    assert all(match.title == "Calculus" and match.is_ambiguous for match in matches)
    result = ask("Look up Calculus.", "lookup", "Calculus")
    assert result.needs_clarification
    assert "AMA1131 (Calculus)" in result.answer and "AMA1702 (Calculus)" in result.answer
    assert "AMA1707 (" not in result.answer and "AMA1100 (" not in result.answer


def test_rule_reference_completion_satisfies_only_the_math_group(ask):
    profile = StudentProfile.model_validate(FIXTURE["profile"])
    confirmed = profile.model_dump()
    result = ask(
        "After I complete AMA1751, can I take AMA3602?",
        "hypothetical_eligibility", "AMA3602", completed_subjects=["AMA1751"], profile=profile,
    )

    report, = result.tool_results
    assert (report.subject_id, report.status, report.source_ids) == ("sm-001", "ineligible", RULE_SOURCES)
    steps = {step.rule_or_node_id: step for step in report.proof_trace}
    prerequisite = next(step for step in steps.values() if step.operation == "prerequisite")
    root, = [steps[item] for item in prerequisite.inputs]
    statistics, mathematics = [steps[item] for item in root.inputs]
    assert (statistics.operation, statistics.result) == ("any", "missing")
    assert (mathematics.operation, mathematics.result, mathematics.evidence_subject_ids) == (
        "any", "satisfied", ["sm-011"],
    )
    assert "Counting AMA1751 as completed satisfies a pre-requisite group." in result.answer
    assert "one of (AMA1501, AMA1602, DSAI1102, AMA1616, DSAI1103, AMA2634)" in result.answer
    assert "AMA1120" not in result.answer
    assert "Co-requisite information has not been verified." in result.answer
    assert result.source_ids == RULE_SOURCES
    assert profile.model_dump() == confirmed


@pytest.mark.parametrize(
    "year, coverage, sources",
    [
        ("2024/25", "version_available", HISTORICAL_SOURCES),
        ("2025/26", "version_missing", RECODE_SOURCES),
        (YEAR, "version_available", RECODE_SOURCES + CURRENT_SOURCES),
    ],
)
def test_recode_preserves_identity_year_and_sources(ask, year, coverage, sources):
    result = ask(f"How many credits is AMA1611 in {year}?", "credits", "AMA1611")
    match, = resolve_subject_identity("AMA1611", year)
    assert (match.subject_id, match.coverage, result.source_ids) == ("sm-003", coverage, sources)
    with open_repository() as repository:
        assert repository.subject_coverage(match.subject_id, year) == coverage
        for source in sources:
            assert repository.get_source_ref(source).url_or_document
        if year == "2024/25":
            assert repository.previous_codes("AMA1611", year) == []
            assert repository.get_source_ref("ME_SDF_AMA1611_2024_25").academic_year == year
        else:
            alias, = repository.previous_codes("AMA1611", year)
            assert (alias.effective_year, alias.to_subject_id, alias.source_ids) == (
                "2025/26", "sm-003", RECODE_SOURCES,
            )

    if year == "2024/25":
        assert "AMA1611 (Data Analytics Fundamentals) in 2024/25. 3 credits." in result.answer
        assert "resolves to" not in result.answer
    elif year == "2025/26":
        assert "I found a subject identity for AMA1611." in result.answer
        assert "Its 2025/26 subject version is missing." in result.answer
        assert "3 credits" not in result.answer
        assert search_knowledge(f"Credits for AMA1611 in {year}", None).snippets == []
    else:
        assert "AMA1611 resolves to DSAI1102 in 2026/27." in result.answer
        assert "DSAI1102 (Data Analytics Fundamentals) in 2026/27. 3 credits." in result.answer


def test_unknown_code_has_no_identity_or_sources(ask):
    result = ask("How many credits is AMA9999?", "credits", "AMA9999")
    assert "I couldn't find a subject identity for AMA9999 in the catalogue." in result.answer
    assert result.source_ids == []
    assert resolve_subject_identity("AMA9999", YEAR) == []
    with open_repository() as repository:
        assert repository.subject_coverage("unknown-id", YEAR) == "unknown"


def test_exact_offering_and_other_fields_have_independent_coverage(ask):
    result = ask("Is AMA1100 offered in 2026/27 Semester 2?", "offering", "AMA1100")
    unknown, s1, tentative = result.answer.split("\n\n")
    assert unknown == "The offering status for AMA1100 in Semester 2 in 2026/27 is unknown."
    assert s1 == "Also, AMA1100 is listed for Semester 1 in 2026/27. [AMA_OFFER_AMA1100]"
    assert tentative == "Offering listings are tentative."
    assert result.source_ids == ["AMA_OFFER_AMA1100"]
    assert search_knowledge("Is AMA1100 offered in 2026/27 Semester 2?", None).snippets == []

    result = ask("How is AMA1100 assessed in 2026/27?", "assessment", "AMA1100")
    assert "Assessment information is missing for AMA1100" in result.answer
    assert "2026/27 subject version is missing" not in result.answer
    assert result.source_ids == ["SDF_AMA1100", "AMA_OFFER_AMA1100"]

    result = ask("What is the syllabus for AMA1100 in 2026/27?", "syllabus", "AMA1100")
    assert "Syllabus information is missing for AMA1100" in result.answer
    result = ask("What is the syllabus for AMA1707 in 2026/27?", "syllabus", "AMA1707")
    assert "differential_calculus" in result.answer
    assert result.source_ids == ["SDF_CONTENT_AMA1707", "AMA_OFFER_AMA1707"]


def test_hypothetical_completion_with_old_code_keeps_mapping_sources(ask):
    result = ask(
        "After I complete AMA1611, can I take AMA3602?",
        "hypothetical_eligibility", "AMA3602", completed_subjects=["AMA1611"],
    )
    report, = result.tool_results
    assert report.status == "ineligible"
    assert "Counting DSAI1102 as completed satisfies a pre-requisite group." in result.answer
    assert "one of (AMA1007, AMA1751, AMA1120" in result.answer
    assert result.source_ids == RECODE_SOURCES + CURRENT_SOURCES + RULE_SOURCES


@pytest.mark.parametrize(
    "query, expected",
    [
        ("AMA9999", ["couldn't find a subject identity for AMA9999"]),
        ("Introduction to Statistics", ["matches multiple subjects", "AMA1602", "AMA2634"]),
    ],
)
def test_hypothetical_completion_requests_specific_clarification(ask, query, expected):
    result = ask(
        f"After I complete {query}, can I take AMA3602?",
        "hypothetical_eligibility", "AMA3602", completed_subjects=[query],
    )
    assert result.needs_clarification
    assert result.tool_results is None
    assert all(fragment in result.answer for fragment in expected)
