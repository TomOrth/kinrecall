"""Offline fixtures for the amendment review contract.

Each test gets its own temporary SQLite file seeded from the demo fixtures.
No network call, no model call, no wall clock.
"""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import delete, update
from sqlmodel import Session

from app.core.records import append_text_version
from app.storage import db, models
from app.storage.seed import seed_database


@pytest.fixture
def database_path(tmp_path: Path) -> Path:
    """A freshly seeded temporary database file for one test."""
    path = tmp_path / "kinrecall.db"
    db.initialize(path)
    with db.session_scope(path) as session:
        seed_database(session)
    return path


@pytest.fixture
def session(database_path: Path):
    """An open session to the test's seeded database, closed on teardown."""
    session = db.open_session(database_path)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def replace_report(session: Session):
    """Swap one stored document's verbatim text, as a counselor editing input would."""

    def _replace(document_id: str, text: str) -> None:
        """Append a new wording for one stored report."""
        report = session.get(models.Report, document_id)
        assert report is not None, f"{document_id} is not in the demo history"
        with db.transaction(session):
            append_text_version(
                session,
                family_id=report.family_id,
                record_kind="report",
                record_id=document_id,
                text=text,
            )

    return _replace


@pytest.fixture
def add_report(session: Session):
    """Store one more document, in any family."""

    def _add(
        *,
        document_id: str,
        family_id: str,
        person_id: str,
        document_type: str,
        document_date: date,
        text: str,
        laboratory_id: str | None = None,
    ) -> None:
        """Insert one report row with the given text and metadata."""
        session.add(
            models.Report(
                document_id=document_id,
                family_id=family_id,
                person_id=person_id,
                document_type=document_type,
                document_date=document_date.isoformat(),
                original_text=text,
                source_location=f"tests#{document_id}",
                laboratory_id=laboratory_id,
            )
        )
        session.commit()

    return _add


@pytest.fixture
def set_laboratory(session: Session):
    """Bind or clear the issuing laboratory on one stored record."""
    columns = {
        "report": (models.Report, models.Report.document_id),
        "amendment": (models.Amendment, models.Amendment.amendment_id),
    }

    def _set(kind: str, record_id: str, laboratory_id: str | None) -> None:
        """Set or clear one record's issuing laboratory."""
        model, key = columns[kind]
        result = session.execute(
            update(model)
            .where(key == record_id)
            .values(laboratory_id=laboratory_id)
        )
        assert result.rowcount == 1, f"{record_id} is not in the demo history"
        session.commit()

    return _set


@pytest.fixture
def replace_amendment(session: Session):
    """Swap the amendment text, as a second lab letter would."""

    def _replace(amendment_id: str, text: str) -> None:
        """Append a new wording for one stored amendment."""
        amendment = session.get(models.Amendment, amendment_id)
        assert amendment is not None, f"{amendment_id} is not in the demo history"
        with db.transaction(session):
            append_text_version(
                session,
                family_id=amendment.family_id,
                record_kind="amendment",
                record_id=amendment_id,
                text=text,
            )

    return _replace


@pytest.fixture
def drop_reports(session: Session):
    """Remove documents from the history so one relative stands alone."""

    def _drop(*document_ids: str) -> None:
        """Delete the named report rows."""
        for document_id in document_ids:
            session.execute(
                delete(models.Report).where(models.Report.document_id == document_id)
            )
        session.commit()

    return _drop


@pytest.fixture
def redate_report(session: Session):
    """Move one stored document's date, as a corrected filing date would."""

    def _redate(document_id: str, document_date: date) -> None:
        """Set one report's document date."""
        result = session.execute(
            update(models.Report)
            .where(models.Report.document_id == document_id)
            .values(document_date=document_date.isoformat())
        )
        assert result.rowcount == 1, f"{document_id} is not in the demo history"
        session.commit()

    return _redate


@pytest.fixture
def move_report(session: Session):
    """File one stored document under another relative in the same family."""

    def _move(document_id: str, person_id: str) -> None:
        """Re-file one report under another person."""
        result = session.execute(
            update(models.Report)
            .where(models.Report.document_id == document_id)
            .values(person_id=person_id)
        )
        assert result.rowcount == 1, f"{document_id} is not in the demo history"
        session.commit()

    return _move
