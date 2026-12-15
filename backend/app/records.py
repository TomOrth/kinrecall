"""The stored records a counselor can replay, as the demo's input editor.

The product's records are immutable, and this module is the one place that
replaces one. It exists because the interesting routes are answers to input
changes: a negative result that becomes a declined test is a contradiction,
and a discharge from orthopedics is a missing HCM plan. A counselor has to be
able to cause both, or the screen only ever shows the happy path.

The versions are recorded drafts, the same ones the offline extractor holds,
so a replaced record is still read by extraction rather than by the browser.
Each replacement is authorized by a `FamilyScope` before any text is read or
written, and nothing here touches a recorded task: a decision froze its own
copy of the sources, so replacing a document leaves the history intact.
"""

import sqlite3

from pydantic import BaseModel

from app.access import Document, resolve_scope
from app.extraction_fixtures import (
    DECLINED_R2,
    ORTHOPEDIC_R3,
    UNEXPLAINED_DISCHARGE_R3,
)
from app.seed_data import DEMO_SEED

#: The stored text of each seeded report, keyed by document ID.
_SEEDED_TEXTS = {report.document_id: report.original_text for report in DEMO_SEED.reports}


class RecordVersion(BaseModel):
    """One wording a stored record can be replaced with."""

    version_id: str
    label: str
    #: What the replacement is expected to show. Never clinical advice.
    detail: str
    text: str


#: The records the demo can change, and the wordings it can change them to.
#: A record not listed here has no recorded replacement, so the app offers
#: nothing extraction would refuse.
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


def recorded_versions(
    connection: sqlite3.Connection, *, family_id: str, record_id: str
) -> list[RecordVersion]:
    """The recorded wordings of one document, or none for another record."""
    scope = resolve_scope(connection, family_id=family_id, document_id=record_id)
    scope.read_document(record_id)
    return list(DOCUMENT_VERSIONS.get(record_id, ()))


def replace_text(
    connection: sqlite3.Connection,
    *,
    family_id: str,
    record_id: str,
    text: str,
) -> Document:
    """Store the text a counselor loaded and return the record it became."""
    scope = resolve_scope(connection, family_id=family_id, document_id=record_id)
    scope.read_document(record_id)
    with connection:
        connection.execute(
            "UPDATE reports SET original_text = ? "
            "WHERE document_id = ? AND family_id = ?",
            (text, record_id, scope.family_id),
        )
    return scope.read_document(record_id)
