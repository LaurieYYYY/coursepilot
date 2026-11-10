"""Validate an editable semester plan against the versioned subject records."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from .constraints import evaluate_eligibility, target_academic_term
from .models import EligibilityStatus, OfferingStatus, PlanReport, StudentProfile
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
