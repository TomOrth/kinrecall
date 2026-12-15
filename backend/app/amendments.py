"""The amendment a counselor drops into the running app.

A preview is computed from the stored amendment row, so replacing that row's
text is what changes the preview. `replace_text` stores the text a counselor
pasted and `recorded_versions` lists the wordings the offline extractor has a
recorded draft for.

The versions exist because the fixture adapter identifies a document by its
record ID and the SHA-256 of its exact text. A counselor switching the demo
input to another variant must send the same words the draft was recorded
against, or extraction reports `unsupported_fixture` and the gate stops. The
app reads those texts from here instead of repeating them in the browser.

Every read and write goes through a `FamilyScope`, so an amendment from
another family is rejected before its text is read or written.
"""

import sqlite3

from pydantic import BaseModel

from app.access import Amendment, resolve_scope
from app.extraction_fixtures import FORMAT_ONLY_AMENDMENT, V18_AMENDMENT
from app.seed_data import DEMO_SEED

#: The amendment the demo is built around. The versions below are recorded
#: drafts for this record, so one family's demo cannot offer another's.
DEMO_AMENDMENT_ID = DEMO_SEED.amendments[0].amendment_id
AS_ISSUED_TEXT = DEMO_SEED.amendments[0].original_text


class AmendmentVersion(BaseModel):
    """One amendment wording a counselor can load into the running app."""

    version_id: str
    label: str
    #: What loading this version is expected to show. Never clinical advice.
    detail: str
    text: str


#: The recorded versions, in the order the app offers them. Each one is a real
#: input change, so switching between them is a replay and not a reset.
AMENDMENT_VERSIONS: tuple[AmendmentVersion, ...] = (
    AmendmentVersion(
        version_id="as-issued",
        label="As issued · V17",
        detail="The amendment the lab sent: V17 revised to uncertain significance.",
        text=AS_ISSUED_TEXT,
    ),
    AmendmentVersion(
        version_id="v18",
        label="Same gene · V18",
        detail="A different finding in the same gene, so no V17 discharge matches.",
        text=V18_AMENDMENT,
    ),
    AmendmentVersion(
        version_id="format-only",
        label="Formatting correction",
        detail="The same classification reissued, so no downgrade is recorded.",
        text=FORMAT_ONLY_AMENDMENT,
    ),
)


def recorded_versions(
    connection: sqlite3.Connection, *, family_id: str, amendment_id: str
) -> list[AmendmentVersion]:
    """The recorded versions of one amendment, or none for another record.

    A version is offered only for the amendment the drafts were recorded
    against, so the app cannot suggest a text that extraction would refuse.
    """
    scope = resolve_scope(
        connection, family_id=family_id, amendment_id=amendment_id
    )
    scope.read_amendment(amendment_id)
    if amendment_id != DEMO_AMENDMENT_ID:
        return []
    return list(AMENDMENT_VERSIONS)


def replace_text(
    connection: sqlite3.Connection,
    *,
    family_id: str,
    amendment_id: str,
    text: str,
) -> Amendment:
    """Store the text a counselor pasted, and return the amendment it became.

    The status becomes `uploaded`, because an amendment a counselor dropped in
    is no longer only staged. Nothing else about the row changes: the report it
    names, its date and its laboratory stay as ingestion recorded them, so a
    replacement input can only change what the letter says.
    """
    scope = resolve_scope(
        connection, family_id=family_id, amendment_id=amendment_id
    )
    scope.read_amendment(amendment_id)
    with connection:
        connection.execute(
            "UPDATE amendments SET original_text = ?, status = 'uploaded' "
            "WHERE amendment_id = ? AND family_id = ?",
            (text, amendment_id, scope.family_id),
        )
    return scope.read_amendment(amendment_id)
