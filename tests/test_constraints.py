import json
from pathlib import Path

import pytest

from scripts.import_sqlite import build_database
from src.constraints import check_eligibility, infer_available_subjects
from src.models import StudentProfile
from src.repository import open_repository
from src.resolver import resolve_subject


FIXTURE_PATH = Path(__file__).resolve().parents[1] / "data/fixtures/synthetic_prerequisites.json"
TARGET = "SUBJECT_X"


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    payload = json.loads(FIXTURE_PATH.read_bytes())
    profile = StudentProfile.model_validate(payload["profile"])
    path = tmp_path / "studymate.sqlite3"
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(path))
    return payload, profile, path


def build(scenario):
    payload, profile, path = scenario
    input_path = path.with_suffix(".json")
    input_path.write_text(json.dumps(payload), encoding="utf-8")
    build_database([input_path], path, allow_synthetic=True)
    return profile


def target_rule(scenario):
    payload, _, _ = scenario
    return next(rule for rule in payload["subject_rules"] if rule["subject_id"] == TARGET)


@pytest.mark.parametrize(
    "completed, expected_status, expected_missing, or_result, leaf_results",
    [
        (["SUBJECT_A", "SUBJECT_C"], "eligible", [], "satisfied", ["satisfied", "missing"]),
        (["SUBJECT_A"], "ineligible", ["SUBJECT_C"], "satisfied", ["satisfied", "missing"]),
        (["SUBJECT_B", "SUBJECT_C"], "eligible", [], "satisfied", ["missing", "satisfied"]),
        (["SUBJECT_C"], "ineligible", [], "missing", ["missing", "missing"]),
    ],
)
def test_prerequisite_branches_and_provenance(
    scenario, completed, expected_status, expected_missing, or_result, leaf_results,
):
    profile = build(scenario).model_copy(update={"completed_subject_ids": completed})
    report = check_eligibility(TARGET, profile)
    assert report.status == expected_status
    assert report.missing_prerequisites == expected_missing
    assert report == check_eligibility(TARGET, profile)
    assert report.reason_codes == [
        "requirements_satisfied" if expected_status == "eligible" else "prerequisite_missing"
    ]

    by_id = {}
    for step in report.proof_trace:
        assert step.rule_or_node_id not in by_id
        assert all(child in by_id for child in step.inputs)
        assert set(step.source_ids) <= set(report.source_ids)
        by_id[step.rule_or_node_id] = step

    root = report.proof_trace[-1]
    prerequisite, exclusion, corequisite = [by_id[node_id] for node_id in root.inputs]
    assert root.operation == "eligibility"
    assert root.result == prerequisite.result == (
        "satisfied" if expected_status == "eligible" else "missing"
    )
    assert exclusion.result == corequisite.result == "satisfied"
    conjunction = by_id[prerequisite.inputs[0]]
    alternatives, required = [by_id[node_id] for node_id in conjunction.inputs]
    assert (conjunction.operation, conjunction.result) == ("all", prerequisite.result)
    assert (alternatives.operation, alternatives.result) == ("any", or_result)
    leaves = [by_id[node_id] for node_id in alternatives.inputs]
    assert [leaf.evidence_subject_ids for leaf in leaves] == [["SUBJECT_A"], ["SUBJECT_B"]]
    assert [leaf.result for leaf in leaves] == leaf_results
    assert required.evidence_subject_ids == ["SUBJECT_C"]
    assert required.result == ("satisfied" if "SUBJECT_C" in completed else "missing")
    with open_repository() as repository:
        assert report.source_ids == ["TEST_SOURCE_CATALOG"]
        for source_id in report.source_ids:
            assert repository.get_source_ref(source_id).academic_year == "2026/27"


def test_verified_empty_missing_and_unverified_rules(scenario):
    profile = build(scenario)
    empty, unverified, absent = [
        check_eligibility(f"SUBJECT_{letter}", profile) for letter in "ABC"
    ]
    assert empty.status == "eligible"
    for report, reason in [(unverified, "subject_rule_unverified"), (absent, "subject_rule_missing")]:
        assert report.status == "unknown"
        assert report.reason_codes == [reason]
        assert all(step.result == "unknown" for step in report.proof_trace)


def test_unverified_expression_cannot_prove_a_violation(scenario):
    target_rule(scenario)["verified"] = False
    profile = build(scenario).model_copy(update={"completed_subject_ids": []})
    report = check_eligibility(TARGET, profile)
    assert report.status == "unknown"
    assert report.reason_codes == ["subject_rule_unverified"]
    assert report.missing_prerequisites == []
    assert not any(step.operation == "course" for step in report.proof_trace)


def test_known_failure_takes_precedence_over_unknown_fields(scenario):
    target_rule(scenario)["exclusion_expr"] = None
    profile = build(scenario)
    blocked = profile.model_copy(update={"completed_subject_ids": ["SUBJECT_A"]})
    report = check_eligibility(TARGET, blocked)
    assert report.status == "ineligible"
    assert report.reason_codes == ["prerequisite_missing", "exclusion_unrecorded"]
    assert report.missing_prerequisites == ["SUBJECT_C"]
    report = check_eligibility(TARGET, profile)
    assert report.status == "unknown"
    assert report.reason_codes == ["exclusion_unrecorded"]


