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
GateReason = Literal[
    "finding_mismatch",
    "report_mismatch",
    "no_downgrade",
    "multiple_causal_findings",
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
    """Decide whether one amendment triggers review for one authorized family."""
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
