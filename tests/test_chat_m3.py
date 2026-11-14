"""Verify that reply generation cannot change the results of academic actions."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts.evaluate_chat import FIXTURE, M3_CASES, M3_REPLAY_CASES, check_turn, observe_turn, run_case
from scripts.import_sqlite import build_database, public_inputs
from src import chat
from src.chat_reply import REPLY_PROMPT
from src.models import ConversationState, StudentProfile
from src.repository import open_repository


@pytest.fixture
def profile(tmp_path, monkeypatch):
    database = tmp_path / "evaluation.sqlite3"
    build_database(public_inputs(), database)
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(database))
    return StudentProfile.model_validate(FIXTURE["profile"])


@pytest.mark.parametrize("case_id", sorted(M3_REPLAY_CASES))
def test_m3_eval_uses_one_tool_run_for_both_answers(case_id, profile):
    case = run_case(case_id)
    assert case["acceptance"]["passed"] == case["acceptance"]["total"]
    with open_repository() as repository:
        for turn in case["turns"]:
            assert turn["generation"]["status"] == "generated"
            calls = [event for event in turn["trace"] if event["stage"] in {"router", "generation"}]
            assert [event["stage"] for event in calls] == ["router", "generation"]
            assert all(event["elapsed_ms"] >= 0 for event in calls)
            assert turn["profile_before"] == turn["profile_after"]
            assert all(repository.get_source_ref(source).source_id == source for source in turn["source_ids"])
            for evidence, result in zip(calls[1]["input"]["actions"], turn["action_results"], strict=True):
                assert evidence["academic_year"] == result["academic_year"]
                assert evidence["semesters"] == result["semesters"]
                assert evidence["profile_source"] == result["profile_source"]
                assert evidence["preview_id"] == result["preview_id"]
                assert {source for paragraph in evidence["paragraphs"] for source in paragraph["source_ids"]} == set(result["source_ids"])
                if result["type"] in {"recommendation", "eligibility", "prerequisites"}:
                    assert evidence["profile_inputs"]["completed_subject_ids"] == result["effective_profile"]["completed_subject_ids"]
                    assert evidence["profile_inputs"]["target_term"] == result["effective_profile"]["target_term"]


def test_reply_reorders_complete_sections_with_stable_scope():
    compound, assessment, comparison = run_case("m2_compound")["turns"]
    assert compound["answer"].startswith("For Semester 1 in 2026/27, my top suggestions are DSAI1102, AMA1100, AMA1707.")
    assert "For **AMA3602** in Semester 2 of 2026/27" in compound["answer"]
    assert compound["answer"].count("Using your pending preview to add AMA1751") == 2
    assert compound["answer"].endswith("Use Apply or Cancel in What-if. [SDF_RULE_AMA3602, AMA_OFFER_AMA3602]")
    assert compound["generation"]["template_answer"].startswith("Pending preview")
    assert assessment["answer"].startswith("In 2026/27, **AMA3602** is assessed by")
    assert comparison["answer"].startswith("For 2026/27, I compared the subjects using your confirmed interests.")
    assert comparison["pending_preview"] == compound["pending_preview"]


def completion_plan(actions):
    return json.dumps({"mode": "new", "actions": actions})


def test_confirmed_prerequisite_and_eligibility_actions_can_share_one_explanation(profile):
    turn_spec, = M3_CASES["m3_confirmed_prerequisites"]["turns"]
    profile.completed_subject_ids = ["sm-011", "sm-003"]
    eligibility, = turn_spec["plan"]["actions"]
    route = completion_plan([{**eligibility, "type": "prerequisites"}, eligibility])
    reply = json.dumps({"sections": [
        {"evidence_id": 1, "layout": "requirements_first"},
        {"evidence_id": 2, "layout": "answer_first"},
    ]})
    turn, *_ = observe_turn(turn_spec["question"], profile, [], Mock(side_effect=[route, reply]), ConversationState(), None)
    assert check_turn(turn, turn_spec["expect"])["passed"]
    assert len(turn["action_results"]) == 2
    assert turn["generation"]["template_answer"].count("**unknown**") == 2
    assert turn["answer"].count("**unknown**") == 1


def test_separate_semesters_keep_separate_verdicts(profile):
    actions = [
        {"type": action, "subjects": ["AMA3602"], "semesters": [semester]}
        for action, semester in (("prerequisites", "S1"), ("eligibility", "S2"))
    ]
    answer = '{"sections": [{"evidence_id": 1, "layout": "answer_first"}, {"evidence_id": 2, "layout": "answer_first"}]}'
    turn, *_ = observe_turn(
        "Do I meet AMA3602 prerequisites for Semester 1 and am I eligible for AMA3602 in Semester 2?",
        profile, [], Mock(side_effect=[completion_plan(actions), answer]), ConversationState(), None,
    )
    assert turn["generation"]["status"] == "generated"
    for semester in ("Semester 1", "Semester 2"):
        assert f"For **AMA3602** in {semester} of 2026/27" in turn["answer"]
    assert turn["answer"].count("**ineligible**") == 2


@pytest.mark.parametrize("bad_reply, reason", [
    ("AMA3602 is eligible.", "invalid_reply"),
    ("You need all of AMA1501, AMA1602, DSAI1102, AMA1616, DSAI1103 and AMA2634.", "invalid_reply"),
    ("This is the Semester 1 result.", "invalid_reply"),
    ("The examination counts for 70%.", "invalid_reply"),
    ("You can also take AMA9999.", "invalid_reply"),
    ({"source_ids": ["FABRICATED_SOURCE"]}, "invalid_reply"),
    ({"source_ids": ["SDF_ASSESS_AMA3602"]}, "invalid_reply"),
    ({"layout": "S1_eligible"}, "invalid_evidence"),
    ({"evidence_id": 9}, "invalid_evidence"),
    ({"evidence_id": 1}, "invalid_evidence"),
    ({"evidence_id": 3}, "invalid_evidence"),
    ("invalid JSON", "invalid_reply"),
    (chat.LLMError("The language service request timed out."), "service_error"),
])
def test_bad_generation_falls_back_without_executing_again(monkeypatch, profile, bad_reply, reason):
    missing_group = isinstance(bad_reply, str) and bad_reply.startswith("You need all of")
    profile.completed_subject_ids = [] if missing_group else ["sm-003"]
    before = profile.model_copy(deep=True)
    route = completion_plan([
        {"type": "propose_completed", "subject": "AMA1751"},
        {"type": "eligibility", "subjects": ["AMA3602"], "profile": {"kind": "action_preview", "action": 1}},
        {"type": "assessment", "subjects": ["AMA3602"]},
    ])
    section = {"evidence_id": 2, "layout": "answer_first"}
    if isinstance(bad_reply, dict):
        section.update(bad_reply)
    if isinstance(bad_reply, str) and bad_reply != "invalid JSON":
        section["paragraph"] = bad_reply
    output = json.dumps({"sections": [section, {"evidence_id": 3, "layout": "answer_first"}]})
    if isinstance(bad_reply, Exception) or bad_reply == "invalid JSON":
        output = bad_reply
    replies = Mock(side_effect=[route, output])
    monkeypatch.setattr(chat, "_llm_client", lambda: SimpleNamespace(complete=replies))
    check = Mock(wraps=chat.evaluate_eligibility)
    proposal = Mock(wraps=chat.preview_profile_change)
    execute = Mock(wraps=chat._execute_action)
    monkeypatch.setattr(chat, "evaluate_eligibility", check)
    monkeypatch.setattr(chat, "preview_profile_change", proposal)
    monkeypatch.setattr(chat, "_execute_action", execute)

    response = chat.run_chat("I finished AMA1751. With that included, can I take AMA3602 and how is it assessed?", profile, [])

    assert response.reply_generation.status == "fallback"
    assert response.reply_generation.reason == reason
    assert response.answer == response.reply_generation.template_answer
    verdict = "ineligible" if missing_group else "unknown"
    assert f"**{verdict}**" in response.answer and "Co-requisite information has not been verified." in response.answer
    if missing_group:
        assert "one of (AMA1501, AMA1602, DSAI1102, AMA1616, DSAI1103, AMA2634)" in response.answer
    assert "Examination 60%" in response.answer and "Use Apply or Cancel in What-if." in response.answer
    assert "AMA9999" not in response.answer and "FABRICATED_SOURCE" not in response.answer
    assert replies.call_count == 2 and execute.call_count == 3
    check.assert_called_once()
    proposal.assert_called_once()
    assert profile == before
    assert response.profile_preview.result.updated_profile.completed_subject_ids == [*before.completed_subject_ids, "sm-011"]
    assert response.action_results[1].preview_id == response.profile_preview.preview_id
    assert response.conversation.pending_task is None
    assert response.conversation.last_task.action.type == "assessment"
    assert response.conversation.last_task.profile is None


def test_failed_dependency_and_clarification_are_preserved(monkeypatch, profile):
    route = completion_plan([
        {"type": "propose_completed", "subject": "AMA1751"},
        {"type": "eligibility", "subjects": ["AMA3602"], "profile": {"kind": "action_preview", "action": 1}},
        {"type": "credits", "subjects": ["AMA9999"]},
        {"type": "assessment", "subjects": ["AMA3602"]},
    ])
    monkeypatch.setattr(chat, "preview_profile_change", Mock(side_effect=RuntimeError("failed")))
    complete = Mock(side_effect=[route, '{"sections": [{"evidence_id": 4, "layout": "answer_first"}]}'])
    turn, context, preview = observe_turn(
        "I finished AMA1751. With that included, can I take AMA3602? Credits for AMA9999 and assessment for AMA3602?",
        profile, [], complete, ConversationState(), None,
    )
    assert turn["generation"]["status"] == "generated"
    assert not turn["planning_failed"] and turn["tool_failed"]
    assert turn["needs_clarification"] and context.pending_task is not None and preview is None
    assert [result["status"] for result in turn["action_results"]] == ["failed", "skipped", "clarification", "succeeded"]
    assert "could not finish" in turn["answer"] and "was skipped" in turn["answer"]
    assert "couldn't find a subject identity for AMA9999" in turn["answer"]
    assert "Examination 60%" in turn["answer"]
    assert complete.call_args.args[0][0]["content"] == REPLY_PROMPT


def test_evaluator_distinguishes_planning_failure_from_reply_fallback(profile):
    question = "How is AMA3602 assessed?"
    route = completion_plan([{"type": "assessment", "subjects": ["AMA3602"]}])
    planning_client = Mock(return_value="invalid JSON")
    generation_client = Mock(side_effect=[route, chat.LLMError("The language service request timed out.")])
    failed, *_ = observe_turn(question, profile, [], planning_client, ConversationState(), None)
    fallback, *_ = observe_turn(question, profile, [], generation_client, ConversationState(), None)
    invalid_dependency = completion_plan([{"type": "assessment", "subjects": ["AMA3602"], "depends_on": [1]}])
    rejected, *_ = observe_turn(question, profile, [], Mock(return_value=invalid_dependency), ConversationState(), None)
    assert failed["planning_failed"] and not failed["tool_failed"]
    assert failed["generation"]["status"] == "not_requested"
    assert rejected["planning_failed"] and not rejected["tool_failed"]
    assert rejected["generation"]["status"] == "not_requested"
    assert not fallback["planning_failed"] and not fallback["tool_failed"]
    assert fallback["generation"]["reason"] == "service_error"
    assert fallback["answer"] == fallback["generation"]["template_answer"]
    assert [event["stage"] for event in fallback["trace"] if "elapsed_ms" in event] == ["router", "generation"]
