"""Family-scoped access to the authorized synthetic roster.

A counselor works one family at a time. Every read of stored text goes
through a `FamilyScope`, which is the only object that can list people,
documents or amendments and the only object that can load original text.
Each scope is built by `resolve_scope` from trusted metadata: the selected
family plus the person, document or amendment IDs the request names. An ID
that belongs to another family is rejected before any text is read.

Metadata and text are separate reads on purpose. `document_meta` returns the
listing a worklist shows and never selects `original_text`. `read_document`
authorizes the document row first, then loads its text in a second query that
still carries the family ID.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import load_only
from sqlmodel import Session, select

from app.core.domain import DocumentType
from app.errors import ApiError
from app.storage import models


class AccessError(ApiError):
    """A request that the authorized roster does not permit."""


class NotAuthorized(AccessError):
    """No family was selected, or the family is not in the authorized roster."""

    code = "not_authorized"
    status_code = 403


class ConflictingIdentity(AccessError):
    """A named ID belongs to a family other than the selected one.

    The message names the record, never the family it belongs to, so a
    rejected request cannot confirm what another family holds.
    """

    code = "conflicting_ids"
    status_code = 409


class RecordNotFound(AccessError):
    """A named ID is not in the demo roster at all."""

    code = "not_found"
    status_code = 404


class InvalidBundle(AccessError):
    """An uploaded family bundle the roster cannot hold as it stands.

    Nothing was written. The message names the row that failed, so the sender
    can fix the bundle and retry.
    """

    code = "invalid_bundle"
    status_code = 400


class Person(BaseModel):
    """One person on a family roster, without documents or text."""

    person_id: str
    family_id: str
    display_name: str


class DocumentMeta(BaseModel):
    """One stored document without its text."""

    document_id: str
    family_id: str
    person_id: str
    document_type: DocumentType
    document_date: date
    source_location: str
    #: The laboratory that issued the document, from ingestion metadata.
    laboratory_id: str | None = None


class Document(DocumentMeta):
    """One stored document with its verbatim text."""

    original_text: str
    #: The appended text version this read returned, or None for the base row.
    version_id: int | None = None


class AmendmentMeta(BaseModel):
    """One lab amendment without its text."""

    amendment_id: str
    family_id: str
    names_report_id: str | None
    status: Literal["staged", "uploaded"]
    document_date: date
    source_location: str
    #: The laboratory that issued the amendment, from ingestion metadata.
    laboratory_id: str | None = None


class Amendment(AmendmentMeta):
    """One lab amendment with its verbatim text."""

    original_text: str
    #: The appended text version this read returned, or None for the base row.
    version_id: int | None = None


class RosterLink(BaseModel):
    """One explicit edge between two people in the same family.

    Kinship comes from here and never from a name, so the family tree draws
    only the relationships the roster states.
    """

    model_config = ConfigDict(extra="forbid")

    person_id: str = Field(min_length=1)
    relative_person_id: str = Field(min_length=1)
    relationship: str = Field(min_length=1)


class FamilyRoster(BaseModel):
    """One family's people and the edges between them."""

    family_id: str
    people: list[Person]
    links: list[RosterLink]


class TextVersion(BaseModel):
    """One append-only wording of a stored report or amendment."""

    version_id: int
    record_kind: Literal["report", "amendment"]
    record_id: str
    family_id: str
    text: str
    created_at: str


class StoredRecord(BaseModel):
    """One stored report or amendment, whichever table holds the ID.

    The canonical read for a citation: the record kind comes from which table
    holds the ID, never from a caller guessing report first and falling back.
    """

    record_id: str
    record_kind: Literal["report", "amendment"]
    family_id: str
    person_id: str | None = None
    document_type: DocumentType | Literal["amendment"]
    record_date: date
    source_location: str
    laboratory_id: str | None = None
    text: str
    version_id: int | None = None


_DOCUMENT_COLUMNS = (
    models.Report.document_id,
    models.Report.family_id,
    models.Report.person_id,
    models.Report.document_type,
    models.Report.document_date,
    models.Report.source_location,
    models.Report.laboratory_id,
)
_AMENDMENT_COLUMNS = (
    models.Amendment.amendment_id,
    models.Amendment.family_id,
    models.Amendment.names_report_id,
    models.Amendment.status,
    models.Amendment.document_date,
    models.Amendment.source_location,
    models.Amendment.laboratory_id,
)


class _FamilyRow(Protocol):
    """A stored row that belongs to exactly one family."""

    family_id: str


_FamilyRowT = TypeVar("_FamilyRowT", bound=_FamilyRow)


