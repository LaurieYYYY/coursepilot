"""Exercise the shared Chat and What-if confirmation paths in Streamlit."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from scripts.evaluate_chat import FIXTURE, M4_CASES, run_case, score_turn, simulated_completion
from scripts.import_sqlite import build_database, public_inputs
from src import chat
from src.models import StudentProfile, SyntheticFixture
from src.planner import validate_plan
from src.repository import PROJECT_ROOT


PREFERENCES = M4_CASES["m4_preferences"]["turns"]


@pytest.fixture
def ui(tmp_path, monkeypatch):
    def start(*, demo=False, profile=None):
        database = tmp_path / "m4.sqlite3"
        fixture_path = PROJECT_ROOT / "data/fixtures/synthetic_preferences.json"
        if demo:
            build_database(public_inputs(), database)
            profile = profile or StudentProfile.model_validate(FIXTURE["profile"])
        else:
            build_database([fixture_path], database, allow_synthetic=True)
            profile = SyntheticFixture.model_validate_json(fixture_path.read_text()).profile
        monkeypatch.setenv("STUDYMATE_DB_PATH", str(database))
        app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=15)
        app.session_state.profile = profile
        app.run()

        def ask(question, plan):
            complete = Mock(side_effect=lambda messages: simulated_completion(messages, {"plan": plan}))
            monkeypatch.setattr(chat, "_llm_client", lambda: SimpleNamespace(complete=complete))
            app.chat_input(key="chat_question").set_value(question).run()
            assert not app.exception
            return app.session_state.chat_turns[-1][1]

        return app, ask

    return start


def confirm(app, location, button):
    preview = app.session_state.what_if_preview
    key = f"{location}_{button}_{preview.preview_id}"
    app.button(key=key).click().run()
    assert not app.exception


def test_atomic_preferences_keep_plan_and_graph_in_sync(ui, monkeypatch):
    app, ask = ui()
    app.selectbox(key="target_subject_id").set_value("ML").run()
    before = app.session_state.profile.model_copy(deep=True)
    graph = app.get("graphviz_chart")[0].proto.spec
    preview_call = Mock(wraps=chat.preview_profile_change)
    monkeypatch.setattr(chat, "preview_profile_change", preview_call)

    ask(PREFERENCES[0]["question"], PREFERENCES[0]["plan"])
    preview_call.assert_called_once()
    preview = app.session_state.what_if_preview
    chat_settings, what_if_settings = [table.value for table in app.table if "Setting" in table.value.columns]
    assert chat_settings.equals(what_if_settings)
    assert chat_settings.to_dict("records") == [
        {"Setting": "Interests", "Before": "Data visualization", "After": "Machine learning"},
        {"Setting": "Avoid final exam", "Before": "False", "After": "True"},
        {"Setting": "Maximum credits", "Before": "15", "After": "12"},
    ]
    assert preview.plan_before.status == "valid"
    assert preview.result.plan_report.status == "invalid" and preview.result.plan_report.total_credits == 14
    assert preview.result.graph_deltas[0].before == preview.result.graph_deltas[0].after
    assert preview.result.eligibility_deltas == []
    ranks = {d.subject_id: (d.before_rank, d.after_rank) for d in preview.result.recommendation_deltas}
    assert ranks == {"ML": (2, 1), "VIS": (1, 2)}
    assert app.session_state.profile == before
    assert app.multiselect(key="interest_input").value == ["data_visualization"]
    assert not app.checkbox(key="exam_input").value
    assert app.number_input(key="credit_cap_input").value == 15
    confirmed = ask("What can I take next?", {"mode": "new", "actions": [{"type": "recommendation"}]})
    assert "1. TEST-VIS" in confirmed.answer
    confirm(app, "chat", "cancel")
    assert app.session_state.profile == before and "what_if_preview" not in app.session_state
    assert not any(button.key == "open_updated_planner" for button in app.button)

    ask(PREFERENCES[2]["question"], PREFERENCES[2]["plan"])
    confirm(app, "what_if", "apply")
    profile = app.session_state.profile
    assert profile.interests == ["machine_learning"] == app.multiselect(key="interest_input").value
    assert profile.max_credits == app.number_input(key="credit_cap_input").value == 12
    assert profile.assessment_preferences.prefer_project_based and app.checkbox(key="project_input").value
    assert profile.assessment_preferences.avoid_final_exam and app.checkbox(key="exam_input").value
    assert profile.completed_subject_ids == before.completed_subject_ids
    assert profile.selected_subject_ids == before.selected_subject_ids
    assert "what_if_preview" not in app.session_state
    assert any("Total credits (14.0) exceed the credit cap (12.0)" in block.value for block in app.error)
    assert app.get("graphviz_chart")[0].proto.spec == graph
    assert any("1. TEST-ML" in block.value for block in app.markdown)
    answer = ask("What can I take next?", {"mode": "new", "actions": [{"type": "recommendation"}]})
    assert "1. TEST-ML" in answer.answer and "TEST_PREF_ML_SYLLABUS" in answer.source_ids


def test_stale_batch_rebases_on_sidebar_and_graph_before_apply(ui):
    app, ask = ui()
    ask(PREFERENCES[0]["question"], PREFERENCES[0]["plan"])
    old_id = app.session_state.what_if_preview.preview_id
    app.checkbox(key="project_input").set_value(False).run()
    confirm(app, "chat", "apply")
    preview = app.session_state.what_if_preview
    assert preview.refreshed and preview.preview_id != old_id
    assert not preview.result.updated_profile.assessment_preferences.prefer_project_based
    assert app.session_state.profile.max_credits == 15
    assert not any(button.key == "open_updated_planner" for button in app.button)
    app.selectbox(key="target_subject_id").set_value("ML").run()
    confirm(app, "what_if", "apply")
    assert app.session_state.what_if_preview.graph_subject_id == "ML"
    assert app.session_state.profile.max_credits == 15
    confirm(app, "chat", "apply")
    assert app.session_state.profile.max_credits == 12
    assert not app.session_state.profile.assessment_preferences.prefer_project_based


def test_applied_chat_interest_opens_updated_planner_in_same_session(ui):
    app, ask = ui(demo=True)
    assert any("1. AMA1707" in item.value for item in app.markdown)
    question = "Focus on data visualization."
    reply = ask(question, {"mode": "new", "actions": [{
        "type": "propose_preferences",
        "changes": {"type": "update_preferences", "interests": ["data_visualization"]},
    }]})
    assert "I prepared a single preview for your requested preference changes. Use Apply or Cancel." in reply.answer
    assert not any(button.key == "open_updated_planner" for button in app.button)
    assert not app.session_state.profile.interests

    confirm(app, "chat", "apply")
    assert app.session_state.active_tab == "Chat"
    assert app.session_state.profile.interests == ["data_visualization"]
    app.button(key="open_updated_planner").click().run()

    assert not app.exception
    assert app.session_state.active_tab == "Semester Planner"
    assert app.session_state.chat_turns[-1][0] == question
    assert app.session_state.profile.interests == ["data_visualization"]
    assert any("1. DSAI1102" in item.value for item in app.markdown)
    assert any("Matched interests: data_visualization." in item.value for item in app.caption)


def test_chat_eligibility_and_completion_followup_open_the_target_graph(ui):
    app, ask = ui(demo=True)
    app.selectbox(key="target_subject_id").set_value("sm-003").run()
    current = ask("Can I take AMA3602?", {"mode": "new", "actions": [
        {"type": "eligibility", "subjects": ["AMA3602"]},
    ]})
    assert "ineligible" in current.answer.lower()
    app.button(key="open_graph_0_sm-001").click().run()
    assert not app.exception
    assert app.session_state.active_tab == "Prerequisite Graph"
    assert app.selectbox(key="target_subject_id").value == "sm-001"
    assert any("AMA1751" in line and "Missing" in line for line in app.get("graphviz_chart")[0].proto.spec.splitlines())

    app.session_state.active_tab = "Chat"
    reply = ask("I forgot I already completed AMA1751. What else do I need?", {"mode": "new", "actions": [
        {"type": "propose_completed", "subject": "AMA1751"},
        {"type": "prerequisites", "profile": {"kind": "action_preview", "action": 1}},
    ]})
    assert "**Statistics group** still requires one of" in reply.answer
    assert "**Mathematics group** is satisfied by AMA1751" in reply.answer
    preview_id = app.session_state.what_if_preview.preview_id
    assert any(item.value == "The graph uses your confirmed profile." for item in app.caption)
    app.button(key="open_graph_1_sm-001").click().run()
    assert not app.exception
    assert app.session_state.profile.completed_subject_ids == []
    assert app.session_state.what_if_preview.preview_id == preview_id

    app.session_state.active_tab = "Chat"
    confirm(app, "chat", "apply")
    app.button(key="open_graph_1_sm-001").click().run()
    assert not app.exception
    assert app.session_state.active_tab == "Prerequisite Graph"
    assert app.session_state.profile.completed_subject_ids == ["sm-011"]
    assert "what_if_preview" not in app.session_state
    assert any("AMA1751" in line and "Completed" in line for line in app.get("graphviz_chart")[0].proto.spec.splitlines())


def test_demo_completion_changes_confirmed_chat_graph_and_planner_together(ui):
    profile = StudentProfile.model_validate({**FIXTURE["profile"], "selected_subject_ids": ["sm-001"]})
    app, ask = ui(demo=True, profile=profile)
    app.selectbox(key="target_subject_id").set_value("sm-001").run()
    proposal = {"mode": "new", "actions": [{"type": "propose_completed", "subject": "AMA1751"}]}
    eligibility = {"type": "eligibility", "subjects": ["AMA3602"]}
    ask("I've completed AMA1751.", proposal)
    confirmed_plan = app.session_state.what_if_preview.result.plan_report
    current = ask("Can I take AMA3602?", {"mode": "new", "actions": [eligibility]})
    assert "Using your confirmed profile." in current.answer and "**Mathematics group** still requires" in current.answer
    temporary = ask("Can I take AMA3602 using the pending preview?", {
        "mode": "new", "actions": [{**eligibility, "profile": {"kind": "pending_preview"}}],
    })
    assert "Using your pending preview" in temporary.answer and "**Mathematics group** is satisfied by AMA1751" in temporary.answer
    assert app.session_state.profile.completed_subject_ids == []
    assert any("AMA1751" in line and "Missing" in line for line in app.get("graphviz_chart")[0].proto.spec.splitlines())
    confirm(app, "what_if", "cancel")
    assert app.session_state.profile.completed_subject_ids == [] and "what_if_preview" not in app.session_state
    ask("I've completed AMA1751.", proposal)
    old_preview_id = app.session_state.what_if_preview.preview_id
    confirm(app, "chat", "apply")
    assert app.session_state.profile.selected_subject_ids == ["sm-001"]
    assert app.session_state.profile.completed_subject_ids == ["sm-011"]
    assert any("AMA1751" in line and "Completed" in line for line in app.get("graphviz_chart")[0].proto.spec.splitlines())
    assert any("AMA3602" in value.value and "Eligibility ineligible" in value.value for value in app.markdown)
    assert validate_plan(app.session_state.profile) == confirmed_plan
    final = ask("Can I take AMA3602?", {"mode": "new", "actions": [eligibility]})
    assert "Using your confirmed profile." in final.answer and "**Mathematics group** is satisfied by AMA1751" in final.answer
    assert "**Statistics group** still requires one of" in final.answer and "Co-requisite information has not been verified" in final.answer
    assert all(old_preview_id not in (button.key or "") for button in app.button)


@pytest.mark.parametrize("invalid", ["negative_cap", "null_cap", "unclear_cap", "split_batch"])
def test_invalid_new_group_keeps_the_current_preview_and_confirmed_profile(ui, invalid):
    app, ask = ui()
    ask(PREFERENCES[0]["question"], PREFERENCES[0]["plan"])
    snapshot = app.session_state.what_if_preview.model_copy(deep=True)
    before = app.session_state.profile.model_copy(deep=True)
    plan = json.loads(json.dumps(PREFERENCES[0]["plan"]))
    action, = plan["actions"]
    if invalid in {"negative_cap", "null_cap"}:
        action["changes"]["max_credits"] = -1 if invalid == "negative_cap" else None
        fragment = "max_credits"
    elif invalid == "unclear_cap":
        action["changes"].pop("max_credits")
        action["clarify"] = ["max_credits"]
        fragment = "What maximum credit load should I use?"
    else:
        plan["actions"].append(action.copy())
        fragment = "Include all requested preference fields in one"
    reply = ask("I want a different interest, fewer exams, and a credit limit.", plan)
    assert reply.needs_clarification and fragment in reply.answer
    assert app.session_state.profile == before
    assert app.session_state.what_if_preview == snapshot


def test_replaced_preview_id_cannot_apply_or_cancel_newer_proposal(ui, monkeypatch):
    from app import apply_preview, cancel_preview

    app, ask = ui()
    ask(PREFERENCES[0]["question"], PREFERENCES[0]["plan"])
    old_id = app.session_state.what_if_preview.preview_id
    ask(PREFERENCES[2]["question"], PREFERENCES[2]["plan"])
    new_preview = app.session_state.what_if_preview
    assert old_id != new_preview.preview_id
    assert all(old_id not in (button.key or "") for button in app.button)
    state = SimpleNamespace(
        profile=app.session_state.profile, get={"what_if_preview": new_preview}.get,
        pop=Mock(),
    )
    monkeypatch.setattr("app.st", SimpleNamespace(session_state=state))
    apply_preview(old_id)
    cancel_preview(old_id)
    assert state.profile.max_credits == 15
    state.pop.assert_not_called()


def test_compound_preference_proposal_can_feed_recommendation_through_m3(ui):
    app, ask = ui()
    plan = {"mode": "new", "actions": [
        *PREFERENCES[0]["plan"]["actions"],
        {"type": "recommendation", "profile": {"kind": "action_preview", "action": 1}},
    ]}
    reply = ask(PREFERENCES[0]["question"] + " With these changes, what should I take next?", plan)
    assert reply.reply_generation.status == "generated"
    assert "Using your pending preview" in reply.answer and "1. TEST-ML" in reply.answer
    assert "TEST_PREF_ML_SYLLABUS" in reply.source_ids
    assert app.session_state.profile.interests == ["data_visualization"]
    assert app.session_state.what_if_preview.result.updated_profile.interests == ["machine_learning"]


def preference_plan(**changes):
    return {"mode": "new", "actions": [{
        "type": "propose_preferences", "changes": {"type": "update_preferences", **changes},
    }]}


def test_explicit_credit_cap_rejects_wrong_amount_and_unrequested_preference(ui, monkeypatch):
    app, ask = ui()
    preview = Mock(wraps=chat.preview_profile_change)
    monkeypatch.setattr(chat, "preview_profile_change", preview)
    question = "Set my maximum to 12 credits."
    reply = ask(question, preference_plan(max_credits=18, avoid_final_exam=True))
    assert reply.needs_clarification
    assert "maximum credits to 12" in reply.answer and "avoid final exam" in reply.answer.casefold()
    assert "interests" not in reply.answer.casefold() and "project" not in reply.answer.casefold()
    preview.assert_not_called()
    assert "what_if_preview" not in app.session_state

    ask(question, preference_plan(max_credits=12))
    confirm(app, "chat", "apply")
    assert app.session_state.profile.max_credits == 12
    assert not app.session_state.profile.assessment_preferences.avoid_final_exam


@pytest.mark.parametrize(("question", "proposed", "field"), [
    ("Cap my load at twelve credits and avoid final exams.", {"max_credits": 12}, "Avoid final exam"),
    ("Cap my load at twelve credits and avoid final exams.", {"max_credits": 12, "avoid_final_exam": False}, "Avoid final exam"),
    ("Do not avoid final exams anymore.", {"avoid_final_exam": True}, "Avoid final exam"),
    ("My credit limit is 12 or maybe 15. What can I take?", {"max_credits": 18}, "maximum credit load"),
    ("Don't set my maximum to 12 credits.", {"max_credits": 12}, "Maximum credits"),
    ("Set my credit cap to 12.5 credits.", {"max_credits": 12}, "maximum credits to 12.5"),
    ("Switch my interests to machine learning.", {"interests": ["data_visualization"]}, "Interests"),
    ("Prefer project-based assessments.", {"prefer_project_based": False}, "Prefer project-based assessment"),
])
def test_conflicting_or_omitted_preference_keeps_existing_preview(ui, question, proposed, field):
    app, ask = ui()
    ask(PREFERENCES[0]["question"], PREFERENCES[0]["plan"])
    previous = app.session_state.what_if_preview
    before = app.session_state.profile.model_copy(deep=True)
    reply = ask(question, preference_plan(**proposed))
    assert reply.needs_clarification and field.casefold() in reply.answer.casefold()
    assert app.session_state.profile == before
    assert app.session_state.what_if_preview == previous


def test_grounded_answer_scores_visible_ranking_and_credit_cap(tmp_path, monkeypatch):
    database = tmp_path / "preferences.sqlite3"
    build_database([PROJECT_ROOT / M4_CASES["m4_preferences"]["dataset"]], database, allow_synthetic=True)
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(database))
    observation = run_case("m4_preferences")["turns"][-1]
    expected = PREFERENCES[-1]["expect"]
    assert score_turn(observation, expected)["grounded_answer_accuracy"]

    answer = observation["answer"]
    restyled = answer.replace("1. TEST-ML.", "**TEST-ML is first.**").replace("credit cap is", "credit limit is")
    # The alternative expresses the result without a numbered list.
    restyled = restyled.replace("2. TEST-VIS.", "TEST-VIS.").replace("3. TEST-LAB.", "TEST-LAB.")
    assert score_turn({**observation, "answer": restyled}, expected)["grounded_answer_accuracy"]

    wrong_rank = answer.replace("1. TEST-ML.", "1. TEST-VIS.").replace("2. TEST-VIS.", "2. TEST-ML.")
    wrong_cap = answer.replace("credit cap is 12 credits", "credit cap is 15 credits")
    for bad in (wrong_rank, wrong_cap, answer + "\n\nTEST-VIS is first. The credit limit is 15 credits."):
        metrics = score_turn({**observation, "answer": bad}, expected)
        assert not metrics["grounded_answer_accuracy"]
        assert all(passed for metric, passed in metrics.items() if metric != "grounded_answer_accuracy")
