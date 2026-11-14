import json
import sqlite3
from pathlib import Path

import pytest

from scripts import import_sqlite
from scripts.import_sqlite import build_database
from src.models import AllExpr
from src.repository import SubjectVersionNotFoundError, get_subject, open_repository
from src.resolver import resolve_subject, resolve_subject_identity
from src.retrieval import search_knowledge

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "data/fixtures/synthetic_prerequisites.json"
)
ARCHIVE_YEAR = "2025/26"
CATALOG_YEAR = "2026/27"


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "studymate.sqlite3"
    monkeypatch.setenv("STUDYMATE_DB_PATH", str(path))
    build_database([FIXTURE_PATH], path, allow_synthetic=True)
    return path


@pytest.fixture
def payload():
    return json.loads(FIXTURE_PATH.read_bytes())


def rebuild(database, payload):
    path = database.with_suffix(".json")
    path.write_text(json.dumps(payload), encoding="utf-8")
    return build_database([path], database, allow_synthetic=True)


def test_code_resolution_prioritizes_the_years_direct_match(database, payload):
    alias = payload["subject_aliases"][0]
    alias["effective_year"] = ARCHIVE_YEAR
    rebuild(database, payload)

    historical, = resolve_subject("  test-old-a ", ARCHIVE_YEAR)
    current, = resolve_subject("TEST-OLD-A", CATALOG_YEAR)
    assert (historical.display_code, historical.match_type) == ("TEST-OLD-A", "code")
    assert historical.source_ids == ["TEST_SOURCE_ARCHIVE"]
    assert (current.display_code, current.match_type) == ("TEST-A", "previous_code")
    assert current.subject_id == historical.subject_id
    assert current.source_ids == alias["source_ids"]


def test_effective_alias_with_missing_version_reports_the_gap(database, payload):
    payload["subject_aliases"][0]["effective_year"] = "2027/28"
    rebuild(database, payload)

    with pytest.raises(SubjectVersionNotFoundError, match="2027/28") as raised:
        resolve_subject("TEST-OLD-A", "2027/28")
    assert raised.value.subject_ids == ["SUBJECT_A"]
    assert raised.value.source_ids == ["TEST_SOURCE_CATALOG", "TEST_SOURCE_ARCHIVE"]
    with pytest.raises(SubjectVersionNotFoundError, match="2027/28"):
        get_subject("SUBJECT_A", "2027/28")


@pytest.mark.parametrize(
    "changes",
    [
        {"effective_year": "2027/28"},
        {"verified": False},
        {"relation_type": "official_equivalence"},
        {"relation_type": "prerequisite_alternative"},
    ],
)
def test_inapplicable_alias_does_not_resolve(database, payload, changes):
    payload["subject_aliases"][0].update(changes)
    rebuild(database, payload)

    assert resolve_subject("TEST-OLD-A", CATALOG_YEAR) == []
    assert resolve_subject_identity("TEST-OLD-A", CATALOG_YEAR) == []


def test_shared_title_and_shared_alias_return_ambiguous_candidates(database, payload):
    payload["subjects"][0]["canonical_title"] = "Shared Title"
    payload["subject_versions"][2]["title"] = "Shared Title"
    alias = payload["subject_aliases"][0]
    payload["subject_aliases"].append({**alias, "to_subject_id": "SUBJECT_B"})
    rebuild(database, payload)

    for query, match_type in [(" shared   title ", "title"), ("TEST-OLD-A", "previous_code")]:
        results = resolve_subject(query, CATALOG_YEAR)
        assert [result.subject_id for result in results] == ["SUBJECT_A", "SUBJECT_B"]
        assert all(result.is_ambiguous and result.match_type == match_type for result in results)


def test_repeated_import_keeps_one_copy_of_each_record(database):
    with open_repository() as original:
        original_view = original.get_subject("SUBJECT_X", CATALOG_YEAR)
        assert build_database([FIXTURE_PATH], database, allow_synthetic=True) == 17
        assert original.get_subject("SUBJECT_X", CATALOG_YEAR) == original_view
    assert get_subject("SUBJECT_X", CATALOG_YEAR) == original_view
    with open_repository() as repository:
        assert len(repository.subjects()) == 4
        assert len(repository.versions(CATALOG_YEAR)) == 4


