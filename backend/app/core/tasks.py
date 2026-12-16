"""Durable human decisions about one routed review.

A preview is temporary. It is computed from stored documents and writes
nothing, so dropping a second amendment in front of a counselor changes no
record. A task is durable: a counselor decided it, and the row keeps who
decided, what they decided, when, and the exact source text they were shown.

One table, `review_tasks`, holds the current decision and its history. A row
is current while `superseded_at` is NULL, and a partial unique index on
family, amendment, person and review type allows exactly one current row per
key. A later decision inserts a new row and stamps the earlier one, so the
history is the table itself and an earlier decision is never overwritten.

The evidence a task carries is a copy, not a reference. Each citation is
frozen with its verbatim text and character span when the task is assigned,
so a task still shows what the reviewer read after the source document is
replaced. The frozen copy is what makes the record auditable.

Nothing here sends a message or schedules care. A decision is an internal
worklist row, and every row is a description of what a human read.
"""

import json
import sqlite3
from collections.abc import Sequence
from datetime import date, datetime, timezone
from typing import Literal, get_args
from urllib.parse import quote

from pydantic import BaseModel

from app.core.access import FamilyScope, RecordNotFound
from app.core.domain import EvidenceRef, Span
from app.core.route_engine import PersonReview, Route

#: What a counselor decided about one routed review.
#: assign  - the relative's record goes to the review queue
#: dismiss - the record needs no review
#: defer   - a specialist must judge the record first
ReviewDecision = Literal["assign", "dismiss", "defer"]
DECISIONS: frozenset[str] = frozenset(get_args(ReviewDecision))

#: How a recorded decision entered the history.
#: assigned - the first decision for this key
#: replaced - a later decision that superseded the one before it
ReviewAction = Literal["assigned", "replaced"]

#: What kind of stored record a citation points at.
RecordKind = Literal["report", "amendment"]


class EvidenceSnapshot(BaseModel):
    """One cited record, copied at the moment a counselor decided.

    `reference` is the verbatim quote and its span, the same shape extraction
    produces. `record_date` and `kind` come from the stored row, so a task
    shows when the source was written without reading it again.
    """

    reference: EvidenceRef
    kind: RecordKind
    record_date: date


class ReviewDecisionRecord(BaseModel):
    """One recorded decision. The history is these, in the order they were made."""

    task_id: str
    action: ReviewAction
    reviewer: str
    owner: str
    decision: ReviewDecision
    source_refs: list[str]
    evidence: list[EvidenceSnapshot]
    recorded_at: datetime
    #: Set when a later decision replaced this one.
    superseded_at: datetime | None = None


class ReviewTask(BaseModel):
    """One review's current decision, with the history that led to it."""

    task_id: str
    family_id: str
    amendment_id: str
    person_id: str
    review_type: Route
    owner: str
    reviewer: str
    decision: ReviewDecision
    source_refs: list[str]
    evidence: list[EvidenceSnapshot]
    #: The first decision's time, and the current decision's time.
    created_at: datetime
    updated_at: datetime
    #: Every decision for this task, oldest first.
    history: list[ReviewDecisionRecord]


def task_id_for(amendment_id: str, person_id: str, review_type: str) -> str:
    """The stable ID of one review. Every decision for it keeps this ID.

    Each component is percent-escaped before joining, so opaque IDs that
    contain the separator cannot collide and mix two reviews into one task.
    """
    parts = (amendment_id, person_id, review_type)
    return ":".join(quote(part, safe="") for part in parts)


def _now() -> str:
    """Current UTC time as an ISO 8601 string for a stored timestamp."""
    return datetime.now(timezone.utc).isoformat()


def _freeze(
    record_id: str, kind: RecordKind, record_date: date, text: str
) -> EvidenceSnapshot:
    """Copy one record's own text, with the span that covers all of it."""
    span = Span(start=0, end=len(text)) if text.strip() else None
    return EvidenceSnapshot(
        reference=EvidenceRef(
            document_id=record_id,
            quote=text,
            locator="document",
            span=span,
        ),
        kind=kind,
        record_date=record_date,
    )


