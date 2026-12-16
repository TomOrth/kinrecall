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

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import ClassVar, Literal

from pydantic import BaseModel

from app.domain import DocumentType


class AccessError(Exception):
    """A request that the authorized roster does not permit."""

    code: ClassVar[str]
    status_code: ClassVar[int]

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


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


class RosterLink(BaseModel):
    """One explicit edge between two people in the same family.

    Kinship comes from here and never from a name, so the family tree draws
    only the relationships the roster states.
    """

    person_id: str
    relative_person_id: str
    relationship: str


class FamilyRoster(BaseModel):
    """One family's people and the edges between them."""

    family_id: str
    people: list[Person]
    links: list[RosterLink]


_DOCUMENT_COLUMNS = (
    "document_id, family_id, person_id, document_type, document_date, "
    "source_location, laboratory_id"
)
_AMENDMENT_COLUMNS = (
    "amendment_id, family_id, names_report_id, status, document_date, "
    "source_location, laboratory_id"
)


@dataclass(frozen=True)
class FamilyScope:
    """One authorized family. Construct it with `resolve_scope`."""

    connection: sqlite3.Connection
    family_id: str

    def people(self) -> list[Person]:
        rows = self.connection.execute(
            "SELECT person_id, family_id, display_name FROM people "
            "WHERE family_id = ? ORDER BY person_id",
            (self.family_id,),
        ).fetchall()
        return [Person(**dict(row)) for row in rows]

    def person(self, person_id: str) -> Person:
        row = self._authorize(
            self.connection.execute(
                "SELECT person_id, family_id, display_name FROM people "
                "WHERE person_id = ?",
                (person_id,),
            ).fetchone(),
            record_id=person_id,
            kind="person",
        )
        return Person(**dict(row))

    def document_meta(self, person_id: str | None = None) -> list[DocumentMeta]:
        """List documents in this family, without loading any text."""
        if person_id is not None:
            self.person(person_id)
            rows = self.connection.execute(
                f"SELECT {_DOCUMENT_COLUMNS} FROM reports "
                "WHERE family_id = ? AND person_id = ? "
                "ORDER BY document_date, document_id",
                (self.family_id, person_id),
            ).fetchall()
        else:
            rows = self.connection.execute(
                f"SELECT {_DOCUMENT_COLUMNS} FROM reports WHERE family_id = ? "
                "ORDER BY document_date, document_id",
                (self.family_id,),
            ).fetchall()
        return [DocumentMeta(**dict(row)) for row in rows]

    def read_document(self, document_id: str) -> Document:
        """Authorize the document, then load its text."""
        meta = DocumentMeta(
            **dict(
                self._authorize(
                    self.connection.execute(
                        f"SELECT {_DOCUMENT_COLUMNS} FROM reports WHERE document_id = ?",
                        (document_id,),
                    ).fetchone(),
                    record_id=document_id,
                    kind="document",
                )
            )
        )
        self.person(meta.person_id)
        text = self.connection.execute(
            "SELECT original_text FROM reports WHERE document_id = ? AND family_id = ?",
            (document_id, self.family_id),
        ).fetchone()
        if text is None:  # pragma: no cover - the two reads share one connection
            raise RecordNotFound(f"document {document_id} is not in the roster")
        return Document(**meta.model_dump(), original_text=text["original_text"])

    def roster(self) -> FamilyRoster:
        """Every person in this family, and every edge inside it.

        An edge is listed only when both ends are in the family, so a link
        that named another roster's person would draw nothing here.
        """
        rows = self.connection.execute(
            "SELECT person_id, relative_person_id, relationship FROM roster_links "
            "WHERE person_id IN (SELECT person_id FROM people WHERE family_id = ?) "
            "AND relative_person_id IN "
            "(SELECT person_id FROM people WHERE family_id = ?) "
            "ORDER BY person_id, relative_person_id",
            (self.family_id, self.family_id),
        ).fetchall()
        return FamilyRoster(
            family_id=self.family_id,
            people=self.people(),
            links=[RosterLink(**dict(row)) for row in rows],
        )

    def amendment_meta(self) -> list[AmendmentMeta]:
        """List amendments in this family, without loading any text."""
        rows = self.connection.execute(
            f"SELECT {_AMENDMENT_COLUMNS} FROM amendments WHERE family_id = ? "
            "ORDER BY document_date, amendment_id",
            (self.family_id,),
        ).fetchall()
        return [AmendmentMeta(**dict(row)) for row in rows]

    def read_amendment(self, amendment_id: str) -> Amendment:
        """Authorize the amendment, then load its text."""
        meta = AmendmentMeta(
            **dict(
                self._authorize(
                    self.connection.execute(
                        f"SELECT {_AMENDMENT_COLUMNS} FROM amendments "
                        "WHERE amendment_id = ?",
                        (amendment_id,),
                    ).fetchone(),
                    record_id=amendment_id,
                    kind="amendment",
                )
            )
        )
        text = self.connection.execute(
            "SELECT original_text FROM amendments "
            "WHERE amendment_id = ? AND family_id = ?",
            (amendment_id, self.family_id),
        ).fetchone()
        if text is None:  # pragma: no cover - the two reads share one connection
            raise RecordNotFound(f"amendment {amendment_id} is not in the roster")
        return Amendment(**meta.model_dump(), original_text=text["original_text"])

    def _authorize(
        self, row: sqlite3.Row | None, *, record_id: str, kind: str
    ) -> sqlite3.Row:
        """Reject a missing record, then a record from another family."""
        if row is None:
            raise RecordNotFound(f"{kind} {record_id} is not in the roster")
        if row["family_id"] != self.family_id:
            raise ConflictingIdentity(
                f"{kind} {record_id} is not part of the selected family"
            )
        return row


def resolve_scope(
    connection: sqlite3.Connection,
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
    row = connection.execute(
        "SELECT family_id FROM families WHERE family_id = ?", (family_id,)
    ).fetchone()
    if row is None:
        raise NotAuthorized("the selected family is not in the authorized roster")

    scope = FamilyScope(connection=connection, family_id=family_id)
    if person_id is not None:
        scope.person(person_id)
    if document_id is not None:
        scope.read_document(document_id)
    if amendment_id is not None:
        scope.read_amendment(amendment_id)
    return scope