def test_alias_ambiguity_survives_an_unavailable_candidate(database, payload):
    alias = payload["subject_aliases"][0]
    alias["effective_year"] = ARCHIVE_YEAR
    payload["subject_aliases"].append({**alias, "to_subject_id": "SUBJECT_B"})
    payload["subject_versions"][0]["code"] = "TEST-ARCHIVE-A"
    rebuild(database, payload)

    historical, = resolve_subject("TEST-OLD-A", ARCHIVE_YEAR)
    assert historical.subject_id == "SUBJECT_A"
    assert historical.is_ambiguous
    candidates = resolve_subject_identity("TEST-OLD-A", ARCHIVE_YEAR)
    assert [(match.subject_id, match.coverage, match.is_ambiguous) for match in candidates] == [
        ("SUBJECT_A", "version_available", True),
        ("SUBJECT_B", "version_missing", True),
    ]


@pytest.mark.parametrize(
    "table, index, changes, message",
    [
        ("subject_versions", 1, {"source_ids": ["MISSING_SOURCE"]}, "unknown source_ids"),
        ("subject_versions", 1, {"source_ids": []}, "at least one reference"),
        ("subject_versions", 1, {"code": " test-b "}, "UNIQUE constraint failed"),
        ("assessments", 0, {"academic_year": ARCHIVE_YEAR}, "FOREIGN KEY constraint failed"),
        ("subject_aliases", 0, {"to_subject_id": "MISSING"}, "FOREIGN KEY constraint failed"),
        ("offerings", 0, {"semester": "Semester 2"}, "semester"),
        ("subject_rules", 2, {"prerequisite_expr": {"all": [{"any": [{"course": "MISSING"}]}]}},
         "unknown rule subject IDs"),
        ("subject_rules", 2, {"prerequisite_expr": {
            "any": [{"unverified_condition": "or equivalent", "source_ids": ["MISSING"]}]}},
         "unknown source_ids"),
    ],
)
def test_failed_import_preserves_queryable_database(database, payload, table, index, changes, message):
    previous = database.read_bytes()
    payload[table][index].update(changes)
    with pytest.raises(ValueError, match=message):
        rebuild(database, payload)
    assert database.read_bytes() == previous
    assert [match.display_code for match in resolve_subject("TEST-OLD-A", CATALOG_YEAR)] == ["TEST-A"]
    assert not list(database.parent.glob(f".{database.name}-*"))