def evidence_for(
    scope: FamilyScope, citations: Sequence[str]
) -> list[EvidenceSnapshot]:
    """Freeze the source text behind each citation, in the order cited.

    Every read goes through the family scope's canonical record read, so a
    citation from another family is rejected here and never copied into a task.
    """
    snapshots: list[EvidenceSnapshot] = []
    for record_id in citations:
        record = scope.read_record(record_id)
        snapshots.append(
            _freeze(
                record_id,
                record.record_kind,
                record.record_date,
                record.text,
            )
        )
    return snapshots


def _row_for_key(
    connection: sqlite3.Connection,
    *,
    family_id: str,
    amendment_id: str,
    person_id: str,
    review_type: str,
) -> sqlite3.Row | None:
    """The current row for one key, or None when nothing is assigned."""
    return connection.execute(
        "SELECT * FROM review_tasks WHERE family_id = ? AND amendment_id = ? "
        "AND person_id = ? AND review_type = ? AND superseded_at IS NULL",
        (family_id, amendment_id, person_id, review_type),
    ).fetchone()


def current_task_id(
    scope: FamilyScope,
    *,
    amendment_id: str,
    person_id: str,
    review_type: str,
) -> str | None:
    """The task ID already assigned for one key, or None."""
    row = _row_for_key(
        scope.connection,
        family_id=scope.family_id,
        amendment_id=amendment_id,
        person_id=person_id,
        review_type=review_type,
    )
    return None if row is None else row["task_id"]


def _same_decision(
    row: sqlite3.Row, *, reviewer: str, owner: str, decision: str
) -> bool:
    """Whether an existing task row already records this exact decision.

    Args:
        row: Existing task row for the same amendment, person and review type.
        reviewer: Counselor making the decision.
        owner: Counselor who now owns the task.
        decision: Decision value, such as `assign`.

    Returns:
        True when the row matches all three fields.
    """
    return (
        row["reviewer"] == reviewer
        and row["owner"] == owner
        and row["decision"] == decision
    )


def record_decision(
    scope: FamilyScope,
    *,
    amendment_id: str,
    person_id: str,
    review_type: Route,
    reviewer: str,
    owner: str,
    decision: ReviewDecision = "assign",
    citations: Sequence[str] | None = None,
) -> str:
    """Record one decision and return its task ID. Idempotent per decision.

    The same decision recorded twice returns the stored task ID and writes
    nothing, so a retry, a double click or a replayed amendment adds no row. A
    different decision supersedes the current row and keeps both in the
    history. `citations` is read only when the key has no task yet, because
    the first assignment is what freezes the evidence.

    This command owns its transaction: a racing writer can take the key
    between the read and the insert, so the second attempt sees the row that
    won and treats it as a retry.
    """
    if decision not in DECISIONS:
        raise ValueError(f"{decision} is not a review decision")

    connection = scope.connection
    task_id = task_id_for(amendment_id, person_id, review_type)
    for attempt in (0, 1):
        current = _row_for_key(
            connection,
            family_id=scope.family_id,
            amendment_id=amendment_id,
            person_id=person_id,
            review_type=review_type,
        )
        if current is None:
            if citations is None:
                raise ValueError(f"{task_id} has no cited evidence to freeze")
            action: ReviewAction = "assigned"
            source_refs = list(citations)
            evidence = [
                snapshot.model_dump(mode="json")
                for snapshot in evidence_for(scope, source_refs)
            ]
        else:
            if _same_decision(
                current, reviewer=reviewer, owner=owner, decision=decision
            ):
                return current["task_id"]
            connection.execute(
                "UPDATE review_tasks SET superseded_at = ? WHERE record_id = ?",
                (_now(), current["record_id"]),
            )
            action = "replaced"
            #: The evidence is frozen once per task. A later decision is about
            #: the same review, so it keeps the sources the reviewer was shown.
            source_refs = json.loads(current["source_refs"])
            evidence = json.loads(current["evidence"])

        try:
            connection.execute(
                "INSERT INTO review_tasks (task_id, amendment_id, family_id, "
                "person_id, review_type, reviewer, owner, decision, source_refs, "
                "evidence, action, recorded_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    amendment_id,
                    scope.family_id,
                    person_id,
                    review_type,
                    reviewer,
                    owner,
                    decision,
                    json.dumps(source_refs),
                    json.dumps(evidence),
                    action,
                    _now(),
                ),
            )
            connection.commit()
        except sqlite3.IntegrityError:
            connection.rollback()
            if attempt:
                raise
            continue
        return task_id
    raise AssertionError("record_decision exhausted its attempts")  # pragma: no cover