def test_exclusion_only_reports_matching_branches(scenario):
    rule = target_rule(scenario)
    rule["prerequisite_expr"] = None
    rule["exclusion_expr"] = {"any": [
        {"all": [{"course": "SUBJECT_A"}, {"course": "SUBJECT_B"}]},
        {"course": "SUBJECT_C"},
    ]}
    profile = build(scenario)
    report = check_eligibility(TARGET, profile)
    assert report.status == "ineligible"
    assert report.conflicts == ["SUBJECT_C"]
    assert report.reason_codes == ["prerequisite_unrecorded", "exclusion_conflict"]
    exclusion, = (step for step in report.proof_trace if step.operation == "exclusion")
    matched, = (step for step in report.proof_trace if step.rule_or_node_id in exclusion.inputs)
    assert (matched.result, exclusion.result) == ("satisfied", "missing")
    planned = profile.model_copy(update={"selected_subject_ids": [TARGET, "SUBJECT_B"]})
    assert check_eligibility(TARGET, planned).conflicts == ["SUBJECT_A", "SUBJECT_B", "SUBJECT_C"]
    no_match = profile.model_copy(update={"completed_subject_ids": ["SUBJECT_A"]})
    assert check_eligibility(TARGET, no_match).conflicts == []
    assert check_eligibility(TARGET, no_match).status == "unknown"


@pytest.mark.parametrize("has_satisfied_alternative", [False, True])
def test_corequisite_conditions_are_not_inferred_from_a_plan(scenario, has_satisfied_alternative):
    alternatives = [{"course": "SUBJECT_B"}]
    if has_satisfied_alternative:
        alternatives.append({"all": []})
    target_rule(scenario)["corequisite_expr"] = {"any": alternatives}
    profile = build(scenario).model_copy(update={"selected_subject_ids": [TARGET, "SUBJECT_B"]})
    report = check_eligibility(TARGET, profile)
    assert any(
        step.operation == "course" and step.result == "unknown" for step in report.proof_trace
    )
    assert report.status == ("eligible" if has_satisfied_alternative else "unknown")
    assert report.reason_codes == [
        "requirements_satisfied" if has_satisfied_alternative else "corequisite_conditions_unsupported"
    ]


def test_year_lookup_and_resolver_use_stable_subject_ids(scenario):
    profile = build(scenario)
    historical_a, = resolve_subject("TEST-OLD-A", "2026/27")
    resolved_x, = resolve_subject("TEST-X", "2026/27")
    resolved_profile = profile.model_copy(update={
        "completed_subject_ids": [historical_a.subject_id, "SUBJECT_C"],
        "target_term": "2026/27-S1",  # X only has an offering in S2.
    })
    assert check_eligibility(resolved_x.subject_id, resolved_profile).status == "eligible"
    archive = profile.model_copy(update={"target_term": "2025/26-S3", "completed_subject_ids": []})
    report = check_eligibility(TARGET, archive)
    assert (report.status, report.reason_codes) == ("unknown", ["subject_version_missing"])
    assert report.proof_trace[-1].result == "unknown"
    assert check_eligibility("SUBJECT_UNKNOWN", profile).reason_codes == ["subject_unknown"]
    assert [candidate.subject_id for candidate in infer_available_subjects(archive)] == ["SUBJECT_A"]


@pytest.mark.parametrize("selected", [[], [TARGET]])
def test_batch_checks_never_promote_eligibility_or_selection_to_completion(scenario, selected):
    payload, _, _ = scenario
    payload["subjects"].append({"subject_id": "SUBJECT_Y", "canonical_title": "Synthetic Target Y"})
    version = next(version for version in payload["subject_versions"] if version["subject_id"] == TARGET)
    payload["subject_versions"].append({**version, "subject_id": "SUBJECT_Y", "code": "TEST-Y"})
    payload["subject_rules"].append({
        **target_rule(scenario), "subject_id": "SUBJECT_Y", "prerequisite_expr": {"course": TARGET},
    })
    profile = build(scenario).model_copy(update={"selected_subject_ids": selected})
    candidates = infer_available_subjects(profile)
    assert [report.subject_id for report in candidates] == ["SUBJECT_B", TARGET, "SUBJECT_Y"]
    assert [report.status for report in candidates] == ["unknown", "eligible", "ineligible"]
    assert candidates[-1].missing_prerequisites == [TARGET]
    assert candidates == [check_eligibility(report.subject_id, profile) for report in candidates]
    assert candidates == infer_available_subjects(profile)

    target_rule(scenario)["prerequisite_expr"] = {"course": "SUBJECT_Y"}
    build(scenario)
    cyclic = infer_available_subjects(profile)
    assert [(report.status, report.missing_prerequisites) for report in cyclic[1:]] == [
        ("ineligible", ["SUBJECT_Y"]), ("ineligible", [TARGET]),
    ]
