"""Typed extraction for one authorized document.

One document goes in. One typed event comes out, or the issues that stopped
it. Identity (document ID, family, person, type, date) comes from the stored
row and never from the adapter, so a reply cannot claim to describe another
record or another family.

A claim survives only when its quote occurs verbatim in the stored text. The
verified quote keeps the character span the app highlights, so a counselor
opens the exact words rather than a summary. A quote the text does not
contain is rejected and surfaced; it never becomes evidence.

This module reads the database and never writes to it, so extraction cannot
assign a review or create a task. The adapters live in `app.fireworks` and
`app.extraction_fixtures`; `app.model.build_extractor` picks one.
"""

from datetime import date
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.access import Amendment, Document, FamilyScope
from app.domain import (
    AMENDMENT_CLAIM_FIELDS,
    CLAIM_FIELDS,
    AmendmentEvent,
    ClinicalEvent,
    DocumentType,
    EvidenceRef,
    Span,
)

#: A record kind the adapter may be given.
RecordType = DocumentType | Literal["amendment"]

#: What a counselor can be shown instead of a silent decision.
IssueCode = Literal[
    "unverified_quote",  # the source does not contain the quote
    "missing_field",  # the document does not state a field its type must state
    "invalid_response",  # the adapter could not return a usable draft
    "ambiguous",  # two readings the document leaves open
]

#: The fields a document of each type must state. A field the adapter leaves
#: empty becomes a review issue; extraction never invents one.
REQUIRED_FIELDS: dict[DocumentType, tuple[str, ...]] = {
    "lab_report": ("variant_key", "classification"),
    "test_result": ("variant_key", "test_result"),
    "discharge_letter": ("variant_key", "plan", "stated_reason"),
    "clinic_note": ("plan",),
    "letter": ("plan",),
}

#: The fields an amendment must state.
AMENDMENT_REQUIRED_FIELDS = (
    "variant_key",
    "names_report_id",
    "previous_classification",
    "revised_classification",
)


class ExtractionIssue(BaseModel):
    """One reason a counselor must look, tied to the record that raised it."""

    code: IssueCode
    record_id: str
    field: str | None = None
    detail: str


class ExtractionInput(BaseModel):
    """The one record an adapter may see, and nothing else."""

    record_id: str
    record_kind: Literal["report", "amendment"]
    document_type: RecordType
    document_date: date
    text: str


