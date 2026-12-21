"""Per-relative routes over one dated evidence chain, after the amendment gate.

One qualified amendment and one relative's stored documents go in. One route
comes out, or none. The route says what a counselor does next, and every
citation is a stored document a reviewer can open.

The gate answers whether an amendment triggers family review at all (#6).
This module answers what each relative's record shows (#7). It reads typed
events from `app.extraction` and never the prose a second time: the one place
a plan's wording is read is `app.core.domain.plan_kind`, a fixed vocabulary, so no
model reply decides a route.

`ROUTE_CHECKS` is an ordered tuple, the same shape as the gate's. The first
check that answers decides the route, so a contradiction outranks a
resumption, which outranks a discharge review. A relative no check answers is
not on the worklist, because a record that makes no claim about the amended
finding gives a counselor nothing to review.

A route is a description of the record. It is never clinical advice, a
screening schedule or a message to a relative.
"""

from dataclasses import dataclass, field, replace
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.core.access import FamilyScope
from app.core.domain import (
    ClinicalEvent,
    PlanKind,
    mentions_hcm,
    normalize_term,
    plan_kind,
    points_at_prior_statement,
    states_finding_absence,
    states_result_withdrawal,
)
from app.extraction import ExtractionIssue, Extractor, extract_report

#: What a counselor does with one relative's record.
#: review_discharge  - the discharge relied on the amended finding
#: reconcile_active  - care already resumed; keep the review, no new request
#: missing_evidence  - a claim the clinic cannot support with a stored report
#: manual_review     - conflicting or withdrawn evidence a human must judge
Route = Literal[
    "review_discharge", "reconcile_active", "missing_evidence", "manual_review"
]


class PersonReview(BaseModel):
    """One relative's route, with the sentence and documents a counselor reads."""

    person_id: str
    route: Route
    #: Why this route, stated as what the record shows. Never clinical advice.
    reason: str
    #: Document IDs in date order. Every citation resolves to a stored source.
    citations: list[str]
    #: Set when this person already has an assignment for this amendment.
    task_id: str | None = None
    #: True when this is a stored assignment the current input no longer
    #: routes. It stays visible next to the current recommendation, never
    #: replaces it.
    historical: bool = False
    issues: list[ExtractionIssue] = Field(default_factory=list)


@dataclass(frozen=True)
class RouteContext:
    """The amendment under review, as every route check reads it."""

    amendment_id: str
    amendment_date: date
    #: The finding the amendment revises, as the amendment states it.
    finding: str
    #: The report the amendment revises, which is the source case's document.
    source_report_id: str
    #: The person who holds that report. The source case is not a relative, so
    #: no route is computed for it.
    source_person_id: str


@dataclass(frozen=True)
class RelativeEvent:
    """One stored document's typed facts, as the route checks read them.

    This is the reducer's unit: every word a route cares about is decided
    here once, so the checks compare kinds and flags rather than strings.
    """

    document_id: str
    event_date: date
    plan_kind: PlanKind | None
    mentions_hcm: bool
    #: A discharge whose stated reason is the amended finding's absence. This
    #: is the document that relied on the classification the amendment revises.
    relies_on_finding: bool
    #: A discharge whose stated reason points at an earlier statement, such as
    #: "in view of that result", without stating an absence of its own. The
    #: chain, not the document, supplies what the reason points at.
    reason_points_back: bool
    states_withdrawal: bool
    #: The document states the amended finding itself.
    targets_finding: bool
    test_result: Literal["positive", "negative", "not_tested"] | None


@dataclass(frozen=True)
class RelativeChain:
    """One relative's dated evidence, and the records that could not be read."""

    person_id: str
    #: Every document this relative has in the family, in date order.
    events: list[RelativeEvent] = field(default_factory=list)
    #: Documents extraction could not read. A gap a reviewer must see.
    unreadable: list[str] = field(default_factory=list)
    issues: list[ExtractionIssue] = field(default_factory=list)


#: One check's answer: the route, the sentence a counselor reads, and the
#: documents the check read.
Verdict = tuple[Route, str, list[str]]


def _citations(events: list[RelativeEvent]) -> list[str]:
    """Document IDs in date order, without a repeat."""
    ordered = sorted(events, key=lambda event: (event.event_date, event.document_id))
    seen: list[str] = []
    for event in ordered:
        if event.document_id not in seen:
            seen.append(event.document_id)
    return seen


