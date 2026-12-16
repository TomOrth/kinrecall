"""The amendment review preview contract.

One amendment goes in, one preview comes out. The preview holds a gate
verdict and one route per relative. The gate answers "does this amendment
trigger family review at all" (#6). The routes answer "what does each
relative's record show" (#7) and live in `app.routes`. Assignment (#9)
writes a durable task through `app.tasks`, and the next preview shows it, so
replaying an amendment never duplicates work.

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

Extraction's issues are inputs too. The event carries the report reference
from the stored row, so a letter that names another report would otherwise
be matched against the row's report. Check 2 reads the issues extraction
raised about that reference and blocks qualification when the letter and the
row disagree (`conflicting_identity`), the letter states no reference
(`missing_field`), or no surviving quote states the reference
(`unsupported_evidence`).

A letter that only muses ("if V17 were reclassified"), or only reports a
public database entry, states no completed revision of the laboratory's own
report. Extraction is what reads that, and the event then lacks the prior or
revised classification, which the first check reports as
`incomplete_extraction`. The gate never decides that from the prose itself.
"""

import sqlite3
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel, Field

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
from app.extraction import (
    Extractor,
    ExtractionIssue,
    extract_amendment,
    extract_report,
)
from app.model import build_extractor
from app.routes import PersonReview, Route, RouteContext, route_family
from app.tasks import (
    DECISIONS,
    ReviewDecision,
    attach_assignments,
    current_task_id,
    record_decision,
)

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
#: conflicting_identity         extraction and the stored row name different
#:                              reports, so the gate would match the wrong one
#: unsupported_evidence         the letter states no report reference, or no
#:                              surviving quote states it, so the match rests on
#:                              metadata alone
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
    "conflicting_identity",
    "unsupported_evidence",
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
    #: The classification the amendment revises the finding to. This is the
    #: new wording a counselor compares with the report's own sentence.
    amendment_revised_classification: str | None = None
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
    #: What extraction could not prove about the amendment, so a counselor
    #: sees why an input was not read instead of an empty worklist.
    issues: list[ExtractionIssue] = Field(default_factory=list)


@dataclass(frozen=True)
class GateFacts:
    """The typed facts one gate check reads.

    `report` is None only on the paths that stop before a report was read, so
    a report mismatch is still reported with the amendment's own fields.
    `amendment_issues` is what extraction reported about the amendment, so a
    check can refuse to match on facts extraction could not prove.
    """

    amendment_id: str
    amendment: AmendmentEvent | None
    report: ClinicalEvent | None
    amendment_laboratory: str | None
    report_laboratory: str | None
    amendment_issues: list[ExtractionIssue]
    report_issues: list[ExtractionIssue]


#: Extraction issues about the report reference that stop automatic
#: qualification, and the reason each one reports. Each means the gate cannot
#: show the amendment revises the report the stored row names: the letter and
#: the row disagree (`ambiguous`), the letter states no reference at all
#: (`missing_field`), or no surviving quote states the reference
#: (`unsupported_claim`), so the match would rest on metadata alone.
REFERENCE_ISSUES: dict[str, GateReason] = {
    "ambiguous": "conflicting_identity",
    "missing_field": "unsupported_evidence",
    "unsupported_claim": "unsupported_evidence",
}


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


def _report_reference_is_proven(facts: GateFacts) -> Verdict | None:
    """Extraction and the stored row agree on the report, and a quote says so.

    The event carries the stored row's report reference, so without this check
    a letter that names a different report would still be matched against the
    row's report and could qualify on the wrong record.
    """
    for issue in facts.amendment_issues:
        reason = REFERENCE_ISSUES.get(issue.code)
        if reason is not None and issue.field == "names_report_id":
            return (reason, issue.detail)
    return None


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
    _report_reference_is_proven,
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
        amendment_revised_classification=(
            amendment.revised_classification if amendment else None
        ),
        report_classification=report.classification if report else None,
        amendment_laboratory=facts.amendment_laboratory,
        report_laboratory=facts.report_laboratory,
    )


def _stopped(
    facts: GateFacts, reason: GateReason, detail: str
) -> tuple[AmendmentGate, GateFacts]:
    """One outside_trigger answer, with the facts it was read from."""
    return _verdict(facts, "outside_trigger", reason, detail), facts


