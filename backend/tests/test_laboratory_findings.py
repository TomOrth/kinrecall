"""Laboratory identity and multiple causal findings, the gate's typed inputs.

Every case runs offline against the seeded F17 and F71 fixtures. The issuing
laboratory comes from the stored row, the report's own statement about further
findings is a claim that needs a quote, and a case the facts cannot settle
leaves the single-variant rule for a specialist.
"""

import sqlite3
from datetime import date

import pytest
from pydantic import ValidationError

from app.core.access import resolve_scope
from app.core.domain import (
    ClinicalEvent,
    EvidenceRef,
    Finding,
    classification_causality,
    match_laboratory,
    single_variant_verdict,
)
from app.extraction import (
    ExtractionDraft,
    FindingDraft,
    extract_amendment,
    extract_report,
)
from app.extraction.fixtures import (
    BENIGN_SECOND_R1,
    TWO_FINDING_R1,
    FixtureExtractor,
    fixture_key,
)
from app.storage.seed_data import DEMO_LABORATORY, F71_LABORATORY, OTHER_LABORATORY

F17 = "F17"
F71 = "F71"
R1 = "R1"
R6 = "R6"
A1 = "A1"
R1_PRIMARY_QUOTE = "Our finding V17 in MYBPC3 is classified as likely pathogenic."
R1_ABSENCE_QUOTE = "No second pathogenic or likely pathogenic finding was reported."
#: A document that both reports a second finding and says none was reported.
CONTRADICTORY_R1 = f"{TWO_FINDING_R1} {R1_ABSENCE_QUOTE}"


def replaced_draft(record_id: str, text: str, draft: ExtractionDraft) -> FixtureExtractor:
    """One recorded draft, replaced for exact document content."""
    return FixtureExtractor(
        {**FixtureExtractor().drafts, fixture_key(record_id, text): draft}
    )


def f17(connection: sqlite3.Connection):
    """Authorized scope for the seeded F17 family."""
    return resolve_scope(connection, family_id=F17)


def extract_r1(connection: sqlite3.Connection):
    """Extract report R1 with the offline fixture extractor."""
    return extract_report(f17(connection), R1, extractor=FixtureExtractor())


# --- laboratory identity, stored and read -----------------------------------


def test_seeded_records_carry_the_issuing_laboratory(connection: sqlite3.Connection):
    scope = f17(connection)

    documents = {meta.document_id: meta.laboratory_id for meta in scope.document_meta()}
    assert documents[R1] == DEMO_LABORATORY
    assert documents["R2"] == DEMO_LABORATORY, "the familial analysis came from the lab"
    assert documents[R6] is None, "a clinic letter names no laboratory"

    (amendment,) = scope.amendment_meta()
    assert amendment.amendment_id == A1
    assert amendment.laboratory_id == DEMO_LABORATORY

    f71 = resolve_scope(connection, family_id=F71)
    assert [meta.laboratory_id for meta in f71.document_meta()] == [F71_LABORATORY]


def test_a_report_read_carries_its_laboratory(connection: sqlite3.Connection):
    scope = f17(connection)

    assert scope.read_document(R1).laboratory_id == DEMO_LABORATORY
    assert scope.read_amendment(A1).laboratory_id == DEMO_LABORATORY


def test_the_events_carry_the_stored_laboratory(connection: sqlite3.Connection):
    scope = f17(connection)

    report = extract_report(scope, R1, extractor=FixtureExtractor()).event
    amendment = extract_amendment(scope, A1, extractor=FixtureExtractor()).event

    assert report.laboratory_id == DEMO_LABORATORY
    assert amendment.laboratory_id == DEMO_LABORATORY
    assert (
        match_laboratory(
            amendment=amendment.laboratory_id, report=report.laboratory_id
        )
        == "same"
    )


def test_a_record_without_laboratory_identity_stays_unknown(
    connection: sqlite3.Connection, set_laboratory
):
    set_laboratory("report", R1, None)
    scope = f17(connection)

    report = extract_report(scope, R1, extractor=FixtureExtractor()).event
    amendment = extract_amendment(scope, A1, extractor=FixtureExtractor()).event

    assert report.laboratory_id is None
    assert (
        match_laboratory(
            amendment=amendment.laboratory_id, report=report.laboratory_id
        )
        == "unknown"
    ), "a missing identity cannot prove the two records agree"


