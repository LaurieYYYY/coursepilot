import json
from pathlib import Path

import pytest

from scripts.import_sqlite import build_database
from src.models import AssessmentPreferences, ProfileChange, StudentProfile
from src.planner import simulate_profile_change, validate_plan
from src.recommender import recommend_subjects, recommendation_lists
from src.repository import open_repository


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = PROJECT_ROOT / "data/fixtures/synthetic_prerequisites.json"
YEAR = "2026/27"
A, B, C, X = ("SUBJECT_A", "SUBJECT_B", "SUBJECT_C", "SUBJECT_X")
CATALOG = "TEST_SOURCE_CATALOG"
SYLLABUS = "TEST_SOURCE_SYLLABUS"


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    records = json.loads(FIXTURE.read_text())
    profile = StudentProfile.model_validate(records.pop("profile")).model_copy(update={
        "completed_subject_ids": [],
        "selected_subject_ids": [],
        "interests": [],
        "assessment_preferences": AssessmentPreferences(prefer_project_based=False, avoid_final_exam=False),
    })
    for key in ("synthetic", "description", "profile_change"):
        records.pop(key)
    records["source_refs"].append({**records["source_refs"][0], "source_id": SYLLABUS})
    records["subject_rules"] = [
        {
            "subject_id": subject, "academic_year": YEAR, "prerequisite_expr": prerequisite,
            "exclusion_expr": exclusion, "corequisite_expr": corequisite,
            "verified": True, "source_ids": [CATALOG],
        }
        for subject, prerequisite, exclusion, corequisite in (
            (A, {"all": []}, {"course": B}, {"all": []}),
            (B, {"all": []}, {"all": []}, {"all": []}),
            (C, {"course": A}, {"all": []}, {"all": []}),
            (X, {"all": []}, {"all": []}, None),
        )
    ]
    records["subject_contents"] = [
        {
            "subject_id": subject, "academic_year": year, "summary_en": "Synthetic syllabus.",
            "topic_tags": [tag], "source_ids": [SYLLABUS],
        }
        for subject, year, tag in (
            (A, YEAR, "data_visualization"),
            (B, YEAR, "differential_calculus"),
            (A, "2025/26", "differential_calculus"),
        )
    ]
    records["offerings"] = [
        {
            "subject_id": subject, "academic_year": YEAR, "semester": "S2",
            "status": "offered", "source_ids": [CATALOG], "verified": True,
        }
        for subject in (A, B, C, X)
    ]

    path = tmp_path / "planning.sqlite3"
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(path))

    def build():
        input_path = path.with_suffix(".json")
        input_path.write_text(json.dumps(records))
        build_database([input_path], path, allow_synthetic=True)

    return profile, records, build


def test_ranking_changes_with_interests_and_cites_the_exact_year(scenario):
    profile, _, build = scenario
    build()
    baseline = recommend_subjects(profile)
    assert [item.subject_id for item in baseline] == [A, B]
    assert baseline[0].score == baseline[1].score == 0
    assert recommend_subjects(profile, limit=1) == baseline[:1]
    assert recommend_subjects(profile, limit=0) == []

    for tag, expected in ((" Data Visualization ", [A, B]), ("differential_calculus", [B, A])):
        interested = profile.model_copy(update={"interests": [tag]})
        ranked = recommend_subjects(interested)
        assert ranked == recommend_subjects(interested)
        assert [item.subject_id for item in ranked] == expected
        assert ranked[0].score_breakdown == {"interests": 0.60, "assessment": 0, "programme": 0}
        assert SYLLABUS in ranked[0].source_ids
        assert any(reason.startswith("Matched interests") and SYLLABUS in reason for reason in ranked[0].reasons)
        assert any(reason.startswith("No selected interests match") for reason in ranked[1].reasons)
        assert any(reason.startswith("Programme relevance unknown") for reason in ranked[0].reasons)
        with open_repository() as repository:
            assert all(repository.get_source_ref(source) for source in ranked[0].source_ids)


