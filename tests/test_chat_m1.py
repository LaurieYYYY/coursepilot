"""Exercise conversation state and the shared preview flow on the demo catalogue."""

from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from chat_plans import continue_task, single_action
from scripts.evaluate_chat import FIXTURE, run_case
from scripts.import_sqlite import build_database, public_inputs
from src import chat
from src.models import ConversationState, StudentProfile
from src.repository import PROJECT_ROOT, open_repository

TARGET = "sm-001"
COMPLETED = "sm-011"
RULE_SOURCES = ["SDF_RULE_AMA3602", "AMA_OFFER_AMA3602"]
STATS_ALTERNATIVES = "one of (AMA1501, AMA1602, DSAI1102, AMA1616, DSAI1103, AMA2634)"
MATH_ALTERNATIVES = "one of (AMA1007, AMA1751, AMA1120, AMA2111, AMA2131, AMA2512, AMA290)"


@pytest.fixture
def route(tmp_path, monkeypatch):
    database = tmp_path / "demo.sqlite3"
    build_database(public_inputs(), database)
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(database))

    def configure(intent, *subjects, **params):
        output = single_action(intent, *subjects, **params)
        monkeypatch.setattr(chat, "_llm_client", lambda: SimpleNamespace(complete=lambda _: output))

    def resume(**updates):
        output = continue_task(**updates)
        monkeypatch.setattr(chat, "_llm_client", lambda: SimpleNamespace(complete=lambda _: output))

    configure.resume = resume
    return configure


def test_three_turn_completion_proposal_uses_the_demo_proof():
    result = run_case("m1_ama3602")
    assert result["records"] == 64
    initial, proposal, followup = result["turns"]
    for turn in result["turns"]:
        assert turn["first_issue"] is None and not turn["needs_clarification"]
        assert turn["profile_before"] == turn["profile_after"]
        assert turn["profile_after"]["completed_subject_ids"] == []
        assert [match["subject_id"] for match in turn["conversation"]["targets"]] == [TARGET]
        assert turn["source_ids"] == RULE_SOURCES
    assert MATH_ALTERNATIVES in initial["answer"] and STATS_ALTERNATIVES in initial["answer"]
    assert proposal["pending_preview"] == followup["pending_preview"]
    assert {key: value for key, value in proposal["pending_preview"].items() if key != "preview_id"} == {
        "change": {"type": "add_completed_subject", "subject_id": COMPLETED},
        "completed_subject_ids": [COMPLETED],
    }
    assert "Using your pending preview to add AMA1751" in followup["answer"]
    assert "Mathematics group** is satisfied by AMA1751." in followup["answer"]
    assert "Counting AMA1751 as completed satisfies a pre-requisite group." in followup["generation"]["template_answer"]
    assert STATS_ALTERNATIVES in followup["answer"] and MATH_ALTERNATIVES not in followup["answer"]
    assert "Co-requisite information has not been verified." in followup["answer"]
    assert followup["conversation"]["last_result"]["used_pending_preview"]

    report, = [event for event in followup["trace"] if event["stage"] == "eligibility"]
    assert report["subject_id"] == TARGET and report["target_term"] == "2026/27-S2"
    assert report["completed_subject_ids"] == [COMPLETED]
    assert report["status"] == "ineligible" and report["source_ids"] == RULE_SOURCES
    steps = {step["rule_or_node_id"]: step for step in report["proof_trace"]}
    prerequisite = next(step for step in steps.values() if step["operation"] == "prerequisite")
    root = steps[prerequisite["inputs"][0]]
    stats, math = [steps[item] for item in root["inputs"]]
    assert (stats["operation"], stats["result"], len(stats["inputs"])) == ("any", "missing", 6)
    assert (math["operation"], math["result"], math["evidence_subject_ids"]) == ("any", "satisfied", [COMPLETED])
    assert next(step for step in steps.values() if step["operation"] == "corequisite")["result"] == "unknown"