def test_a_second_laboratory_is_a_mismatch(
    connection: sqlite3.Connection, set_laboratory
):
    set_laboratory("amendment", A1, OTHER_LABORATORY)
    scope = f17(connection)

    report = extract_report(scope, R1, extractor=FixtureExtractor()).event
    amendment = extract_amendment(scope, A1, extractor=FixtureExtractor()).event

    assert amendment.laboratory_id == OTHER_LABORATORY
    assert (
        match_laboratory(
            amendment=amendment.laboratory_id, report=report.laboratory_id
        )
        == "different"
    )


def test_the_draft_cannot_set_the_laboratory():
    with pytest.raises(ValidationError):
        ExtractionDraft(variant_key="V17", laboratory_id=OTHER_LABORATORY)


def test_a_matching_laboratory_key_is_compared_without_case_or_padding():
    assert match_laboratory(amendment=" lab-hcm-01 ", report="LAB-HCM-01") == "same"
    assert match_laboratory(amendment="LAB-HCM-01", report="LAB-HCM-02") == "different"
    assert match_laboratory(amendment=None, report=None) == "unknown"
    assert match_laboratory(amendment="  ", report=DEMO_LABORATORY) == "unknown"


# --- the report's statement about further findings --------------------------


def test_r1_documents_the_absence_of_a_second_causal_finding(
    connection: sqlite3.Connection,
):
    event = extract_r1(connection).event

    assert event.additional_findings == []
    assert event.additional_findings_status == "none_documented"
    assert single_variant_verdict(event) == "single_variant"
    assert R1_ABSENCE_QUOTE in [reference.quote for reference in event.evidence], (
        "documented absence must point at the sentence that documents it"
    )


def test_a_second_causal_finding_keeps_its_classification_and_evidence(
    connection: sqlite3.Connection, replace_report
):
    replace_report(R1, TWO_FINDING_R1)

    result = extract_r1(connection)

    assert result.issues == []
    event = result.event
    assert event.variant_key == "V17", "the primary finding keeps its own fields"
    (finding,) = event.additional_findings
    assert (finding.variant_key, finding.classification) == ("V22", "likely pathogenic")
    quote = "A second finding V22 in MYH7 is also classified as likely pathogenic."
    assert [reference.quote for reference in finding.evidence] == [quote]
    assert set(finding.claim_evidence) == {"variant_key", "classification"}
    assert single_variant_verdict(event) == "multiple_causal_findings"


def test_a_second_benign_finding_leaves_the_single_variant_rule(
    connection: sqlite3.Connection, replace_report
):
    replace_report(R1, BENIGN_SECOND_R1)

    event = extract_r1(connection).event

    (finding,) = event.additional_findings
    assert (finding.variant_key, finding.classification) == ("V31", "benign")
    assert event.additional_findings_status == "reported"
    assert single_variant_verdict(event) == "single_variant", (
        "a documented benign finding is settled, not a second causal finding"
    )


def test_an_absence_claim_with_no_quote_is_not_believed(connection: sqlite3.Connection):
    scope = f17(connection)
    claimed = ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings_status="none_documented",
        quotes=[R1_PRIMARY_QUOTE],
    )

    result = extract_report(
        scope,
        R1,
        extractor=replaced_draft(R1, scope.read_document(R1).original_text, claimed),
    )

    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "additional_findings_status")
    ]
    assert result.event.additional_findings_status == "not_stated"
    assert single_variant_verdict(result.event) == "specialist_review", (
        "silence is not documented absence"
    )


def test_a_report_silent_about_further_findings_needs_a_specialist(
    connection: sqlite3.Connection,
):
    event = extract_report(f17(connection), R6, extractor=FixtureExtractor()).event

    assert event.additional_findings_status == "not_stated"
    assert single_variant_verdict(event) == "specialist_review"


def test_a_finding_with_an_unverifiable_quote_is_dropped(
    connection: sqlite3.Connection, replace_report
):
    replace_report(R1, TWO_FINDING_R1)
    invented = ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings=[
            FindingDraft(
                variant_key="V99",
                classification="pathogenic",
                quotes=["A third finding V99 in TNNI3 is classified as pathogenic."],
            )
        ],
        quotes=[R1_PRIMARY_QUOTE],
    )

    result = extract_report(
        f17(connection),
        R1,
        extractor=replaced_draft(R1, TWO_FINDING_R1, invented),
    )

    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unverified_quote", "additional_findings[0]"),
        ("unverified_quote", "additional_findings[0]"),
    ]
    assert result.event.additional_findings == []
    assert single_variant_verdict(result.event) == "specialist_review"


