"""Validation rules for spans, evidence references and typed clinical events."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.core.domain import (
    AmendmentEvent,
    ClinicalEvent,
    EvidenceRef,
    Span,
    mentions_hcm,
    plan_kind,
    points_at_prior_statement,
    states_finding_absence,
    states_result_withdrawal,
)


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


@pytest.mark.parametrize(
    ("plan", "kind"),
    [
        ("discharged her from routine HCM surveillance", "discharge"),
        ("Routine family screening ended", "discharge"),
        (
            "resumed regular HCM surveillance with our inherited heart service",
            "resume",
        ),
        ("We have requested the original report.", "evidence_request"),
        (
            "we would have discharged her from routine HCM surveillance",
            "hypothetical",
        ),
        ("continue annual review in clinic", "other"),
        (None, None),
        ("   ", None),
    ],
)
def test_plan_kind_reads_the_stated_plan(plan, kind):
    assert plan_kind(plan) == kind


def test_a_conditional_plan_is_never_a_discharge():
    """The kind is read once, so no caller has to know the wording."""
    assert plan_kind("if the result were absent we would have discharged her") == (
        "hypothetical"
    )


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("discharged her from routine HCM surveillance", True),
        ("Routine family screening ended", True),
        ("discharged her from orthopedics", False),
        (None, False),
    ],
)
def test_mentions_hcm_names_the_clinics_own_service(statement, expected):
    assert mentions_hcm(statement) is expected


@pytest.mark.parametrize(
    ("reason", "finding", "expected"),
    [
        ("she did not inherit familial finding V17", "V17", True),
        ("Familial V17 was absent", "V17", True),
        ("she did not inherit familial finding V17", "V18", False),
        ("she did not inherit familial finding V1", "V17", False),
        ("the family asked about screening", "V17", False),
        (None, "V17", False),
    ],
)
def test_finding_absence_needs_the_finding_and_an_absence(reason, finding, expected):
    assert states_finding_absence(reason, finding) is expected


def test_a_withdrawal_is_read_from_any_stated_field():
    assert states_result_withdrawal(
        "The V17 result reported in R2 was issued in error and is withdrawn.",
        None,
        None,
    )
    assert not states_result_withdrawal("continue annual review", None, None)


def test_amendment_event_without_evidence_is_rejected():
    with pytest.raises(ValidationError):
        AmendmentEvent(
            amendment_id="A1",
            family_id="F17",
            event_date=date(2026, 12, 14),
            revised_classification="variant of uncertain significance",
        )


@pytest.mark.parametrize(
    ("plan", "kind"),
    [
        ("HCM follow-up was discontinued", "discharge"),
        ("routine HCM screening ended", "discharge"),
        ("HCM surveillance stopped for this reason", "discharge"),
        ("Released from family HCM screening", "discharge"),
        ("there is no further scheduled HCM surveillance", "discharge"),
        ("Remains off the screening list", "discharge"),
        (
            "the basis for stopping family HCM follow-up",
            "discharge",
        ),
        ("we closed her HCM follow-up", "discharge"),
        ("HCM surveillance stops on this basis", "discharge"),
        ("we are ending family HCM screening", "discharge"),
        ("consider stopping family HCM screening", "hypothetical"),
        ("if the result were absent we would stop screening", "hypothetical"),
        ("the visit was extended", "other"),
        ("the letter was enclosed with the report", "other"),
        ("consider discharge from HCM screening", "hypothetical"),
        ("If negative for V17, consider discharge from HCM screening", "hypothetical"),
        (
            "We have not discontinued HCM surveillance and follow-up remains active",
            "resume",
        ),
        ("The inherited cardiac team reopened surveillance", "resume"),
        ("Regular HCM monitoring has since recommenced", "resume"),
        ("Records requested.", "evidence_request"),
    ],
)
def test_plan_kind_reads_the_archive_wording(plan, kind):
    assert plan_kind(plan) == kind


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("In view of that result, routine HCM screening was stopped", True),
        ("On that basis we discharged her from HCM surveillance", True),
        ("She did not inherit the familial finding", False),
        ("routine HCM screening ended", False),
        (None, False),
    ],
)
def test_points_at_prior_statement_reads_the_deictic_phrases(reason, expected):
    assert points_at_prior_statement(reason) is expected


@pytest.mark.parametrize(
    ("reason", "finding", "expected"),
    [
        (
            "The absence of the familial finding led to cessation of routine "
            "HCM surveillance.",
            "MOCK-3108",
            True,
        ),
        ("because the family variant was excluded", "MOCK-3103", True),
        ("owing to that exclusion", "MOCK-3107", True),
        (
            "Targeted MOCK-9999 was absent. We ended HCM screening because of "
            "that result.",
            "MOCK-3103",
            False,
        ),
        ("she did not inherit familial finding V17", "V18", False),
    ],
)
def test_finding_absence_reads_a_generic_reference_but_never_another_finding(
    reason, finding, expected
):
    """A note may say "the family variant". It may not say a different variant."""
    assert states_finding_absence(reason, finding) is expected


def test_a_withdrawal_is_read_when_the_note_says_withdrew():
    assert states_result_withdrawal(
        "Lab withdrew the negative result for specimen misidentification.",
        None,
        None,
    )
