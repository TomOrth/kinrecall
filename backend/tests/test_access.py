"""Family isolation from issue #4, at the scope and model boundary.

Every read of stored text goes through a FamilyScope. These tests prove the
scope rejects missing authorization and conflicting IDs, and that a recording
model stub sees no F71 text when it is driven from an F17 scope.
"""

import sqlite3

import pytest

from app.core.access import (
    ConflictingIdentity,
    NotAuthorized,
    RecordNotFound,
    resolve_scope,
)
from app.extraction.model import RecordingModel, build_document_request
from app.storage.seed_data import DEMO_SEED, F71_LEAKAGE_MARKER

F17 = "F17"
F71 = "F71"
MAYA = "F17-P2"
F71_PERSON = "F71-P1"
F71_DOCUMENT = "R71-1"


def test_no_family_selected_is_not_authorized(connection: sqlite3.Connection):
    with pytest.raises(NotAuthorized):
        resolve_scope(connection, family_id="")
    with pytest.raises(NotAuthorized):
        resolve_scope(connection, family_id="   ")


def test_a_family_outside_the_roster_is_not_authorized(connection: sqlite3.Connection):
    with pytest.raises(NotAuthorized) as raised:
        resolve_scope(connection, family_id="F99")
    assert raised.value.code == "not_authorized"


def test_a_person_from_another_family_conflicts(connection: sqlite3.Connection):
    with pytest.raises(ConflictingIdentity) as raised:
        resolve_scope(connection, family_id=F17, person_id=F71_PERSON)
    assert raised.value.code == "conflicting_ids"
    assert raised.value.detail == (
        "person F71-P1 is not part of the selected family"
    ), "a rejection names the record, never the family it belongs to"

    with pytest.raises(ConflictingIdentity):
        resolve_scope(connection, family_id=F71, person_id=MAYA)


def test_a_cross_family_document_read_is_rejected_before_any_text(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id=F17)

    with pytest.raises(ConflictingIdentity) as raised:
        scope.read_document(F71_DOCUMENT)

    assert raised.value.code == "conflicting_ids"
    assert F71_LEAKAGE_MARKER not in str(raised.value)
    assert "Familial V71" not in str(raised.value)


def test_a_document_not_in_the_roster_is_not_found(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)

    with pytest.raises(RecordNotFound) as raised:
        scope.read_document("R99")
    assert raised.value.code == "not_found"


def test_listings_never_select_another_family(connection: sqlite3.Connection):
    f17 = resolve_scope(connection, family_id=F17)
    f71 = resolve_scope(connection, family_id=F71)

    assert {person.person_id for person in f17.people()} == {
        "F17-P1",
        "F17-P2",
        "F17-P3",
        "F17-P4",
    }
    assert {meta.document_id for meta in f17.document_meta()} == {
        "R1",
        "R2",
        "R3",
        "R4",
        "R5",
        "R6",
    }
    assert [meta.amendment_id for meta in f17.amendment_meta()] == ["A1"]
    assert [meta.document_id for meta in f71.document_meta()] == [F71_DOCUMENT]


def test_metadata_listing_carries_no_text(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)

    listing = scope.document_meta()
    payload = "".join(meta.model_dump_json() for meta in listing)

    assert "HCM panel" not in payload, "the listing must not load original text"


def test_a_recording_model_sees_only_the_scoped_family(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)
    model = RecordingModel()

    for meta in scope.document_meta():
        model.complete(build_document_request(scope, meta.document_id))

    assert len(model.requests) == 6, "one request per authorized F17 document"
    seen = "\n".join(request.prompt for request in model.requests)
    assert F71_LEAKAGE_MARKER not in seen
    assert "V71" not in seen
    assert all(request.family_id == F17 for request in model.requests)

    with pytest.raises(ConflictingIdentity):
        build_document_request(scope, F71_DOCUMENT)

    f71 = resolve_scope(connection, family_id=F71)
    model.complete(build_document_request(f71, F71_DOCUMENT))
    assert F71_LEAKAGE_MARKER in model.requests[-1].prompt, (
        "the stub must record real input, so an absent marker means isolation"
    )


def test_a_requested_version_that_does_not_exist_is_not_found(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id=F17)

    with pytest.raises(RecordNotFound):
        scope.read_document("R3", version_id=999)


def test_a_record_with_no_appended_version_reads_its_stored_text(
    connection: sqlite3.Connection,
):
    """A database from before the version table serves the base row."""
    with connection:
        connection.execute(
            "DELETE FROM record_versions WHERE record_kind = 'report' "
            "AND record_id = 'R3'"
        )
    stored = next(
        report.original_text
        for report in DEMO_SEED.reports
        if report.document_id == "R3"
    )
    scope = resolve_scope(connection, family_id=F17)

    document = scope.read_document("R3")

    assert document.version_id is None
    assert document.original_text == stored


def test_a_record_id_outside_the_roster_is_not_found(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17)

    with pytest.raises(RecordNotFound):
        scope.read_record("NOPE")


def test_resolve_scope_authorizes_a_named_document(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=F17, document_id="R3")
    assert scope.family_id == F17

    with pytest.raises(ConflictingIdentity):
        resolve_scope(connection, family_id=F17, document_id=F71_DOCUMENT)
