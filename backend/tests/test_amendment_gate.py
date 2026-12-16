"""The amendment gate from issue #6.

The gate decides whether one amendment triggers the single-variant HCM
workflow at all. It reads typed facts from extraction, so every case here
swaps stored text, a laboratory key, a date or a report reference and asserts
the verdict. Nothing calls a network or a model.

Case numbers 2, 9 and 10 of the brief's table also live in
`tests/test_review_contract.py`; they stay there because the preview contract
pins the reason strings. This file covers the rest of the gate's acceptance
criteria: a real revision qualifies, a hypothetical letter and a public
database entry do not, a reversed date and an ambiguous report defer, and a
report the family does not hold is a mismatch rather than a read.
"""

import sqlite3

import pytest

from app.core.access import ConflictingIdentity, resolve_scope
from app.core.domain import is_trigger_downgrade, normalize_term
from app.core.review import gate_amendment, preview_amendment
from app.extraction.fixtures import (
    AMBIGUOUS_R1,
    BENIGN_SECOND_R1,
    CONFLICTING_REPORT_AMENDMENT,
    DATABASE_UPDATE_AMENDMENT,
    HYPOTHETICAL_AMENDMENT,
    MISSING_REPORT_REFERENCE_AMENDMENT,
    PRIOR_CLASSIFICATION_AMENDMENT,
    SILENT_R1,
    UNREFERENCED_REPORT_AMENDMENT,
    FixtureExtractor,
)
from app.storage.seed_data import DEMO_LABORATORY, F71_LEAKAGE_MARKER, OTHER_LABORATORY

AMENDMENT_A1 = "A1"
FAMILY_F17 = "F17"
FAMILY_F71 = "F71"
R1 = "R1"
F71_DOCUMENT = "R71-1"


def gate(connection: sqlite3.Connection, extractor=None):
    """Run the amendment gate on the F17 fixture amendment."""
    return gate_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
        extractor=extractor,
    )


# --- the trigger ------------------------------------------------------------


def test_a1_on_r1_qualifies_with_every_fact_shown(connection: sqlite3.Connection):
    verdict = gate(connection)

    assert verdict.status == "qualifies"
    assert verdict.reason is None
    assert verdict.amendment_finding == "V17"
    assert verdict.report_finding == "V17"
    assert verdict.amendment_previous_classification == "likely pathogenic"
    assert verdict.report_classification == "likely pathogenic"
    assert verdict.amendment_laboratory == DEMO_LABORATORY
    assert verdict.report_laboratory == DEMO_LABORATORY


def test_a_second_benign_finding_still_qualifies(connection, replace_report):
    replace_report(R1, BENIGN_SECOND_R1)

    verdict = gate(connection)

    assert verdict.status == "qualifies", (
        "a benign second finding is settled as not causal, so the single-variant "
        "rule still runs"
    )


# --- letters that revise nothing --------------------------------------------


def test_a_hypothetical_letter_cannot_trigger_review(connection, replace_amendment):
    replace_amendment(AMENDMENT_A1, HYPOTHETICAL_AMENDMENT)

    verdict = gate(connection)

    assert verdict.status == "outside_trigger"
    assert verdict.reason == "incomplete_extraction"
    assert verdict.detail is not None
    assert "revised_classification" in verdict.detail


def test_a_public_database_update_alone_cannot_trigger_review(
    connection, replace_amendment
):
    replace_amendment(AMENDMENT_A1, DATABASE_UPDATE_AMENDMENT)

    verdict = gate(connection)

    assert verdict.status == "outside_trigger", (
        "a database listing does not revise the laboratory's own report"
    )
    assert verdict.reason == "incomplete_extraction"


def test_an_unreadable_amendment_is_an_incomplete_extraction(
    connection, replace_amendment
):
    replace_amendment(AMENDMENT_A1, "A letter about a rearranged appointment.")

    verdict = gate(connection)

    assert verdict.status == "outside_trigger"
    assert verdict.reason == "incomplete_extraction"


def test_a_letter_naming_another_report_cannot_qualify(connection, replace_amendment):
    """Extraction and the stored row disagree, so no match can be shown."""
    replace_amendment(AMENDMENT_A1, CONFLICTING_REPORT_AMENDMENT)

    verdict = gate(connection)

    assert verdict.status == "outside_trigger", (
        "a letter that names R99 must not be matched against the stored R1"
    )
    assert verdict.reason == "conflicting_identity"
    assert "R99" in (verdict.detail or "")
    assert "R1" in (verdict.detail or "")


def test_a_report_reference_no_quote_states_cannot_qualify(
    connection, replace_amendment
):
    """The reference rests on metadata alone, so the match is unproven."""
    replace_amendment(AMENDMENT_A1, UNREFERENCED_REPORT_AMENDMENT)

    verdict = gate(connection)

    assert verdict.status == "outside_trigger"
    assert verdict.reason == "unsupported_evidence"
    assert "names_report_id" in (verdict.detail or "")


def test_an_amendment_with_no_report_reference_cannot_qualify(
    connection, replace_amendment
):
    """Stored metadata names R1, but the letter itself names no report."""
    replace_amendment(AMENDMENT_A1, MISSING_REPORT_REFERENCE_AMENDMENT)

    verdict = gate(connection)

    assert verdict.status == "outside_trigger", (
        "a missing report reference must not match the stored row's report"
    )
    assert verdict.reason == "unsupported_evidence"
    assert "names_report_id" in (verdict.detail or "")
    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )
    assert preview.reviews == [], "no relative is routed without a proven reference"


