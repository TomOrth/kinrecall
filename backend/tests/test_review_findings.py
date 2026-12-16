"""Regression tests for the review findings.

Covers append-only text versions, report issues in the preview, typed task and
citation keys, the unseen wording gaps, and source locations on evidence.
"""

import sqlite3
from pathlib import Path

import pytest

from app.core.access import resolve_scope
from app.core.domain import (
    plan_kind,
    points_at_prior_statement,
    states_finding_absence,
)
from app.core.records import recorded_versions
from app.core.review import preview_amendment
from app.core.tasks import task_id_for
from app.eval.archive import load_split
from app.eval.benchmark import predict_case
from app.eval.compare import read_answers
from app.extraction import record_evidence, stated_test_result
from app.extraction.fixtures import ORTHOPEDIC_R3, V18_AMENDMENT, FixtureExtractor

ROOT = Path(__file__).resolve().parents[2]
F17 = "F17"
A1 = "A1"


def test_replacing_an_amendment_appends_a_version_and_preview_can_target_either(
    connection, replace_amendment
):
    scope = resolve_scope(connection, family_id=F17)
    base = scope.read_amendment(A1)
    replace_amendment(A1, V18_AMENDMENT)
    replace_amendment(A1, V18_AMENDMENT)

    versions = scope.text_versions(A1)
    assert [version.text for version in versions] == [base.original_text, V18_AMENDMENT]
    stored = connection.execute(
        "SELECT original_text FROM amendments WHERE amendment_id = ?", (A1,)
    ).fetchone()["original_text"]
    assert stored == base.original_text, "the base row text must stay immutable"

    latest = preview_amendment(
        resolve_scope(connection, family_id=F17),
        amendment_id=A1,
    )
    assert latest.gate.reason == "finding_mismatch"
    original = preview_amendment(
        resolve_scope(connection, family_id=F17),
        amendment_id=A1,
        version_id=versions[0].version_id,
    )
    assert original.gate.status == "qualifies"


def test_replacing_a_report_keeps_its_base_text_and_appends_a_version(
    connection, replace_report
):
    scope = resolve_scope(connection, family_id=F17)
    base = scope.read_document("R3")
    replace_report("R3", ORTHOPEDIC_R3)

    assert scope.read_document("R3").original_text == ORTHOPEDIC_R3
    assert [version.text for version in scope.text_versions("R3")] == [
        base.original_text,
        ORTHOPEDIC_R3,
    ]
    assert (
        connection.execute(
            "SELECT original_text FROM reports WHERE document_id = 'R3'"
        ).fetchone()["original_text"]
        == base.original_text
    )


def test_the_schema_refuses_to_overwrite_stored_text(connection):
    with pytest.raises(sqlite3.DatabaseError):
        connection.execute(
            "UPDATE reports SET original_text = 'overwritten' WHERE document_id = 'R3'"
        )
    connection.rollback()


def test_preview_surfaces_report_extraction_issues(connection, replace_report):
    replace_report("R1", "An unrecorded report wording that no draft covers.")

    preview = preview_amendment(
        resolve_scope(connection, family_id=F17),
        amendment_id=A1,
    )

    assert preview.gate.status == "outside_trigger"
    assert preview.gate.reason == "incomplete_extraction"
    assert any(
        issue.record_id == "R1" and issue.code == "unsupported_fixture"
        for issue in preview.issues
    )


def test_task_keys_escape_components_so_opaque_ids_cannot_collide():
    assert task_id_for("A-1", "B", "review") != task_id_for("A", "1-B", "review")
    assert task_id_for("A:1", "B", "review") != task_id_for("A", "1:B", "review")
    assert task_id_for("A/1", "B", "review") != task_id_for("A", "1/B", "review")


def test_read_record_resolves_reports_and_amendments_canonically(connection):
    scope = resolve_scope(connection, family_id=F17)

    report = scope.read_record("R1")
    amendment = scope.read_record(A1)

    assert (report.record_kind, report.person_id) == ("report", "F17-P1")
    assert amendment.record_kind == "amendment"
    assert amendment.person_id is None


def test_evidence_carries_source_location_and_paragraph_locator(connection):
    scope = resolve_scope(connection, family_id=F17)

    evidence = record_evidence(scope, "R2", extractor=FixtureExtractor())

    assert evidence.source_location == "seed/f17#R2"
    assert evidence.quotes
    assert all(quote.locator.startswith("paragraph ") for quote in evidence.quotes)


def test_unseen_wording_gaps_are_read_by_the_shared_vocabulary():
    assert (
        plan_kind(
            "He continues under annual HCM review with the inherited heart service."
        )
        == "resume"
    )
    assert (
        plan_kind("She attends the inherited heart clinic yearly for HCM surveillance.")
        == "resume"
    )
    assert points_at_prior_statement(
        "Given that negative result, we ended her routine HCM surveillance."
    )
    assert (
        stated_test_result(
            "Targeted testing found the familial MYBPC3 MOCK-6102 variant was not present."
        )
        == "negative"
    )
    assert states_finding_absence(
        "The familial MYBPC3 MOCK-6102 variant was not present.", "MOCK-6102"
    )


def test_both_unseen_splits_route_every_decision_as_expected():
    for directory in ("eval-unseen-2", "eval-unseen-3"):
        cases = load_split(ROOT / directory, "dev")
        answers = read_answers(ROOT / directory, "dev")
        for case in cases:
            predicted = {row.person_id: row.route for row in predict_case(case)}
            for relative in case.relatives:
                key = (case.case_id, relative.person_id)
                assert predicted[relative.person_id] == answers[key]["route"], key


def test_an_amendment_without_recorded_drafts_offers_no_versions(
    connection: sqlite3.Connection,
):
    with connection:
        connection.execute(
            "INSERT INTO amendments (amendment_id, family_id, names_report_id, status, "
            "document_date, original_text, source_location) "
            "VALUES ('A9', 'F17', 'R1', 'staged', '2025-01-01', "
            "'An amendment with no draft.', 'tests#A9')"
        )
    scope = resolve_scope(connection, family_id=F17)

    assert recorded_versions(scope, record_id="A9") == []