def _gate(
    connection: sqlite3.Connection,
    *,
    amendment_id: str,
    family_id: str,
    extractor: Extractor | None = None,
    version_id: int | None = None,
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
    amendment = scope.read_amendment(amendment_id, version_id=version_id)
    facts = GateFacts(
        amendment_id=amendment_id,
        amendment=None,
        report=None,
        amendment_laboratory=amendment.laboratory_id,
        report_laboratory=None,
        amendment_issues=[],
        report_issues=[],
    )

    amendment_extraction = extract_amendment(
        scope, amendment_id, extractor=extractor, version_id=version_id
    )
    facts = replace(
        facts,
        amendment=amendment_extraction.event,
        amendment_issues=amendment_extraction.issues,
    )
    if facts.amendment is None:
        return _stopped(
            facts,
            "incomplete_extraction",
            "the amendment could not be read as a typed event",
        )

    report_id = facts.amendment.names_report_id
    if report_id is None:
        return _stopped(
            facts,
            "report_mismatch",
            "the amendment names no report, so it revises nothing",
        )
    try:
        report = scope.read_document(report_id)
    except (ConflictingIdentity, RecordNotFound):
        return _stopped(
            facts,
            "report_mismatch",
            f"report {report_id} is not in the selected family",
        )

    report_extraction = extract_report(scope, report_id, extractor=extractor)
    facts = replace(
        facts,
        report_laboratory=report.laboratory_id,
        report=report_extraction.event,
        report_issues=report_extraction.issues,
    )
    if facts.report is None:
        return _stopped(
            facts,
            "incomplete_extraction",
            f"report {report_id} could not be read as a typed event",
        )

    for check in GATE_CHECKS:
        verdict = check(facts)
        if verdict is not None:
            reason, detail = verdict
            return _stopped(facts, reason, detail)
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
    version_id: int | None = None,
) -> ReviewPreview:
    """Preview one amendment against the immutable history of one family.

    The routes run only for a qualified amendment, and each one is read
    through the family scope. Stored assignments are attached afterwards, so
    a replay shows the work instead of duplicating it. An amendment that no
    longer qualifies still lists the tasks assigned under it, so replacing
    the input hides no decision a counselor already made.
    """
    extractor = extractor or build_extractor(Settings())
    gate, facts = _gate(
        connection,
        amendment_id=amendment_id,
        family_id=family_id,
        extractor=extractor,
        version_id=version_id,
    )
    issues = [*facts.amendment_issues, *facts.report_issues]
    if gate.status != "qualifies":
        return ReviewPreview(
            amendment_id=amendment_id,
            family_id=family_id,
            gate=gate,
            reviews=attach_assignments(
                connection, [], amendment_id=amendment_id, family_id=family_id
            ),
            issues=issues,
        )

    scope = resolve_scope(
        connection, family_id=family_id, amendment_id=amendment_id
    )
    context = RouteContext(
        amendment_id=amendment_id,
        amendment_date=facts.amendment.event_date,
        finding=facts.amendment.variant_key,
        source_report_id=facts.report.document_id,
        source_person_id=facts.report.person_id,
    )
    reviews = route_family(scope, context=context, extractor=extractor)
    return ReviewPreview(
        amendment_id=amendment_id,
        family_id=family_id,
        gate=gate,
        reviews=attach_assignments(
            connection, reviews, amendment_id=amendment_id, family_id=family_id
        ),
        issues=issues,
    )


def source_person_id(
    connection: sqlite3.Connection, *, family_id: str, amendment_id: str
) -> str | None:
    """The person who holds the report one amendment revises.

    None means the named report is not stored in this family, which the gate
    already reports as `report_mismatch`. The lookup stays inside the family,
    so it can never name a person from another roster.
    """
    row = connection.execute(
        "SELECT reports.person_id FROM amendments "
        "JOIN reports ON reports.document_id = amendments.names_report_id "
        "AND reports.family_id = amendments.family_id "
        "WHERE amendments.amendment_id = ? AND amendments.family_id = ?",
        (amendment_id, family_id),
    ).fetchone()
    return None if row is None else row["person_id"]


def assign_review(
    connection: sqlite3.Connection,
    *,
    amendment_id: str,
    person_id: str,
    review_type: Route,
    owner: str,
    reviewer: str,
    decision: ReviewDecision = "assign",
    extractor: Extractor | None = None,
) -> str:
    """Persist one explicit human decision and return its task ID.

    The reviewer, the decision, the owner, the review type and the frozen
    source excerpts are the durable record. Repeating the same decision is a
    retry and writes nothing. A different decision supersedes the current one
    and keeps both in the history, so nothing a counselor decided is erased.

    A review type the current input does not route cannot be assigned, so a
    decision always corresponds to a route the preview showed. The source case
    is not a relative, so it can never receive a relative's review either.
    """
    if decision not in DECISIONS:
        raise ValueError(f"{decision} is not a review decision")
    row = connection.execute(
        "SELECT family_id FROM amendments WHERE amendment_id = ?", (amendment_id,)
    ).fetchone()
    if row is None:
        raise RecordNotFound(f"amendment {amendment_id} is not in the roster")
    family_id = row["family_id"]
    if person_id == source_person_id(
        connection, family_id=family_id, amendment_id=amendment_id
    ):
        raise RecordNotFound(
            f"{person_id} holds the report {amendment_id} revises, so it is the "
            "source case and not a relative with a review to assign"
        )
    scope = resolve_scope(
        connection,
        family_id=family_id,
        person_id=person_id,
        amendment_id=amendment_id,
    )

    citations: list[str] | None = None
    if (
        current_task_id(
            connection,
            family_id=family_id,
            amendment_id=amendment_id,
            person_id=person_id,
            review_type=review_type,
        )
        is None
    ):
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
                if candidate.person_id == person_id
                and candidate.route == review_type
                and candidate.task_id is None
            ),
            None,
        )
        if review is None:
            #: A racing writer can take the key between the read above and
            #: the preview. That row now exists, so record_decision treats
            #: this call as the retry or replacement it is.
            if current_task_id(
                connection,
                family_id=family_id,
                amendment_id=amendment_id,
                person_id=person_id,
                review_type=review_type,
            ) is None:
                raise RecordNotFound(
                    f"{person_id} has no {review_type} review for {amendment_id}"
                )
        else:
            citations = review.citations

    return record_decision(
        connection,
        scope=scope,
        amendment_id=amendment_id,
        person_id=person_id,
        review_type=review_type,
        reviewer=reviewer,
        owner=owner,
        decision=decision,
        citations=citations,
    )
