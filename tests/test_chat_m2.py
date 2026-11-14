"""Verify ordered plans, grounded tool inputs, and typed clarification state."""

import json
from types import SimpleNamespace

import pytest

from scripts.evaluate_chat import FIXTURE, M2_CASES, run_case
from scripts.import_sqlite import build_database, public_inputs
from src import chat
from src.models import ConversationState, StudentProfile

ELIGIBILITY = {"type": "eligibility", "subjects": ["AMA3602"]}
HYPOTHESIS = {"kind": "hypothetical", "add_completed": ["AMA1751"]}
ADD = {"type": "propose_completed", "subject": "AMA1751"}
REFERENCE = {"kind": "action_preview", "action": 1}


@pytest.fixture
def session(tmp_path, monkeypatch):
    db = tmp_path / "demo.sqlite3"
    build_database(public_inputs(), db)
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(db))
    profile = StudentProfile.model_validate(FIXTURE["profile"])

    def ask(question, *actions, context=None, preview=None, mode="new", **updates):
        plan = {"mode": mode, "actions": actions} if mode == "new" else {"mode": mode, "updates": updates}
        monkeypatch.setattr(
            chat, "_llm_client", lambda: SimpleNamespace(complete=lambda _: json.dumps(plan)),
        )
        return chat.run_chat(
            question, profile, [], conversation=context or ConversationState(), pending_preview=preview,
        )

    return ask, profile


@pytest.mark.parametrize("case_id", M2_CASES)
def test_m2_evaluation(case_id):
    case = run_case(case_id)
    assert case["acceptance"]["passed"] == case["acceptance"]["total"], [
        turn["acceptance"] for turn in case["turns"]
    ]
    for turn in case["turns"]:
        assert len([event for event in turn["trace"] if event["stage"] == "router"]) == 1
        assert turn["profile_before"] == turn["profile_after"]


def test_same_effective_inputs_and_evidence_across_clarification_phrasings():
    results = [run_case(f"m2_semester_{label}") for label in ("plain", "please", "with_year")]
    answered = [case["turns"][1] for case in results]
    assert answered[0]["action_results"] == answered[1]["action_results"] == answered[2]["action_results"]
    assert answered[0]["source_ids"] == answered[1]["source_ids"] == answered[2]["source_ids"]
    assert answered[0]["source_ids"] == ["SDF_RULE_AMA3602", "AMA_OFFER_AMA3602"]
    for turn in answered:
        assert turn["conversation"]["pending_task"] is None
        report, = turn["action_results"][0]["tool_results"]
        proof = {step["rule_or_node_id"]: step for step in report["proof_trace"]}
        root = next(step for step in proof.values() if step["operation"] == "prerequisite")
        stats, math = [proof[node] for node in proof[root["inputs"][0]]["inputs"]]
        assert stats["result"] == "missing"
        assert math["result"] == "satisfied" and math["evidence_subject_ids"] == ["sm-011"]


def test_compound_actions_use_the_same_proposed_snapshot():
    case = run_case("m2_compound")
    compound, _, comparison = case["turns"]
    ids = [action["preview_id"] for action in compound["action_results"]]
    assert ids == [compound["pending_preview"]["preview_id"]] * 3
    assert comparison["action_results"][0]["preview_id"] is None


def test_pending_reference_binds_to_the_only_earlier_proposal_when_no_preview_exists(session):
    ask, _ = session
    first = ask("Can I take AMA3602?", ELIGIBILITY)
    result = ask(
        "I forgot that I had took AMA1751, what else do I need?",
        ADD, {"type": "prerequisites", "profile": {"kind": "pending_preview"}},
        context=first.conversation,
    )
    proposal, check = result.action_results
    assert result.action_plan.root.actions[1].profile.action == 1
    assert proposal.preview_id == check.preview_id
    assert check.subject_ids == ["sm-001"]
    assert check.effective_profile.completed_subject_ids == ["sm-011"]
    assert not result.needs_clarification


