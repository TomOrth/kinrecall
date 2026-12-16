"""Replayable record text for reports and amendments.

The stored history is append-only. A report or amendment row keeps the text
ingestion stored, and every replacement is a new row in `record_versions`, so
an earlier wording is never overwritten. A preview reads the latest version by
default, or one explicit version when a caller replays it. A recorded task
still freezes its own copy of the excerpts it was assigned with.

The recorded demo wordings live here too. They are the texts the offline
extractor has a draft for, offered by version ID rather than repeated in the
browser. Every read and write goes through a `FamilyScope`, so another family's
record is rejected before its text is read or written.
"""

from datetime import datetime, timezone

from pydantic import BaseModel
from sqlalchemy import update
from sqlmodel import Session, select

from app.core.access import Amendment, Document, FamilyScope
from app.extraction.fixtures import (
    DECLINED_R2,
    FORMAT_ONLY_AMENDMENT,
    ORTHOPEDIC_R3,
    UNEXPLAINED_DISCHARGE_R3,
    V18_AMENDMENT,
)
from app.storage import db, models
from app.storage.seed_data import DEMO_SEED

#: The stored text of each seeded report, keyed by document ID.
_SEEDED_TEXTS = {
    report.document_id: report.original_text for report in DEMO_SEED.reports
}

#: The amendment the demo is built around.
DEMO_AMENDMENT_ID = DEMO_SEED.amendments[0].amendment_id
AS_ISSUED_TEXT = DEMO_SEED.amendments[0].original_text


class RecordVersion(BaseModel):
    """One recorded wording a stored record can be replayed with."""

    version_id: str
    label: str
    #: What the wording is expected to show. Never clinical advice.
    detail: str
    text: str


#: Kept as a name for the amendment pane's response model.
AmendmentVersion = RecordVersion


DOCUMENT_VERSIONS: dict[str, tuple[RecordVersion, ...]] = {
    "R2": (
        RecordVersion(
            version_id="as-stored",
            label="As stored · negative",
            detail="The targeted analysis for V17 was negative.",
            text=_SEEDED_TEXTS["R2"],
        ),
        RecordVersion(
            version_id="declined",
            label="Testing declined",
            detail="No negative is stored, so a discharge that relied on one contradicts it.",
            text=DECLINED_R2,
        ),
    ),
    "R3": (
        RecordVersion(
            version_id="as-stored",
            label="As stored · HCM discharge",
            detail="The discharge names routine HCM surveillance.",
            text=_SEEDED_TEXTS["R3"],
        ),
        RecordVersion(
            version_id="orthopedics",
            label="Orthopedics discharge",
            detail="The discharge names another service, so no HCM plan is documented.",
            text=ORTHOPEDIC_R3,
        ),
        RecordVersion(
            version_id="unexplained",
            label="No reason documented",
            detail="The discharge names routine HCM surveillance but no reason tied to the finding.",
            text=UNEXPLAINED_DISCHARGE_R3,
        ),
    ),
}

AMENDMENT_VERSIONS: tuple[RecordVersion, ...] = (
    RecordVersion(
        version_id="as-issued",
        label="As issued · V17",
        detail="The amendment the lab sent: V17 revised to uncertain significance.",
        text=AS_ISSUED_TEXT,
    ),
    RecordVersion(
        version_id="v18",
        label="Same gene · V18",
        detail="A different finding in the same gene, so no V17 discharge matches.",
        text=V18_AMENDMENT,
    ),
    RecordVersion(
        version_id="format-only",
        label="Formatting correction",
        detail="The same classification reissued, so no downgrade is recorded.",
        text=FORMAT_ONLY_AMENDMENT,
    ),
)


def recorded_versions(scope: FamilyScope, *, record_id: str) -> list[RecordVersion]:
    """The recorded wordings of one report or amendment, or none.

    A version is offered only for the record the drafts were recorded against,
    so the app cannot suggest a text extraction would refuse.
    """
    record = scope.read_record(record_id)
    if record.record_kind == "report":
        return list(DOCUMENT_VERSIONS.get(record_id, ()))
    if record_id != DEMO_AMENDMENT_ID:
        return []
    return list(AMENDMENT_VERSIONS)


def _now() -> str:
    """Current UTC time as an ISO 8601 string for a stored timestamp."""
    return datetime.now(timezone.utc).isoformat()


def append_text_version(
    session: Session,
    *,
    family_id: str,
    record_kind: str,
    record_id: str,
    text: str,
) -> int:
    """Append one wording to a record's history, or reuse the current one.

    Idempotent: replacing a record with the text it already shows writes no
    row. The caller owns the transaction.
    """
    current = session.exec(
        select(models.RecordVersion)
        .where(
            models.RecordVersion.record_kind == record_kind,
            models.RecordVersion.record_id == record_id,
            models.RecordVersion.family_id == family_id,
        )
        .order_by(models.RecordVersion.version_id.desc())
        .limit(1)
    ).first()
    if current is not None and current.text == text:
        assert current.version_id is not None
        return current.version_id
    version = models.RecordVersion(
        record_kind=record_kind,
        record_id=record_id,
        family_id=family_id,
        text=text,
        created_at=_now(),
    )
    session.add(version)
    session.flush()
    assert version.version_id is not None
    return version.version_id


def replace_text(
    scope: FamilyScope,
    *,
    record_id: str,
    text: str,
) -> Document | Amendment:
    """Append a new wording for one report or amendment and return it.

    The stored row keeps its original text. An amendment's status becomes
    `uploaded`, because an amendment a counselor dropped in is no longer only
    staged. Nothing about a recorded task changes: a decision froze its own
    copy of the sources.
    """
    record = scope.read_record(record_id)
    with db.transaction(scope.session):
        append_text_version(
            scope.session,
            family_id=scope.family_id,
            record_kind=record.record_kind,
            record_id=record_id,
            text=text,
        )
        if record.record_kind == "amendment":
            scope.session.execute(
                update(models.Amendment)
                .where(
                    models.Amendment.amendment_id == record_id,
                    models.Amendment.family_id == scope.family_id,
                )
                .values(status="uploaded")
            )
    if record.record_kind == "report":
        return scope.read_document(record_id)
    return scope.read_amendment(record_id)
