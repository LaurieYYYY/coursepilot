"""Keyword retrieval over sourced facts for one explicit academic year."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

from .models import (
    AllExpr, AnyExpr, CourseExpr, EvidenceBundle, EvidenceSnippet, OfferingStatus, RuleExpr,
)
from .repository import (
    ACADEMIC_YEAR_PATTERN,
    Repository,
    SubjectVersionNotFoundError,
    lookup_key,
    open_repository,
    validate_academic_year,
)
from .resolver import resolve_in_repository

YEAR_MENTION = re.compile(rf"(?<!\d){ACADEMIC_YEAR_PATTERN}(?!\d)")
SEMESTER_MENTION = re.compile(
    r"\b(?:s(?:em(?:esters?)?)?\.?\s*"
    r"(?P<numbers>[0-9]+\b(?:(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+|\s*&\s*)[0-9]+\b)*)"
    r"|(?P<ordinal>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|[0-9]+(?:st|nd|rd|th))"
    r"\s+semester\b|summer(?:\s+term)?\b)",
    re.IGNORECASE,
)
ORDINAL_SEMESTERS = {"first": "S1", "1st": "S1", "second": "S2", "2nd": "S2", "third": "S3", "3rd": "S3"}
COURSE_CODE = re.compile(r"(?<![a-z0-9])[a-z]{2,}[0-9][a-z0-9]{2,}(?![a-z0-9])")
WORDS = re.compile(r"[^\W_]+(?:[-_][^\W_]+)*")
TOPIC_WORDS = {
    "subject": {"credit", "credits", "department", "title"},
    "assessment": {"assessment", "assessments", "exam", "examination", "weight", "weights"},
    "content": {"summary", "syllabus", "synopsis", "topic", "topics"},
    "prerequisite": {"prerequisite", "prerequisites"},
    "exclusion": {"exclusion", "exclusions"},
    "corequisite": {"corequisite", "corequisites", "co-requisite", "co-requisites"},
    "offering": {"availability", "available", "offering", "offerings", "offered", "semester"},
}
QUESTION_WORDS = set(
    "a an and are can course do does for how i in is of or please tell me the to what when which with".split()
)


def mentioned_semesters(question: str) -> list[str]:
    """Return semester mentions, retaining unsupported values for validation."""
    semesters = []
    for mention in SEMESTER_MENTION.finditer(question):
        if numbers := mention["numbers"]:
            semesters.extend(f"S{number}" for number in re.findall(r"[0-9]+", numbers))
        elif ordinal := mention["ordinal"]:
            semesters.append(ORDINAL_SEMESTERS.get(ordinal.casefold(), ordinal))
        else:
            semesters.append("S3")
    return list(dict.fromkeys(semesters))


def display_rule(expression: RuleExpr, labels: dict[str, str]) -> dict:
    if isinstance(expression, CourseExpr):
        return {"course": labels.get(expression.course, expression.course)}
    if isinstance(expression, AllExpr):
        return {"all": [display_rule(child, labels) for child in expression.all]}
    if isinstance(expression, AnyExpr):
        return {"any": [display_rule(child, labels) for child in expression.any]}
    return expression.model_dump()


def subject_evidence(
    repository: Repository, subject_id: str, year: str, semesters: set[str],
    labels: dict[str, str],
) -> Iterator[tuple[str, EvidenceSnippet]]:
    view = repository.get_subject(subject_id, year)
    version = view.version
    label = f"{version.code} {version.title} ({year})"
    department = version.offering_department or "unknown"
    credits = "unknown" if version.credits is None else f"{version.credits:g}"
    yield "subject", EvidenceSnippet(
        text=f"{label}: {credits} credits, department {department} ({version.verification_status}).",
        source_ids=version.source_ids,
    )
    if view.assessment is not None:
        components = ", ".join(
            f"{part.type} {part.weight_pct:g}%" for part in view.assessment.components
        )
        yield "assessment", EvidenceSnippet(
            text=f"{label}: assessment — {components}.", source_ids=view.assessment.source_ids
        )
    if view.content is not None:
        tags = ", ".join(view.content.topic_tags)
        yield "content", EvidenceSnippet(
            text=f"{label}: {view.content.summary_en} Topics: {tags}.",
            source_ids=view.content.source_ids,
        )
    if view.rules is not None:
        for kind in ("prerequisite", "exclusion", "corequisite"):
            expression = getattr(view.rules, f"{kind}_expr")
            value = "unknown"
            if view.rules.verified and expression is not None:
                value = json.dumps(display_rule(expression, labels), ensure_ascii=False, separators=(",", ":"))
            yield kind, EvidenceSnippet(
                text=f"{label}: {kind} — {value}.", source_ids=view.rules.source_ids
            )
    for offering in repository.offerings(subject_id, year):
        if semesters and offering.semester not in semesters:
            continue
        verification = "verified" if offering.verified else "unverified"
        if offering.status == OfferingStatus.OFFERED:
            verification += "; schedule subject to change"
        yield "offering", EvidenceSnippet(
            text=f"{label}: {offering.semester} offering listing — {offering.status.value} ({verification}).",
            source_ids=offering.source_ids,
        )


def search_knowledge(question: str, subject_ids: list[str] | None) -> EvidenceBundle:
    years = set(YEAR_MENTION.findall(question))
    if len(years) != 1:
        raise ValueError("question must specify exactly one academic year in YYYY/YY format")
    year = validate_academic_year(years.pop())
    query = lookup_key(YEAR_MENTION.sub(" ", question))
    semesters = set(mentioned_semesters(query))
    words = set(WORDS.findall(SEMESTER_MENTION.sub(" ", query)))
    topics = {kind for kind, keywords in TOPIC_WORDS.items() if words & keywords}
    if semesters and not topics:
        topics.add("offering")
    terms = words - QUESTION_WORDS
    if "offering" in topics:
        terms.add("offering")

    with open_repository() as repository:
        focused_ids = None if subject_ids is None else dict.fromkeys(subject_ids)
        codes = set(COURSE_CODE.findall(query)) | (words & repository.known_code_keys())
        if codes:
            matched_ids: dict[str, None] = {}
            for code in sorted(codes):
                try:
                    matches = resolve_in_repository(repository, code, year)
                except SubjectVersionNotFoundError:
                    continue
                for match in matches:
                    if match.match_type in {"code", "previous_code"}:
                        matched_ids[match.subject_id] = None
            focused_ids = matched_ids if focused_ids is None else {
                subject_id: None for subject_id in focused_ids if subject_id in matched_ids
            }
        if focused_ids is None:
            title_ids = {
                version.subject_id
                for version in repository.versions(year)
                if lookup_key(version.title)
                and re.search(rf"(?<!\w){re.escape(lookup_key(version.title))}(?!\w)", query)
            }
            if title_ids:
                focused_ids = dict.fromkeys(sorted(title_ids))

        ids = focused_ids if focused_ids is not None else [
            version.subject_id for version in repository.versions(year)
        ]
        snippets = []
        labels = repository.subject_labels(year)
        for subject_id in ids:
            for kind, snippet in subject_evidence(repository, subject_id, year, semesters, labels):
                if topics and kind not in topics:
                    continue
                if focused_ids is not None or terms.intersection(WORDS.findall(lookup_key(snippet.text))):
                    snippets.append(snippet)
    return EvidenceBundle(snippets=snippets)
