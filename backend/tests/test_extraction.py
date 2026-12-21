"""Document extraction from issue #5.

Every case runs offline against the seeded F17 history through the fixture
adapter. Identity comes from the stored row, a quote the source does not
contain is rejected, and extraction writes nothing.
"""

from datetime import date

import pytest
from sqlalchemy import text
from sqlmodel import Session
from pydantic import ValidationError

from app.core.access import ConflictingIdentity, resolve_scope
from app.core.domain import EvidenceRef
from app.extraction import (
    ExtractionDraft,
    canonical_classification,
    classification_mentions,
    extract_amendment,
    extract_report,
    stated_test_result,
)
from app.extraction.fixtures import (
    DECLINED_R2,
    FORMAT_ONLY_AMENDMENT,
    ORTHOPEDIC_R3,
    TWO_FINDING_R1,
    FixtureExtractor,
    fixture_key,
)

F17 = "F17"
MAYA = "F17-P2"
R2 = "R2"
R2_TEXT = "Targeted familial analysis for V17 was negative."


def drafts(*, text: str = R2_TEXT, **overrides: ExtractionDraft) -> FixtureExtractor:
    """Replace one recorded draft for exact document content."""
    ((record_id, draft),) = overrides.items()
    return FixtureExtractor(
        {**FixtureExtractor().drafts, fixture_key(record_id, text): draft}
    )


def table_counts(session: Session) -> dict[str, int]:
    """Row count per table in the open database."""
    tables = session.scalars(
        text("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
    ).all()
    return {
        table: session.scalar(text(f"SELECT COUNT(*) FROM {table}"))
        for table in tables
    }


def test_r2_end_to_end(session: Session):
    scope = resolve_scope(session, family_id=F17)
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


def test_identity_comes_from_the_stored_row(session: Session):
    scope = resolve_scope(session, family_id=F17)

    with pytest.raises(ValidationError):
        ExtractionDraft(
            document_id="R9",
            family_id="F71",
            person_id="F71-P1",
            variant_key="V17",
        )

    event = extract_report(scope, R2, extractor=FixtureExtractor()).event
    assert (event.document_id, event.family_id, event.person_id) == (R2, F17, MAYA)


def test_a_fabricated_quote_is_rejected_and_surfaced(session: Session):
    scope = resolve_scope(session, family_id=F17)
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
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)
    mixed = ExtractionDraft(
        variant_key="V17",
        test_result="negative",
        quotes=[R2_TEXT, "Testing for V17 was declined."],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=mixed))

    assert [reference.quote for reference in result.event.evidence] == [R2_TEXT]
    assert [issue.detail for issue in result.issues] == ["Testing for V17 was declined."]


def test_a_reflowed_quote_is_not_verbatim(session: Session):
    scope = resolve_scope(session, family_id=F17)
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


def test_a_missing_required_field_is_surfaced(session: Session):
    scope = resolve_scope(session, family_id=F17)
    incomplete = ExtractionDraft(variant_key="V17", quotes=[R2_TEXT])

    result = extract_report(scope, R2, extractor=drafts(R2=incomplete))

    assert result.event.test_result is None
    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("missing_field", "test_result")
    ]


def test_an_ambiguous_reading_is_surfaced_not_decided(session: Session):
    scope = resolve_scope(session, family_id=F17)
    recalled = ExtractionDraft(
        plan="We have requested the original report.",
        uncertainty="Family recalls a normal test elsewhere.",
        quotes=[
            "Family recalls a normal test elsewhere. We have requested the "
            "original report."
        ],
        ambiguity=["the recalled test is not identified by name or target"],
    )

    result = extract_report(
        scope,
        "R6",
        extractor=drafts(
            text=scope.read_document("R6").original_text, **{"R6": recalled}
        ),
    )

    assert result.event.uncertainty == "Family recalls a normal test elsewhere."
    assert [(issue.code, issue.detail) for issue in result.issues] == [
        ("ambiguous", "the recalled test is not identified by name or target")
    ]


def test_an_unauthorized_document_never_reaches_the_adapter(
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)
    extractor = FixtureExtractor()

    with pytest.raises(ConflictingIdentity):
        extract_report(scope, "R71-1", extractor=extractor)

    assert extractor.requests == [], "no text may reach an adapter before the check"


def test_extraction_writes_nothing(session: Session):
    scope = resolve_scope(session, family_id=F17)
    before = table_counts(session)

    extractor = FixtureExtractor()
    for meta in scope.document_meta():
        extract_report(scope, meta.document_id, extractor=extractor)
    extract_amendment(scope, "A1", extractor=extractor)

    assert table_counts(session) == before, "extraction cannot create a task"