@dataclass(frozen=True)
class FamilyScope:
    """One authorized family. Construct it with `resolve_scope`."""

    session: Session
    family_id: str

    def people(self) -> list[Person]:
        """Every person in this authorized family, ordered by ID."""
        rows = self.session.exec(
            select(models.Person)
            .where(models.Person.family_id == self.family_id)
            .order_by(models.Person.person_id)
        ).all()
        return [Person.model_validate(row, from_attributes=True) for row in rows]

    def person(self, person_id: str) -> Person:
        """Authorize and return one person in this family.

        Args:
            person_id: Person to read.

        Returns:
            The authorized person.

        Raises:
            ConflictingIdentity: The person belongs to another family.
            RecordNotFound: The person is not in the roster.
        """
        row = self._authorize(
            self.session.get(models.Person, person_id),
            record_id=person_id,
            kind="person",
        )
        return Person.model_validate(row, from_attributes=True)

    def document_meta(self, person_id: str | None = None) -> list[DocumentMeta]:
        """List documents in this family, without loading any text."""
        statement = select(models.Report).options(load_only(*_DOCUMENT_COLUMNS))
        if person_id is not None:
            self.person(person_id)
            statement = statement.where(
                models.Report.family_id == self.family_id,
                models.Report.person_id == person_id,
            )
        else:
            statement = statement.where(models.Report.family_id == self.family_id)
        rows = self.session.exec(
            statement.order_by(models.Report.document_date, models.Report.document_id)
        ).all()
        return [
            DocumentMeta.model_validate(row, from_attributes=True) for row in rows
        ]

    def _text_for(
        self,
        record_kind: Literal["report", "amendment"],
        record_id: str,
        base_text: str,
        version_id: int | None,
    ) -> tuple[str, int | None]:
        """The current or requested appended wording of one authorized record."""
        statement = select(models.RecordVersion).where(
            models.RecordVersion.record_kind == record_kind,
            models.RecordVersion.record_id == record_id,
            models.RecordVersion.family_id == self.family_id,
        )
        if version_id is None:
            row = self.session.exec(
                statement.order_by(models.RecordVersion.version_id.desc()).limit(1)
            ).first()
            if row is None:
                return base_text, None
            return row.text, row.version_id
        row = self.session.exec(
            statement.where(models.RecordVersion.version_id == version_id)
        ).first()
        if row is None:
            raise RecordNotFound(
                f"{record_kind} {record_id} version {version_id} is not in the roster"
            )
        return row.text, row.version_id

    def read_document(
        self, document_id: str, *, version_id: int | None = None
    ) -> Document:
        """Authorize the document, then load its current or requested text."""
        row = self._authorize(
            self.session.exec(
                select(models.Report)
                .options(load_only(*_DOCUMENT_COLUMNS))
                .where(models.Report.document_id == document_id)
            ).first(),
            record_id=document_id,
            kind="document",
        )
        meta = DocumentMeta.model_validate(row, from_attributes=True)
        self.person(meta.person_id)
        base_text = self.session.exec(
            select(models.Report.original_text).where(
                models.Report.document_id == document_id,
                models.Report.family_id == self.family_id,
            )
        ).one()
        text, chosen = self._text_for("report", document_id, base_text, version_id)
        return Document(**meta.model_dump(), original_text=text, version_id=chosen)

    def roster(self) -> FamilyRoster:
        """Every person in this family, and every edge inside it.

        An edge is listed only when both ends are in the family, so a link
        that named another roster's person would draw nothing here.
        """
        family_people = select(models.Person.person_id).where(
            models.Person.family_id == self.family_id
        )
        rows = self.session.exec(
            select(models.RosterLink)
            .where(
                models.RosterLink.person_id.in_(family_people),
                models.RosterLink.relative_person_id.in_(family_people),
            )
            .order_by(
                models.RosterLink.person_id, models.RosterLink.relative_person_id
            )
        ).all()
        return FamilyRoster(
            family_id=self.family_id,
            people=self.people(),
            links=[
                RosterLink.model_validate(row, from_attributes=True) for row in rows
            ],
        )

    def amendment_meta(self) -> list[AmendmentMeta]:
        """List amendments in this family, without loading any text."""
        rows = self.session.exec(
            select(models.Amendment)
            .options(load_only(*_AMENDMENT_COLUMNS))
            .where(models.Amendment.family_id == self.family_id)
            .order_by(models.Amendment.document_date, models.Amendment.amendment_id)
        ).all()
        return [
            AmendmentMeta.model_validate(row, from_attributes=True) for row in rows
        ]

    def read_amendment(
        self, amendment_id: str, *, version_id: int | None = None
    ) -> Amendment:
        """Authorize the amendment, then load its current or requested text."""
        row = self._authorize(
            self.session.exec(
                select(models.Amendment)
                .options(load_only(*_AMENDMENT_COLUMNS))
                .where(models.Amendment.amendment_id == amendment_id)
            ).first(),
            record_id=amendment_id,
            kind="amendment",
        )
        meta = AmendmentMeta.model_validate(row, from_attributes=True)
        base_text = self.session.exec(
            select(models.Amendment.original_text).where(
                models.Amendment.amendment_id == amendment_id,
                models.Amendment.family_id == self.family_id,
            )
        ).one()
        text, chosen = self._text_for("amendment", amendment_id, base_text, version_id)
        return Amendment(**meta.model_dump(), original_text=text, version_id=chosen)

    def read_record(
        self, record_id: str, *, version_id: int | None = None
    ) -> StoredRecord:
        """Read one cited record by ID, whichever table holds it.

        A report is authorized first only when that row exists; an amendment is
        read when no report row exists. An ID that belongs to another family is
        refused before any text is loaded, and a cross-table ID collision is
        rejected at the import boundary and by a schema trigger.
        """
        report = self.session.exec(
            select(models.Report)
            .options(load_only(*_DOCUMENT_COLUMNS))
            .where(models.Report.document_id == record_id)
        ).first()
        if report is not None:
            self._authorize(report, record_id=record_id, kind="document")
            self.person(report.person_id)
            document = self.read_document(record_id, version_id=version_id)
            return StoredRecord(
                record_id=record_id,
                record_kind="report",
                family_id=document.family_id,
                person_id=document.person_id,
                document_type=document.document_type,
                record_date=document.document_date,
                source_location=document.source_location,
                laboratory_id=document.laboratory_id,
                text=document.original_text,
                version_id=document.version_id,
            )
        amendment_row = self.session.exec(
            select(models.Amendment)
            .options(load_only(*_AMENDMENT_COLUMNS))
            .where(models.Amendment.amendment_id == record_id)
        ).first()
        if amendment_row is not None:
            self._authorize(amendment_row, record_id=record_id, kind="amendment")
            amendment = self.read_amendment(record_id, version_id=version_id)
            return StoredRecord(
                record_id=record_id,
                record_kind="amendment",
                family_id=amendment.family_id,
                person_id=None,
                document_type="amendment",
                record_date=amendment.document_date,
                source_location=amendment.source_location,
                laboratory_id=amendment.laboratory_id,
                text=amendment.original_text,
                version_id=amendment.version_id,
            )
        raise RecordNotFound(f"record {record_id} is not in the roster")

    def text_versions(self, record_id: str) -> list[TextVersion]:
        """Every stored wording of one record, oldest first."""
        record = self.read_record(record_id)
        rows = self.session.exec(
            select(models.RecordVersion)
            .where(
                models.RecordVersion.record_kind == record.record_kind,
                models.RecordVersion.record_id == record_id,
                models.RecordVersion.family_id == self.family_id,
            )
            .order_by(models.RecordVersion.version_id)
        ).all()
        return [TextVersion.model_validate(row, from_attributes=True) for row in rows]

    def _authorize(
        self, row: _FamilyRowT | None, *, record_id: str, kind: str
    ) -> _FamilyRowT:
        """Reject a missing record, then a record from another family."""
        if row is None:
            raise RecordNotFound(f"{kind} {record_id} is not in the roster")
        if row.family_id != self.family_id:
            raise ConflictingIdentity(
                f"{kind} {record_id} is not part of the selected family"
            )
        return row


def list_families(session: Session) -> list[str]:
    """Every family ID in the roster, in a stable order.

    The listing carries IDs and nothing else, so no family's text or people
    reach a request that has not selected one.
    """
    return list(
        session.exec(
            select(models.Family.family_id).order_by(models.Family.family_id)
        ).all()
    )


def resolve_scope(
    session: Session,
    *,
    family_id: str,
    person_id: str | None = None,
    document_id: str | None = None,
    amendment_id: str | None = None,
) -> FamilyScope:
    """Build a scope from trusted metadata, or reject the request.

    Every named ID is checked against the selected family before the caller
    can read any text. Passing no IDs authorizes the family alone.
    """
    if not family_id or not family_id.strip():
        raise NotAuthorized("no family was selected")
    if session.get(models.Family, family_id) is None:
        raise NotAuthorized("the selected family is not in the authorized roster")

    scope = FamilyScope(session=session, family_id=family_id)
    if person_id is not None:
        scope.person(person_id)
    if document_id is not None:
        scope.read_document(document_id)
    if amendment_id is not None:
        scope.read_amendment(amendment_id)
    return scope
