"""Validate semester plans and preview changes to a student profile."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from .constraints import evaluate_eligibility, target_academic_term
from .graph import get_prerequisite_graph
from .models import (
    EligibilityDelta,
    EligibilityStatus,
    GraphDelta,
    OfferingStatus,
    PlanReport,
    ProfileChange,
    RecommendationDelta,
    SetAssessmentPreferences,
    SetCreditCap,
    SetInterests,
    SimulationResult,
    StudentProfile,
    SubjectListChange,
)
from .recommender import recommend_subjects
from .repository import open_repository


def validate_plan(profile: StudentProfile) -> PlanReport:
    year, semester = target_academic_term(profile)
    selected = Counter(profile.selected_subject_ids)
    completed = set(profile.completed_subject_ids)
    violations = []
    warnings = []
    reports = []
    source_ids = []
    known_credits = Decimal(0)
    credits_missing = False

    with open_repository() as repository:
        versions = {version.subject_id: version for version in repository.versions(year)}
        labels = repository.subject_labels(year)
        for subject_id, count in selected.items():
            label = labels.get(subject_id, subject_id)
            if count > 1:
                violations.append(f"{label} appears {count} times in the plan.")
            if subject_id in completed:
                violations.append(f"{label} is already completed.")

            version = versions.get(subject_id)
            if version is None or version.credits is None or version.verification_status != "verified":
                credits_missing = True
                warnings.append(f"{label} has no verified credit value for {year}.")
            else:
                known_credits += Decimal(str(version.credits))

            offering = repository.verified_offering(subject_id, year, semester)
            if offering is not None:
                source_ids.extend(offering.source_ids)
            if offering is None or offering.status == OfferingStatus.UNKNOWN:
                warnings.append(f"{label} has unknown offering status for {year}-{semester}.")
            elif offering.status == OfferingStatus.NOT_OFFERED:
                sources = ", ".join(offering.source_ids)
                violations.append(f"{label} is recorded as not offered for {year}-{semester}. [{sources}]")

            report = evaluate_eligibility(repository, subject_id, year, profile)
            reports.append(report)
            source_ids.extend(report.source_ids)
            if report.status == EligibilityStatus.INELIGIBLE:
                if "exclusion_conflict" in report.reason_codes:
                    conflicts = ", ".join(labels.get(item, item) for item in report.conflicts)
                    detail = f" with {conflicts}" if conflicts else ""
                    violations.append(f"{label} has an exclusion conflict{detail}.")
                if "prerequisite_missing" in report.reason_codes:
                    violations.append(f"{label} has unmet prerequisite requirements.")
            elif report.status == EligibilityStatus.UNKNOWN:
                warnings.append(f"{label} has unknown subject eligibility.")

    credit_cap = Decimal(str(profile.max_credits))
    if known_credits > credit_cap:
        credit_label = "Known credits" if credits_missing else "Total credits"
        violations.append(f"{credit_label} ({known_credits:g}) exceed the credit cap ({credit_cap:g}).")

    return PlanReport(
        selected_subject_ids=profile.selected_subject_ids,
        total_credits=None if credits_missing else float(known_credits),
        credit_cap=profile.max_credits,
        status="invalid" if violations else "unknown" if warnings else "valid",
        violations=violations,
        warnings=warnings,
        per_subject_reports=reports,
        source_ids=list(dict.fromkeys(source_ids)),
    )


def simulate_profile_change(
    profile: StudentProfile, change: ProfileChange, *, graph_subject_id: str | None = None,
) -> SimulationResult:
    """Preview the change, with an optional subject for the graph comparison."""
    updated = profile.model_copy(deep=True)
    payload = change.root
    match payload:
        case SubjectListChange(type=kind, subject_id=subject_id):
            field = "completed_subject_ids" if "completed" in kind else "selected_subject_ids"
            ids = getattr(updated, field)
            if kind.startswith("remove_"):
                setattr(updated, field, [item for item in ids if item != subject_id])
            elif subject_id not in ids:
                ids.append(subject_id)
        case SetInterests(interests=interests):
            updated.interests = interests.copy()
        case SetAssessmentPreferences(assessment_preferences=preferences):
            updated.assessment_preferences = preferences.model_copy(deep=True)
        case SetCreditCap(max_credits=cap):
            updated.max_credits = cap

    year, _ = target_academic_term(profile)
    eligibility_deltas = []
    with open_repository() as repository:
        subject_ids = {version.subject_id for version in repository.versions(year)}
        subject_ids.update(profile.selected_subject_ids, updated.selected_subject_ids)
        for subject_id in sorted(subject_ids):
            before = evaluate_eligibility(repository, subject_id, year, profile).status
            after = evaluate_eligibility(repository, subject_id, year, updated).status
            if before != after:
                eligibility_deltas.append(EligibilityDelta(subject_id=subject_id, before=before, after=after))

    before_ranked = {
        item.subject_id: (rank, item) for rank, item in enumerate(recommend_subjects(profile), start=1)
    }
    after_ranked = {
        item.subject_id: (rank, item) for rank, item in enumerate(recommend_subjects(updated), start=1)
    }
    recommendation_deltas = []
    for subject_id in dict.fromkeys([*before_ranked, *after_ranked]):
        before_rank, before_item = before_ranked.get(subject_id, (None, None))
        after_rank, after_item = after_ranked.get(subject_id, (None, None))
        if (before_rank, before_item) != (after_rank, after_item):
            recommendation_deltas.append(RecommendationDelta(
                subject_id=subject_id, before=before_item, after=after_item,
                before_rank=before_rank, after_rank=after_rank,
            ))
    graph_deltas = None
    if graph_subject_id is not None:
        graph_deltas = [GraphDelta(
            subject_id=graph_subject_id,
            before=get_prerequisite_graph(graph_subject_id, profile),
            after=get_prerequisite_graph(graph_subject_id, updated),
        )]

    return SimulationResult(
        updated_profile=updated,
        eligibility_deltas=eligibility_deltas,
        recommendation_deltas=recommendation_deltas,
        plan_report=validate_plan(updated),
        graph_deltas=graph_deltas,
    )