def test_pending_reference_keeps_the_original_preview_when_available(session):
    ask, _ = session
    existing = ask("I completed AMA1751.", ADD).profile_preview
    result = ask(
        "I completed DSAI1102. Can I take AMA3602 using the preview I had before?",
        {"type": "propose_completed", "subject": "DSAI1102"},
        {**ELIGIBILITY, "profile": {"kind": "pending_preview"}},
        preview=existing,
    )
    proposal, check = result.action_results
    assert proposal.preview_id != existing.preview_id == check.preview_id
    assert check.effective_profile.completed_subject_ids == ["sm-011"]
    assert result.profile_preview.result.updated_profile.completed_subject_ids == ["sm-003"]


def test_ordinary_query_ignores_the_models_unstated_default_semester(session):
    ask, profile = session
    profile.completed_subject_ids = ["sm-003"]
    hypothetical = ask(
        "Suppose I haven't taken DSAI1102. Can I take AMA3602?",
        {**ELIGIBILITY, "profile": {"kind": "hypothetical", "remove_completed": ["DSAI1102"]}},
    )
    result = ask(
        "Can I take AMA3602?",
        {**ELIGIBILITY, "academic_year": "2026/27", "semesters": ["S2"]},
        context=hypothetical.conversation,
    )
    action, = result.action_results
    assert action.effective_profile.target_term == "2026/27-S2"
    assert action.profile_source == "confirmed"
    assert action.effective_profile.completed_subject_ids == ["sm-003"]


def test_revision_updates_year_and_preserves_target_and_hypothesis(session):
    ask, profile = session
    pending = ask(
        "After I complete AMA1751, can I take AMA3602 in Semesters 1 and 2 of 2026/27?",
        {**ELIGIBILITY, "profile": HYPOTHESIS},
    )
    reject = ask(
        "Semester 1 in 2025/26.", context=pending.conversation, mode="continue",
        semesters=["S1"], academic_year="2025/26",
    )
    assert reject.needs_clarification and "change the earlier request" in reject.answer
    revised = ask(
        "Actually, check Semester 1 in 2025/26.", context=pending.conversation, mode="revise",
        semesters=["S1"], academic_year="2025/26",
    )
    action, = revised.action_results
    assert action.effective_profile.completed_subject_ids == ["sm-011"]
    assert action.effective_profile.target_term == "2025/26-S1"
    assert action.subject_ids == ["sm-001"] and action.tool_results[0].status == "unknown"
    assert revised.conversation.pending_task is None and profile.completed_subject_ids == []


def test_model_can_select_a_previously_stated_semester_by_reference(session):
    ask, _ = session
    pending = ask(
        "After I complete AMA1751, can I take AMA3602 in Semesters 1 and 2?",
        {**ELIGIBILITY, "profile": HYPOTHESIS},
    )
    result = ask(
        "Let's go with the earlier one.", context=pending.conversation, mode="continue", semesters=["S1"],
    )
    assert result.action_results[0].effective_profile.target_term == "2026/27-S1"
    assert result.action_results[0].effective_profile.completed_subject_ids == ["sm-011"]


def test_revision_can_switch_target_and_keep_the_pending_hypothesis(session):
    ask, _ = session
    pending = ask(
        "After I complete AMA1751, can I take AMA3602 in Semesters 1 and 2 of 2026/27?",
        {**ELIGIBILITY, "profile": HYPOTHESIS},
    )
    changed = ask("Actually, check AMA1707.", context=pending.conversation, mode="revise", subjects=["AMA1707"])
    assert changed.needs_clarification and "Which one semester in 2026/27 should I use to check AMA1707?" in changed.answer
    reply = ask("Semester 1, please.", context=changed.conversation, mode="continue", semesters=["S1"])
    action, = reply.action_results
    assert action.subject_ids == ["sm-028"]
    assert action.effective_profile.completed_subject_ids == ["sm-011"]


