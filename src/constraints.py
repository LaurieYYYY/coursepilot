"""Evaluate verified subject-level rules against a fixed student profile.

Trace inputs are child node IDs in expression order, and each course leaf's
evidence_subject_ids identifies its referenced subject. Steps are emitted after
their children, ending with the eligibility node. Under an exclusion node,
expression steps report whether the conflict pattern matches. The exclusion
node reports whether the restriction is satisfied.
"""

from __future__ import annotations

from .models import (
    AllExpr,
    CourseExpr,
    EligibilityReport,
    EligibilityStatus,
    ProofResult,
    ProofStep,
    RuleExpr,
    StudentProfile,
    UnverifiedConditionExpr,
)
from .repository import (
    Repository,
    SubjectVersionNotFoundError,
    open_repository,
    validate_academic_year,
)


ELIGIBILITY_REASON_TEXT = {
    "subject_unknown": "The subject is missing from the catalogue.",
    "subject_version_missing": "The subject has no record for the target academic year.",
    "subject_rule_missing": "There is no rule record for the target academic year.",
    "subject_rule_unverified": "The rule record has not been verified.",
    "prerequisite_unrecorded": "Pre-requisite information has not been verified.",
    "exclusion_unrecorded": "Exclusion information has not been verified.",
    "corequisite_unrecorded": "Co-requisite information has not been verified.",
    "prerequisite_missing": "At least one required pre-requisite condition is unmet.",
    "prerequisite_condition_unverified": "An unverified condition may affect the pre-requisite result.",
    "exclusion_conflict": "A completed or planned subject conflicts with this target.",
    "corequisite_conditions_unsupported": "The recorded Co-requisite cannot be verified from this profile.",
    "requirements_satisfied": "The verified subject-level requirements are satisfied.",
}


def check_eligibility(subject_id: str, profile: StudentProfile) -> EligibilityReport:
    """Check a stable subject ID. Resolve display codes via src.resolver first."""
    year = target_academic_year(profile)
    with open_repository() as repository:
        return evaluate_eligibility(repository, subject_id.strip(), year, profile)


def infer_available_subjects(profile: StudentProfile) -> list[EligibilityReport]:
    """Batch-check unfinished, versioned subjects in stable subject-ID order."""
    year = target_academic_year(profile)
    completed = set(profile.completed_subject_ids)
    with open_repository() as repository:
        return [
            evaluate_eligibility(repository, version.subject_id, year, profile)
            for version in repository.versions(year)
            if version.subject_id not in completed
        ]


def target_academic_year(profile: StudentProfile) -> str:
    return target_academic_term(profile)[0]


def target_academic_term(profile: StudentProfile) -> tuple[str, str]:
    year, _, semester = profile.target_term.strip().rpartition("-")
    if semester not in {"S1", "S2", "S3"}:
        raise ValueError(f"invalid target_term {profile.target_term!r}; expected YYYY/YY-S1, -S2 or -S3")
    return validate_academic_year(year), semester


def _all(results: list[ProofResult]) -> ProofResult:
    if "missing" in results:
        return "missing"
    if "unknown" in results:
        return "unknown"
    return "satisfied"


def _any(results: list[ProofResult]) -> ProofResult:
    if "satisfied" in results:
        return "satisfied"
    if "unknown" in results:
        return "unknown"
    return "missing"


def _evaluate_expression(
    expression: RuleExpr,
    node_id: str,
    facts: set[str] | None,
    source_ids: list[str],
    trace: list[ProofStep],
) -> tuple[ProofStep, set[str]]:
    """Return a step and the matching or necessarily missing subject IDs."""
    inputs: list[str] = []
    condition_text = None
    result: ProofResult = "unknown"
    if isinstance(expression, CourseExpr):
        operation = "course"
        subjects = {expression.course}
        # A course leaf tests facts directly, even when course rules form a cycle.
        if facts is not None:
            result = "satisfied" if expression.course in facts else "missing"
    elif isinstance(expression, UnverifiedConditionExpr):
        operation = "unverified_condition"
        condition_text = expression.unverified_condition
        source_ids = expression.source_ids
        subjects = set()
    else:
        if isinstance(expression, AllExpr):
            operation, children, combine = "all", expression.all, _all
        else:
            operation, children, combine = "any", expression.any, _any
        evaluated = [
            _evaluate_expression(child, f"{node_id}/{index}", facts, source_ids, trace)
            for index, child in enumerate(children)
        ]
        inputs = [step.rule_or_node_id for step, _ in evaluated]
        result = combine([step.result for step, _ in evaluated])
        contributing = [ids for step, ids in evaluated if step.result == result]
        if result == "unknown":
            subjects = set()
        elif operation == "any" and result == "missing":
            # Only IDs required by every alternative are individually mandatory.
            subjects = set.intersection(*contributing)
        else:
            subjects = set().union(*contributing)

    step = ProofStep(
        rule_or_node_id=node_id, operation=operation, inputs=inputs, result=result,
        evidence_subject_ids=sorted(subjects), source_ids=source_ids, condition_text=condition_text,
    )
    trace.append(step)
    return step, subjects


