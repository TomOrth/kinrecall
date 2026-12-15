"""The amendment review preview contract.

One amendment goes in, one preview comes out. The preview holds a gate
verdict and one route per relative. The gate answers "does this amendment
trigger family review at all" (#6). The routes answer "what does each
relative's record show" (#7) and live in `app.routes`. Assignment (#9) writes
a durable task, and the next preview shows it, so replaying an amendment
never duplicates work.

Issue #3 fixes this shape and the ten expectations in
`tests/test_review_contract.py`. The gate landed in #6 and the routes in #7,
so a preview that qualifies now lists every relative whose record makes a
claim about the amended finding.

The gate's inputs are typed facts, not a second reading of the text. An
event carries the issuing laboratory and the report's own statement about
further findings, so same-laboratory matching and the multi-finding rule
read fields rather than parse prose. Each check below is one question with
one answer, and the order is the tuple `GATE_CHECKS`: the first check that
answers stops the workflow, so the reason a counselor sees is the first
thing that did not agree.

A letter that only muses ("if V17 were reclassified"), or only reports a
public database entry, states no completed revision of the laboratory's own
report. Extraction is what reads that, and the event then lacks the prior or
revised classification, which the first check reports as
`incomplete_extraction`. The gate never decides that from the prose itself.
"""

import json
import sqlite3
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel

from app.access import ConflictingIdentity, RecordNotFound, resolve_scope
from app.config import Settings
from app.domain import (
    AmendmentEvent,
    ClinicalEvent,
    is_trigger_downgrade,
    match_laboratory,
    normalize_term,
    single_variant_verdict,
)
from app.extraction import Extractor, extract_amendment, extract_report
from app.model import build_extractor
from app.routes import PersonReview, Route, RouteContext, route_family

#: Why an amendment does or does not trigger review.
#: finding_mismatch             the amendment revises a different finding
#: report_mismatch              the report it names is not in this family
#: no_downgrade                 the revision is not a downgrade
#: multiple_causal_findings     the report carries a second causal finding
#: laboratory_mismatch          the amendment came from another laboratory
#: laboratory_missing           one record carries no laboratory identity
#: additional_findings_unknown  the report does not settle whether more exist
#: classification_mismatch      the amendment's prior classification is not the
#:                              classification the report states
#: chronology_mismatch          the amendment is not dated after the report
#: incomplete_extraction        the typed event lacks a fact the gate needs
GateReason = Literal[
    "finding_mismatch",
    "report_mismatch",
    "no_downgrade",
    "multiple_causal_findings",
    "laboratory_mismatch",
    "laboratory_missing",
    "additional_findings_unknown",
    "classification_mismatch",
    "chronology_mismatch",
    "incomplete_extraction",
]


class AmendmentGate(BaseModel):
    """The single-variant decision that runs before any relative is read."""

    amendment_id: str
    status: Literal["qualifies", "outside_trigger"]
    reason: GateReason | None = None
    #: The sentence a counselor reads next to the reason.
    detail: str | None = None
    #: The finding the amendment revises, and the finding the named report
    #: carries. Both are shown so a mismatch is visible, not inferred.
    amendment_finding: str | None = None
    report_finding: str | None = None
    #: The classification the amendment says it replaces, and the one the
    #: report states. Both are shown for the same reason.
    amendment_previous_classification: str | None = None
    report_classification: str | None = None
    #: The laboratory that issued each record, shown for the same reason.
    #: None means the stored record carries no laboratory identity.
    amendment_laboratory: str | None = None
    report_laboratory: str | None = None


class ReviewPreview(BaseModel):
    amendment_id: str
    family_id: str
    gate: AmendmentGate | None
    #: Empty when the gate returns outside_trigger.
    reviews: list[PersonReview]


@dataclass(frozen=True)
class GateFacts:
    """The typed facts one gate check reads.

    `report` is None only on the paths that stop before a report was read, so
    a report mismatch is still reported with the amendment's own fields.
    """

    amendment_id: str
    amendment: AmendmentEvent | None
    report: ClinicalEvent | None
    amendment_laboratory: str | None
    report_laboratory: str | None