def test_a1_extracts_the_report_reference_and_both_classifications(
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)

    result = extract_amendment(scope, "A1", extractor=FixtureExtractor())
    event = result.event

    assert result.issues == []
    assert event.names_report_id == "R1"
    assert event.variant_key == "V17"
    assert event.previous_classification == "likely pathogenic"
    assert event.revised_classification == "variant of uncertain significance"
    assert isinstance(event.evidence[0], EvidenceRef)
    assert event.evidence[0].document_id == "A1"


def test_a_variant_the_document_does_not_name_is_dropped(
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)
    wrong_variant = ExtractionDraft(
        variant_key="V18",
        test_result="negative",
        quotes=[R2_TEXT],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=wrong_variant))

    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "variant_key")
    ]
    assert result.event.variant_key is None, "a claim no quote states is not kept"
    assert result.event.test_result == "negative", "the supported claim survives"
    assert result.event.claim_evidence["test_result"][0].quote == R2_TEXT


def test_an_unrelated_quotation_supports_no_claim(session: Session):
    scope = resolve_scope(session, family_id=F17)
    unrelated = ExtractionDraft(
        variant_key="V18",
        test_result="positive",
        quotes=["Targeted familial analysis"],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=unrelated))

    assert result.event is None, "one verbatim quote cannot carry two wrong claims"
    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "variant_key"),
        ("unsupported_claim", "test_result"),
        ("unsupported_claim", None),
    ]


def test_an_inverted_test_result_is_flagged_and_the_supported_claim_kept(
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)
    inverted = ExtractionDraft(
        variant_key="V17",
        test_result="positive",
        quotes=[R2_TEXT],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=inverted))

    assert result.event.variant_key == "V17"
    assert result.event.test_result is None
    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "test_result")
    ]


def test_a_negated_term_does_not_support_the_claim(
    session: Session, replace_report
):
    text = "Targeted familial analysis for V17 was not negative."
    replace_report(R2, text)
    scope = resolve_scope(session, family_id=F17)
    negated = ExtractionDraft(
        variant_key="V17",
        test_result="negative",
        quotes=[text],
    )

    result = extract_report(scope, R2, extractor=drafts(text=text, R2=negated))

    assert result.event.variant_key == "V17"
    assert result.event.test_result is None, "a negated term supports nothing"
    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "test_result")
    ]


def test_a_claim_never_borrows_support_from_a_longer_identifier(
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)
    partial_id = ExtractionDraft(
        variant_key="V1",
        test_result="negative",
        quotes=[R2_TEXT],
    )

    result = extract_report(scope, R2, extractor=drafts(R2=partial_id))

    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "variant_key")
    ]
    assert result.event.variant_key is None


def test_a_classification_does_not_borrow_support_from_a_longer_term(
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)
    r1_quote = "Our finding V17 in MYBPC3 is classified as likely pathogenic."
    shorter_term = ExtractionDraft(
        variant_key="V17",
        classification="pathogenic",
        quotes=[r1_quote],
    )

    result = extract_report(
        scope,
        "R1",
        extractor=drafts(
            text=scope.read_document("R1").original_text, R1=shorter_term
        ),
    )

    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("unsupported_claim", "classification")
    ]
    assert result.event.classification is None
    assert result.event.variant_key == "V17"


def test_a_report_reference_the_letter_changes_is_surfaced(
    session: Session,
):
    scope = resolve_scope(session, family_id=F17)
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

    result = extract_amendment(
        scope,
        "A1",
        extractor=drafts(
            text=scope.read_amendment("A1").original_text, A1=retargeted
        ),
    )

    assert result.event.names_report_id == "R1", "the stored record names the report"
    assert [(issue.code, issue.field) for issue in result.issues] == [
        ("ambiguous", "names_report_id"),
        ("unsupported_claim", "names_report_id"),
    ], "the quote does not state R9, so the reference needs a human too"


def test_every_seeded_record_extracts_without_an_issue(session: Session):
    scope = resolve_scope(session, family_id=F17)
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
    session: Session,
):
    scope = resolve_scope(session, family_id="F71")

    result = extract_report(scope, "R71-1", extractor=FixtureExtractor())

    assert result.event.family_id == "F71"
    assert result.event.person_id == "F71-P1"


def test_fixture_versions_follow_amendment_content(
    session: Session, replace_amendment
):
    scope = resolve_scope(session, family_id=F17)
    extractor = FixtureExtractor()
    original_text = scope.read_amendment("A1").original_text

    original = extract_amendment(scope, "A1", extractor=extractor)
    replace_amendment("A1", original_text.replace("V17", "V18"))
    changed = extract_amendment(scope, "A1", extractor=extractor)
    replace_amendment("A1", original_text)
    restored = extract_amendment(scope, "A1", extractor=extractor)

    assert original.event.variant_key == "V17"
    assert changed.issues == []
    assert changed.event.variant_key == "V18"
    assert restored.issues == []
    assert restored.event.variant_key == "V17"