def test_duplicate_rows_and_json_keys_are_rejected(database, payload):
    payload["source_refs"].append(payload["source_refs"][0])
    with pytest.raises(ValueError, match="source_refs.*UNIQUE"):
        rebuild(database, payload)
    input_path = database.with_suffix(".json")
    input_path.write_text('{"subjects": [], "subjects": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON key 'subjects'"):
        build_database([input_path], database)


def test_subject_views_distinguish_missing_and_explicit_empty_data(database):
    empty = get_subject("SUBJECT_A", CATALOG_YEAR)
    unknown = get_subject("SUBJECT_B", CATALOG_YEAR)
    no_rule = get_subject("SUBJECT_C", CATALOG_YEAR)
    assert empty.assessment is None
    assert empty.rules.verified and empty.rules.prerequisite_expr == AllExpr(all=[])
    assert unknown.rules is not None and unknown.rules.prerequisite_expr is None
    assert no_rule.rules is None
    assert get_subject("SUBJECT_X", CATALOG_YEAR).assessment.components[0].weight_pct == 60


def test_subject_content_uses_exact_version_and_syllabus_sources(database, payload):
    content = {
        "subject_id": "SUBJECT_A", "academic_year": CATALOG_YEAR,
        "summary_en": "An introduction to linear models.",
        "topic_tags": ["linear_models"], "source_ids": ["TEST_SOURCE_CATALOG"],
    }
    payload["subject_contents"] = [content]
    rebuild(database, payload)

    assert get_subject("SUBJECT_A", CATALOG_YEAR).content.model_dump() == content
    assert get_subject("SUBJECT_A", ARCHIVE_YEAR).content is None
    snippet, = search_knowledge(f"Syllabus for TEST-A in {CATALOG_YEAR}?", None).snippets
    assert content["summary_en"] in snippet.text and "linear_models" in snippet.text
    with open_repository() as repository:
        assert repository.get_source_ref(snippet.source_ids[0]).academic_year == CATALOG_YEAR

    content["academic_year"] = "2027/28"
    with pytest.raises(ValueError, match="subject_contents.*FOREIGN KEY"):
        rebuild(database, payload)


def test_pre_content_database_still_reads_subjects(database):
    with sqlite3.connect(database) as connection:
        connection.execute("DROP TABLE subject_contents")
    assert get_subject("SUBJECT_X", CATALOG_YEAR).content is None


def test_retrieval_uses_year_topic_and_record_sources(database):
    historical = search_knowledge(f"Credits for TEST-OLD-A in {ARCHIVE_YEAR}?", None)
    current = search_knowledge(f"Credits for TEST-OLD-A in {CATALOG_YEAR}?", None)
    assessment = search_knowledge(f"Assessments for TEST-X in {CATALOG_YEAR}?", None)
    assert historical.snippets[0].source_ids == ["TEST_SOURCE_ARCHIVE"]
    assert "TEST-OLD-A" in historical.snippets[0].text and ARCHIVE_YEAR in historical.snippets[0].text
    assert "TEST-A" in current.snippets[0].text and CATALOG_YEAR in current.snippets[0].text
    snippet, = assessment.snippets
    assert "project 60%" in snippet.text and "coursework 40%" in snippet.text
    with open_repository() as repository:
        for evidence in [*historical.snippets, *current.snippets, snippet]:
            assert evidence.source_ids
            for source_id in evidence.source_ids:
                assert repository.get_source_ref(source_id).source_id == source_id


def test_retrieval_has_explicit_year_and_preserves_rule_unknowns(database):
    known, unknown = search_knowledge(f"Prerequisites for {CATALOG_YEAR}", ["SUBJECT_A", "SUBJECT_B"]).snippets
    assert '{"all":[]}' in known.text
    assert "unknown" in unknown.text
    assert search_knowledge(f"Assessment in {CATALOG_YEAR}", ["SUBJECT_A"]).snippets == []
    assert search_knowledge(f"Credits in {CATALOG_YEAR}", []).snippets == []
    for question in ["Credits?", f"Compare credits for {ARCHIVE_YEAR} and {CATALOG_YEAR}"]:
        with pytest.raises(ValueError, match="exactly one academic year"):
            search_knowledge(question, None)


def test_missing_semester_returns_no_offering_evidence(database):
    assert search_knowledge(f"Is TEST-X offered in {CATALOG_YEAR} Sem 1?", None).snippets == []
    snippet, = search_knowledge(f"Is TEST-X offered in {CATALOG_YEAR} S2?", None).snippets
    assert "S2 offering listing" in snippet.text
    assert snippet.source_ids == ["TEST_SOURCE_CATALOG"]


@pytest.mark.parametrize(
    "term, semester",
    [
        ("S1", "S1"), ("Sem 1", "S1"), ("Semester 1", "S1"), ("first semester", "S1"),
        ("Sem. 2", "S2"), ("Semester 2", "S2"), ("Summer Term", "S3"),
    ],
)
def test_retrieval_filters_multiple_offerings_by_semester(database, payload, term, semester):
    s2, = payload["offerings"]
    payload["offerings"].extend({**s2, "semester": value} for value in ("S1", "S3"))
    rebuild(database, payload)

    snippet, = search_knowledge(f"TEST-X in {CATALOG_YEAR} {term}?", None).snippets
    assert f"{semester} offering listing" in snippet.text
    assert snippet.source_ids == s2["source_ids"]


def test_unqualified_offering_search_keeps_each_semester_label(database, payload):
    s2, = payload["offerings"]
    payload["offerings"].append({**s2, "semester": "S1"})
    rebuild(database, payload)

    first, second = search_knowledge(f"Offerings for TEST-X in {CATALOG_YEAR}?", None).snippets
    assert "S1 offering listing" in first.text
    assert "S2 offering listing" in second.text
    assert first.source_ids == second.source_ids == s2["source_ids"]


def test_retrieval_keeps_only_the_two_requested_semesters(database, payload):
    s2, = payload["offerings"]
    payload["offerings"].extend({**s2, "semester": value} for value in ("S1", "S3"))
    rebuild(database, payload)

    first, second = search_knowledge(f"TEST-X in Semesters 1 and 2 in {CATALOG_YEAR}?", None).snippets
    assert "S1 offering listing" in first.text
    assert "S2 offering listing" in second.text


@pytest.mark.parametrize("subject_ids", [None, ["SUBJECT_X"]])
def test_unknown_code_does_not_fall_back_to_other_subjects(database, subject_ids):
    assert search_knowledge(f"Credits for AMA9999 in {CATALOG_YEAR}?", subject_ids).snippets == []


def test_code_with_no_version_returns_no_evidence(database):
    assert search_knowledge(f"Credits for TEST-X in {ARCHIVE_YEAR}?", None).snippets == []


def test_public_import_uses_only_public_collection_files(tmp_path, monkeypatch, payload):
    monkeypatch.setattr(import_sqlite, "PROJECT_ROOT", tmp_path)
    directory = tmp_path / "data/public"
    directory.mkdir(parents=True)
    with pytest.raises(ValueError, match="no reviewed JSON"):
        import_sqlite.public_inputs()
    external = tmp_path / "draft.json"
    external.write_bytes(FIXTURE_PATH.read_bytes())
    symlink = directory / "linked.json"
    symlink.symlink_to(external)
    with pytest.raises(ValueError, match="inside data/public"):
        import_sqlite.public_inputs()
    symlink.unlink()
    public_file = directory / "courses.json"
    public_file.write_bytes(FIXTURE_PATH.read_bytes())
    output = tmp_path / "public.sqlite3"
    with pytest.raises(ValueError, match="synthetic"):
        build_database(import_sqlite.public_inputs(), output)

    public_file.write_text(
        json.dumps({key: payload[key] for key in ("subjects", "subject_versions")}), encoding="utf-8"
    )
    sources = directory / "sources.json"
    sources.write_text(json.dumps({"source_refs": payload["source_refs"]}), encoding="utf-8")
    assert build_database(import_sqlite.public_inputs(), output) == 11


def test_streamlit_starts_from_bundled_public_collections(tmp_path, monkeypatch, payload):
    from streamlit.testing.v1 import AppTest

    from src import repository

    output = tmp_path / "data/generated/studymate.sqlite3"
    monkeypatch.delenv("STUDYMATE_DB_PATH", raising=False)
    monkeypatch.setattr(repository, "DEFAULT_DB_PATH", output)
    monkeypatch.setattr(import_sqlite, "PROJECT_ROOT", tmp_path)
    app = AppTest.from_file(str(FIXTURE_PATH.parents[2] / "app.py")).run()
    assert "no reviewed JSON files" in app.error[0].value
    assert not output.exists()

    directory = tmp_path / "data/public"
    directory.mkdir(parents=True)
    collections = {name: payload[name] for name in import_sqlite.TABLE_KEYS if name in payload}
    (directory / "courses.json").write_text(json.dumps(collections), encoding="utf-8")
    app.run()
    assert not app.exception
    assert not app.error
    assert "TEST-X — Synthetic Target X" in app.selectbox(key="target_subject_id").options
    with open_repository() as db:
        assert db.get_source_ref("TEST_SOURCE_CATALOG").source_id == "TEST_SOURCE_CATALOG"
    first_build = output.stat().st_mtime_ns
    app.run()
    assert output.stat().st_mtime_ns == first_build