#: One check's answer: the reason, and the sentence a counselor reads.
Verdict = tuple[GateReason, str]


def _amendment_states_a_revision(facts: GateFacts) -> Verdict | None:
    """Every fact the amendment must state, or the gate has nothing to match."""
    amendment = facts.amendment
    missing = [
        name
        for name in ("variant_key", "previous_classification", "revised_classification")
        if getattr(amendment, name) is None
    ]
    if not missing:
        return None
    return (
        "incomplete_extraction",
        f"the amendment does not state {', '.join(missing)}, "
        "so it records no completed revision",
    )


def _report_precedes_the_amendment(facts: GateFacts) -> Verdict | None:
    """An amendment revises a report that already exists."""
    amendment, report = facts.amendment, facts.report
    if report.event_date < amendment.event_date:
        return None
    return (
        "chronology_mismatch",
        f"the amendment is dated {amendment.event_date.isoformat()}, "
        f"not after the report dated {report.event_date.isoformat()}",
    )


def _laboratory_binds_the_records(facts: GateFacts) -> Verdict | None:
    """One laboratory issued both records, and both say which."""
    match = match_laboratory(
        amendment=facts.amendment_laboratory, report=facts.report_laboratory
    )
    if match == "same":
        return None
    if match == "different":
        return (
            "laboratory_mismatch",
            f"the amendment came from {facts.amendment_laboratory}, "
            f"the report from {facts.report_laboratory}",
        )
    return (
        "laboratory_missing",
        "one record carries no laboratory identity, so the origin is unproven",
    )


def _finding_matches(facts: GateFacts) -> Verdict | None:
    """The amendment revises the finding the report states, not another one."""
    amended = normalize_term(facts.amendment.variant_key)
    reported = normalize_term(facts.report.variant_key)
    if amended == reported:
        return None
    return (
        "finding_mismatch",
        f"the amendment revises {facts.amendment.variant_key}, "
        f"the report states {facts.report.variant_key}",
    )


def _prior_classification_agrees(facts: GateFacts) -> Verdict | None:
    """The amendment replaces the classification the report actually states."""
    stated = normalize_term(facts.amendment.previous_classification)
    reported = normalize_term(facts.report.classification)
    if stated == reported:
        return None
    return (
        "classification_mismatch",
        f"the amendment revises {facts.amendment.previous_classification}, "
        f"the report states {facts.report.classification}",
    )


def _revision_is_a_downgrade(facts: GateFacts) -> Verdict | None:
    """Only a causal classification revised away from causal opens the workflow."""
    previous = facts.amendment.previous_classification
    revised = facts.amendment.revised_classification
    if is_trigger_downgrade(previous=previous, revised=revised):
        return None
    return (
        "no_downgrade",
        f"{previous} revised to {revised} is not the trigger revision",
    )


def _report_is_single_variant(facts: GateFacts) -> Verdict | None:
    """The single-variant rule runs only on a report that settles its findings."""
    verdict = single_variant_verdict(facts.report)
    if verdict == "single_variant":
        return None
    if verdict == "multiple_causal_findings":
        return (
            "multiple_causal_findings",
            "the report states a second potentially causal finding, "
            "which leaves the single-variant rule",
        )
    return (
        "additional_findings_unknown",
        "the report does not settle whether another causal finding exists, "
        "so the case needs a specialist",
    )


#: The gate, in order. The first check that answers stops the workflow.
GATE_CHECKS = (
    _amendment_states_a_revision,
    _report_precedes_the_amendment,
    _laboratory_binds_the_records,
    _finding_matches,
    _prior_classification_agrees,
    _revision_is_a_downgrade,
    _report_is_single_variant,
)


