import json
from pathlib import Path

import pytest

from scripts.import_sqlite import build_database
from src.constraints import check_eligibility, infer_available_subjects
from src.graph import explain_prerequisites, get_prerequisite_graph
from src.models import GraphView, StudentProfile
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


@pytest.mark.parametrize(
    ("completed", "expected"),
    [(["SUBJECT_A", "SUBJECT_C"], "satisfied"), (["SUBJECT_A"], "unknown"), ([], "missing")],
)
def test_unverified_condition_is_a_sourced_leaf_with_tri_state_gates(scenario, completed, expected):
    rule = target_rule(scenario)
    rule["prerequisite_expr"] = {"all": [
        {"course": "SUBJECT_A"},
        {"any": [
            {"course": "SUBJECT_C"},
            {"unverified_condition": "or equivalent", "source_ids": ["TEST_SOURCE_ARCHIVE"]},
        ]},
    ]}
    rule["source_ids"].append("TEST_SOURCE_ARCHIVE")
    profile = build(scenario).model_copy(update={"completed_subject_ids": completed})

    graph, report = explain_prerequisites(TARGET, profile)

    leaf, = [node for node in graph.nodes if node.label == "or equivalent"]
    assert graph.node_statuses[leaf.id] == "unknown"
    assert leaf.id not in graph.operator_nodes
    assert leaf.source_ids == ["TEST_SOURCE_ARCHIVE"]
    assert graph.node_statuses[graph.nodes[0].id] == expected
    assert ("prerequisite_condition_unverified" in report.reason_codes) == (expected == "unknown")


@pytest.mark.parametrize(
    "completed, prerequisite, eligibility",
    [
        (["SUBJECT_A", "SUBJECT_C"], "satisfied", "eligible"),
        (["SUBJECT_B", "SUBJECT_C"], "satisfied", "eligible"),
        (["SUBJECT_A"], "missing", "ineligible"),
    ],
)
def test_graph_projects_the_prerequisite_proof(scenario, completed, prerequisite, eligibility):
    profile = build(scenario).model_copy(update={"completed_subject_ids": completed})
    graph, report = explain_prerequisites(TARGET, profile)
    assert graph == get_prerequisite_graph(TARGET, profile)
    assert report == check_eligibility(TARGET, profile)
    assert report.status == eligibility
    assert graph.academic_year == "2026/27"
    assert graph.source_ids == report.source_ids
    assert GraphView.model_validate_json(graph.model_dump_json()) == graph

    steps = {step.rule_or_node_id: step for step in report.proof_trace}
    nodes = {node.id: node for node in graph.nodes}
    assert len(nodes) == len(graph.nodes) == 6
    assert nodes.keys() == graph.node_statuses.keys()
    assert {(edge.source, edge.target) for edge in graph.edges} == {
        (node_id, child) for node_id in nodes for child in steps[node_id].inputs
    }
    assert all(edge.source in nodes and edge.target in nodes for edge in graph.edges)
    assert {node.label for node in nodes.values() if node.id in graph.operator_nodes} == {"AND", "OR"}
    for node_id, node in nodes.items():
        step = steps[node_id]
        assert node.source_ids == step.source_ids
        expected = step.result
        if step.operation == "course" and node.subject_id in completed:
            expected = "completed"
        assert graph.node_statuses[node_id] == expected
    assert graph.node_statuses[graph.nodes[0].id] == prerequisite
    assert graph.nodes[0].label == "TEST-X — Synthetic Target X"
    alternative, = (node for node, operator in graph.operator_nodes.items() if operator == "any")
    assert graph.node_statuses[alternative] == "satisfied"
    required, = (node for node in nodes.values() if node.subject_id == "SUBJECT_C")
    assert graph.node_statuses[required.id] == ("completed" if "SUBJECT_C" in completed else "missing")


def test_graph_distinguishes_unknown_and_verified_empty_rules(scenario):
    profile = build(scenario)
    missing, report = explain_prerequisites("SUBJECT_C", profile)
    assert report.reason_codes == ["subject_rule_missing"]
    assert report.status == "unknown"
    assert list(missing.node_statuses.values()) == ["unknown"]
    assert missing.edges == []
    assert missing.nodes[0].label == "TEST-C — Synthetic Subject C"

    empty, report = explain_prerequisites("SUBJECT_A", profile)
    assert report.status == "eligible"
    assert list(empty.node_statuses.values()) == ["satisfied", "satisfied"]
    assert empty.nodes[1].label == "AND (no conditions)"


def test_graph_labels_reference_only_subject_and_separates_overall_status(scenario):
    payload, _, _ = scenario
    payload["subject_versions"] = [
        version for version in payload["subject_versions"] if version["subject_id"] != "SUBJECT_C"
    ]
    target_rule(scenario)["corequisite_expr"] = None
    graph, report = explain_prerequisites(TARGET, build(scenario))
    referenced, = (node for node in graph.nodes if node.subject_id == "SUBJECT_C")
    assert referenced.label == "Synthetic Subject C"
    assert graph.node_statuses[referenced.id] == "completed"
    assert graph.node_statuses[graph.nodes[0].id] == "satisfied"
    assert report.status == "unknown"
    assert report.reason_codes == ["corequisite_unrecorded"]


def test_streamlit_profile_keeps_completed_and_planned_subjects_separate(scenario):
    from streamlit.testing.v1 import AppTest

    profile = build(scenario).model_copy(update={
        "completed_subject_ids": [], "selected_subject_ids": ["SUBJECT_C"],
    })
    app = AppTest.from_file(str(FIXTURE_PATH.parents[2] / "app.py"))
    app.session_state["profile"] = profile
    app.run()
    app.selectbox(key="target_subject_id").select(TARGET).run()
    completed = app.multiselect(key="completed_subject_input")
    completed.select("SUBJECT_A").run()
    assert not app.exception
    assert "Overall eligibility** · Ineligible" in app.markdown[0].value
    app.multiselect(key="completed_subject_input").select("SUBJECT_C").run()
    assert not app.exception
    assert "Overall eligibility** · Eligible" in app.markdown[0].value
    app.selectbox(key="target_subject_id").select("SUBJECT_A").run()
    assert app.session_state["target_subject_id"] == "SUBJECT_A"
    assert app.session_state["profile"].completed_subject_ids == ["SUBJECT_A", "SUBJECT_C"]
    assert app.session_state["profile"].selected_subject_ids == ["SUBJECT_C"]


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
