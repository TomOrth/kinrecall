"""The amendment review preview contract.

One amendment goes in, one preview comes out. The preview holds a gate
verdict and one route per relative. The gate answers "does this amendment
trigger family review at all" (#6). The routes answer "what does each
relative's record show" (#7). Assignment (#9) writes a durable task and the
next preview shows it, so replaying an amendment never duplicates work.

Issue #3 fixes this shape and the ten expectations in
`tests/test_review_contract.py`. The engine lands in #6 and #7. Until then
the functions below are stubs that return an empty preview, so the contract
tests fail on unmet behavior rather than on imports or setup.

The gate's inputs are typed facts, not a second reading of the text. An
event carries the issuing laboratory and the report's own statement about
further findings, so same-laboratory matching and the multi-finding rule
read fields rather than parse prose.
"""

import sqlite3
from typing import Literal

from pydantic import BaseModel

#: What a counselor does with one relative's record.
#: review_discharge  - the discharge relied on the amended finding
#: reconcile_active  - care already resumed; keep the review, no new request
#: missing_evidence  - a claim the clinic cannot support with a stored report
#: manual_review     - conflicting or withdrawn evidence a human must judge
Route = Literal["review_discharge", "reconcile_active", "missing_evidence", "manual_review"]

#: Why an amendment does or does not trigger review.
#: finding_mismatch             the amendment revises a different finding
#: report_mismatch              the report it names is not in this family
#: no_downgrade                 the revision is not a downgrade
#: multiple_causal_findings     the report carries a second causal finding
#: laboratory_mismatch          the amendment came from another laboratory
#: laboratory_missing           one record carries no laboratory identity
#: additional_findings_unknown  the report does not say whether more exist
GateReason = Literal[
    "finding_mismatch",
    "report_mismatch",
    "no_downgrade",
    "multiple_causal_findings",
    "laboratory_mismatch",
    "laboratory_missing",
    "additional_findings_unknown",
]


class AmendmentGate(BaseModel):
    """The single-variant decision that runs before any relative is read."""

    amendment_id: str
    status: Literal["qualifies", "outside_trigger"]
    reason: GateReason | None = None
    #: The finding the amendment revises, and the finding the named report
    #: carries. Both are shown so a mismatch is visible, not inferred.
    amendment_finding: str | None = None
    report_finding: str | None = None
    #: The laboratory that issued each record, shown for the same reason.
    #: None means the stored record carries no laboratory identity.
    amendment_laboratory: str | None = None
    report_laboratory: str | None = None


class PersonReview(BaseModel):
    """One relative's route, with the documents a counselor can open."""

    person_id: str
    route: Route
    #: Document IDs only. Every citation resolves to a stored verbatim source.
    citations: list[str]
    #: Set when this person already has an assignment for this amendment.
    task_id: str | None = None


class ReviewPreview(BaseModel):
    amendment_id: str
    family_id: str
    #: None until the gate is implemented.
    gate: AmendmentGate | None
    #: Empty when the gate returns outside_trigger.
    reviews: list[PersonReview]


def gate_amendment(
    connection: sqlite3.Connection, *, amendment_id: str, family_id: str
) -> AmendmentGate | None:
    """Decide whether one amendment triggers review for one authorized family.

    #6 answers this from the domain facts, not from a new reading of the text:
    `domain.match_laboratory` compares the amendment's laboratory with the
    named report's, and `domain.single_variant_verdict` says whether the report
    qualifies for the single-variant rule. Neither runs here yet.
    """
    return None


def preview_amendment(
    connection: sqlite3.Connection, *, amendment_id: str, family_id: str
) -> ReviewPreview:
    """Preview one amendment against the immutable history of one family."""
    gate = gate_amendment(connection, amendment_id=amendment_id, family_id=family_id)
    return ReviewPreview(
        amendment_id=amendment_id, family_id=family_id, gate=gate, reviews=[]
    )


def assign_review(
    connection: sqlite3.Connection,
    *,
    amendment_id: str,
    person_id: str,
    review_type: Route,
    owner: str,
) -> str:
    """Persist one human decision and return its task ID. Idempotent per key."""
    raise NotImplementedError("review assignment lands in #9")
