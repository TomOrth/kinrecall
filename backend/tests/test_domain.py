from datetime import date

import pytest
from pydantic import ValidationError

from app.domain import AmendmentEvent, ClinicalEvent, EvidenceRef, Span


def test_event_with_claim_requires_evidence():
    with pytest.raises(ValidationError):
        ClinicalEvent(
            document_id="R2",
            family_id="F17",
            person_id="F17-P2",
            document_type="test_result",
            event_date=date(2020, 7, 13),
            variant_key="V17",
            test_result="negative",
        )


def test_event_keeps_claim_with_evidence():
    reference = EvidenceRef(
        document_id="R2",
        quote="Targeted familial analysis for V17 was negative.",
        locator="paragraph 1",
    )
    event = ClinicalEvent(
        document_id="R2",
        family_id="F17",
        person_id="F17-P2",
        document_type="test_result",
        event_date=date(2020, 7, 13),
        variant_key="V17",
        test_result="negative",
        evidence=[reference],
        claim_evidence={
            "variant_key": [reference],
            "test_result": [reference],
        },
    )

    assert event.variant_key == "V17"
    assert event.claim_evidence["test_result"][0].document_id == "R2"


def test_a_claim_evidence_reference_outside_the_pooled_evidence_is_rejected():
    reference = EvidenceRef(
        document_id="R2",
        quote="Targeted familial analysis for V17 was negative.",
        locator="paragraph 1",
    )
    with pytest.raises(ValidationError):
        ClinicalEvent(
            document_id="R2",
            family_id="F17",
            person_id="F17-P2",
            document_type="test_result",
            event_date=date(2020, 7, 13),
            variant_key="V17",
            evidence=[],
            claim_evidence={"variant_key": [reference]},
        )


def test_span_rejects_an_empty_or_reversed_range():
    with pytest.raises(ValidationError):
        Span(start=4, end=4)
    with pytest.raises(ValidationError):
        Span(start=9, end=4)
    with pytest.raises(ValidationError):
        Span(start=-1, end=4)


def test_amendment_event_keeps_both_classifications_with_evidence():
    reference = EvidenceRef(
        document_id="A1",
        quote="MYBPC3 finding V17 is revised from likely pathogenic",
        locator="paragraph 1",
        span=Span(start=33, end=87),
    )
    event = AmendmentEvent(
        amendment_id="A1",
        family_id="F17",
        names_report_id="R1",
        event_date=date(2026, 12, 14),
        variant_key="V17",
        previous_classification="likely pathogenic",
        revised_classification="variant of uncertain significance",
        evidence=[reference],
        claim_evidence={
            "variant_key": [reference],
            "previous_classification": [reference],
            "revised_classification": [reference],
        },
    )

    assert event.previous_classification == "likely pathogenic"
    assert event.revised_classification == "variant of uncertain significance"
    assert event.evidence[0].span == Span(start=33, end=87)


def test_amendment_event_without_evidence_is_rejected():
    with pytest.raises(ValidationError):
        AmendmentEvent(
            amendment_id="A1",
            family_id="F17",
            event_date=date(2026, 12, 14),
            revised_classification="variant of uncertain significance",
        )
