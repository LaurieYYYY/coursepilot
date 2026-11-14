"""Resolve course identities and report exact academic-year coverage."""

from __future__ import annotations

from .models import ResolvedSubject, Subject, SubjectAlias, SubjectIdentityMatch, SubjectVersion
from .repository import (
    Repository,
    SubjectVersionNotFoundError,
    lookup_key,
    open_repository,
    validate_academic_year,
)


def resolve_subject(query: str, academic_year: str) -> list[ResolvedSubject]:
    year = validate_academic_year(academic_year)
    with open_repository() as repository:
        return resolve_in_repository(repository, query, year)


def resolve_in_repository(
    repository: Repository, query: str, year: str
) -> list[ResolvedSubject]:
    """Compatibility interface for callers that require a version."""
    matches = resolve_identity_in_repository(repository, query, year)
    versioned = [match for match in matches if match.coverage == "version_available"]
    if versioned:
        return [
            ResolvedSubject.model_validate(match.model_dump(exclude={"coverage", "title"}))
            for match in versioned
        ]
    known = [match for match in matches if match.match_type != "reference_code"]
    if known:
        sources = list(dict.fromkeys(source for match in known for source in match.source_ids))
        raise SubjectVersionNotFoundError(query, year, [match.subject_id for match in known], sources)
    return []


def resolve_subject_identity(query: str, academic_year: str) -> list[SubjectIdentityMatch]:
    """Resolve stable identities with coverage. An empty list means no match."""
    year = validate_academic_year(academic_year)
    with open_repository() as repository:
        return resolve_identity_in_repository(repository, query, year)


def resolve_identity_in_repository(
    repository: Repository, query: str, year: str
) -> list[SubjectIdentityMatch]:
    key = lookup_key(query)
    if not key:
        return []

    code_history = repository.versions_by_code(query)
    for version in code_history:
        if version.academic_year == year:
            return [_version_match(version, version.code, "code")]

    subjects = {subject.subject_id: subject for subject in repository.subjects()}
    versions = {version.subject_id: version for version in repository.versions(year)}
    aliases = repository.previous_codes(query, year)
    if aliases:
        by_subject: dict[str, list[SubjectAlias]] = {}
        for alias in aliases:
            by_subject.setdefault(alias.to_subject_id, []).append(alias)
        matches = []
        for subject_id, mappings in by_subject.items():
            value = mappings[0].from_code
            sources = [source for mapping in mappings for source in mapping.source_ids]
            if version := versions.get(subject_id):
                matches.append(_version_match(version, value, "previous_code", sources))
            else:
                matches.append(_missing_match(
                    repository, subjects[subject_id], year, value, "previous_code", sources,
                ))
        return _mark_ambiguity(matches)

    reference_matches = {
        subject.subject_id: _missing_match(repository, subject, year, subject.reference_code, "reference_code", [])
        for subject in subjects.values()
        if subject.subject_id not in versions
        and subject.reference_code and lookup_key(subject.reference_code) == key
    }
    if reference_matches:
        # A reference code and a historical code can identify different subjects.
        history_matches = _historical_matches(repository, subjects, versions, code_history, year, query)
        return _mark_ambiguity(list((reference_matches | history_matches).values()))

    exact = {}
    partial = []
    for version in versions.values():
        names = (version.title, subjects[version.subject_id].canonical_title)
        exact_title = next((title for title in names if key == lookup_key(title)), None)
        if exact_title:
            exact[version.subject_id] = _version_match(version, exact_title, "title")
            continue
        partial_title = next((title for title in names if key in lookup_key(title)), None)
        if partial_title:
            partial.append(_version_match(version, partial_title, "title"))
    title_history = [version for version in repository.versions() if key == lookup_key(version.title)]
    exact.update(_historical_matches(repository, subjects, versions, code_history + title_history, year, query))
    for subject_id, subject in subjects.items():
        if subject_id not in versions and subject_id not in exact and key == lookup_key(subject.canonical_title):
            exact[subject_id] = _missing_match(
                repository, subject, year, subject.canonical_title, "title", [],
            )
    return _mark_ambiguity(list(exact.values()) or partial)


def _historical_matches(
    repository: Repository, subjects: dict[str, Subject], versions: dict[str, SubjectVersion],
    history: list[SubjectVersion], year: str, query: str,
) -> dict[str, SubjectIdentityMatch]:
    by_subject: dict[str, list[SubjectVersion]] = {}
    for version in history:
        if version.subject_id not in versions:
            by_subject.setdefault(version.subject_id, []).append(version)
    return {
        subject_id: _missing_match(
            repository, subjects[subject_id], year, query,
            "code" if lookup_key(query) == lookup_key(records[0].code) else "title",
            [source for version in records for source in version.source_ids],
            display_code=records[0].code,
        )
        for subject_id, records in by_subject.items()
    }


def resolve_conversation_target(
    repository: Repository, target: SubjectIdentityMatch, query: str, year: str,
) -> SubjectIdentityMatch:
    """Keep the resolved identity when a follow-up switches academic years."""
    for match in resolve_identity_in_repository(repository, query, year):
        if match.subject_id == target.subject_id:
            return match.model_copy(update={"is_ambiguous": False})
    for version in repository.versions(year):
        if version.subject_id == target.subject_id:
            return _version_match(version, version.code, "code")
    subject = next(subject for subject in repository.subjects() if subject.subject_id == target.subject_id)
    return _missing_match(
        repository, subject, year, query, target.match_type, target.source_ids, display_code=target.display_code,
    )


def _version_match(
    version: SubjectVersion, value: str, match_type: str, mapping_sources: list[str] | None = None,
) -> SubjectIdentityMatch:
    return SubjectIdentityMatch(
        subject_id=version.subject_id,
        matched_value=value,
        match_type=match_type,
        display_code=version.code,
        title=version.title,
        academic_year=version.academic_year,
        is_ambiguous=False,
        coverage="version_available",
        source_ids=list(dict.fromkeys([*(mapping_sources or []), *version.source_ids])),
    )


def _missing_match(
    repository: Repository, subject: Subject, year: str, value: str, match_type: str,
    sources: list[str], *, display_code: str | None = None,
) -> SubjectIdentityMatch:
    coverage = repository.subject_coverage(subject.subject_id, year)
    if coverage == "rule_reference_only" or match_type == "reference_code":
        sources = [*sources, *repository.rule_reference_sources(subject.subject_id)]
    return SubjectIdentityMatch(
        subject_id=subject.subject_id,
        matched_value=value,
        match_type=match_type,
        display_code=display_code or subject.reference_code or value,
        title=subject.canonical_title,
        academic_year=year,
        is_ambiguous=False,
        coverage=coverage,
        source_ids=list(dict.fromkeys(sources)),
    )


def _mark_ambiguity(matches: list[SubjectIdentityMatch]) -> list[SubjectIdentityMatch]:
    if len(matches) > 1:
        for match in matches:
            match.is_ambiguous = True
    return matches
