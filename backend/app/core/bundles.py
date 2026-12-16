"""One family's data bundle: the upload shape and the export shape.

A bundle is the whole family a counselor hands the clinic: the people, the
explicit roster edges, the stored documents and the staged amendments. The
export route returns one and the import route accepts the same one, so a
downloaded family can be re-uploaded unchanged and a hand-written bundle
needs no field the export does not show.

Every row omits the family ID. The bundle's `family_id` is the only family
field, so a row cannot claim another family and a copy-paste between bundles
cannot move a record across the family line.

The import validates the whole bundle before it writes a row. An ID that
already exists in another family is rejected as `conflicting_ids`, the same
answer any cross-family read gets, so an upload can never re-home another
family's record. A bundle that is merely malformed is `invalid_bundle`, and
nothing is written.

What extraction does with uploaded text is unchanged. The offline adapter
holds drafts only for recorded record IDs and exact texts, so a new family's
documents are stored and shown verbatim, and a preview reports
`unsupported_fixture` until the Fireworks adapter is configured.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select

from app.core.access import (
    Amendment,
    ConflictingIdentity,
    Document,
    FamilyScope,
    InvalidBundle,
    RosterLink,
)
from app.core.domain import DocumentType
from app.core.records import append_text_version
from app.storage import db, models


class BundlePerson(BaseModel):
    """One person, without the family field the bundle already states."""

    model_config = ConfigDict(extra="forbid")

    person_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)


class BundleDocument(BaseModel):
    """One stored document with its verbatim text."""

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    person_id: str = Field(min_length=1)
    document_type: DocumentType
    document_date: date
    original_text: str = Field(min_length=1)
    source_location: str = Field(min_length=1)
    #: The laboratory that issued the document, from ingestion metadata.
    laboratory_id: str | None = None


class BundleAmendment(BaseModel):
    """One lab amendment in an uploaded or exported family bundle.

    The report it names may be one this family does not hold, which the preview
    shows as a report mismatch.
    """

    model_config = ConfigDict(extra="forbid")

    amendment_id: str = Field(min_length=1)
    names_report_id: str | None = None
    status: Literal["staged", "uploaded"] = "staged"
    document_date: date
    original_text: str = Field(min_length=1)
    source_location: str = Field(min_length=1)
    #: The laboratory that issued the amendment, from ingestion metadata.
    laboratory_id: str | None = None


class FamilyBundle(BaseModel):
    """One family's people, roster edges, documents and amendments."""

    model_config = ConfigDict(extra="forbid")

    family_id: str = Field(min_length=1)
    people: list[BundlePerson] = Field(min_length=1)
    links: list[RosterLink] = Field(default_factory=list)
    documents: list[BundleDocument] = Field(default_factory=list)
    amendments: list[BundleAmendment] = Field(default_factory=list)