def test_new_task_discards_pending_hypothesis(session):
    ask, _ = session
    pending = ask(
        "After I complete AMA1751, can I take AMA3602 in Semesters 1 and 2?",
        {**ELIGIBILITY, "profile": HYPOTHESIS},
    )
    result = ask("New question: can I take DSAI1102 in Semester 1?", {
        "type": "eligibility", "subjects": ["DSAI1102"],
    }, context=pending.conversation)
    action, = result.action_results
    assert action.subject_ids == ["sm-003"] and action.profile_source == "confirmed"
    assert action.effective_profile.completed_subject_ids == []
    assert result.conversation.pending_task is None


@pytest.mark.parametrize("replace", [False, True])
def test_canceled_or_replaced_preview_requires_a_new_profile_choice(session, replace):
    ask, profile = session
    proposal = ask("I completed AMA1751.", ADD).profile_preview
    pending = ask(
        "Using the preview, can I take AMA3602 in Semesters 1 and 2?",
        {**ELIGIBILITY, "profile": {"kind": "pending_preview"}}, preview=proposal,
    )
    current = ask("I completed AMA1751.", ADD).profile_preview if replace else None
    assert not current or current.preview_id != proposal.preview_id
    reply = ask(
        "Semester 1, please.", context=pending.conversation, preview=current, mode="continue", semesters=["S1"],
    )
    assert reply.needs_clarification and "original preview is no longer available" in reply.answer
    assert reply.tool_results is None and reply.conversation.pending_task.missing == ["profile"]
    assert reply.conversation.pending_task.semesters == ["S1"]
    resumed = ask(
        "Use my confirmed profile.", context=reply.conversation, preview=current, mode="continue",
        profile={"kind": "confirmed"},
    )
    action, = resumed.action_results
    assert action.effective_profile.target_term == "2026/27-S1"
    assert action.subject_ids == ["sm-001"] and action.effective_profile.completed_subject_ids == []
    assert resumed.profile_preview is None and profile.completed_subject_ids == []


def test_failed_preview_skips_dependents_and_runs_independent_action(session, monkeypatch):
    ask, profile = session
    original = ask("I completed AMA1751.", ADD).profile_preview

    def failed_preview(*args, **kwargs):
        raise RuntimeError("diagnostic for the unavailable simulation service")

    monkeypatch.setattr(chat, "preview_profile_change", failed_preview)
    result = ask(
        "I completed DSAI1102. With that change can I take AMA3602? How many credits is AMA1707?",
        {"type": "propose_completed", "subject": "DSAI1102"},
        {**ELIGIBILITY, "profile": REFERENCE},
        {"type": "credits", "subjects": ["AMA1707"]},
        preview=original,
    )
    assert [item.status for item in result.action_results] == ["failed", "skipped", "succeeded"]
    assert result.action_results[1].effective_profile is None
    assert result.action_results[2].subject_ids == ["sm-028"]
    assert "Action 2 was skipped because action 1 did not finish." in result.answer
    assert "diagnostic for the unavailable" not in result.answer
    assert result.profile_preview is None and not result.clear_profile_preview
    assert profile.completed_subject_ids == []


@pytest.mark.parametrize(
    "first, expected",
    [
        ({"type": "credits", "subjects": ["AMA9999"]}, "couldn't find a subject identity for AMA9999"),
        ({"type": "lookup", "subjects": ["Calculus"]}, "Which subject code did you mean?"),
    ],
)
def test_unresolved_subject_prevents_a_dependent_action(session, first, expected):
    ask, _ = session
    result = ask(
        "Look up AMA9999 or Calculus, then check AMA3602.", first,
        {**ELIGIBILITY, "depends_on": [1]},
    )
    assert [item.status for item in result.action_results] == ["clarification", "skipped"]
    assert expected in result.answer and result.tool_results is None


