"""Resolve course identity against an exact academic-year snapshot."""

from __future__ import annotations

from .models import ResolvedSubject, SubjectAlias, SubjectVersion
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
    key = lookup_key(query)
    if not key:
        return []

    code_history = repository.versions_by_code(query)
    for version in code_history:
        if version.academic_year == year:
            return [match(version, version.code, "code", False)]

    versions = {version.subject_id: version for version in repository.versions(year)}
    aliases = repository.previous_codes(query, year)
    if aliases:
        by_subject: dict[str, list[SubjectAlias]] = {}
        for alias in aliases:
            by_subject.setdefault(alias.to_subject_id, []).append(alias)
        candidates = []
        for subject_id, mappings in by_subject.items():
            if subject_id in versions:
                candidates.append(match(
                    versions[subject_id], mappings[0].from_code, "previous_code", len(by_subject) > 1,
                    [source for mapping in mappings for source in mapping.source_ids],
                ))
        if candidates:
            return candidates
        sources = list(dict.fromkeys(source for alias in aliases for source in alias.source_ids))
        raise SubjectVersionNotFoundError(query, year, list(by_subject), sources)

    titles = {subject.subject_id: subject.canonical_title for subject in repository.subjects()}
    exact = []
    partial = []
    for version in versions.values():
        names = (version.title, titles[version.subject_id])
        exact_title = next((title for title in names if key == lookup_key(title)), None)
        if exact_title:
            exact.append((version, exact_title))
            continue
        partial_title = next((title for title in names if key in lookup_key(title)), None)
        if partial_title:
            partial.append((version, partial_title))
    title_matches = exact or partial
    if title_matches:
        return [
            match(version, title, "title", len(title_matches) > 1) for version, title in title_matches
        ]

    missing = [version for version in code_history if version.subject_id not in versions]
    missing.extend(
        version for version in repository.versions()
        if version.subject_id not in versions and key == lookup_key(version.title)
    )
    missing_ids = dict.fromkeys(version.subject_id for version in missing)
    missing_ids.update(
        dict.fromkeys(subject_id for subject_id, title in titles.items()
                      if subject_id not in versions and key == lookup_key(title))
    )
    if missing_ids:
        sources = list(dict.fromkeys(source for version in missing for source in version.source_ids))
        raise SubjectVersionNotFoundError(query, year, list(missing_ids), sources)
    return []


def match(
    version: SubjectVersion,
    value: str,
    match_type: str,
    ambiguous: bool,
    mapping_sources: list[str] | None = None,
) -> ResolvedSubject:
    return ResolvedSubject(
        subject_id=version.subject_id,
        matched_value=value,
        match_type=match_type,
        display_code=version.code,
        academic_year=version.academic_year,
        is_ambiguous=ambiguous,
        source_ids=list(dict.fromkeys([*(mapping_sources or []), *version.source_ids])),
    )