def import_bundle(session: Session, *, bundle: FamilyBundle) -> None:
    """Validate one bundle, then upsert its rows into its own family.

    Nothing is written before every row passes, so a rejected bundle leaves
    the database as it was. Re-importing the same bundle writes the same
    rows, so an upload that is retried after a crash converges instead of
    duplicating.
    """
    _validate(session, bundle)

    with db.transaction(session):
        session.execute(
            sqlite_insert(models.Family)
            .values(family_id=bundle.family_id)
            .on_conflict_do_nothing()
        )
        people = sqlite_insert(models.Person)
        db.execute_rows(
            session,
            people.on_conflict_do_update(
                index_elements=["person_id"],
                set_={
                    "family_id": people.excluded.family_id,
                    "display_name": people.excluded.display_name,
                },
            ),
            [
                {
                    "person_id": person.person_id,
                    "family_id": bundle.family_id,
                    "display_name": person.display_name,
                }
                for person in bundle.people
            ],
        )
        links = sqlite_insert(models.RosterLink)
        db.execute_rows(
            session,
            links.on_conflict_do_nothing(
                index_elements=[
                    "person_id",
                    "relative_person_id",
                    "relationship",
                ]
            ),
            [
                {
                    "person_id": link.person_id,
                    "relative_person_id": link.relative_person_id,
                    "relationship": link.relationship,
                }
                for link in bundle.links
            ],
        )
        reports = sqlite_insert(models.Report)
        db.execute_rows(
            session,
            reports.on_conflict_do_update(
                index_elements=["document_id"],
                set_={
                    "family_id": reports.excluded.family_id,
                    "person_id": reports.excluded.person_id,
                    "document_type": reports.excluded.document_type,
                    "document_date": reports.excluded.document_date,
                    "source_location": reports.excluded.source_location,
                    "laboratory_id": reports.excluded.laboratory_id,
                },
            ),
            [
                {
                    "document_id": document.document_id,
                    "family_id": bundle.family_id,
                    "person_id": document.person_id,
                    "document_type": document.document_type,
                    "document_date": document.document_date.isoformat(),
                    "original_text": document.original_text,
                    "source_location": document.source_location,
                    "laboratory_id": document.laboratory_id,
                }
                for document in bundle.documents
            ],
        )
        for document in bundle.documents:
            append_text_version(
                session,
                family_id=bundle.family_id,
                record_kind="report",
                record_id=document.document_id,
                text=document.original_text,
            )
        amendments = sqlite_insert(models.Amendment)
        db.execute_rows(
            session,
            amendments.on_conflict_do_update(
                index_elements=["amendment_id"],
                set_={
                    "family_id": amendments.excluded.family_id,
                    "names_report_id": amendments.excluded.names_report_id,
                    "status": amendments.excluded.status,
                    "document_date": amendments.excluded.document_date,
                    "source_location": amendments.excluded.source_location,
                    "laboratory_id": amendments.excluded.laboratory_id,
                },
            ),
            [
                {
                    "amendment_id": amendment.amendment_id,
                    "family_id": bundle.family_id,
                    "names_report_id": amendment.names_report_id,
                    "status": amendment.status,
                    "document_date": amendment.document_date.isoformat(),
                    "original_text": amendment.original_text,
                    "source_location": amendment.source_location,
                    "laboratory_id": amendment.laboratory_id,
                }
                for amendment in bundle.amendments
            ],
        )
        for amendment in bundle.amendments:
            append_text_version(
                session,
                family_id=bundle.family_id,
                record_kind="amendment",
                record_id=amendment.amendment_id,
                text=amendment.original_text,
            )


def export_bundle(scope: FamilyScope) -> FamilyBundle:
    """Read one family back as the bundle the import route accepts."""
    people = scope.people()
    links = scope.roster().links
    documents = [
        scope.read_document(meta.document_id) for meta in scope.document_meta()
    ]
    amendments = [
        scope.read_amendment(meta.amendment_id) for meta in scope.amendment_meta()
    ]
    return FamilyBundle(
        family_id=scope.family_id,
        people=[
            BundlePerson(person_id=person.person_id, display_name=person.display_name)
            for person in people
        ],
        links=links,
        documents=[_bundle_document(document) for document in documents],
        amendments=[_bundle_amendment(amendment) for amendment in amendments],
    )


def _bundle_document(document: Document) -> BundleDocument:
    """Convert a stored document into its export bundle row.

    Args:
        document: Authorized document with its text.

    Returns:
        The bundle row carrying the same fields.
    """
    return BundleDocument(
        document_id=document.document_id,
        person_id=document.person_id,
        document_type=document.document_type,
        document_date=document.document_date,
        original_text=document.original_text,
        source_location=document.source_location,
        laboratory_id=document.laboratory_id,
    )


def _bundle_amendment(amendment: Amendment) -> BundleAmendment:
    """Convert a stored amendment into its export bundle row.

    Args:
        amendment: Authorized amendment with its text.

    Returns:
        The bundle row carrying the same fields.
    """
    return BundleAmendment(
        amendment_id=amendment.amendment_id,
        names_report_id=amendment.names_report_id,
        status=amendment.status,
        document_date=amendment.document_date,
        original_text=amendment.original_text,
        source_location=amendment.source_location,
        laboratory_id=amendment.laboratory_id,
    )