def _record(row: sqlite3.Row) -> ReviewDecisionRecord:
    """Parse one stored decision row into its typed record.

    Args:
        row: Row from `review_decisions`.

    Returns:
        The decision record with decoded source refs and evidence snapshots.
    """
    return ReviewDecisionRecord(
        task_id=row["task_id"],
        action=row["action"],
        reviewer=row["reviewer"],
        owner=row["owner"],
        decision=row["decision"],
        source_refs=json.loads(row["source_refs"]),
        evidence=[
            EvidenceSnapshot.model_validate(snapshot)
            for snapshot in json.loads(row["evidence"])
        ],
        recorded_at=datetime.fromisoformat(row["recorded_at"]),
        superseded_at=(
            datetime.fromisoformat(row["superseded_at"])
            if row["superseded_at"]
            else None
        ),
    )


def _task(rows: list[sqlite3.Row]) -> ReviewTask:
    """One task from its history, with the current decision first."""
    row = next(row for row in rows if row["superseded_at"] is None)
    current = _record(row)
    history = [_record(entry) for entry in rows]
    return ReviewTask(
        task_id=current.task_id,
        family_id=row["family_id"],
        amendment_id=row["amendment_id"],
        person_id=row["person_id"],
        review_type=row["review_type"],
        owner=current.owner,
        reviewer=current.reviewer,
        decision=current.decision,
        source_refs=current.source_refs,
        evidence=current.evidence,
        created_at=history[0].recorded_at,
        updated_at=current.recorded_at,
        history=history,
    )


def read_task(scope: FamilyScope, *, task_id: str) -> ReviewTask:
    """One task and its full history, or a record-not-found error."""
    rows = scope.connection.execute(
        "SELECT * FROM review_tasks WHERE task_id = ? AND family_id = ? "
        "ORDER BY record_id",
        (task_id, scope.family_id),
    ).fetchall()
    if not rows:
        raise RecordNotFound(f"task {task_id} is not in the selected family")
    return _task(list(rows))


def list_tasks(scope: FamilyScope) -> list[ReviewTask]:
    """Every task in one family, current decision first."""
    rows = scope.connection.execute(
        "SELECT * FROM review_tasks WHERE family_id = ? "
        "ORDER BY person_id, review_type, record_id",
        (scope.family_id,),
    ).fetchall()
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(row["task_id"], []).append(row)
    return [_task(group) for group in grouped.values()]


def attach_assignments(
    scope: FamilyScope,
    reviews: list[PersonReview],
    *,
    amendment_id: str,
) -> list[PersonReview]:
    """Attach stored tasks, and keep a task the current input no longer routes.

    A preview never drops an assignment. A task whose route the current input
    no longer produces is listed with the documents it was assigned with, so
    a counselor's earlier decision stays visible next to the new preview.
    """
    rows = scope.connection.execute(
        "SELECT task_id, person_id, review_type, source_refs "
        "FROM review_tasks WHERE amendment_id = ? AND family_id = ? "
        "AND superseded_at IS NULL ORDER BY person_id, review_type",
        (amendment_id, scope.family_id),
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
                historical=True,
            )
        )
    return assigned