def test_unknown_action_and_forward_dependency_are_rejected(session):
    ask, _ = session
    illegal = ask("Add AMA1751 and apply.", ADD, {"type": "profile.apply"})
    assert illegal.needs_clarification and illegal.profile_preview is None
    assert "profile.apply" in illegal.answer and "actions.2" in illegal.answer

    forward = ask("Can I take AMA3602?", {**ELIGIBILITY, "depends_on": [1]})
    assert forward.action_results[0].status == "failed"
    assert "must reference an earlier action" in forward.answer
    wrong_tool = ask(
        "How many credits is AMA1707? With its preview, can I take AMA3602?",
        {"type": "credits", "subjects": ["AMA1707"]},
        {**ELIGIBILITY, "profile": REFERENCE},
    )
    assert [item.status for item in wrong_tool.action_results] == ["succeeded", "failed"]
    assert "Action 1 cannot produce a profile preview for action 2" in wrong_tool.answer


def test_missing_preview_output_never_uses_an_existing_preview(session):
    ask, profile = session
    existing = ask("I completed AMA1751.", ADD).profile_preview
    profile.completed_subject_ids = ["sm-003"]
    result = ask(
        "I completed DSAI1102. With that included, can I take AMA3602?",
        {"type": "propose_completed", "subject": "DSAI1102"},
        {**ELIGIBILITY, "profile": REFERENCE},
        preview=existing,
    )
    assert [item.status for item in result.action_results] == ["succeeded", "clarification"]
    assert "did not produce a preview" in result.answer and result.tool_results is None
    assert result.profile_preview is None and not result.clear_profile_preview
    resumed = ask(
        "Use my confirmed profile.", context=result.conversation, preview=existing, mode="continue",
        profile={"kind": "confirmed"},
    )
    assert resumed.action_results[0].effective_profile.completed_subject_ids == ["sm-003"]


def test_comparison_clarification_adds_the_second_subject(session):
    ask, _ = session
    first = ask("Compare AMA3602 with another course.", {"type": "comparison", "subjects": ["AMA3602"]})
    assert first.needs_clarification
    assert first.conversation.pending_task.targets[0].subject_id == "sm-001"
    result = ask("DSAI1102, please.", context=first.conversation, mode="continue", subjects=["DSAI1102"])
    assert result.action_results[0].subject_ids == ["sm-001", "sm-003"]
    assert not result.needs_clarification


def test_comparison_reuses_two_separate_actions_from_the_previous_turn(session):
    ask, profile = session
    profile.interests = ["data visualization"]
    first = ask(
        "Show the syllabus of AMA1707 and tell me the credits for DSAI1102.",
        {"type": "syllabus", "subjects": ["AMA1707"]},
        {"type": "credits", "subjects": ["DSAI1102"]},
    )
    comparison = ask(
        "Compare these two and tell me which suits my interests.",
        {"type": "comparison", "match_interests": True},
        context=first.conversation,
    )
    assert comparison.action_results[0].subject_ids == ["sm-028", "sm-003"]
    assert "DSAI1102 matches more of your selected interests" in comparison.answer
    assert "Assessment information is missing for AMA1707" in comparison.answer
    assert "Assessment information is missing for DSAI1102" in comparison.answer
    assert {"SDF_CONTENT_AMA1707", "SDF_CONTENT_DSAI1102"}.issubset(comparison.source_ids)


def test_compound_offering_checks_keep_their_own_terms(session):
    ask, _ = session
    result = ask(
        "Was AMA1611 offered in Semester 1 of 2024/25? Is AMA1100 offered in Semester 2 of 2026/27?",
        {"type": "offering", "subjects": ["AMA1611"], "academic_year": "2024/25", "semesters": ["S1"]},
        {"type": "offering", "subjects": ["AMA1100"], "academic_year": "2026/27", "semesters": ["S2"]},
    )
    first, second = result.action_results
    assert (first.academic_year, first.semesters, first.subject_ids) == ("2024/25", ["S1"], ["sm-003"])
    assert (second.academic_year, second.semesters, second.subject_ids) == ("2026/27", ["S2"], ["sm-019"])
    assert "The offering status for AMA1100 in Semester 2 in 2026/27 is unknown." in result.answer