def _validate(session: Session, bundle: FamilyBundle) -> None:
    """Reject a bundle the roster cannot hold, before any row is written."""
    _reject_duplicates(bundle)

    _reject_cross_family_ids(
        session,
        bundle_family=bundle.family_id,
        model=models.Person,
        key="person_id",
        ids=[person.person_id for person in bundle.people],
    )
    _reject_cross_family_ids(
        session,
        bundle_family=bundle.family_id,
        model=models.Report,
        key="document_id",
        ids=[document.document_id for document in bundle.documents],
    )
    _reject_cross_family_ids(
        session,
        bundle_family=bundle.family_id,
        model=models.Amendment,
        key="amendment_id",
        ids=[amendment.amendment_id for amendment in bundle.amendments],
    )
    _reject_cross_kind_ids(
        session,
        bundle_family=bundle.family_id,
        incoming_model=models.Report,
        other_model=models.Amendment,
        other_key="amendment_id",
        ids=[document.document_id for document in bundle.documents],
    )
    _reject_cross_kind_ids(
        session,
        bundle_family=bundle.family_id,
        incoming_model=models.Amendment,
        other_model=models.Report,
        other_key="document_id",
        ids=[amendment.amendment_id for amendment in bundle.amendments],
    )

    # A document or an edge may name a person the family already holds, so
    # the authorized set is the bundle's people plus the stored ones.
    known = {person.person_id for person in bundle.people}
    stored = session.exec(
        select(models.Person.person_id).where(
            models.Person.family_id == bundle.family_id
        )
    ).all()
    known.update(stored)

    for document in bundle.documents:
        if document.person_id not in known:
            raise InvalidBundle(
                f"document {document.document_id} names person "
                f"{document.person_id}, who is not in this family"
            )
    for link in bundle.links:
        for person_id in (link.person_id, link.relative_person_id):
            if person_id not in known:
                raise InvalidBundle(
                    f"a roster edge names person {person_id}, who is not in this family"
                )


def _reject_duplicates(bundle: FamilyBundle) -> None:
    """One ID one row. A duplicate would make the upsert order-dependent."""
    for name, ids in (
        ("person", [person.person_id for person in bundle.people]),
        ("document", [document.document_id for document in bundle.documents]),
        ("amendment", [amendment.amendment_id for amendment in bundle.amendments]),
    ):
        if len(set(ids)) != len(ids):
            raise InvalidBundle(f"the bundle names one {name} ID twice")
    record_ids = [document.document_id for document in bundle.documents] + [
        amendment.amendment_id for amendment in bundle.amendments
    ]
    if len(set(record_ids)) != len(record_ids):
        raise InvalidBundle("the bundle names one record ID twice")


def _reject_cross_family_ids(
    session: Session,
    *,
    bundle_family: str,
    model,
    key: str,
    ids: list[str],
) -> None:
    """An ID that already belongs to another family cannot be re-homed."""
    if not ids:
        return
    column = getattr(model, key)
    rows = session.exec(
        select(column, model.family_id).where(column.in_(ids))
    ).all()
    for record_id, family_id in rows:
        if family_id != bundle_family:
            raise ConflictingIdentity(
                f"{model.__tablename__} {record_id} is not part of the selected family"
            )


def _reject_cross_kind_ids(
    session: Session,
    *,
    bundle_family: str,
    incoming_model,
    other_model,
    other_key: str,
    ids: list[str],
) -> None:
    """A report and an amendment may not share an ID.

    Citations carry a bare record ID, so one ID must resolve to exactly one
    stored record. A collision with another family is the same refusal any
    cross-family read gets; a collision inside the family is an invalid bundle.
    """
    if not ids:
        return
    column = getattr(other_model, other_key)
    rows = session.exec(
        select(column, other_model.family_id).where(column.in_(ids))
    ).all()
    for record_id, family_id in rows:
        if family_id != bundle_family:
            raise ConflictingIdentity(
                f"{other_model.__tablename__} {record_id} is not part of the "
                "selected family"
            )
        raise InvalidBundle(
            f"{incoming_model.__tablename__} {record_id} shares an ID with "
            f"{other_model.__tablename__}"
        )
