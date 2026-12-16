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

import sqlite3
from datetime import datetime, timezone

from pydantic import BaseModel

from app.access import Amendment, Document, resolve_scope
from app.extraction_fixtures import (
    DECLINED_R2,
    FORMAT_ONLY_AMENDMENT,
    ORTHOPEDIC_R3,
    UNEXPLAINED_DISCHARGE_R3,
    V18_AMENDMENT,
)
from app.seed_data import DEMO_SEED

#: The stored text of each seeded report, keyed by document ID.
_SEEDED_TEXTS = {report.document_id: report.original_text for report in DEMO_SEED.reports}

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


def recorded_versions(
    connection: sqlite3.Connection, *, family_id: str, record_id: str
) -> list[RecordVersion]:
    """The recorded wordings of one report or amendment, or none.

    A version is offered only for the record the drafts were recorded against,
    so the app cannot suggest a text extraction would refuse.
    """
    scope = resolve_scope(connection, family_id=family_id)
    record = scope.read_record(record_id)
    if record.record_kind == "report":
        return list(DOCUMENT_VERSIONS.get(record_id, ()))
    if record_id != DEMO_AMENDMENT_ID:
        return []
    return list(AMENDMENT_VERSIONS)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def append_text_version(
    connection: sqlite3.Connection,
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
    current = connection.execute(
        "SELECT version_id, text FROM record_versions "
        "WHERE record_kind = ? AND record_id = ? AND family_id = ? "
        "ORDER BY version_id DESC LIMIT 1",
        (record_kind, record_id, family_id),
    ).fetchone()
    if current is not None and current["text"] == text:
        return current["version_id"]
    cursor = connection.execute(
        "INSERT INTO record_versions (record_kind, record_id, family_id, text, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (record_kind, record_id, family_id, text, _now()),
    )
    return int(cursor.lastrowid)


def replace_text(
    connection: sqlite3.Connection,
    *,
    family_id: str,
    record_id: str,
    text: str,
) -> Document | Amendment:
    """Append a new wording for one report or amendment and return it.

    The stored row keeps its original text. An amendment's status becomes
    `uploaded`, because an amendment a counselor dropped in is no longer only
    staged. Nothing about a recorded task changes: a decision froze its own
    copy of the sources.
    """
    scope = resolve_scope(connection, family_id=family_id)
    record = scope.read_record(record_id)
    with connection:
        append_text_version(
            connection,
            family_id=scope.family_id,
            record_kind=record.record_kind,
            record_id=record_id,
            text=text,
        )
        if record.record_kind == "amendment":
            connection.execute(
                "UPDATE amendments SET status = 'uploaded' "
                "WHERE amendment_id = ? AND family_id = ?",
                (record_id, scope.family_id),
            )
    if record.record_kind == "report":
        return scope.read_document(record_id)
    return scope.read_amendment(record_id)