def _relative_event(event: ClinicalEvent, context: RouteContext) -> RelativeEvent:
    """Read one typed event into the facts a route check uses."""
    kind = plan_kind(event.plan)
    finding = normalize_term(context.finding)
    stated = normalize_term(event.variant_key)
    targets = stated is not None and stated == finding
    #: A document that names a different finding is about that finding, so its
    #: discharge cannot rest on the amended one. A document that names none may
    #: still point at the family finding as "the family variant".
    names_other_finding = stated is not None and not targets
    return RelativeEvent(
        document_id=event.document_id,
        event_date=event.event_date,
        plan_kind=kind,
        mentions_hcm=mentions_hcm(event.plan),
        relies_on_finding=(
            kind == "discharge"
            and not names_other_finding
            and states_finding_absence(event.stated_reason, finding)
        ),
        reason_points_back=(
            kind == "discharge"
            and not names_other_finding
            and points_at_prior_statement(event.stated_reason)
        ),
        states_withdrawal=states_result_withdrawal(
            event.plan, event.uncertainty, event.stated_reason
        ),
        targets_finding=targets,
        test_result=event.test_result,
    )


def build_chain(
    scope: FamilyScope,
    person_id: str,
    *,
    context: RouteContext,
    extractor: Extractor,
) -> RelativeChain:
    """Read one relative's documents into typed facts, in date order.

    Every document is read through the family scope for this person, so a
    chain can only hold that relative's own records.
    """
    events: list[RelativeEvent] = []
    unreadable: list[str] = []
    issues: list[ExtractionIssue] = []
    for meta in scope.document_meta(person_id):
        result = extract_report(scope, meta.document_id, extractor=extractor)
        issues.extend(result.issues)
        event = result.event
        if event is None:
            unreadable.append(meta.document_id)
            continue
        # A generic clinic note can legitimately contain no action. If its
        # quotes describe one, an empty plan must not hide a later change.
        if any(
            issue.code == "missing_field" and issue.field == "plan"
            for issue in result.issues
        ) and (
            meta.document_type == "discharge_letter"
            or any(
                plan_kind(ref.quote) in ("resume", "discharge", "evidence_request")
                for ref in event.evidence
            )
        ):
            issues.append(
                ExtractionIssue(
                    code="ambiguous",
                    record_id=meta.document_id,
                    field="plan",
                    detail="Check the original document for the care action.",
                )
            )
        events.append(_relative_event(event, context))
    return RelativeChain(
        person_id=person_id,
        events=_resolve_pointed_reliance(events),
        unreadable=unreadable,
        issues=issues,
    )


def _resolve_pointed_reliance(events: list[RelativeEvent]) -> list[RelativeEvent]:
    """Let a discharge rest on an earlier result its reason points back at.

    A note can say "In view of that result, screening was stopped" in a later
    document than the result itself. The stated reason names nothing, so the
    chain supplies it: a discharge whose reason points back relies on the
    amended finding when an earlier document in the same relative's chain
    states a negative result for that finding.

    What the resolution refuses is decided elsewhere, on purpose. A result for
    another finding does not target the amended one, a later result never
    precedes the discharge it would explain, and a scope builds one person's
    chain so another relative's result cannot appear. A withdrawn or
    conflicting result is answered by the contradiction check, which runs
    before any discharge is read.
    """
    resolved: list[RelativeEvent] = []
    for event in events:
        if (
            event.plan_kind == "discharge"
            and event.reason_points_back
            and not event.relies_on_finding
            and any(
                prior is not event
                and prior.targets_finding
                and prior.test_result == "negative"
                and prior.event_date <= event.event_date
                for prior in events
            )
        ):
            event = replace(event, relies_on_finding=True)
        resolved.append(event)
    return resolved


def _results_for_finding(chain: RelativeChain) -> list[RelativeEvent]:
    """Events whose test result targets the finding under review.

    Args:
        chain: The relative's typed event chain.

    Returns:
        Events carrying a test result that targets the finding.
    """
    return [
        event
        for event in chain.events
        if event.test_result is not None and event.targets_finding
    ]