def evaluate_eligibility(
    repository: Repository, subject_id: str, year: str, profile: StudentProfile,
) -> EligibilityReport:
    """Evaluate using the caller's open repository snapshot."""
    completed = set(profile.completed_subject_ids)
    selected = set(profile.selected_subject_ids)
    root_id = f"{subject_id}:{year}:eligibility"
    trace: list[ProofStep] = []
    reasons: list[str] = []
    missing: set[str] = set()
    conflicts: set[str] = set()
    sources: list[str] = []
    restrictions: list[ProofStep] = []

    try:
        view = repository.get_subject(subject_id, year)
    except KeyError:
        reasons.append("subject_unknown")
    except SubjectVersionNotFoundError:
        reasons.append("subject_version_missing")
    else:
        rule = view.rules
        rule_sources = rule.source_ids if rule is not None else []
        sources = rule_sources or view.version.source_ids
        expressions: dict[str, RuleExpr | None] = {}
        if rule is None:
            reasons.append("subject_rule_missing")
        elif not rule.verified:
            reasons.append("subject_rule_unverified")
        else:
            expressions = {
                "prerequisite": rule.prerequisite_expr,
                "exclusion": rule.exclusion_expr,
                "corequisite": rule.corequisite_expr,
            }

        for kind, facts in (
            ("prerequisite", completed),
            ("exclusion", completed | (selected - {subject_id})),
            # CourseExpr cannot specify whether prior completion or concurrent
            # enrollment counts. A plan selection alone does not verify either.
            ("corequisite", None),
        ):
            node_id = f"{root_id}/{kind}"
            result: ProofResult = "unknown"
            inputs: list[str] = []
            evidence: set[str] = set()
            expression = expressions.get(kind)
            if expression is not None:
                step, evidence = _evaluate_expression(
                    expression, f"{node_id}/expr", facts, rule_sources, trace,
                )
                inputs.append(step.rule_or_node_id)
                result = step.result
                if kind == "exclusion" and result != "unknown":
                    empty = isinstance(expression, AllExpr) and not expression.all
                    if result == "satisfied" and not empty:
                        result = "missing"
                        conflicts = evidence
                        reasons.append("exclusion_conflict")
                    else:
                        result = "satisfied"
                        evidence = set()
                elif kind == "prerequisite" and result == "missing":
                    missing = evidence
                    reasons.append("prerequisite_missing")
                elif kind == "prerequisite" and result == "unknown":
                    reasons.append("prerequisite_condition_unverified")
                elif kind == "corequisite" and result == "unknown":
                    reasons.append("corequisite_conditions_unsupported")
            elif kind in expressions:
                reasons.append(f"{kind}_unrecorded")

            restriction = ProofStep(
                rule_or_node_id=node_id, operation=kind, inputs=inputs, result=result,
                evidence_subject_ids=sorted(evidence), source_ids=rule_sources,
            )
            restrictions.append(restriction)
            trace.append(restriction)

    result = _all([step.result for step in restrictions]) if restrictions else "unknown"
    statuses = {
        "satisfied": EligibilityStatus.ELIGIBLE,
        "missing": EligibilityStatus.INELIGIBLE,
        "unknown": EligibilityStatus.UNKNOWN,
    }
    trace.append(ProofStep(
        rule_or_node_id=root_id, operation="eligibility",
        inputs=[step.rule_or_node_id for step in restrictions], result=result,
        evidence_subject_ids=sorted(missing | conflicts), source_ids=sources,
    ))
    return EligibilityReport(
        subject_id=subject_id, status=statuses[result],
        reason_codes=reasons or ["requirements_satisfied"],
        missing_prerequisites=sorted(missing), conflicts=sorted(conflicts),
        proof_trace=trace, source_ids=sources,
    )
