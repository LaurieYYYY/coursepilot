from pathlib import Path

import pytest
from pydantic import ValidationError

from src.models import (
    AliasRelation,
    AllExpr,
    AnyExpr,
    Assessment,
    CourseExpr,
    EligibilityReport,
    EligibilityStatus,
    GraphView,
    Offering,
    OfferingStatus,
    ProfileChange,
    SimulationResult,
    SubjectAlias,
    SubjectListChange,
    SubjectRule,
    SubjectVersion,
    SubjectView,
    SyntheticFixture,
)


FIXTURE_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "fixtures"
    / "synthetic_prerequisites.json"
)


@pytest.fixture
def scenario() -> SyntheticFixture:
    return SyntheticFixture.model_validate_json(FIXTURE_PATH.read_bytes())


def test_fixture_round_trips_with_synthetic_sources(scenario):
    reloaded = SyntheticFixture.model_validate_json(scenario.model_dump_json())
    assert reloaded == scenario
    assert reloaded.synthetic is True
    source_ids = {source.source_id for source in reloaded.source_refs}
    assert all(source.access_level == "synthetic_test_data" for source in reloaded.source_refs)
    assert all(version.code.startswith("TEST-") for version in reloaded.subject_versions)
    assert all(alias.from_code.startswith("TEST-") for alias in reloaded.subject_aliases)
    for record in [*reloaded.subject_versions, *reloaded.subject_aliases, *reloaded.subject_rules]:
        assert record.source_ids and set(record.source_ids) <= source_ids


def test_nested_prerequisite_survives_json_round_trip(scenario):
    target = next(rule for rule in scenario.subject_rules if rule.subject_id == "SUBJECT_X")
    reloaded = SubjectRule.model_validate_json(target.model_dump_json())

    assert isinstance(reloaded.prerequisite_expr, AllExpr)
    alternatives, required_course = reloaded.prerequisite_expr.all
    assert isinstance(alternatives, AnyExpr)
    assert alternatives.any == [CourseExpr(course="SUBJECT_A"), CourseExpr(course="SUBJECT_B")]
    assert required_course == CourseExpr(course="SUBJECT_C")
    assert reloaded.model_dump(mode="json")["prerequisite_expr"] == {
        "all": [
            {"any": [{"course": "SUBJECT_A"}, {"course": "SUBJECT_B"}]},
            {"course": "SUBJECT_C"},
        ],
    }


@pytest.mark.parametrize(
    "expression",
    [
        {},
        {"course": "SUBJECT_A", "all": []},
        {"all": [], "any": [{"course": "SUBJECT_A"}]},
        {"not": {"course": "SUBJECT_A"}},
        {"all": {"course": "SUBJECT_A"}},
        {"any": []},
        {"any": [None]},
        {"all": [{"any": [{"course": "SUBJECT_A", "verified": True}]}]},
        {"course": ["SUBJECT_A"]},
        {"course": " "},
    ],
)
def test_invalid_expression_shapes_are_rejected(scenario, expression):
    payload = scenario.subject_rules[0].model_dump()
    payload["prerequisite_expr"] = expression
    with pytest.raises(ValidationError):
        SubjectRule.model_validate(payload)


def test_missing_and_verified_empty_rules_keep_distinct_json_values(scenario):
    reloaded = SyntheticFixture.model_validate_json(scenario.model_dump_json())
    rules = {rule.subject_id: rule for rule in reloaded.subject_rules}

    assert rules["SUBJECT_A"].verified is True
    assert rules["SUBJECT_B"].verified is False
    for field in ("prerequisite_expr", "exclusion_expr", "corequisite_expr"):
        assert rules["SUBJECT_A"].model_dump(mode="json")[field] == {"all": []}
        assert rules["SUBJECT_B"].model_dump(mode="json")[field] is None


def test_verified_record_can_still_contain_unknown_rule_fields(scenario):
    target = next(rule for rule in scenario.subject_rules if rule.subject_id == "SUBJECT_X")
    payload = {**target.model_dump(mode="json"), "corequisite_expr": None}
    rule = SubjectRule.model_validate(payload)
    assert rule.verified is True
    assert isinstance(rule.prerequisite_expr, AllExpr)
    assert rule.model_dump(mode="json")["corequisite_expr"] is None


def test_subject_view_keeps_explicit_missing_data(scenario):
    view = SubjectView(
        version=scenario.subject_versions[0], assessment=None, rules=None, source_ids=[]
    )
    assert view.model_dump(mode="json")["assessment"] is None
    assert view.model_dump(mode="json")["rules"] is None


def test_legacy_code_preserves_subject_id_across_version_years(scenario):
    versions = {
        version.academic_year: version
        for version in scenario.subject_versions
        if version.subject_id == "SUBJECT_A"
    }
    alias, = scenario.subject_aliases
    assert alias.relation_type is AliasRelation.PREVIOUS_CODE
    assert alias.from_code == versions["2025/26"].code == "TEST-OLD-A"
    assert versions["2026/27"].code == "TEST-A"
    assert alias.to_subject_id == versions[alias.effective_year].subject_id == "SUBJECT_A"


@pytest.mark.parametrize("year_fields", [{}, {"academic_year": " "}])
def test_version_requires_an_explicit_academic_year(scenario, year_fields):
    payload = scenario.subject_versions[0].model_dump(exclude={"academic_year"})
    with pytest.raises(ValidationError, match="academic_year"):
        SubjectVersion.model_validate({**payload, **year_fields})