def test_score_ties_use_display_code_before_subject_id(scenario):
    profile, records, build = scenario
    version = next(
        row for row in records["subject_versions"] if row["subject_id"] == A and row["academic_year"] == YEAR
    )
    version["code"] = "TEST-Z"
    build()
    assert [item.subject_id for item in recommend_subjects(profile)] == [B, A]


def test_simulation_reports_rank_changes_even_when_the_recommendation_is_identical(scenario):
    profile, _, build = scenario
    build()
    profile.interests = ["optimization"]
    result = simulate_profile_change(
        profile, ProfileChange.model_validate({"type": "set_interests", "interests": ["differential_calculus"]}),
    )
    assert profile.interests == ["optimization"]
    by_id = {delta.subject_id: delta for delta in result.recommendation_deltas}
    assert by_id[A].before == by_id[A].after
    assert (by_id[A].before_rank, by_id[A].after_rank) == (1, 2)
    assert (by_id[B].before_rank, by_id[B].after_rank) == (2, 1)


@pytest.mark.parametrize("payload, field, value", [
    ({"type": "add_completed_subject", "subject_id": A}, "completed_subject_ids", [B, A]),
    ({"type": "add_completed_subject", "subject_id": B}, "completed_subject_ids", [B]),
    ({"type": "add_selected_subject", "subject_id": C}, "selected_subject_ids", [A, C]),
    ({"type": "remove_selected_subject", "subject_id": A}, "selected_subject_ids", []),
    ({"type": "set_credit_cap", "max_credits": 0}, "max_credits", 0),
    ({
        "type": "set_assessment_preferences",
        "assessment_preferences": {"prefer_project_based": True, "avoid_final_exam": True},
    }, "assessment_preferences", {"prefer_project_based": True, "avoid_final_exam": True}),
])
def test_simulation_applies_typed_changes_on_an_independent_copy(scenario, payload, field, value):
    profile, _, build = scenario
    build()
    profile.completed_subject_ids = [B]
    profile.selected_subject_ids = [A]
    original = profile.model_dump()
    change = ProfileChange.model_validate(payload)
    result = simulate_profile_change(profile, change)
    assert result.updated_profile.model_dump() == {**original, field: value}
    assert result.plan_report == validate_plan(result.updated_profile)
    result.updated_profile.selected_subject_ids.clear()
    result.updated_profile.assessment_preferences.prefer_project_based = False
    assert profile.model_dump() == original
    assert change.model_dump() == payload


@pytest.mark.parametrize(
    "target, offering_update, primary_ids, pending_ids",
    [
        (B, {"semester": "S1"}, [A], [B, X]),
        (A, {"academic_year": "2025/26"}, [B], [A, X]),
        (B, {"verified": False}, [A], [B, X]),
        (B, {"status": "unknown"}, [A], [B, X]),
        (B, {"status": "not_offered"}, [A], [X]),
    ],
)
def test_recommendation_hard_filters(scenario, target, offering_update, primary_ids, pending_ids):
    profile, records, build = scenario
    next(row for row in records["offerings"] if row["subject_id"] == target).update(offering_update)
    build()
    primary, pending = recommendation_lists(profile)
    assert [item.subject_id for item in primary] == primary_ids
    assert [item.subject_id for item in pending] == pending_ids
    completed = profile.model_copy(update={"completed_subject_ids": [A, B]})
    assert [item.subject_id for item in recommend_subjects(completed)] == [C]


@pytest.mark.parametrize(
    "matching, verified, expected_score", [(True, True, 0.15), (False, True, 0), (True, False, 0)]
)
def test_programme_relevance_requires_a_verified_matching_cohort(scenario, matching, verified, expected_score):
    profile, records, build = scenario
    records["programme_rules"] = [{
        "programme_id": profile.programme_id,
        "intake_year": profile.intake_year if matching else "2020/21",
        "requirements": {"relevant_subject_ids": [B]},
        "source_ids": [CATALOG], "verified": verified,
    }]
    build()
    by_id = {item.subject_id: item for item in recommend_subjects(profile)}
    assert by_id[B].score_breakdown["programme"] == expected_score
    assert any(
        reason.startswith("Listed as relevant" if expected_score else "Programme relevance unknown")
        for reason in by_id[B].reasons
    )


