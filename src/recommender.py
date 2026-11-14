"""Rank individually feasible subjects using evidence from the target year."""

from __future__ import annotations

import re

from .constraints import evaluate_eligibility, target_academic_term
from .models import (
    Assessment,
    AssessmentPreferences,
    EligibilityStatus,
    OfferingStatus,
    Recommendation,
    StudentProfile,
    SubjectContent,
)
from .repository import lookup_key, open_repository


WEIGHTS = {"interests": 0.60, "assessment": 0.25, "programme": 0.15}
FINAL_EXAM_PATTERN = re.compile(
    r"\bfinal (?:(?:closed book|open book|in person|online|oral|practical|take home|written) )*"
    r"exam(?:ination)?s?\b"
)


def normalize_interest(value: str) -> str:
    return re.sub(r"[-\s]+", "_", value.strip().casefold())


def interest_match(content: SubjectContent | None, interests: set[str]) -> tuple[float, str]:
    if content is None or not content.topic_tags:
        return 0, "Interest match unknown: verified syllabus tags are unavailable."
    if not interests:
        return 0, "No interests selected."
    matches = sorted(interests.intersection(content.topic_tags))
    if not matches:
        return 0, "No selected interests match the recorded syllabus tags."
    return len(matches) / len(interests), f"Matched interests: {', '.join(matches)}."


def _assessment_match(
    assessment: Assessment | None, preferences: AssessmentPreferences,
) -> tuple[float, str]:
    if assessment is None:
        return 0, "Assessment match unknown: verified assessment data are unavailable."
    component_types = [
        re.sub(r"[^a-z0-9]+", " ", component.type.casefold()).strip()
        for component in assessment.components if component.weight_pct > 0
    ]
    matches = []
    reasons = []
    if preferences.prefer_project_based:
        has_project = any(re.search(r"\bprojects?\b", name) for name in component_types)
        matches.append(has_project)
        reasons.append("a project component is listed" if has_project else "no project component is listed")
    if preferences.avoid_final_exam:
        has_exam = any(
            name in {"exam", "examination"} or FINAL_EXAM_PATTERN.search(name)
            for name in component_types
        )
        matches.append(not has_exam)
        reasons.append("an exam component is listed" if has_exam else "no final exam component is listed")
    if not matches:
        return 0, "No assessment preferences selected."
    return sum(matches) / len(matches), f"Recorded assessment: {', '.join(reasons)}."


def recommend_subjects(profile: StudentProfile, limit: int = 5) -> list[Recommendation]:
    return recommendation_lists(profile, limit)[0]


def recommendation_lists(
    profile: StudentProfile, limit: int = 5,
) -> tuple[list[Recommendation], list[Recommendation]]:
    """Return ranked recommendations and a separate list to verify, each up to limit."""
    year, semester = target_academic_term(profile)
    if limit <= 0:
        return [], []
    completed = set(profile.completed_subject_ids)
    individual_profile = profile.model_copy(update={"selected_subject_ids": []})
    interests = {normalize_interest(tag) for tag in profile.interests} - {""}
    ranked: list[Recommendation] = []
    pending: list[Recommendation] = []

    with open_repository() as repository:
        programme = repository.programme_rule(profile.programme_id, profile.intake_year)
        relevant = programme.requirements.get("relevant_subject_ids") if programme else None
        if not isinstance(relevant, list) or not all(
            isinstance(subject_id, str) and subject_id.strip() for subject_id in relevant
        ):
            relevant = None

        for version in repository.versions(year):
            subject_id = version.subject_id
            if subject_id in completed:
                continue
            offering = repository.verified_offering(subject_id, year, semester)
            offering_status = offering.status if offering else OfferingStatus.UNKNOWN
            if offering_status == OfferingStatus.NOT_OFFERED:
                continue
            eligibility = evaluate_eligibility(repository, subject_id, year, individual_profile)
            if eligibility.status == EligibilityStatus.INELIGIBLE:
                continue

            view = repository.get_subject(subject_id, year)
            verified = version.verification_status == "verified"
            content = view.content if verified else None
            assessment = view.assessment if verified else None
            interest_score, interest_reason = interest_match(content, interests)
            assessment_score, assessment_reason = _assessment_match(assessment, profile.assessment_preferences)
            programme_score = float(relevant is not None and subject_id in relevant)
            if relevant is None:
                programme_reason = "Programme relevance unknown: no verified relevance list for this programme and intake."
            elif programme_score:
                programme_reason = "Listed as relevant by the verified programme rule."
            else:
                programme_reason = "Absent from the verified programme relevance list."

            evidence = [
                (interest_reason, content.source_ids if content and interests else []),
                (assessment_reason, assessment.source_ids if assessment and (
                    profile.assessment_preferences.prefer_project_based
                    or profile.assessment_preferences.avoid_final_exam
                ) else []),
                (programme_reason, programme.source_ids if programme and relevant is not None else []),
                (
                    f"Listed for {year}-{semester} (tentative)."
                    if offering_status == OfferingStatus.OFFERED
                    else f"Offering status unknown for {year}-{semester}.",
                    offering.source_ids if offering else [],
                ),
            ]
            if eligibility.status == EligibilityStatus.UNKNOWN:
                evidence.append(("Subject eligibility unknown.", eligibility.source_ids))

            breakdown = {
                key: round(WEIGHTS[key] * score, 6)
                for key, score in (
                    ("interests", interest_score), ("assessment", assessment_score),
                    ("programme", programme_score),
                )
            }
            recommendation = Recommendation(
                subject_id=subject_id, code=version.code, eligibility=eligibility.status,
                offering_status=offering_status, score=round(sum(breakdown.values()), 6),
                score_breakdown=breakdown,
                reasons=[f"{reason} [{', '.join(ids)}]" if ids else reason for reason, ids in evidence],
                source_ids=list(dict.fromkeys([
                    *eligibility.source_ids, *(source for _, ids in evidence for source in ids),
                ])),
            )
            if eligibility.status == EligibilityStatus.ELIGIBLE and offering_status == OfferingStatus.OFFERED:
                ranked.append(recommendation)
            else:
                pending.append(recommendation)

    ranked.sort(key=lambda item: (-item.score, lookup_key(item.code), item.subject_id))
    pending.sort(key=lambda item: (lookup_key(item.code), item.subject_id))
    return ranked[:limit], pending[:limit]