def _reliance_discharges(chain: RelativeChain) -> list[RelativeEvent]:
    """Events that state a discharge relying on the finding.

    Args:
        chain: The relative's typed event chain.

    Returns:
        Events whose `relies_on_finding` flag is set.
    """
    return [event for event in chain.events if event.relies_on_finding]


def _before_amendment(
    events: list[RelativeEvent], context: RouteContext
) -> list[RelativeEvent]:
    """Only a record dated before the amendment can have relied on the old one."""
    return [event for event in events if event.event_date < context.amendment_date]


def _contradicted_record(chain: RelativeChain, context: RouteContext) -> Verdict | None:
    """Conflicting, withdrawn or misidentified results a human must judge."""
    if chain.unreadable:
        return (
            "manual_review",
            "a stored record for this relative could not be read as a typed event, "
            "so the chain has a gap only a reviewer can settle",
            list(chain.unreadable),
        )

    rejected = [
        issue.record_id
        for issue in chain.issues
        if (
            issue.code == "unsupported_claim"
            and issue.field in ("variant_key", "test_result", "plan", "stated_reason")
        )
        or (issue.code == "ambiguous" and issue.field == "plan")
        or (issue.code == "missing_field" and issue.field == "test_result")
    ]
    if rejected:
        return (
            "manual_review",
            "A key claim could not be verified. Check the source before relying on this history.",
            list(dict.fromkeys(rejected)),
        )

    withdrawn = [event for event in chain.events if event.states_withdrawal]
    results = _results_for_finding(chain)
    if withdrawn:
        return (
            "manual_review",
            "a stored record withdraws a result, so the chain cannot be relied "
            "on until a reviewer reads it",
            _citations(withdrawn + results),
        )

    #: Two results that disagree are a contradiction on their own. A reviewer
    #: has to read them before any discharge can be trusted.
    if len({event.test_result for event in results}) > 1:
        return (
            "manual_review",
            "the stored results for the amended finding disagree, so the chain "
            "needs a reviewer",
            _citations(results),
        )

    for discharge in _reliance_discharges(chain):
        conflicting = [
            event
            for event in results
            if event.test_result in ("not_tested", "positive")
        ]
        if conflicting:
            return (
                "manual_review",
                "the discharge states the amended finding was absent, "
                f"but the stored result says {conflicting[0].test_result}",
                _citations([discharge] + conflicting),
            )
        if not results:
            other_finding = [
                event
                for event in chain.events
                if event.test_result is not None and not event.targets_finding
            ]
            if other_finding:
                return (
                    "manual_review",
                    "the discharge states the amended finding was absent, "
                    "but the only stored result is for a different finding",
                    _citations([discharge] + other_finding),
                )
            continue
        if not any(event.event_date <= discharge.event_date for event in results):
            return (
                "manual_review",
                "the stored result is dated after the discharge that rests on it, "
                "so the chronology cannot support the reliance",
                _citations([discharge] + results),
            )
    return None


def _latest_care_plan(
    chain: RelativeChain, context: RouteContext
) -> RelativeEvent | None:
    """The latest HCM plan on record before the amendment.

    A plan dated after the amendment is a fresh decision, not history the
    review reads. The latest plan before it is what the record currently says,
    so an earlier resumption cannot outrank a discharge that followed it.
    """
    plans = [
        event
        for event in _before_amendment(chain.events, context)
        if event.plan_kind in ("resume", "discharge") and event.mentions_hcm
    ]
    return max(
        plans,
        key=lambda event: (event.event_date, event.document_id),
        default=None,
    )


def _care_resumed(chain: RelativeChain, context: RouteContext) -> Verdict | None:
    """Care that already resumed keeps its review and needs no new request."""
    latest = _latest_care_plan(chain, context)
    if latest is None or latest.plan_kind != "resume":
        return None
    for discharge in _before_amendment(_reliance_discharges(chain), context):
        if discharge.event_date < latest.event_date:
            return (
                "reconcile_active",
                "care already resumed after the discharge, so no request to "
                "resume care is raised",
                _citations([discharge, latest]),
            )
    return None