def test_semester_continuation_preserves_every_resolved_eligibility_target(session):
    ask, _ = session
    pending = ask(
        "Can I take AMA3602 and AMA1707 in Semesters 1 and 2?",
        {"type": "eligibility", "subjects": ["AMA3602", "AMA1707"]},
    )
    resumed = ask("Semester 1.", context=pending.conversation, mode="continue", semesters=["S1"])
    action, = resumed.action_results
    assert action.status == "succeeded"
    assert action.subject_ids == ["sm-001", "sm-028"]
    assert [item.subject_id for item in action.tool_results] == action.subject_ids


def test_subject_continuation_keeps_the_other_verified_subject(session):
    ask, _ = session
    pending = ask(
        "How many credits are AMA3602 and AMA9999?",
        {"type": "credits", "subjects": ["AMA3602", "AMA9999"]},
    )
    assert pending.needs_clarification and pending.conversation.pending_task.missing == ["subjects"]
    resumed = ask("AMA1707, please.", context=pending.conversation, mode="continue", subjects=["AMA1707"])
    assert resumed.action_results[0].subject_ids == ["sm-001", "sm-028"]


@pytest.mark.parametrize("reverse", [False, True])
def test_independent_actions_keep_the_pre_turn_academic_year(session, reverse):
    ask, _ = session
    requests = [
        ("How many credits is AMA1611 in 2024/25", {
            "type": "credits", "subjects": ["AMA1611"], "academic_year": "2024/25",
        }),
        ("how is AMA3602 assessed", {"type": "assessment", "subjects": ["AMA3602"]}),
    ]
    if reverse:
        requests.reverse()
    clauses, actions = zip(*requests)
    result = ask(", and ".join(clauses) + "?", *actions)
    results = {item.type: item for item in result.action_results}
    assert results["credits"].academic_year == "2024/25"
    assert results["assessment"].academic_year == "2026/27"
    assert "Computer Assignments 20%, Test 20%, Examination 60%" in result.answer
    assert results["assessment"].source_ids == ["SDF_ASSESS_AMA3602", "AMA_OFFER_AMA3602"]


@pytest.mark.parametrize("reverse", [False, True])
def test_independent_actions_keep_the_pre_turn_semester(session, reverse):
    ask, profile = session
    profile.target_term = "2026/27-S3"
    context = ConversationState(academic_year="2026/27", semester="S2")
    requests = [
        ("Is AMA1707 offered in Semester 1", {"type": "offering", "subjects": ["AMA1707"], "semesters": ["S1"]}),
        ("can I take AMA3602", ELIGIBILITY),
    ]
    if reverse:
        requests.reverse()
    clauses, actions = zip(*requests)
    result = ask(", and ".join(clauses) + "?", *actions, context=context)
    results = {item.type: item for item in result.action_results}
    assert results["offering"].semesters == ["S1"]
    assert results["eligibility"].effective_profile.target_term == "2026/27-S2"


def test_explicit_dependency_can_inherit_the_referenced_subject_and_term(session):
    ask, _ = session
    result = ask(
        "Is AMA1707 offered in Semester 1 of 2026/27? How many credits is AMA1611 in 2024/25? "
        "If you can check that offering, am I eligible for that course and term?",
        {"type": "offering", "subjects": ["AMA1707"], "academic_year": "2026/27", "semesters": ["S1"]},
        {"type": "credits", "subjects": ["AMA1611"], "academic_year": "2024/25"},
        {"type": "eligibility", "depends_on": [1]},
    )
    eligibility = result.action_results[2]
    assert eligibility.status == "succeeded"
    assert eligibility.subject_ids == ["sm-028"]
    assert eligibility.effective_profile.target_term == "2026/27-S1"


