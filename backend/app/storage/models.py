"""SQLModel table models for the demo database.

Each class maps one stored table. Columns keep the SQLite types and text
formats the schema has always used: dates and timestamps are stored as ISO
8601 strings, and `source_refs` and `evidence` as JSON text, so an existing
database file upgrades in place and raw SQL readers see the same values.

The schema's triggers, partial unique index and in-place upgrades cannot be
expressed as SQLModel fields, so `app.storage.db` owns them and creates these
tables from this metadata.
"""

from sqlalchemy import CheckConstraint
from sqlmodel import Field, SQLModel


class AppMeta(SQLModel, table=True):
    """One named value about the database, such as its schema version."""

    __tablename__ = "app_meta"

    key: str = Field(primary_key=True)
    value: str


class Family(SQLModel, table=True):
    """One family roster, identified by its family ID."""

    __tablename__ = "families"

    family_id: str = Field(primary_key=True)


class Person(SQLModel, table=True):
    """One person on a family roster."""

    __tablename__ = "people"

    person_id: str = Field(primary_key=True)
    family_id: str = Field(foreign_key="families.family_id")
    display_name: str


class RosterLink(SQLModel, table=True):
    """One explicit edge between two people in the same family."""

    __tablename__ = "roster_links"

    person_id: str = Field(foreign_key="people.person_id", primary_key=True)
    relative_person_id: str = Field(foreign_key="people.person_id", primary_key=True)
    relationship: str = Field(primary_key=True)


class Report(SQLModel, table=True):
    """One stored clinical document and its verbatim text."""

    __tablename__ = "reports"

    document_id: str = Field(primary_key=True)
    family_id: str = Field(foreign_key="families.family_id")
    person_id: str = Field(foreign_key="people.person_id")
    document_type: str
    document_date: str
    original_text: str
    source_location: str
    laboratory_id: str | None = None


class Amendment(SQLModel, table=True):
    """One lab amendment and its verbatim text."""

    __tablename__ = "amendments"
    __table_args__ = (
        CheckConstraint("status IN ('staged', 'uploaded')", name="amendments_status"),
    )

    amendment_id: str = Field(primary_key=True)
    family_id: str = Field(foreign_key="families.family_id")
    names_report_id: str | None = None
    status: str
    document_date: str
    original_text: str
    source_location: str
    laboratory_id: str | None = None


class RecordVersion(SQLModel, table=True):
    """One append-only wording of a stored report or amendment."""

    __tablename__ = "record_versions"
    __table_args__ = (
        CheckConstraint(
            "record_kind IN ('report', 'amendment')",
            name="record_versions_record_kind",
        ),
        {"sqlite_autoincrement": True},
    )

    version_id: int | None = Field(default=None, primary_key=True)
    record_kind: str
    record_id: str
    family_id: str = Field(foreign_key="families.family_id")
    text: str
    created_at: str


class ReviewTask(SQLModel, table=True):
    """One recorded human decision, and its history in earlier rows."""

    __tablename__ = "review_tasks"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('assign', 'dismiss', 'defer')", name="review_tasks_decision"
        ),
        CheckConstraint(
            "action IN ('assigned', 'replaced')", name="review_tasks_action"
        ),
        {"sqlite_autoincrement": True},
    )

    record_id: int | None = Field(default=None, primary_key=True)
    task_id: str
    amendment_id: str = Field(foreign_key="amendments.amendment_id")
    family_id: str = Field(foreign_key="families.family_id")
    person_id: str = Field(foreign_key="people.person_id")
    review_type: str
    reviewer: str
    owner: str
    decision: str
    source_refs: str
    evidence: str
    action: str
    recorded_at: str
    superseded_at: str | None = None