def test_unknown_fixture_content_is_an_explicit_issue(
    session: Session, replace_report
):
    replace_report(R2, "Targeted familial analysis for V19 was negative.")
    scope = resolve_scope(session, family_id=F17)

    result = extract_report(scope, R2, extractor=FixtureExtractor())

    assert result.event is None
    assert [(issue.code, issue.record_id) for issue in result.issues] == [
        ("unsupported_fixture", R2)
    ]


@pytest.mark.parametrize(
    ("document_id", "text", "field", "expected"),
    [
        ("R1", TWO_FINDING_R1, "variant_key", "V17"),
        (R2, DECLINED_R2, "test_result", "not_tested"),
        ("R3", ORTHOPEDIC_R3, "plan", "discharged her from orthopedics"),
    ],
)
def test_modified_regression_reports_have_recorded_drafts(
    session: Session,
    replace_report,
    document_id: str,
    text: str,
    field: str,
    expected: str,
):
    replace_report(document_id, text)
    scope = resolve_scope(session, family_id=F17)

    result = extract_report(scope, document_id, extractor=FixtureExtractor())

    assert result.issues == []
    assert getattr(result.event, field) == expected


def test_format_only_amendment_has_its_own_recorded_draft(
    session: Session, replace_amendment
):
    replace_amendment("A1", FORMAT_ONLY_AMENDMENT)
    scope = resolve_scope(session, family_id=F17)

    result = extract_amendment(scope, "A1", extractor=FixtureExtractor())

    assert result.issues == []
    assert result.event.previous_classification == "likely pathogenic"
    assert result.event.revised_classification == "likely pathogenic"


def test_a_short_classification_form_names_the_full_value():
    """The eval archive writes "uncertain significance" for the same value."""
    mentions = classification_mentions(
        "revised from likely pathogenic to uncertain significance"
    )

    assert [value for _, value in mentions] == [
        "likely pathogenic",
        "variant of uncertain significance",
    ]
    assert canonical_classification("Uncertain  Significance") == (
        "variant of uncertain significance"
    )
    assert canonical_classification("a variant of uncertain significance") == (
        "variant of uncertain significance"
    )


def test_a_classification_with_an_article_is_canonical_before_verification(
    session: Session,
):
    """A live reply phrases the term with an article; it is still the term."""
    scope = resolve_scope(session, family_id=F17)
    wording = ExtractionDraft(
        variant_key="V17",
        names_report_id="R1",
        previous_classification="likely pathogenic",
        revised_classification="a variant of uncertain significance",
        quotes=[
            "Amendment to R1.",
            "MYBPC3 finding V17 is revised from likely pathogenic to a variant of "
            "uncertain significance.",
        ],
    )

    result = extract_amendment(
        scope,
        "A1",
        extractor=drafts(
            text=scope.read_amendment("A1").original_text, A1=wording
        ),
    )

    assert result.issues == []
    assert result.event is not None
    assert result.event.revised_classification == (
        "variant of uncertain significance"
    )


def test_a_longer_classification_form_covers_the_shorter_one():
    mentions = classification_mentions("classified as likely pathogenic")

    assert [value for _, value in mentions] == ["likely pathogenic"]


def test_a_test_result_reads_a_distant_negator():
    """The negator sits words away from the verb, so a window cannot see it."""
    assert stated_test_result("No MYBPC3 MOCK-3106 detected.") == "negative"
    assert (
        stated_test_result("Targeted testing did not detect MYBPC3 MOCK-4101.")
        == "negative"
    )
    assert stated_test_result("Familial MYBPC3 MOCK-3101 detected.") == "positive"
    assert (
        stated_test_result("Patient declined targeted MYBPC3 MOCK-3102 analysis.")
        == "not_tested"
    )
    assert (
        stated_test_result("Echo normal. No copy of the molecular test in our file.")
        is None
    ), "a missing copy of a report states no result"


def test_a_single_finding_phrase_documents_absence(
    session: Session, replace_report
):
    """A report that says "single familial finding" states no other one."""
    text = "HCM. Single familial finding V17 classified as likely pathogenic."
    replace_report("R1", text)
    scope = resolve_scope(session, family_id=F17)
    draft = ExtractionDraft(
        variant_key="V17",
        classification="likely pathogenic",
        additional_findings_status="none_documented",
        quotes=[
            "HCM.",
            "Single familial finding V17 classified as likely pathogenic.",
        ],
    )

    result = extract_report(scope, "R1", extractor=drafts(text=text, R1=draft))

    assert result.event is not None
    assert result.event.additional_findings_status == "none_documented"
    assert result.issues == []
