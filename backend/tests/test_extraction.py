"""Document extraction from issue #5.

Every case runs offline against the seeded F17 history through the fixture
adapter. Identity comes from the stored row, a quote the source does not
contain is rejected, and extraction writes nothing.
"""

import sqlite3
from datetime import date

import pytest
from pydantic import ValidationError

from app.access import ConflictingIdentity, resolve_scope
from app.domain import EvidenceRef
from app.extraction import (
    ExtractionDraft,
    extract_amendment,
    extract_report,
)
from app.extraction_fixtures import FixtureExtractor

F17 = "F17"
MAYA = "F17-P2"
R2 = "R2"
R2_TEXT = "Targeted familial analysis for V17 was negative."


def drafts(**overrides: ExtractionDraft) -> FixtureExtractor:
    """A fixture adapter whose draft for a named record is replaced."""
    return FixtureExtractor({**FixtureExtractor().drafts, **overrides})


def table_counts(connection: sqlite3.Connection) -> dict[str, int]:
    tables = [
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        )
    ]
    return {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in tables
    }


def test_r2_end_to_end(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    extractor = FixtureExtractor()

    result = extract_report(scope, R2, extractor=extractor)
    event = result.event

    assert result.issues == []
    assert event is not None
    assert (
        event.document_id,
        event.family_id,
        event.person_id,
        event.document_type,
        event.event_date,
    ) == (R2, F17, MAYA, "test_result", date(2020, 7, 13))
    assert event.variant_key == "V17"
    assert event.test_result == "negative"
    assert event.classification is None

    source = scope.read_document(R2)
    reference = event.evidence[0]
    assert reference.quote == R2_TEXT
    assert reference.locator == "paragraph 1"
    assert source.original_text[reference.span.start : reference.span.end] == (
        reference.quote
    ), "the span must slice back to the quote"

    assert len(extractor.requests) == 1, "one document, one adapter call"
    assert extractor.requests[0].text == source.original_text


def test_identity_comes_from_the_stored_row(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)

    with pytest.raises(ValidationError):
        ExtractionDraft(
            document_id="R9",
            family_id="F71",
            person_id="F71-P1",
            variant_key="V17",
        )

    event = extract_report(scope, R2, extractor=FixtureExtractor()).event
    assert (event.document_id, event.family_id, event.person_id) == (R2, F17, MAYA)


def test_a_fabricated_quote_is_rejected_and_surfaced(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    altered = ExtractionDraft(
        variant_key="V17",
        test_result="negative",
        quotes=["Targeted familial analysis for V17 was positive."],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=altered))

    assert result.event is None, "a claim with no verbatim source is not kept"
    assert [issue.code for issue in result.issues] == [
        "unverified_quote",
        "unverified_quote",
    ]
    assert result.issues[0].detail == (
        "Targeted familial analysis for V17 was positive."
    ), "the rejected quote is shown so a counselor can compare it"


def test_an_altered_quotation_keeps_only_the_verbatim_ones(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id=F17)
    mixed = ExtractionDraft(
        variant_key="V17",
        test_result="negative",
        quotes=[R2_TEXT, "Testing for V17 was declined."],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=mixed))

    assert [reference.quote for reference in result.event.evidence] == [R2_TEXT]
    assert [issue.detail for issue in result.issues] == ["Testing for V17 was declined."]


def test_a_reflowed_quote_is_not_verbatim(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    reflowed = ExtractionDraft(
        variant_key="V17",
        test_result="negative",
        quotes=["Targeted familial analysis for V17 was  negative."],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=reflowed))

    assert result.event is None
    assert [issue.code for issue in result.issues] == [
        "unverified_quote",
        "unverified_quote",
    ]


def test_a_missing_required_field_is_surfaced(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    incomplete = ExtractionDraft(variant_key="V17", quotes=[R2_TEXT])

    result = extract_report(scope, R2, extractor=drafts(R2=incomplete))

    assert result.event.test_result is None
    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("missing_field", "test_result")
    ]


def test_an_ambiguous_reading_is_surfaced_not_decided(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    recalled = ExtractionDraft(
        plan="We have requested the original report.",
        uncertainty="Family recalls a normal test elsewhere.",
        quotes=[
            "Family recalls a normal test elsewhere. We have requested the "
            "original report."
        ],
        ambiguity=["the recalled test is not identified by name or target"],
    )

    result = extract_report(scope, "R6", extractor=drafts(**{"R6": recalled}))

    assert result.event.uncertainty == "Family recalls a normal test elsewhere."
    assert [(issue.code, issue.detail) for issue in result.issues] == [
        ("ambiguous", "the recalled test is not identified by name or target")
    ]


def test_an_unauthorized_document_never_reaches_the_adapter(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id=F17)
    extractor = FixtureExtractor()

    with pytest.raises(ConflictingIdentity):
        extract_report(scope, "R71-1", extractor=extractor)

    assert extractor.requests == [], "no text may reach an adapter before the check"


def test_extraction_writes_nothing(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    before = table_counts(connection)

    extractor = FixtureExtractor()
    for meta in scope.document_meta():
        extract_report(scope, meta.document_id, extractor=extractor)
    extract_amendment(scope, "A1", extractor=extractor)

    assert table_counts(connection) == before, "extraction cannot create a task"


def test_a1_extracts_the_report_reference_and_both_classifications(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id=F17)

    result = extract_amendment(scope, "A1", extractor=FixtureExtractor())
    event = result.event

    assert result.issues == []
    assert event.names_report_id == "R1"
    assert event.variant_key == "V17"
    assert event.previous_classification == "likely pathogenic"
    assert event.revised_classification == "variant of uncertain significance"
    assert isinstance(event.evidence[0], EvidenceRef)
    assert event.evidence[0].document_id == "A1"


def test_a_report_reference_the_letter_changes_is_surfaced(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id=F17)
    retargeted = ExtractionDraft(
        variant_key="V17",
        names_report_id="R9",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        quotes=[
            "MYBPC3 finding V17 is revised from likely pathogenic to a variant of "
            "uncertain significance."
        ],
    )

    result = extract_amendment(scope, "A1", extractor=drafts(A1=retargeted))

    assert result.event.names_report_id == "R1", "the stored record names the report"
    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("ambiguous", "names_report_id")
    ]


def test_every_seeded_record_extracts_without_an_issue(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    extractor = FixtureExtractor()

    for meta in scope.document_meta():
        result = extract_report(scope, meta.document_id, extractor=extractor)
        assert result.issues == [], f"{meta.document_id}: {result.issues}"
        assert result.event is not None
        assert result.event.evidence, f"{meta.document_id} kept no evidence"

    amendment = extract_amendment(scope, "A1", extractor=extractor)
    assert amendment.issues == []
    assert amendment.event is not None


def test_a_fixture_for_another_family_works_in_its_own_scope(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id="F71")

    result = extract_report(scope, "R71-1", extractor=FixtureExtractor())

    assert result.event.family_id == "F71"
    assert result.event.person_id == "F71-P1"