def test_assessment_preferences_and_missing_scoring_evidence(scenario):
    profile, records, build = scenario
    records["assessments"] = [{
        "subject_id": A, "academic_year": YEAR, "source_ids": [CATALOG],
        "components": [{"type": "Final Examination", "weight_pct": 100}],
    }]
    profile = profile.model_copy(update={
        "interests": ["optimization"],
        "assessment_preferences": AssessmentPreferences(prefer_project_based=True, avoid_final_exam=True),
    })
    build()
    a, b = recommend_subjects(profile)
    assert a.score == b.score == 0
    assert any("no project component is listed, an exam component is listed" in reason for reason in a.reasons)
    assert any(reason.startswith("Assessment match unknown") for reason in b.reasons)

    records["assessments"][0]["components"] = [{"type": "Group project", "weight_pct": 100}]
    records["subject_contents"] = [
        row for row in records["subject_contents"] if row["subject_id"] != A or row["academic_year"] != YEAR
    ]
    build()
    a, b = recommend_subjects(profile)
    assert a.score == 0.25
    assert any(reason.startswith("Interest match unknown") for reason in a.reasons)
    assert any(reason.startswith("No selected interests match") for reason in b.reasons)


@pytest.mark.parametrize(
    "label, expected_score, reason",
    [
        ("Final written examination", 0, "an exam component is listed"),
        ("FINAL-WRITTEN EXAM", 0, "an exam component is listed"),
        ("Final oral exam", 0, "an exam component is listed"),
        ("Final closed-book examination", 0, "an exam component is listed"),
        ("Final online open-book written exam", 0, "an exam component is listed"),
        ("Final project and midterm examination", 0.25, "no final exam component is listed"),
    ],
)
def test_avoid_final_exam_respects_exam_labels(scenario, label, expected_score, reason):
    profile, records, build = scenario
    records["assessments"] = [{
        "subject_id": A, "academic_year": YEAR, "source_ids": [CATALOG],
        "components": [{"type": label, "weight_pct": 100}],
    }]
    build()
    profile = profile.model_copy(update={
        "assessment_preferences": AssessmentPreferences(prefer_project_based=False, avoid_final_exam=True),
    })
    recommendation = next(item for item in recommend_subjects(profile) if item.subject_id == A)
    assert recommendation.score_breakdown["assessment"] == expected_score
    assert f"Recorded assessment: {reason}. [{CATALOG}]" in recommendation.reasons


def test_plan_checks_exclusions_and_uses_only_completed_prerequisites(scenario):
    profile, _, build = scenario
    build()
    selection = [A, B, C]
    planned = profile.model_copy(update={"selected_subject_ids": selection})
    plan = validate_plan(planned)
    assert plan.status == "invalid"
    assert plan.selected_subject_ids == selection
    reports = {item.subject_id: item for item in plan.per_subject_reports}
    assert reports[A].conflicts == [B]
    assert reports[C].missing_prerequisites == [A]
    assert any("exclusion conflict" in reason for reason in plan.violations)
    assert any("unmet prerequisite" in reason for reason in plan.violations)
    assert recommend_subjects(planned) == recommend_subjects(profile)
    assert planned.completed_subject_ids == []


def test_plan_credit_cap_duplicates_and_completed_subjects(scenario):
    profile, records, build = scenario
    next(rule for rule in records["subject_rules"] if rule["subject_id"] == A)["exclusion_expr"] = {"all": []}
    build()
    assert validate_plan(profile).total_credits == 0
    plan_profile = profile.model_copy(update={"selected_subject_ids": [A, B]})
    plan = validate_plan(plan_profile)
    assert (plan.status, plan.total_credits) == ("valid", 6)
    over = validate_plan(plan_profile.model_copy(update={"max_credits": 3}))
    assert (over.status, over.total_credits, over.selected_subject_ids) == ("invalid", 6, [A, B])
    assert any("exceed the credit cap" in reason for reason in over.violations)
    duplicate = validate_plan(plan_profile.model_copy(update={
        "selected_subject_ids": [A, A, B], "completed_subject_ids": [B],
    }))
    assert (duplicate.status, duplicate.total_credits) == ("invalid", 6)
    assert len(duplicate.per_subject_reports) == 2
    assert any("appears 2 times" in reason for reason in duplicate.violations)
    assert any("already completed" in reason for reason in duplicate.violations)