def _verdict(
    facts: GateFacts,
    status: Literal["qualifies", "outside_trigger"],
    reason: GateReason | None = None,
    detail: str | None = None,
) -> AmendmentGate:
    """One gate answer, with every fact it read shown next to it."""
    amendment, report = facts.amendment, facts.report
    return AmendmentGate(
        amendment_id=facts.amendment_id,
        status=status,
        reason=reason,
        detail=detail,
        amendment_finding=amendment.variant_key if amendment else None,
        report_finding=report.variant_key if report else None,
        amendment_previous_classification=(
            amendment.previous_classification if amendment else None
        ),
        report_classification=report.classification if report else None,
        amendment_laboratory=facts.amendment_laboratory,
        report_laboratory=facts.report_laboratory,
    )


def _gate(
    connection: sqlite3.Connection,
    *,
    amendment_id: str,
    family_id: str,
    extractor: Extractor | None = None,
) -> tuple[AmendmentGate, GateFacts]:
    """Decide one amendment, and return the facts the verdict was read from.

    The amendment and the report it names are both read through one
    `FamilyScope`, so a report from another family is a `report_mismatch`
    rather than text that reaches an adapter. Extraction is the only reader
    of the prose; every check after it reads typed facts.

    The facts come back with the verdict so the route engine starts from the
    same events, instead of extracting the amendment a second time.
    """
    extractor = extractor or build_extractor(Settings())
    scope = resolve_scope(
        connection, family_id=family_id, amendment_id=amendment_id
    )
    amendment = scope.read_amendment(amendment_id)
    facts = GateFacts(
        amendment_id=amendment_id,
        amendment=None,
        report=None,
        amendment_laboratory=amendment.laboratory_id,
        report_laboratory=None,
    )

    facts = replace(
        facts,
        amendment=extract_amendment(
            scope, amendment_id, extractor=extractor
        ).event,
    )
    if facts.amendment is None:
        return (
            _verdict(
                facts,
                "outside_trigger",
                "incomplete_extraction",
                "the amendment could not be read as a typed event",
            ),
            facts,
        )

    report_id = facts.amendment.names_report_id
    if report_id is None:
        return (
            _verdict(
                facts,
                "outside_trigger",
                "report_mismatch",
                "the amendment names no report, so it revises nothing",
            ),
            facts,
        )
    try:
        report = scope.read_document(report_id)
    except (ConflictingIdentity, RecordNotFound):
        return (
            _verdict(
                facts,
                "outside_trigger",
                "report_mismatch",
                f"report {report_id} is not in the selected family",
            ),
            facts,
        )

    facts = replace(
        facts,
        report_laboratory=report.laboratory_id,
        report=extract_report(scope, report_id, extractor=extractor).event,
    )
    if facts.report is None:
        return (
            _verdict(
                facts,
                "outside_trigger",
                "incomplete_extraction",
                f"report {report_id} could not be read as a typed event",
            ),
            facts,
        )

    for check in GATE_CHECKS:
        verdict = check(facts)
        if verdict is not None:
            reason, detail = verdict
            return _verdict(facts, "outside_trigger", reason, detail), facts
    return _verdict(facts, "qualifies"), facts


def gate_amendment(
    connection: sqlite3.Connection,
    *,
    amendment_id: str,
    family_id: str,
    extractor: Extractor | None = None,
) -> AmendmentGate:
    """Decide whether one amendment triggers review for one authorized family."""
    return _gate(
        connection,
        amendment_id=amendment_id,
        family_id=family_id,
        extractor=extractor,
    )[0]


def preview_amendment(
    connection: sqlite3.Connection,
    *,
    amendment_id: str,
    family_id: str,
    extractor: Extractor | None = None,
) -> ReviewPreview:
    """Preview one amendment against the immutable history of one family.

    The routes run only for a qualified amendment, and each one is read
    through the family scope. Stored assignments are attached afterwards, so
    a replay shows the work instead of duplicating it.
    """
    extractor = extractor or build_extractor(Settings())
    gate, facts = _gate(
        connection,
        amendment_id=amendment_id,
        family_id=family_id,
        extractor=extractor,
    )
    if gate.status != "qualifies":
        return ReviewPreview(
            amendment_id=amendment_id, family_id=family_id, gate=gate, reviews=[]
        )

    scope = resolve_scope(
        connection, family_id=family_id, amendment_id=amendment_id
    )
    context = RouteContext(
        amendment_id=amendment_id,
        amendment_date=facts.amendment.event_date,
        finding=facts.amendment.variant_key,
        source_report_id=facts.report.document_id,
    )
    reviews = route_family(scope, context=context, extractor=extractor)
    return ReviewPreview(
        amendment_id=amendment_id,
        family_id=family_id,
        gate=gate,
        reviews=_with_assignments(
            connection, reviews, amendment_id=amendment_id, family_id=family_id
        ),
    )