# --- agreement the gate requires --------------------------------------------


def test_a_reversed_chronology_is_outside_the_trigger(connection):
    connection.execute(
        "UPDATE amendments SET document_date = '2018-01-01' WHERE amendment_id = ?",
        (AMENDMENT_A1,),
    )
    connection.commit()

    verdict = gate(connection)

    assert verdict.status == "outside_trigger"
    assert verdict.reason == "chronology_mismatch"
    assert "2018-01-01" in (verdict.detail or "")


def test_a_same_day_amendment_is_outside_the_trigger(connection):
    connection.execute(
        "UPDATE amendments SET document_date = '2019-03-05' WHERE amendment_id = ?",
        (AMENDMENT_A1,),
    )
    connection.commit()

    assert gate(connection).reason == "chronology_mismatch", (
        "the amendment must be dated after the report it revises"
    )


def test_a_prior_classification_the_report_does_not_state_is_a_mismatch(
    connection, replace_amendment
):
    replace_amendment(AMENDMENT_A1, PRIOR_CLASSIFICATION_AMENDMENT)

    verdict = gate(connection)

    assert verdict.status == "outside_trigger"
    assert verdict.reason == "classification_mismatch"
    assert verdict.amendment_previous_classification == "pathogenic"
    assert verdict.report_classification == "likely pathogenic", (
        "both classifications must be shown, not inferred"
    )


def test_an_amendment_from_another_laboratory_is_a_mismatch(connection, set_laboratory):
    set_laboratory("amendment", AMENDMENT_A1, OTHER_LABORATORY)

    verdict = gate(connection)

    assert verdict.reason == "laboratory_mismatch"
    assert verdict.amendment_laboratory == OTHER_LABORATORY
    assert verdict.report_laboratory == DEMO_LABORATORY


def test_a_missing_laboratory_defers_instead_of_matching(connection, set_laboratory):
    set_laboratory("report", R1, None)

    verdict = gate(connection)

    assert verdict.reason == "laboratory_missing"
    assert verdict.report_laboratory is None


# --- the report the amendment names -----------------------------------------


def test_a_report_the_family_does_not_hold_is_a_mismatch(
    connection: sqlite3.Connection,
):
    connection.execute(
        "UPDATE amendments SET names_report_id = 'R9' WHERE amendment_id = ?",
        (AMENDMENT_A1,),
    )
    connection.commit()

    verdict = gate(connection)

    assert verdict.reason == "report_mismatch"
    assert "R9" in (verdict.detail or "")
    assert verdict.report_finding is None


def test_a_report_from_another_family_is_a_mismatch_and_is_never_read(
    connection: sqlite3.Connection,
):
    connection.execute(
        "UPDATE amendments SET names_report_id = ? WHERE amendment_id = ?",
        (F71_DOCUMENT, AMENDMENT_A1),
    )
    connection.commit()
    extractor = FixtureExtractor()

    verdict = gate(connection, extractor=extractor)

    assert verdict.reason == "report_mismatch"
    assert F71_LEAKAGE_MARKER not in verdict.model_dump_json()
    assert [request.record_id for request in extractor.requests] == [AMENDMENT_A1], (
        "only the amendment may reach an adapter; the F71 report is never read"
    )


def test_an_amendment_from_another_family_is_rejected(connection: sqlite3.Connection):
    with pytest.raises(ConflictingIdentity):
        gate_amendment(
            resolve_scope(connection, family_id=FAMILY_F71),
            amendment_id=AMENDMENT_A1,
        )


# --- reports the single-variant rule cannot settle --------------------------


def test_a_silent_report_defers_to_a_specialist(connection, replace_report):
    replace_report(R1, SILENT_R1)

    verdict = gate(connection)

    assert verdict.status == "outside_trigger"
    assert verdict.reason == "additional_findings_unknown", (
        "silence is not the report documenting the absence of a second finding"
    )


def test_an_ambiguous_report_defers_to_a_specialist(connection, replace_report):
    replace_report(R1, AMBIGUOUS_R1)

    verdict = gate(connection)

    assert verdict.reason == "additional_findings_unknown"


# --- the domain rules the gate reads ----------------------------------------


@pytest.mark.parametrize(
    ("previous", "revised"),
    [
        ("pathogenic", "variant of uncertain significance"),
        ("likely pathogenic", "variant of uncertain significance"),
        ("pathogenic", "likely benign"),
        ("likely pathogenic", "benign"),
    ],
)
def test_the_trigger_revision_is_a_causal_classification_revised_away(
    previous: str, revised: str
):
    assert is_trigger_downgrade(previous=previous, revised=revised)


@pytest.mark.parametrize(
    ("previous", "revised"),
    [
        ("likely pathogenic", "likely pathogenic"),
        ("likely pathogenic", "pathogenic"),
        ("variant of uncertain significance", "benign"),
        ("likely benign", "benign"),
        (None, "benign"),
        ("likely pathogenic", None),
        ("likely pathogenic", "a classification the domain does not know"),
    ],
)
def test_other_revisions_are_not_the_trigger(previous, revised):
    assert not is_trigger_downgrade(previous=previous, revised=revised), (
        "an unknown or unstated classification must leave the workflow closed"
    )


def test_classification_terms_compare_after_normalization():
    assert normalize_term("  Likely   Pathogenic ") == normalize_term(
        "likely pathogenic"
    )
    assert normalize_term("   ") is None
