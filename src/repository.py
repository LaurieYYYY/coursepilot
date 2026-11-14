"""Read-only access to the versioned academic knowledge base."""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal, TypeVar

from .models import (
    Assessment,
    ContractModel,
    Offering,
    ProgrammeRule,
    SourceRef,
    Subject,
    SubjectAlias,
    SubjectContent,
    SubjectCoverage,
    SubjectRule,
    SubjectVersion,
    SubjectView,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data/generated/studymate.sqlite3"
ACADEMIC_YEAR_PATTERN = r"[0-9]{4}/[0-9]{2}"

Record = TypeVar("Record", bound=ContractModel)


def lookup_key(value: str) -> str:
    return " ".join(value.casefold().split())


def validate_academic_year(year: str) -> str:
    year = year.strip()
    if not re.fullmatch(ACADEMIC_YEAR_PATTERN, year) or (int(year[:4]) + 1) % 100 != int(year[5:]):
        raise ValueError(f"invalid academic year {year!r}; expected consecutive years in YYYY/YY format")
    return year


class SubjectVersionNotFoundError(LookupError):
    """A known subject has no record for the requested academic year."""

    def __init__(
        self, query: str, academic_year: str, subject_ids: list[str], source_ids: list[str]
    ) -> None:
        self.query = query
        self.academic_year = academic_year
        self.subject_ids = subject_ids
        self.source_ids = source_ids
        super().__init__(f"{query!r}: no subject version for {academic_year} in this database")


class Repository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.has_subject_contents = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'subject_contents'"
        ).fetchone() is not None

    def _records(self, model: type[Record], sql: str, *params: str) -> list[Record]:
        return [model.model_validate_json(row[0]) for row in self.connection.execute(sql, params)]

    def versions_by_code(self, code: str) -> list[SubjectVersion]:
        return self._records(
            SubjectVersion,
            "SELECT record FROM subject_versions WHERE code_key = ? ORDER BY academic_year, subject_id",
            lookup_key(code),
        )

    def previous_codes(self, code: str, academic_year: str) -> list[SubjectAlias]:
        return self._records(
            SubjectAlias,
            """SELECT record FROM subject_aliases
               WHERE from_code_key = ? AND relation_type = 'previous_code'
                 AND verified = 1 AND effective_year <= ?
               ORDER BY to_subject_id, effective_year""",
            lookup_key(code), academic_year,
        )

    def known_code_keys(self) -> set[str]:
        rows = self.connection.execute(
            "SELECT code_key FROM subject_versions UNION SELECT from_code_key FROM subject_aliases"
        )
        return {row[0] for row in rows} | {
            lookup_key(subject.reference_code) for subject in self.subjects() if subject.reference_code
        }

    def subjects(self) -> list[Subject]:
        return self._records(Subject, "SELECT record FROM subjects ORDER BY subject_id")

    def subject_coverage(self, subject_id: str, academic_year: str) -> SubjectCoverage | Literal["unknown"]:
        row = self.connection.execute(
            """SELECT EXISTS(SELECT 1 FROM subject_versions AS v
                             WHERE v.subject_id = s.subject_id AND v.academic_year = ?),
                      EXISTS(SELECT 1 FROM subject_versions AS v WHERE v.subject_id = s.subject_id),
                      json_extract(s.record, '$.reference_code')
               FROM subjects AS s WHERE s.subject_id = ?""",
            (academic_year, subject_id),
        ).fetchone()
        if row is None:
            return "unknown"
        exact, any_version, reference_code = row
        if exact:
            return "version_available"
        if reference_code and not any_version:
            return "rule_reference_only"
        return "version_missing"

    def rule_reference_sources(self, subject_id: str) -> list[str]:
        rules = self._records(
            SubjectRule,
            """SELECT rule.record FROM subject_rules AS rule
               WHERE json_extract(rule.record, '$.verified') = 1
                 AND EXISTS(SELECT 1 FROM json_tree(rule.record)
                            WHERE key = 'course' AND value = ?)
               ORDER BY rule.academic_year, rule.subject_id""",
            subject_id,
        )
        return list(dict.fromkeys(source_id for rule in rules for source_id in rule.source_ids))

    def versions(self, academic_year: str | None = None) -> list[SubjectVersion]:
        if academic_year is None:
            return self._records(
                SubjectVersion, "SELECT record FROM subject_versions ORDER BY subject_id, academic_year"
            )
        return self._records(
            SubjectVersion,
            "SELECT record FROM subject_versions WHERE academic_year = ? ORDER BY subject_id",
            academic_year,
        )

    def subject_labels(self, academic_year: str) -> dict[str, str]:
        """Prefer the exact year's code and title, or the canonical subject name."""
        labels = {
            subject.subject_id: (
                f"{subject.reference_code} — {subject.canonical_title}"
                if subject.reference_code else subject.canonical_title
            )
            for subject in self.subjects()
        }
        labels.update({
            version.subject_id: f"{version.code} — {version.title}"
            for version in self.versions(academic_year)
        })
        return labels

    def get_subject(self, subject_id: str, academic_year: str) -> SubjectView:
        key = (subject_id, academic_year)
        versions = self._records(
            SubjectVersion,
            "SELECT record FROM subject_versions WHERE subject_id = ? AND academic_year = ?",
            *key,
        )
        if not versions:
            if self.subject_coverage(subject_id, academic_year) == "unknown":
                raise KeyError(f"Unknown subject ID {subject_id!r}")
            raise SubjectVersionNotFoundError(subject_id, academic_year, [subject_id], [])

        version, = versions
        assessments = self._records(
            Assessment,
            "SELECT record FROM assessments WHERE subject_id = ? AND academic_year = ?",
            *key,
        )
        rules = self._records(
            SubjectRule,
            "SELECT record FROM subject_rules WHERE subject_id = ? AND academic_year = ?",
            *key,
        )
        contents = self._records(
            SubjectContent,
            "SELECT record FROM subject_contents WHERE subject_id = ? AND academic_year = ?",
            *key,
        ) if self.has_subject_contents else []
        source_ids = dict.fromkeys(
            source_id for record in [version, *assessments, *rules, *contents]
            for source_id in record.source_ids
        )
        return SubjectView(
            version=version,
            assessment=next(iter(assessments), None),
            rules=next(iter(rules), None),
            content=next(iter(contents), None),
            source_ids=list(source_ids),
        )

    def offerings(self, subject_id: str, academic_year: str) -> list[Offering]:
        return self._records(
            Offering,
            """SELECT record FROM offerings WHERE subject_id = ? AND academic_year = ?
               ORDER BY semester""",
            subject_id, academic_year,
        )

    def verified_offering(self, subject_id: str, academic_year: str, semester: str) -> Offering | None:
        records = self._records(
            Offering,
            "SELECT record FROM offerings WHERE subject_id = ? AND academic_year = ? AND semester = ?",
            subject_id, academic_year, semester,
        )
        return next((record for record in records if record.verified), None)

    def programme_rule(self, programme_id: str, intake_year: str) -> ProgrammeRule | None:
        records = self._records(
            ProgrammeRule,
            "SELECT record FROM programme_rules WHERE programme_id = ? AND intake_year = ?",
            programme_id, intake_year,
        )
        return next((record for record in records if record.verified), None)

    def topic_tags(self, academic_year: str) -> list[str]:
        if not self.has_subject_contents:
            return []
        rows = self.connection.execute(
            """SELECT DISTINCT tag.value FROM subject_contents AS content
               JOIN subject_versions AS version USING (subject_id, academic_year)
               JOIN json_each(content.record, '$.topic_tags') AS tag
               WHERE content.academic_year = ?
                 AND json_extract(version.record, '$.verification_status') = 'verified'
               ORDER BY tag.value""",
            (academic_year,),
        )
        return [row[0] for row in rows]

    def get_source_ref(self, source_id: str) -> SourceRef:
        sources = self._records(
            SourceRef, "SELECT record FROM source_refs WHERE source_id = ?", source_id
        )
        if not sources:
            raise KeyError(f"Unknown source ID {source_id!r}")
        return sources[0]


@contextmanager
def open_repository(path: Path | None = None) -> Iterator[Repository]:
    database = path or Path(os.environ.get("STUDYMATE_DB_PATH") or DEFAULT_DB_PATH)
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        connection.execute("BEGIN")
        yield Repository(connection)


def get_subject(subject_id: str, academic_year: str) -> SubjectView:
    year = validate_academic_year(academic_year)
    with open_repository() as repository:
        return repository.get_subject(subject_id.strip(), year)