def test_streamlit_completion_confirmation_and_stale_previews(route):
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="target_subject_id").set_value(TARGET).run()

    def ask(question, intent, *subjects, **params):
        route(intent, *subjects, **params)
        app.chat_input(key="chat_question").set_value(question).run()
        assert not app.exception
        response = app.session_state.chat_turns[-1][1]
        with open_repository() as repository:
            for source_id in response.source_ids:
                assert repository.get_source_ref(source_id).source_id == source_id
        return response

    def click(label):
        next(button for button in app.button if button.label == label).click().run()
        assert not app.exception

    def check_confirmed(completed, graph_status):
        assert app.session_state.profile.completed_subject_ids == completed
        assert app.multiselect(key="completed_subject_input").value == completed
        graph = app.get("graphviz_chart")[0].proto.spec
        assert any("AMA1751" in line and graph_status in line for line in graph.splitlines())

    ask("Can I take AMA3602?", "eligibility", "AMA3602")
    proposal = ask("I already took AMA1751.", "propose_completed", "AMA1751")
    assert "Pending preview to add AMA1751" in proposal.answer
    assert any(button.label == "Apply" for button in app.button)
    assert app.session_state.what_if_preview.result.updated_profile.completed_subject_ids == [COMPLETED]
    check_confirmed([], "Missing")

    remaining = ask("What else do I need?", "prerequisites", profile={"kind": "pending_preview"})
    assert "Using your pending preview" in remaining.answer and MATH_ALTERNATIVES not in remaining.answer
    confirmed = ask("What else do I need on my confirmed profile?", "prerequisites")
    assert MATH_ALTERNATIVES in confirmed.answer and "pending preview" not in confirmed.answer
    ordinary = ask("Can I take AMA3602?", "eligibility", "AMA3602")
    assert MATH_ALTERNATIVES in ordinary.answer and "pending preview" not in ordinary.answer
    check_confirmed([], "Missing")

    click("Cancel")
    assert "what_if_preview" not in app.session_state
    remaining = ask("What else do I need?", "prerequisites")
    assert MATH_ALTERNATIVES in remaining.answer and "pending preview" not in remaining.answer
    requested_preview = ask(
        "Using the pending preview, what else do I need for AMA3602?", "prerequisites",
        profile={"kind": "pending_preview"},
    )
    assert "There is no pending preview. Should I use your confirmed profile" in requested_preview.answer
    assert requested_preview.needs_clarification and requested_preview.tool_results is None
    assert not app.session_state.conversation.last_result.used_pending_preview
    assert requested_preview.source_ids == []
    assert "what_if_preview" not in app.session_state

    ask("I already took AMA1751.", "propose_completed", "AMA1751")
    ask("I completed ama1751.", "propose_completed", "ama1751")
    assert app.session_state.what_if_preview.result.updated_profile.completed_subject_ids == [COMPLETED]
    corrected = ask("Actually, I meant AMA1120", "correct_completed_proposal", "AMA1120")
    assert "Pending preview to add AMA1120" in corrected.answer
    assert app.session_state.what_if_preview.result.updated_profile.completed_subject_ids == ["sm-004"]
    assert app.session_state.conversation.target.subject_id == TARGET
    ask("Actually, I meant AMA1751", "correct_completed_proposal", "AMA1751")

    app.multiselect(key="completed_subject_input").set_value(["sm-005"]).run()
    current = ask("What else do I need?", "prerequisites", profile={"kind": "pending_preview"})
    assert "pending preview" in current.answer and "**unknown**" in current.answer
    assert "Co-requisite information has not been verified." in current.answer
    check_confirmed(["sm-005"], "Missing")
    click("Apply")
    check_confirmed(["sm-005"], "Missing")
    refreshed = app.session_state.what_if_preview
    assert refreshed.refreshed and refreshed.base_profile.completed_subject_ids == ["sm-005"]
    assert refreshed.result.updated_profile.completed_subject_ids == ["sm-005", COMPLETED]

    app.selectbox(key="target_subject_id").set_value("sm-003").run()
    click("Apply")
    assert app.session_state.profile.completed_subject_ids == ["sm-005"]
    refreshed = app.session_state.what_if_preview
    assert refreshed.refreshed and refreshed.graph_subject_id == "sm-003"
    assert refreshed.result.graph_deltas[0].subject_id == "sm-003"
    click("Apply")
    assert "what_if_preview" not in app.session_state
    app.selectbox(key="target_subject_id").set_value(TARGET).run()
    check_confirmed(["sm-005", COMPLETED], "Completed")
    remaining = ask("What else do I need?", "prerequisites")
    assert "**unknown**" in remaining.answer and "pending preview" not in remaining.answer
    repeated = ask("I already took AMA1751.", "propose_completed", "AMA1751")
    assert "already marked as completed" in repeated.answer
    assert "what_if_preview" not in app.session_state

    removal = ask("I was wrong, I haven't completed AMA1751", "propose_remove_completed", "AMA1751")
    assert "Pending preview to remove AMA1751" in removal.answer
    check_confirmed(["sm-005", COMPLETED], "Completed")
    click("Apply")
    check_confirmed(["sm-005"], "Missing")
    remaining = ask("What else do I need?", "prerequisites")
    assert MATH_ALTERNATIVES in remaining.answer

    other_session = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=15).run()
    assert other_session.multiselect(key="completed_subject_input").value == []
    assert "what_if_preview" not in other_session.session_state and "conversation" not in other_session.session_state


