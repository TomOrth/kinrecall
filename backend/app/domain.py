"""Typed events and evidence references for the KinRecall demo domain.

SQLite stores the original documents verbatim. These models describe the
typed event layer that document extraction fills in later. Every clinical
claim must point back at verbatim evidence in a stored document.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

#: Fields that assert a clinical fact rather than describe the document.
_CLAIM_FIELDS = (
    "variant_key",
    "classification",
    "test_result",
    "plan",
    "stated_reason",
    "uncertainty",
)


class EvidenceRef(BaseModel):
    """A verbatim quote tied to one location in one stored document."""

    document_id: str
    quote: str
    locator: str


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
        claims = [field for field in _CLAIM_FIELDS if getattr(self, field) is not None]
        if claims and not self.evidence:
            raise ValueError(
                f"{self.document_id} asserts {', '.join(claims)} with no evidence reference"
            )
        return self