@pytest.mark.parametrize(
    "relation_type, expected",
    [
        ("previous_code", AliasRelation.PREVIOUS_CODE),
        ("official_equivalence", AliasRelation.OFFICIAL_EQUIVALENCE),
        ("prerequisite_alternative", AliasRelation.PREREQUISITE_ALTERNATIVE),
    ],
)
def test_alias_relation_values_round_trip(scenario, relation_type, expected):
    payload = scenario.subject_aliases[0].model_dump(mode="json")
    payload["relation_type"] = relation_type
    alias = SubjectAlias.model_validate(payload)
    assert SubjectAlias.model_validate_json(alias.model_dump_json()).relation_type is expected
    assert alias.model_dump(mode="json")["relation_type"] == relation_type


def test_profile_course_lists_and_what_if_payload_round_trip(scenario):
    reloaded = SyntheticFixture.model_validate_json(scenario.model_dump_json())
    assert reloaded.profile.completed_subject_ids == ["SUBJECT_A", "SUBJECT_C"]
    assert reloaded.profile.selected_subject_ids == ["SUBJECT_X"]
    assert isinstance(reloaded.profile_change.root, SubjectListChange)
    assert reloaded.profile_change.model_dump(mode="json") == {
        "type": "remove_completed_subject",
        "subject_id": "SUBJECT_C",
    }


@pytest.mark.parametrize(
    "payload",
    [
        "Remove C",
        {"type": "remove_completed_subject"},
        {"type": "remove_completed_subject", "subject_id": "SUBJECT_C", "max_credits": 15},
        {"type": "set_credit_cap", "max_credits": -1},
    ],
)
def test_profile_change_requires_a_typed_payload(payload):
    with pytest.raises(ValidationError):
        ProfileChange.model_validate(payload)


def eligibility_payload(status):
    return {
        "subject_id": "SUBJECT_X",
        "status": status,
        "reason_codes": [],
        "missing_prerequisites": [],
        "conflicts": [],
        "proof_trace": [],
        "source_ids": [],
    }


@pytest.mark.parametrize("status", ["eligible", "ineligible", "unknown"])
def test_eligibility_status_round_trips(status):
    report = EligibilityReport.model_validate(eligibility_payload(status))
    reloaded = EligibilityReport.model_validate_json(report.model_dump_json())
    assert report.model_dump(mode="json")["status"] == status
    assert reloaded.status is EligibilityStatus(status)


@pytest.mark.parametrize("status", ["offered", "not_offered", "unknown"])
def test_offering_status_round_trips(scenario, status):
    payload = scenario.offerings[0].model_dump(mode="json")
    payload["status"] = status
    offering = Offering.model_validate(payload)
    assert offering.model_dump(mode="json")["status"] == status
    assert Offering.model_validate_json(offering.model_dump_json()).status is OfferingStatus(status)


def test_eligibility_and_offering_statuses_are_separate(scenario):
    assert type(EligibilityStatus.UNKNOWN) is not type(OfferingStatus.UNKNOWN)
    with pytest.raises(ValidationError, match="status"):
        EligibilityReport.model_validate(eligibility_payload("offered"))
    with pytest.raises(ValidationError, match="status"):
        Offering.model_validate({**scenario.offerings[0].model_dump(), "status": "eligible"})


@pytest.mark.parametrize("weights", [(60, 30), (-1, 101)])
def test_assessment_validates_component_weights_and_totals(scenario, weights):
    payload = scenario.assessments[0].model_dump()
    for component, weight in zip(payload["components"], weights):
        component["weight_pct"] = weight
    with pytest.raises(ValidationError):
        Assessment.model_validate(payload)


def test_service_payloads_round_trip_without_evaluating_rules(scenario):
    report = EligibilityReport.model_validate({
        **eligibility_payload("unknown"),
        "proof_trace": [{
            "rule_or_node_id": "gate",
            "operation": "any",
            "inputs": ["a"],
            "result": "unknown",
            "evidence_subject_ids": [],
            "source_ids": [],
        }],
    })
    graph = GraphView.model_validate({
        "nodes": [
            {"id": "gate", "label": "OR"},
            {"id": "a", "label": "A", "subject_id": "SUBJECT_A"},
        ],
        "edges": [{"source": "gate", "target": "a"}],
        "node_statuses": {"gate": "unknown", "a": "unknown"},
        "operator_nodes": {"gate": "any"},
        "legend": {"unknown": "Missing information"},
        "academic_year": "2026/27",
        "source_ids": [],
    })
    result = SimulationResult.model_validate({
        "updated_profile": scenario.profile,
        "eligibility_deltas": [
            {"subject_id": "SUBJECT_X", "before": "eligible", "after": "unknown"},
        ],
        "recommendation_deltas": [{
            "subject_id": "SUBJECT_X",
            "before": {
                "subject_id": "SUBJECT_X",
                "code": "TEST-X",
                "eligibility": "eligible",
                "offering_status": "offered",
                "score": 0.75,
                "score_breakdown": {"interests": 0.75},
                "reasons": ["Synthetic interest match"],
                "source_ids": [],
            },
            "after": None,
        }],
        "plan_report": {
            "selected_subject_ids": ["SUBJECT_X"],
            "total_credits": None,
            "credit_cap": 15,
            "status": "unknown",
            "violations": [],
            "warnings": [],
            "per_subject_reports": [report],
        },
        "graph_deltas": [{"subject_id": "SUBJECT_X", "before": None, "after": graph}],
    })
    assert result.plan_report.source_ids == []
    assert SimulationResult.model_validate_json(result.model_dump_json()) == result
