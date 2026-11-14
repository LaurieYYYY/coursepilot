"""Regression checks for the current behavior of the five M0 conversations."""

import json

import pytest

from chat_plans import continue_task, single_action
from scripts.evaluate_chat import FIXTURE, run_case
from src import chat
from src.models import ConversationState, StudentProfile


@pytest.mark.parametrize("case_id", FIXTURE["cases"])
def test_chat_m0_conversation(case_id):
    case = FIXTURE["cases"][case_id]
    initial_profile = StudentProfile.model_validate(FIXTURE["profile"]).model_dump(mode="json")
    initial_profile["completed_subject_ids"] = case.get("completed_subject_ids", [])
    result = run_case(case_id)
    assert result["dataset"] == case["dataset"]
    earlier_questions = []

    for actual, turn in zip(result["turns"], case["turns"], strict=True):
        question = turn["question"]
        expected = turn["expected"]
        assert actual["question"] == question
        router, *events = actual["trace"]
        assert router["stage"] == "router"
        assert router["input"]["question"] == question
        assert router["input"]["earlier_user_turns"] == earlier_questions
        assert json.loads(router["output"]) == turn["plan"]
        earlier_questions.append(question)
        assert actual["profile_before"] == actual["profile_after"] == initial_profile

        resolutions = [
            [event["query"], event["academic_year"], [match["display_code"] for match in event["matches"]]]
            for event in events if event["stage"] == "subject_resolution"
        ]
        assert resolutions == expected.get(
            "resolutions", [expected["resolution"]] if "resolution" in expected else [],
        )
        tools = [event for event in events if event["stage"] in {"eligibility", "recommendation"}]
        if "tools" in expected:
            assert len(tools) == len(expected["tools"])
            for tool, wanted in zip(tools, expected["tools"], strict=True):
                assert {key: tool[key] for key in wanted} == wanted
        elif "tool" in expected:
            tool, = tools
            assert {key: tool[key] for key in expected["tool"]} == expected["tool"]
        else:
            assert tools == []

        assert actual["first_issue"] == expected.get("first_issue")
        assert actual["needs_clarification"] == ("clarification" in expected)
        if "clarification" in expected:
            assert actual["answer"] == expected["clarification"]
        template = actual["generation"].get("template_answer", actual["answer"])
        for fragment in expected.get("answer_contains", []):
            assert fragment in template
        assert actual["source_ids"] == expected["source_ids"]


def test_recommendation_semester_clarification_can_be_answered(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from scripts.import_sqlite import build_database
    from src.repository import PROJECT_ROOT

    case = FIXTURE["cases"]["recommendation"]
    database = tmp_path / "recommendations.sqlite3"
    build_database([PROJECT_ROOT / case["dataset"]], database, allow_synthetic=True)
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(database))
    output = single_action("recommendation")
    monkeypatch.setattr(chat, "_llm_client", lambda: SimpleNamespace(complete=lambda _: output))
    profile = StudentProfile.model_validate({
        **FIXTURE["profile"], "completed_subject_ids": case["completed_subject_ids"],
    })
    prior = ConversationState(academic_year="2026/27", semester="S1", task="recommendation")
    ambiguous = chat.run_chat("What can I take next?", profile, [], conversation=prior)
    assert ambiguous.needs_clarification
    output = continue_task(semesters=["S2"])
    clarified = chat.run_chat("Semester 2.", profile, [], conversation=ambiguous.conversation)
    assert not clarified.needs_clarification and clarified.conversation.semester == "S2"
    assert "1. TEST-X." in clarified.answer
    assert profile.target_term == "2026/27-S2"