def test_plan_missing_credits_keep_total_unknown_even_when_known_credits_exceed_cap(scenario):
    profile, records, build = scenario
    for version in records["subject_versions"]:
        if version["subject_id"] == X:
            version["credits"] = None
    build()
    planned = profile.model_copy(update={"selected_subject_ids": [B, X]})
    unknown = validate_plan(planned)
    assert (unknown.status, unknown.total_credits) == ("unknown", None)
    assert any("no verified credit value" in reason for reason in unknown.warnings)
    assert any("unknown subject eligibility" in reason for reason in unknown.warnings)
    over = validate_plan(planned.model_copy(update={"max_credits": 2}))
    assert (over.status, over.total_credits) == ("invalid", None)
    assert any("Known credits" in reason for reason in over.violations)


@pytest.mark.parametrize(
    "offering_update, expected",
    [({"semester": "S1"}, "unknown"), ({"verified": False}, "unknown"), ({"status": "not_offered"}, "invalid")],
)
def test_plan_offering_status_is_exact_and_requires_verification(scenario, offering_update, expected):
    profile, records, build = scenario
    next(row for row in records["offerings"] if row["subject_id"] == B).update(
        source_ids=[SYLLABUS], **offering_update,
    )
    build()
    report = validate_plan(profile.model_copy(update={"selected_subject_ids": [B]}))
    assert report.per_subject_reports[0].status == "eligible"
    assert report.status == expected
    assert "2026/27-S2" in (report.violations or report.warnings)[0]
    assert (SYLLABUS in report.source_ids) == (expected == "invalid")


def test_streamlit_add_cap_and_remove(scenario):
    from streamlit.testing.v1 import AppTest

    _, records, build = scenario
    next(rule for rule in records["subject_rules"] if rule["subject_id"] == A)["exclusion_expr"] = {"all": []}
    build()
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py")).run()
    app.multiselect(key="interest_input").select("data_visualization").run()
    assert any("Matched interests: data_visualization" in item.value for item in app.caption)
    app.checkbox(key="project_input").check().run()
    assert app.session_state.profile.assessment_preferences.prefer_project_based
    app.button(key=f"add_{A}").click().run()
    app.button(key=f"add_{B}").click().run()
    assert app.metric[0].value == "6"
    app.number_input(key="credit_cap_input").set_value(3.0).run()
    assert any("exceed the credit cap" in item.value for item in app.error)
    assert app.session_state.profile.selected_subject_ids == [A, B]
    app.button(key=f"remove_{A}").click().run()
    assert app.metric[0].value == "3"
    assert not app.error
    assert not app.exception
    assert app.session_state.profile.selected_subject_ids == [B]
    assert app.session_state.profile.completed_subject_ids == []


def test_streamlit_shows_verified_not_offered_source_in_planner(scenario):
    from streamlit.testing.v1 import AppTest

    profile, records, build = scenario
    source_id = "TEST_SOURCE_CANCELLATION"
    title = "Synthetic Semester 2 cancellation notice"
    section = "Cancellation table, row 2"
    url = "https://example.com/synthetic/cancellations"
    records["source_refs"].append({
        **records["source_refs"][0], "source_id": source_id, "document_title": title,
        "page_or_section": section, "url_or_document": url,
    })
    next(row for row in records["offerings"] if row["subject_id"] == B).update(
        status="not_offered", source_ids=[source_id],
    )
    build()

    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"))
    app.session_state.profile = profile.model_copy(update={"selected_subject_ids": [B]})
    app.run()
    assert not app.exception
    assert any(f"recorded as not offered for 2026/27-S2. [{source_id}]" in error.value for error in app.error)
    sources = next(block for block in app.expander if block.label == "Planner sources")
    assert any(title in item.value and section in item.value for item in sources.markdown)
    assert [item.proto.url for item in sources.get("link_button")].count(url) == 1