def _with_assignments(
    connection: sqlite3.Connection,
    reviews: list[PersonReview],
    *,
    amendment_id: str,
    family_id: str,
) -> list[PersonReview]:
    """Attach stored tasks, and keep a task the current input no longer routes.

    A replay never drops an assignment. A task whose route the current input
    no longer produces is listed with the documents it was assigned with, so
    a counselor's work stays visible next to the new preview.
    """
    rows = connection.execute(
        "SELECT task_id, person_id, review_type, source_refs FROM review_tasks "
        "WHERE amendment_id = ? AND family_id = ? ORDER BY person_id, review_type",
        (amendment_id, family_id),
    ).fetchall()
    stored = {(row["person_id"], row["review_type"]): row for row in rows}
    routed: set[tuple[str, str]] = set()
    assigned: list[PersonReview] = []
    for review in reviews:
        key = (review.person_id, review.route)
        routed.add(key)
        row = stored.get(key)
        assigned.append(
            review.model_copy(update={"task_id": row["task_id"]}) if row else review
        )
    for key, row in stored.items():
        if key in routed:
            continue
        assigned.append(
            PersonReview(
                person_id=row["person_id"],
                route=row["review_type"],
                reason=(
                    "an assigned review for this relative stays open; the current "
                    "input no longer routes it this way"
                ),
                citations=json.loads(row["source_refs"]),
                task_id=row["task_id"],
            )
        )
    return assigned


def assign_review(
    connection: sqlite3.Connection,
    *,
    amendment_id: str,
    person_id: str,
    review_type: Route,
    owner: str,
    extractor: Extractor | None = None,
) -> str:
    """Persist one human decision and return its task ID. Idempotent per key.

    One amendment, person and review type is one task. Assigning the same key
    again returns the stored ID and leaves the first owner and sources in
    place, so a replay adds no duplicate. Changing an owner is #9's work.
    """
    row = connection.execute(
        "SELECT family_id FROM amendments WHERE amendment_id = ?", (amendment_id,)
    ).fetchone()
    if row is None:
        raise RecordNotFound(f"amendment {amendment_id} is not in the roster")
    family_id = row["family_id"]
    resolve_scope(
        connection,
        family_id=family_id,
        person_id=person_id,
        amendment_id=amendment_id,
    )

    preview = preview_amendment(
        connection,
        amendment_id=amendment_id,
        family_id=family_id,
        extractor=extractor,
    )
    review = next(
        (
            candidate
            for candidate in preview.reviews
            if candidate.person_id == person_id and candidate.route == review_type
        ),
        None,
    )
    if review is None:
        raise RecordNotFound(
            f"{person_id} has no {review_type} review for {amendment_id}"
        )

    connection.execute(
        "INSERT INTO review_tasks (task_id, amendment_id, family_id, person_id, "
        "review_type, owner, source_refs, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')) "
        "ON CONFLICT (amendment_id, person_id, review_type) DO NOTHING",
        (
            f"{amendment_id}-{person_id}-{review_type}",
            amendment_id,
            family_id,
            person_id,
            review_type,
            owner,
            json.dumps(review.citations),
        ),
    )
    connection.commit()
    stored = connection.execute(
        "SELECT task_id FROM review_tasks WHERE amendment_id = ? "
        "AND person_id = ? AND review_type = ?",
        (amendment_id, person_id, review_type),
    ).fetchone()
    return stored["task_id"]