def _care_continues(chain: RelativeChain, context: RouteContext) -> Verdict | None:
    """Documented ongoing HCM surveillance, with or without an earlier discharge.

    A relative already under surveillance needs no resumption request, so the
    review stays open. This is the same answer as `_care_resumed`, which reads
    the discharge first, so it runs after that check and keeps its citations.
    Only the latest HCM plan counts: a discharge dated after the resumption is
    what the record now says, so the earlier surveillance does not answer.
    """
    latest = _latest_care_plan(chain, context)
    if latest is None or latest.plan_kind != "resume":
        return None
    results = [
        result
        for result in _results_for_finding(chain)
        if result.event_date <= latest.event_date
    ]
    return (
        "reconcile_active",
        "the record documents ongoing HCM surveillance, so no request to "
        "resume care is raised",
        _citations(results + [latest]),
    )


def _prior_discharge(chain: RelativeChain, context: RouteContext) -> Verdict | None:
    """A targeted negative and a causal HCM discharge that rested on it."""
    discharges = [
        event
        for event in _before_amendment(_reliance_discharges(chain), context)
        if event.mentions_hcm
    ]
    if not discharges:
        return None
    results = _before_amendment(_results_for_finding(chain), context)
    return (
        "review_discharge",
        "the record states the amended finding was absent and a discharge from HCM "
        "surveillance that rested on it, with no later plan",
        [context.source_report_id]
        + _citations(results + discharges)
        + [context.amendment_id],
    )


def _unsupported_claim(chain: RelativeChain, context: RouteContext) -> Verdict | None:
    """A record that makes a claim about the finding the clinic cannot back."""
    prior = _before_amendment(chain.events, context)
    results = _before_amendment(_results_for_finding(chain), context)

    requests = [event for event in prior if event.plan_kind == "evidence_request"]
    if requests:
        return (
            "missing_evidence",
            "the record asks for the original report, so the test, its target "
            "and any discharge decision are not documented",
            _citations(requests + results) + [context.amendment_id],
        )

    hypothetical = [
        event
        for event in prior
        if event.plan_kind == "hypothetical" and event.targets_finding
    ]
    if hypothetical:
        return (
            "missing_evidence",
            "the record states a plan the clinic considered, not a discharge it "
            "carried out",
            _citations(hypothetical + results) + [context.amendment_id],
        )

    discharges = [event for event in prior if event.plan_kind == "discharge"]
    unrelated = [event for event in discharges if not event.mentions_hcm]
    if unrelated:
        return (
            "missing_evidence",
            "the discharge names no HCM plan, so a discharge from HCM "
            "surveillance is not documented",
            _citations(unrelated + results) + [context.amendment_id],
        )
    unexplained = [event for event in discharges if not event.relies_on_finding]
    if unexplained:
        return (
            "missing_evidence",
            "the HCM discharge states no reason tied to the amended finding, so the "
            "reliance is not documented",
            _citations(unexplained + results) + [context.amendment_id],
        )
    return None


#: The routes, in order. The first check that answers decides the route.
ROUTE_CHECKS = (
    _contradicted_record,
    _care_resumed,
    _care_continues,
    _prior_discharge,
    _unsupported_claim,
)


def route_person(chain: RelativeChain, context: RouteContext) -> PersonReview | None:
    """One route for one relative, or None when the record claims nothing."""
    for check in ROUTE_CHECKS:
        verdict = check(chain, context)
        if verdict is not None:
            route, reason, citations = verdict
            return PersonReview(
                person_id=chain.person_id,
                route=route,
                reason=reason,
                citations=citations,
                issues=chain.issues,
            )
    if any(issue.code != "missing_field" for issue in chain.issues):
        return PersonReview(
            person_id=chain.person_id,
            route="manual_review",
            reason="Extraction left gaps in this record. Check the original wording.",
            citations=list(dict.fromkeys(issue.record_id for issue in chain.issues)),
            issues=chain.issues,
        )
    return None


def route_family(
    scope: FamilyScope, *, context: RouteContext, extractor: Extractor
) -> list[PersonReview]:
    """One route per relative whose record makes a claim about the finding.

    The source case is excluded by ID, not by inference: it holds the report
    the amendment revises, so it is never a relative on the worklist even when
    its own record states a plan.
    """
    reviews: list[PersonReview] = []
    for person in scope.people():
        if person.person_id == context.source_person_id:
            continue
        chain = build_chain(
            scope, person.person_id, context=context, extractor=extractor
        )
        review = route_person(chain, context)
        if review is not None:
            reviews.append(review)
    return reviews