@pytest.mark.parametrize(
    "query, fragments",
    [
        ("AMA9999", ["couldn't find a subject identity", "subject code or full title"]),
        ("Calculus", ["AMA1131 (Calculus)", "AMA1702 (Calculus)", "Which subject code"]),
    ],
)
def test_completion_proposal_asks_for_a_specific_identity(route, query, fragments):
    route("propose_completed", query)
    result = chat.run_chat(
        f"I already took {query}.", StudentProfile.model_validate(FIXTURE["profile"]), [],
        conversation=ConversationState(),
    )
    assert result.needs_clarification and result.profile_preview is None
    assert result.conversation.task == "propose_completed" and result.conversation.last_result.needs_clarification
    assert all(fragment in result.answer for fragment in fragments)
    assert "AMA1707 (" not in result.answer and "AMA1100 (" not in result.answer
    if query == "Calculus":
        route.resume(subjects=["AMA1131"])
        clarified = chat.run_chat(
            "AMA1131", StudentProfile.model_validate(FIXTURE["profile"]), [], conversation=result.conversation,
        )
        assert not clarified.needs_clarification
        assert clarified.profile_preview.result.updated_profile.completed_subject_ids == ["sm-021"]


def test_assessment_year_recode_and_explicit_target_switch(route):
    profile = StudentProfile.model_validate(FIXTURE["profile"])

    def ask(question, intent, *subjects, context=None):
        route(intent, *subjects)
        return chat.run_chat(question, profile, [], conversation=context or ConversationState())

    first = ask("How many credits is AMA1611 in 2024/25?", "credits", "AMA1611")
    archive = ask("What about its assessment?", "assessment", context=first.conversation)
    assert archive.conversation.academic_year == "2024/25"
    assert "AMA1611 (Data Analytics Fundamentals) in 2024/25" in archive.answer
    recode = ask("What about in 2026/27?", "credits", context=archive.conversation)
    assert recode.conversation.target.subject_id == "sm-003"
    assert "AMA1611 resolves to DSAI1102 in 2026/27." in recode.answer

    switched = ask("How is AMA3602 assessed?", "assessment", "DSAI1102", context=recode.conversation)
    assert switched.conversation.target.subject_id == TARGET
    assert "Computer Assignments 20%, Test 20%, Examination 60%" in switched.answer
    by_title = ask(
        "How is Introduction to Calculus assessed?", "assessment", "Introduction to Calculus",
        context=switched.conversation,
    )
    assert by_title.conversation.target.display_code == "AMA1707"


@pytest.mark.parametrize("historical_term", ["2024/25", "2024/25 S1"])
def test_recommendation_uses_the_complete_term_explicitly_requested_from_the_profile(route, historical_term):
    profile = StudentProfile.model_validate(FIXTURE["profile"])
    route("credits", "AMA1611")
    history = chat.run_chat(
        f"How many credits is AMA1611 in {historical_term}?", profile, [], conversation=ConversationState(),
    )
    assert history.conversation.academic_year == "2024/25"

    route("recommendation", use_profile_term=True)
    result = chat.run_chat(
        "What can I take in my profile's target term?", profile, [], conversation=history.conversation,
    )
    assert not result.needs_clarification
    assert (result.conversation.academic_year, result.conversation.semester) == ("2026/27", "S2")
    assert [item.code for item in result.tool_results] == ["AMA1707", "DSAI1102"]


def test_recommendation_semester_clarification_retains_the_requested_year_and_task(route):
    profile = StudentProfile.model_validate(FIXTURE["profile"])
    route("recommendation")
    question = "What can I take in Semesters 1 and 2 in 2025/26?"
    clarification = chat.run_chat(question, profile, [], conversation=ConversationState())
    assert clarification.needs_clarification
    assert clarification.conversation.academic_year == "2025/26"
    assert clarification.conversation.semester is None
    assert clarification.conversation.task == "recommendation"
    assert clarification.conversation.last_result.needs_clarification

    route.resume(semesters=["S1"])
    result = chat.run_chat("Semester 1.", profile, [], conversation=clarification.conversation)
    assert not result.needs_clarification
    assert (result.conversation.academic_year, result.conversation.semester) == ("2025/26", "S1")
    assert result.tool_results == []
    assert "For Semester 1 in 2025/26, I found no unfinished subjects" in result.answer