class ExtractionDraft(BaseModel):
    """Adapter output, parsed at the boundary.

    The draft carries claims and quotes only. Identity fields are absent on
    purpose, and an adapter that returns one is rejected rather than trusted.
    A blank string means the document does not state the field.
    """

    model_config = ConfigDict(extra="forbid")

    variant_key: str | None = None
    classification: str | None = None
    previous_classification: str | None = None
    revised_classification: str | None = None
    names_report_id: str | None = None
    test_result: Literal["positive", "negative", "not_tested"] | None = None
    plan: str | None = None
    stated_reason: str | None = None
    uncertainty: str | None = None
    quotes: list[str] = Field(default_factory=list)
    ambiguity: list[str] = Field(default_factory=list)

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_absent(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    def claim_fields(self) -> list[str]:
        """The report claims this draft states."""
        return [name for name in CLAIM_FIELDS if getattr(self, name) is not None]

    def amendment_claim_fields(self) -> list[str]:
        """The amendment claims this draft states."""
        return [
            name
            for name in AMENDMENT_CLAIM_FIELDS
            if getattr(self, name) is not None
        ]


class ExtractionAdapterError(Exception):
    """An adapter could not return a usable draft."""


class QuoteNotVerbatim(Exception):
    """A quote the stored text does not contain character for character."""


class Extractor(Protocol):
    """One adapter. Given one authorized record, return one draft."""

    name: str

    def extract(self, source: ExtractionInput) -> ExtractionDraft: ...


class ReportExtraction(BaseModel):
    document_id: str
    event: ClinicalEvent | None
    issues: list[ExtractionIssue] = Field(default_factory=list)


class AmendmentExtraction(BaseModel):
    amendment_id: str
    event: AmendmentEvent | None
    issues: list[ExtractionIssue] = Field(default_factory=list)


def resolve_quote(text: str, quote: str) -> Span:
    """Return the span of the first exact occurrence of one quote.

    The comparison is exact. Case folding or whitespace repair would make the
    app highlight words the document does not contain.
    """
    if not quote.strip():
        raise QuoteNotVerbatim("an empty quote is not evidence")
    start = text.find(quote)
    if start < 0:
        raise QuoteNotVerbatim(quote)
    return Span(start=start, end=start + len(quote))


def paragraph_locator(text: str, span: Span) -> str:
    """Name the paragraph a span falls in."""
    return f"paragraph {text.count(chr(10), 0, span.start) + 1}"


def verify_quotes(
    source: ExtractionInput, quotes: list[str]
) -> tuple[list[EvidenceRef], list[ExtractionIssue]]:
    """Keep the quotes the stored text contains and report the rest."""
    references: list[EvidenceRef] = []
    issues: list[ExtractionIssue] = []
    for quote in quotes:
        try:
            span = resolve_quote(source.text, quote)
        except QuoteNotVerbatim:
            issues.append(
                ExtractionIssue(
                    code="unverified_quote",
                    record_id=source.record_id,
                    detail=quote,
                )
            )
            continue
        references.append(
            EvidenceRef(
                document_id=source.record_id,
                quote=quote,
                locator=paragraph_locator(source.text, span),
                span=span,
            )
        )
    return references, issues


def extract_report(
    scope: FamilyScope, document_id: str, *, extractor: Extractor
) -> ReportExtraction:
    """Extract one report. The scope authorizes it before any text is read."""
    document = scope.read_document(document_id)
    source = report_input(document)
    draft, issues = _draft(extractor, source)
    if draft is None:
        return ReportExtraction(document_id=document_id, event=None, issues=issues)
    references, quote_issues = verify_quotes(source, draft.quotes)
    issues += quote_issues
    issues += _missing_fields(source, REQUIRED_FIELDS[document.document_type], draft)
    issues += _ambiguity(source, draft)

    if draft.claim_fields() and not references:
        return ReportExtraction(
            document_id=document_id,
            event=None,
            issues=[
                *issues,
                ExtractionIssue(
                    code="unverified_quote",
                    record_id=document_id,
                    detail="no quote survived verification, so no claim was kept",
                ),
            ],
        )

    return ReportExtraction(
        document_id=document_id,
        event=ClinicalEvent(
            document_id=document.document_id,
            family_id=document.family_id,
            person_id=document.person_id,
            document_type=document.document_type,
            event_date=document.document_date,
            variant_key=draft.variant_key,
            classification=draft.classification,
            test_result=draft.test_result,
            plan=draft.plan,
            stated_reason=draft.stated_reason,
            uncertainty=draft.uncertainty,
            evidence=references,
        ),
        issues=issues,
    )


def extract_amendment(
    scope: FamilyScope, amendment_id: str, *, extractor: Extractor
) -> AmendmentExtraction:
    """Extract one amendment. The scope authorizes it before any text is read."""
    amendment = scope.read_amendment(amendment_id)
    source = amendment_input(amendment)
    draft, issues = _draft(extractor, source)
    if draft is None:
        return AmendmentExtraction(
            amendment_id=amendment_id, event=None, issues=issues
        )
    references, quote_issues = verify_quotes(source, draft.quotes)
    issues += quote_issues
    issues += _missing_fields(source, AMENDMENT_REQUIRED_FIELDS, draft)
    issues += _ambiguity(source, draft)

    if (
        draft.names_report_id is not None
        and draft.names_report_id != amendment.names_report_id
    ):
        issues.append(
            ExtractionIssue(
                code="ambiguous",
                record_id=amendment_id,
                field="names_report_id",
                detail=(
                    f"the letter names {draft.names_report_id}; "
                    f"the stored record names {amendment.names_report_id}"
                ),
            )
        )

    if draft.amendment_claim_fields() and not references:
        return AmendmentExtraction(
            amendment_id=amendment_id,
            event=None,
            issues=[
                *issues,
                ExtractionIssue(
                    code="unverified_quote",
                    record_id=amendment_id,
                    detail="no quote survived verification, so no claim was kept",
                ),
            ],
        )

    return AmendmentExtraction(
        amendment_id=amendment_id,
        event=AmendmentEvent(
            amendment_id=amendment.amendment_id,
            family_id=amendment.family_id,
            names_report_id=amendment.names_report_id,
            event_date=amendment.document_date,
            variant_key=draft.variant_key,
            previous_classification=draft.previous_classification,
            revised_classification=draft.revised_classification,
            evidence=references,
        ),
        issues=issues,
    )


def report_input(document: Document) -> ExtractionInput:
    """What an adapter sees for one authorized report."""
    return ExtractionInput(
        record_id=document.document_id,
        record_kind="report",
        document_type=document.document_type,
        document_date=document.document_date,
        text=document.original_text,
    )


def amendment_input(amendment: Amendment) -> ExtractionInput:
    """What an adapter sees for one authorized amendment."""
    return ExtractionInput(
        record_id=amendment.amendment_id,
        record_kind="amendment",
        document_type="amendment",
        document_date=amendment.document_date,
        text=amendment.original_text,
    )


def _draft(
    extractor: Extractor, source: ExtractionInput
) -> tuple[ExtractionDraft | None, list[ExtractionIssue]]:
    """Ask one adapter. A failed reply is not a draft that states nothing."""
    try:
        return extractor.extract(source), []
    except ExtractionAdapterError as error:
        return None, [
            ExtractionIssue(
                code="invalid_response",
                record_id=source.record_id,
                detail=str(error),
            )
        ]


def _missing_fields(
    source: ExtractionInput, required: tuple[str, ...], draft: ExtractionDraft
) -> list[ExtractionIssue]:
    return [
        ExtractionIssue(
            code="missing_field",
            record_id=source.record_id,
            field=name,
            detail=f"{source.document_type} does not state {name}",
        )
        for name in required
        if getattr(draft, name) is None
    ]


def _ambiguity(
    source: ExtractionInput, draft: ExtractionDraft
) -> list[ExtractionIssue]:
    return [
        ExtractionIssue(code="ambiguous", record_id=source.record_id, detail=note)
        for note in draft.ambiguity
    ]
