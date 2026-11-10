"""Rebuild StudyMate's SQLite database from validated JSON collections."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.models import (
    AllExpr,
    Assessment,
    AnyExpr,
    ContractModel,
    CourseExpr,
    Offering,
    ProgrammeRule,
    RuleExpr,
    SourceRef,
    Subject,
    SubjectAlias,
    SubjectContent,
    SubjectRule,
    SubjectVersion,
    SyntheticFixture,
    UnverifiedConditionExpr,
)
from src.repository import DEFAULT_DB_PATH, PROJECT_ROOT, lookup_key, validate_academic_year

SCHEMA = """
CREATE TABLE subjects (
    subject_id TEXT PRIMARY KEY, record TEXT NOT NULL
);
CREATE TABLE source_refs (
    source_id TEXT PRIMARY KEY, record TEXT NOT NULL
);
CREATE TABLE subject_versions (
    subject_id TEXT REFERENCES subjects, academic_year TEXT, code_key TEXT, record TEXT NOT NULL,
    PRIMARY KEY (subject_id, academic_year), UNIQUE (academic_year, code_key)
);
CREATE INDEX versions_by_code ON subject_versions (code_key);
CREATE TABLE subject_contents (
    subject_id TEXT, academic_year TEXT, record TEXT NOT NULL,
    PRIMARY KEY (subject_id, academic_year),
    FOREIGN KEY (subject_id, academic_year) REFERENCES subject_versions
);
CREATE TABLE subject_aliases (
    from_code_key TEXT, to_subject_id TEXT REFERENCES subjects, relation_type TEXT,
    effective_year TEXT, verified INTEGER, record TEXT NOT NULL,
    PRIMARY KEY (from_code_key, to_subject_id, relation_type, effective_year)
);
CREATE TABLE subject_rules (
    subject_id TEXT, academic_year TEXT, record TEXT NOT NULL,
    PRIMARY KEY (subject_id, academic_year),
    FOREIGN KEY (subject_id, academic_year) REFERENCES subject_versions
);
CREATE TABLE assessments (
    subject_id TEXT, academic_year TEXT, record TEXT NOT NULL,
    PRIMARY KEY (subject_id, academic_year),
    FOREIGN KEY (subject_id, academic_year) REFERENCES subject_versions
);
CREATE TABLE offerings (
    subject_id TEXT, academic_year TEXT, semester TEXT, record TEXT NOT NULL,
    PRIMARY KEY (subject_id, academic_year, semester),
    FOREIGN KEY (subject_id, academic_year) REFERENCES subject_versions
);
CREATE TABLE programme_rules (
    programme_id TEXT, intake_year TEXT, record TEXT NOT NULL,
    PRIMARY KEY (programme_id, intake_year)
);
"""

TABLE_KEYS = {
    "subjects": ("subject_id",),
    "source_refs": ("source_id",),
    "subject_versions": ("subject_id", "academic_year", "code_key"),
    "subject_contents": ("subject_id", "academic_year"),
    "subject_aliases": ("from_code_key", "to_subject_id", "relation_type", "effective_year", "verified"),
    "subject_rules": ("subject_id", "academic_year"),
    "assessments": ("subject_id", "academic_year"),
    "offerings": ("subject_id", "academic_year", "semester"),
    "programme_rules": ("programme_id", "intake_year"),
}


class AcademicRecords(ContractModel):
    subjects: list[Subject] = []
    source_refs: list[SourceRef] = []
    subject_versions: list[SubjectVersion] = []
    subject_contents: list[SubjectContent] = []
    subject_aliases: list[SubjectAlias] = []
    subject_rules: list[SubjectRule] = []
    assessments: list[Assessment] = []
    offerings: list[Offering] = []
    programme_rules: list[ProgrammeRule] = []


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def load_records(path: Path, allow_synthetic: bool) -> AcademicRecords:
    try:
        payload = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
        if allow_synthetic and isinstance(payload, dict) and payload.get("synthetic") is True:
            fixture = SyntheticFixture.model_validate(payload)
            return AcademicRecords.model_validate(fixture.model_dump(include=set(TABLE_KEYS)))
        return AcademicRecords.model_validate(payload)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def rule_leaves(expression: RuleExpr | None) -> Iterator[CourseExpr | UnverifiedConditionExpr]:
    if isinstance(expression, (CourseExpr, UnverifiedConditionExpr)):
        yield expression
    elif isinstance(expression, (AllExpr, AnyExpr)):
        children = expression.all if isinstance(expression, AllExpr) else expression.any
        for child in children:
            yield from rule_leaves(child)


def insert_records(connection: sqlite3.Connection, batches: list[AcademicRecords]) -> int:
    sources = {source.source_id for batch in batches for source in batch.source_refs}
    subjects = {subject.subject_id for batch in batches for subject in batch.subjects}
    count = 0
    for table, columns in TABLE_KEYS.items():
        placeholders = ", ".join("?" for _ in range(len(columns) + 1))
        sql = f"INSERT INTO {table} ({', '.join(columns)}, record) VALUES ({placeholders})"
        for batch in batches:
            for record in getattr(batch, table):
                keys = tuple(
                    lookup_key(getattr(record, name.removesuffix("_key"))) if name.endswith("_key")
                    else getattr(record, name)
                    for name in columns
                )
                try:
                    if any(isinstance(key, str) and not key.strip() for key in keys):
                        raise ValueError("empty record key")
                    for field in ("academic_year", "effective_year", "intake_year"):
                        if field in columns:
                            validate_academic_year(getattr(record, field))
                    if hasattr(record, "source_ids"):
                        validate_sources(record.source_ids, sources)
                    if isinstance(record, SubjectRule):
                        for expression in (
                            record.prerequisite_expr, record.exclusion_expr, record.corequisite_expr
                        ):
                            leaves = list(rule_leaves(expression))
                            unknown = {leaf.course for leaf in leaves if isinstance(leaf, CourseExpr)} - subjects
                            if unknown:
                                raise ValueError(f"unknown rule subject IDs: {sorted(unknown)}")
                            for leaf in leaves:
                                if isinstance(leaf, UnverifiedConditionExpr):
                                    validate_sources(leaf.source_ids, sources)
                                    if not set(leaf.source_ids) <= set(record.source_ids):
                                        raise ValueError("condition source_ids must also appear in the rule source_ids")
                    connection.execute(sql, (*keys, record.model_dump_json()))
                except (ValueError, sqlite3.IntegrityError) as error:
                    raise ValueError(f"{table} {keys}: {error}") from error
                count += 1
    return count


def validate_sources(source_ids: list[str], known_sources: set[str]) -> None:
    if not source_ids:
        raise ValueError("source_ids must contain at least one reference")
    if len(set(source_ids)) != len(source_ids):
        raise ValueError("duplicate source_ids")
    unknown = set(source_ids) - known_sources
    if unknown:
        raise ValueError(f"unknown source_ids: {sorted(unknown)}")


def build_database(inputs: list[Path], output: Path, *, allow_synthetic: bool = False) -> int:
    """Validate a complete batch, then atomically publish its database."""
    batches = [load_records(path, allow_synthetic) for path in inputs]
    if not any(batch.subject_versions for batch in batches):
        raise ValueError("no subject versions supplied")

    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, prefix=f".{output.name}-", delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        with closing(sqlite3.connect(staged)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA)
            count = insert_records(connection, batches)
        os.replace(staged, output)
        return count
    finally:
        staged.unlink(missing_ok=True)


def public_inputs() -> list[Path]:
    directory = PROJECT_ROOT / "data/public"
    paths = sorted(directory.glob("*.json"))
    if not paths:
        raise ValueError("no reviewed JSON files found in data/public/")
    if any(not path.resolve().is_relative_to(directory) for path in paths):
        raise ValueError("public inputs must resolve inside data/public/")
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--review", action="store_true", help="build the local #2 draft database")
    modes.add_argument("--synthetic", action="store_true", help="build a synthetic database")
    args = parser.parse_args()

    try:
        if args.review:
            inputs = [PROJECT_ROOT / "data/private/review/demo_subjects.draft.json"]
            output = DEFAULT_DB_PATH.with_name("studymate.review.sqlite3")
        elif args.synthetic:
            inputs = [PROJECT_ROOT / "data/fixtures/synthetic_prerequisites.json"]
            output = DEFAULT_DB_PATH.with_name("studymate.synthetic.sqlite3")
        else:
            inputs = public_inputs()
            output = DEFAULT_DB_PATH
        count = build_database(inputs, output, allow_synthetic=args.synthetic)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(f"Imported {count} records into {output.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