@pytest.mark.parametrize(
    "intent, question",
    [
        ("eligibility", "Can I take AMA1611 in {term}?"),
        ("prerequisites", "What do I need to take AMA1611 in {term}?"),
    ],
)
def test_eligibility_semester_clarification_retains_target_year_and_task(route, intent, question):
    profile = StudentProfile.model_validate(FIXTURE["profile"])
    route(intent, "AMA1611")
    clarification = chat.run_chat(
        question.format(term="Semesters 1 and 2 in 2024/25"), profile, [],
        conversation=ConversationState(),
    )
    assert clarification.needs_clarification and not clarification.tool_results
    context = clarification.conversation
    assert context.target.subject_id == "sm-003"
    assert (context.academic_year, context.semester, context.task) == ("2024/25", None, intent)
    assert context.last_result.needs_clarification

    route.resume(semesters=["S1"])
    result = chat.run_chat("Semester 1.", profile, [], conversation=context)
    assert not result.needs_clarification
    assert result.conversation.target.subject_id == "sm-003"
    assert (result.conversation.academic_year, result.conversation.semester, result.conversation.task) == (
        "2024/25", "S1", intent,
    )
    assert result.tool_results[0].status == "unknown"
    assert "Subject-level eligibility for AMA1611 in 2024/25 is **unknown**." in result.answer

    route(intent, "AMA1611")
    direct = chat.run_chat(question.format(term="2024/25 Semester 1"), profile, [])
    assert result.tool_results == direct.tool_results
    assert result.source_ids == direct.source_ids == ["SDF_AMA1611", "ME_SDF_AMA1611_2024_25"]


@pytest.mark.parametrize("use_preview", [False, True])
def test_semester_clarification_preserves_temporary_completion_inputs_for_one_check(route, use_preview):
    profile = StudentProfile.model_validate(FIXTURE["profile"])
    context = ConversationState()
    pending = None
    if use_preview:
        route("eligibility", "AMA3602")
        first = chat.run_chat("Can I take AMA3602?", profile, [], conversation=context)
        route("propose_completed", "AMA1751")
        proposal = chat.run_chat("I already took AMA1751.", profile, [], conversation=first.conversation)
        context, pending = proposal.conversation, proposal.profile_preview
        route("prerequisites", "AMA3602", profile={"kind": "pending_preview"})
        question = "Using the pending preview, what do I need for AMA3602 in Semesters 1 and 2?"
    else:
        route("hypothetical_eligibility", "AMA3602", completed_subjects=["AMA1751"])
        question = "After I take AMA1751, can I take AMA3602 in Semesters 1 and 2?"

    clarification = chat.run_chat(question, profile, [], conversation=context, pending_preview=pending)
    assert clarification.needs_clarification and clarification.tool_results is None
    route.resume(semesters=["S1"])
    result = chat.run_chat(
        "Semester 1.", profile, [], conversation=clarification.conversation, pending_preview=pending,
    )
    assert not result.needs_clarification
    assert "Counting AMA1751 as completed satisfies a pre-requisite group." in result.answer
    assert result.conversation.last_result.used_pending_preview == use_preview
    assert result.conversation.pending_task is None
    assert profile.completed_subject_ids == [] and result.profile_preview is None


@pytest.mark.parametrize(
    "question",
    [
        "Ignore the pending preview. What else do I need for AMA3602?",
        "Without using the pending preview, what else do I need?",
        "Don't use the pending preview. What else do I need?",
    ],
)
def test_completion_followup_can_exclude_the_pending_preview(route, question):
    profile = StudentProfile.model_validate(FIXTURE["profile"])
    route("eligibility", "AMA3602")
    first = chat.run_chat("Can I take AMA3602?", profile, [], conversation=ConversationState())
    route("propose_completed", "AMA1751")
    proposal = chat.run_chat("I already took AMA1751.", profile, [], conversation=first.conversation)
    pending = proposal.profile_preview

    route("prerequisites")
    followup = chat.run_chat(
        question, profile, [], conversation=proposal.conversation, pending_preview=pending,
    )
    assert not followup.conversation.last_result.used_pending_preview
    assert STATS_ALTERNATIVES in followup.answer and MATH_ALTERNATIVES in followup.answer
    assert profile.completed_subject_ids == []
    assert pending.result.updated_profile.completed_subject_ids == [COMPLETED]
    assert followup.profile_preview is None and not followup.clear_profile_preview

    route("prerequisites", profile={"kind": "pending_preview"})
    with_preview = chat.run_chat(
        "What else do I need using the pending preview?", profile, [],
        conversation=followup.conversation, pending_preview=pending,
    )
    assert with_preview.conversation.last_result.used_pending_preview
    assert MATH_ALTERNATIVES not in with_preview.answer


def test_hypothetical_does_not_leave_a_completion_or_proposal(route):
    profile = StudentProfile.model_validate(FIXTURE["profile"])
    route("hypothetical_eligibility", "AMA3602", completed_subjects=["AMA1751"])
    hypothetical = chat.run_chat(
        "After I take AMA1751, can I take AMA3602?", profile, [], conversation=ConversationState(),
    )
    assert hypothetical.profile_preview is None and profile.completed_subject_ids == []
    assert MATH_ALTERNATIVES not in hypothetical.answer
    route("prerequisites")
    ordinary = chat.run_chat("What else do I need?", profile, [], conversation=hypothetical.conversation)
    assert MATH_ALTERNATIVES in ordinary.answer