def test_a_finding_whose_classification_is_unsupported_cannot_be_settled(
    connection: sqlite3.Connection, replace_report
):
    replace_report(R1, BENIGN_SECOND_R1)
    overstated = ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings=[
            FindingDraft(
                variant_key="V31",
                classification="pathogenic",
                quotes=["A second finding V31 in MYH7 is classified as benign."],
            )
        ],
        quotes=[R1_PRIMARY_QUOTE],
    )

    result = extract_report(
        f17(connection),
        R1,
        extractor=replaced_draft(R1, BENIGN_SECOND_R1, overstated),
    )

    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "additional_findings[0].classification")
    ]
    (finding,) = result.event.additional_findings
    assert finding.variant_key == "V31"
    assert finding.classification is None, "a classification no quote states is dropped"
    assert single_variant_verdict(result.event) == "specialist_review"


def test_a_documented_finding_and_documented_absence_needs_a_human(
    connection: sqlite3.Connection, replace_report
):
    replace_report(R1, CONTRADICTORY_R1)
    contradictory = ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings=[
            FindingDraft(
                variant_key="V22",
                classification="likely pathogenic",
                quotes=[
                    (
                        "A second finding V22 in MYH7 is also classified as "
                        "likely pathogenic."
                    )
                ],
            )
        ],
        additional_findings_status="none_documented",
        quotes=[R1_PRIMARY_QUOTE, R1_ABSENCE_QUOTE],
    )

    result = extract_report(
        f17(connection),
        R1,
        extractor=replaced_draft(R1, CONTRADICTORY_R1, contradictory),
    )

    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("ambiguous", "additional_findings_status")
    ]
    assert result.event.additional_findings_status == "reported"
    assert single_variant_verdict(result.event) == "multiple_causal_findings"


def test_an_open_reading_of_further_findings_is_ambiguous(
    connection: sqlite3.Connection, replace_report
):
    replace_report(R1, BENIGN_SECOND_R1)
    open_reading = ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings_status="ambiguous",
        quotes=[R1_PRIMARY_QUOTE],
    )

    result = extract_report(
        f17(connection),
        R1,
        extractor=replaced_draft(R1, BENIGN_SECOND_R1, open_reading),
    )

    assert result.event.additional_findings_status == "ambiguous"
    assert single_variant_verdict(result.event) == "specialist_review"


def test_a_causality_the_domain_cannot_settle_is_unknown():
    assert classification_causality("pathogenic") == "causal"
    assert classification_causality("Likely  Pathogenic") == "causal"
    assert classification_causality("variant of uncertain significance") == "causal"
    assert classification_causality("benign") == "non_causal"
    assert classification_causality(None) == "unknown"
    assert classification_causality("risk factor") == "unknown"


# --- the domain refuses an inconsistent event -------------------------------


def event(**overrides) -> ClinicalEvent:
    """Build a valid R1 clinical event with optional field overrides."""
    fields = {
        "document_id": R1,
        "family_id": F17,
        "person_id": "F17-P1",
        "document_type": "lab_report",
        "event_date": date(2019, 3, 5),
        "laboratory_id": DEMO_LABORATORY,
    }
    return ClinicalEvent(**{**fields, **overrides})


def reference(quote: str = R1_ABSENCE_QUOTE) -> EvidenceRef:
    """An evidence reference into report R1 quoting the given text."""
    return EvidenceRef(document_id=R1, quote=quote, locator="paragraph 1")


def test_reported_status_without_a_finding_is_rejected():
    with pytest.raises(ValidationError):
        event(additional_findings_status="reported")


def test_a_finding_claim_without_evidence_is_rejected():
    with pytest.raises(ValidationError):
        Finding(variant_key="V22", classification="likely pathogenic")


def test_a_finding_cannot_cite_evidence_outside_the_event_pool():
    outside = reference("A second finding V22 in MYH7 is also likely pathogenic.")
    finding = Finding(
        variant_key="V22",
        classification="likely pathogenic",
        evidence=[outside],
        claim_evidence={"variant_key": [outside], "classification": [outside]},
    )

    with pytest.raises(ValidationError):
        event(
            evidence=[reference()],
            additional_findings=[finding],
            additional_findings_status="reported",
        )


def test_f71_laboratory_metadata_never_reaches_an_f17_event(
    connection: sqlite3.Connection,
):
    scope = f17(connection)
    extractor = FixtureExtractor()

    events = [
        extract_report(scope, meta.document_id, extractor=extractor).event
        for meta in scope.document_meta()
    ]
    amendment = extract_amendment(scope, A1, extractor=extractor).event

    payload = "".join(model.model_dump_json() for model in [*events, amendment])
    assert F71_LABORATORY not in payload
    assert DEMO_LABORATORY in payload, "the F17 laboratory is the one that appears"
    assert any(model.laboratory_id == DEMO_LABORATORY for model in events)