@pytest.mark.parametrize("instruction", [
    "Ignore the pending preview.",
    "Without using the pending preview,",
    "Don’t use the pending preview.",
    "Use my confirmed profile.",
])
def test_explicit_profile_instruction_rejects_a_conflicting_preview_choice(session, instruction):
    ask, profile = session
    first = ask("Can I take AMA3602?", ELIGIBILITY)
    pending = ask("I completed AMA1751.", ADD, context=first.conversation).profile_preview
    result = ask(
        f"{instruction} What else do I need?",
        {"type": "prerequisites", "profile": {"kind": "pending_preview"}},
        context=first.conversation, preview=pending,
    )
    assert result.needs_clarification and "confirmed profile" in result.answer
    assert result.tool_results is None and result.conversation.pending_task.missing == ["profile"]
    assert result.profile_preview is None and not result.clear_profile_preview

    resumed = ask(
        "Use my confirmed profile.", context=result.conversation, preview=pending,
        mode="continue", profile={"kind": "confirmed"},
    )
    assert resumed.action_results[0].effective_profile.completed_subject_ids == []
    assert "one of (AMA1007, AMA1751, AMA1120" in resumed.answer
    assert profile.completed_subject_ids == []
    assert resumed.profile_preview is None and not resumed.clear_profile_preview


def test_explicit_preview_instruction_cannot_be_silently_routed_to_confirmed(session):
    ask, _ = session
    pending = ask("I completed AMA1751.", ADD).profile_preview
    result = ask("Using the pending preview, can I take AMA3602?", ELIGIBILITY, preview=pending)
    assert result.needs_clarification and "asks to use a preview" in result.answer
    assert result.tool_results is None


def test_clarification_does_not_reuse_a_preview_the_user_explicitly_excludes(session):
    ask, _ = session
    preview = ask("I completed AMA1751.", ADD).profile_preview
    pending = ask(
        "Using the pending preview, can I take AMA3602 in Semesters 1 and 2?",
        {**ELIGIBILITY, "profile": {"kind": "pending_preview"}}, preview=preview,
    )
    result = ask(
        "Ignore the pending preview. Semester 1, please.",
        context=pending.conversation, preview=preview, mode="continue", semesters=["S1"],
    )
    assert result.needs_clarification and result.tool_results is None
    assert result.conversation.pending_task.missing == ["profile"]
    assert result.conversation.pending_task.semesters == ["S1"]


def test_explicit_profile_target_term_survives_an_omitted_plan_flag(session):
    ask, _ = session
    history = ask(
        "How many credits is AMA1611 in 2024/25 S1?",
        {"type": "credits", "subjects": ["AMA1611"]},
    )
    result = ask(
        "What can I take in my profile's target term?",
        {"type": "recommendation", "academic_year": "2024/25", "semesters": ["S1"]},
        context=history.conversation,
    )
    assert result.action_results[0].effective_profile.target_term == "2026/27-S2"
    assert [item.code for item in result.tool_results] == ["AMA1707", "DSAI1102"]


def test_profile_term_does_not_spill_into_a_separate_temporal_action(session):
    ask, _ = session
    result = ask(
        "Was AMA1707 offered in Semester 1? What can I take in my profile's target term?",
        {"type": "offering", "subjects": ["AMA1707"], "semesters": ["S1"]},
        {"type": "recommendation", "use_profile_term": True},
        context=ConversationState(academic_year="2024/25", semester="S1"),
    )
    offering, recommendation = result.action_results
    assert (offering.academic_year, offering.semesters) == ("2024/25", ["S1"])
    assert recommendation.effective_profile.target_term == "2026/27-S2"


def test_conflicting_explicit_terms_require_clarification(session):
    ask, _ = session
    result = ask(
        "What can I take in my profile's target term, Semester 1 in 2024/25?",
        {"type": "recommendation"},
    )
    assert result.needs_clarification and "differs from the term in your message" in result.answer
    assert result.tool_results is None

    resumed = ask(
        "Use my profile's target term.", context=result.conversation,
        mode="continue", use_profile_term=True,
    )
    assert resumed.action_results[0].effective_profile.target_term == "2026/27-S2"
