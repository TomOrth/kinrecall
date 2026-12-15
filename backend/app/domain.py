"""Typed events and evidence references for the KinRecall demo domain.

SQLite stores the original documents verbatim. These models describe the
typed event layer that document extraction fills in later. Every clinical
claim must point back at verbatim evidence in a stored document.
"""

from collections.abc import Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

#: The document kinds the demo stores in `reports`.
DocumentType = Literal[
    "lab_report", "test_result", "discharge_letter", "clinic_note", "letter"
]

#: Fields that assert a clinical fact rather than describe the document.
CLAIM_FIELDS = (
    "variant_key",
    "classification",
    "test_result",
    "plan",
    "stated_reason",
    "uncertainty",
)

#: Fields an amendment asserts. A report reference is metadata, not a claim.
AMENDMENT_CLAIM_FIELDS = (
    "variant_key",
    "previous_classification",
    "revised_classification",
)


def missing_evidence_claims(
    claims: Sequence[str],
    evidence: list["EvidenceRef"],
    claim_evidence: dict[str, list["EvidenceRef"]],
) -> list[str]:
    """Name the stated claims with no evidence reference of their own.

    A claim counts as supported only when its entry in `claim_evidence`
    names references from `evidence`. A pooled list cannot say which
    excerpt carries which claim.
    """
    return [
        name
        for name in claims
        if not claim_evidence.get(name)
        or any(ref not in evidence for ref in claim_evidence[name])
    ]


class Span(BaseModel):
    """A half-open character range in one stored document.

    The range is what the app highlights when a counselor opens the source.
    An empty or reversed range cannot be built.
    """

    start: int = Field(ge=0)
    end: int = Field(ge=0)

    @model_validator(mode="after")
    def end_follows_start(self) -> "Span":
        if self.end <= self.start:
            raise ValueError(f"span end {self.end} must follow start {self.start}")
        return self


class EvidenceRef(BaseModel):
    """A verbatim quote tied to one location in one stored document.

    `span` is set by extraction, which derives it from an exact match in the
    stored text. A reference a human writes may leave it out.
    """

    document_id: str
    quote: str
    locator: str
    span: Span | None = None


class ClinicalEvent(BaseModel):
    """One typed event extracted from one document.

    The demo documents state different subsets of the clinical fields, so
    they are optional. A document that asserts a claim must reference the
    evidence it asserts it from.
    """

    document_id: str
    family_id: str
    person_id: str
    document_type: str
    event_date: date
    variant_key: str | None = None
    classification: str | None = None
    test_result: Literal["positive", "negative", "not_tested", None] = None
    plan: str | None = None
    stated_reason: str | None = None
    uncertainty: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)

    #: The evidence references that state each claim's own value. A claim
    #: field with no entry was not supported and extraction dropped it.
    claim_evidence: dict[str, list[EvidenceRef]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def claims_carry_evidence(self) -> "ClinicalEvent":
        stated = [name for name in CLAIM_FIELDS if getattr(self, name) is not None]
        unsupported = missing_evidence_claims(stated, self.evidence, self.claim_evidence)
        if unsupported:
            raise ValueError(
                f"{self.document_id} asserts {', '.join(unsupported)} "
                "with no evidence reference of its own"
            )
        return self


class AmendmentEvent(BaseModel):
    """One typed amendment: the finding it revises and both classifications.

    The report reference comes from the stored row. A letter that names a
    different report is surfaced by extraction, not written over the record.
    """

    amendment_id: str
    family_id: str
    names_report_id: str | None = None
    event_date: date
    variant_key: str | None = None
    previous_classification: str | None = None
    revised_classification: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)
    #: The evidence references that state each claim's own value.
    claim_evidence: dict[str, list[EvidenceRef]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def claims_carry_evidence(self) -> "AmendmentEvent":
        stated = [
            name
            for name in AMENDMENT_CLAIM_FIELDS
            if getattr(self, name) is not None
        ]
        unsupported = missing_evidence_claims(stated, self.evidence, self.claim_evidence)
        if unsupported:
            raise ValueError(
                f"{self.amendment_id} asserts {', '.join(unsupported)} "
                "with no evidence reference of its own"
            )
        return self
