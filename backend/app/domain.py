"""Typed events and evidence references for the KinRecall demo domain.

SQLite stores the original documents verbatim. These models describe the
typed event layer that document extraction fills in later. Every clinical
claim must point back at verbatim evidence in a stored document.
"""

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


def require_evidence(
    record_id: str, claims: list[str], evidence: list["EvidenceRef"]
) -> None:
    """Reject a typed event that asserts a claim without a source reference."""
    if claims and not evidence:
        raise ValueError(
            f"{record_id} asserts {', '.join(claims)} with no evidence reference"
        )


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

    @model_validator(mode="after")
    def claims_carry_evidence(self) -> "ClinicalEvent":
        require_evidence(
            self.document_id,
            [name for name in CLAIM_FIELDS if getattr(self, name) is not None],
            self.evidence,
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

    @model_validator(mode="after")
    def claims_carry_evidence(self) -> "AmendmentEvent":
        require_evidence(
            self.amendment_id,
            [
                name
                for name in AMENDMENT_CLAIM_FIELDS
                if getattr(self, name) is not None
            ],
            self.evidence,
        )
        return self
