"""Offline fixtures for the amendment review contract.

Each test gets its own temporary SQLite file seeded from the demo fixtures.
No network call, no model call, no wall clock.
"""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

from app.core.records import append_text_version
from app.storage import db
from app.storage.seed import seed_database


@pytest.fixture
def database_path(tmp_path: Path) -> Path:
    """A freshly seeded temporary database file for one test."""
    path = tmp_path / "kinrecall.db"
    db.initialize(path)
    with closing(db.connect(path)) as connection, connection:
        seed_database(connection)
    return path


@pytest.fixture
def connection(database_path: Path):
    """An open connection to the test's seeded database, closed on teardown."""
    connection = db.connect(database_path)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def replace_report(connection: sqlite3.Connection):
    """Swap one stored document's verbatim text, as a counselor editing input would."""

    def _replace(document_id: str, text: str) -> None:
        """Append a new wording for one stored report."""
        row = connection.execute(
            "SELECT family_id FROM reports WHERE document_id = ?", (document_id,)
        ).fetchone()
        assert row is not None, f"{document_id} is not in the demo history"
        with connection:
            append_text_version(
                connection,
                family_id=row["family_id"],
                record_kind="report",
                record_id=document_id,
                text=text,
            )

    return _replace


@pytest.fixture
def add_report(connection: sqlite3.Connection):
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
        connection.execute(
            "INSERT INTO reports (document_id, family_id, person_id, document_type, "
            "document_date, original_text, source_location, laboratory_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                document_id,
                family_id,
                person_id,
                document_type,
                document_date.isoformat(),
                text,
                f"tests#{document_id}",
                laboratory_id,
            ),
        )
        connection.commit()

    return _add


@pytest.fixture
def set_laboratory(connection: sqlite3.Connection):
    """Bind or clear the issuing laboratory on one stored record."""
    columns = {
        "report": ("reports", "document_id"),
        "amendment": ("amendments", "amendment_id"),
    }

    def _set(kind: str, record_id: str, laboratory_id: str | None) -> None:
        """Set or clear one record's issuing laboratory."""
        table, key = columns[kind]
        cursor = connection.execute(
            f"UPDATE {table} SET laboratory_id = ? WHERE {key} = ?",
            (laboratory_id, record_id),
        )
        assert cursor.rowcount == 1, f"{record_id} is not in the demo history"
        connection.commit()

    return _set


@pytest.fixture
def replace_amendment(connection: sqlite3.Connection):
    """Swap the amendment text, as a second lab letter would."""

    def _replace(amendment_id: str, text: str) -> None:
        """Append a new wording for one stored amendment."""
        row = connection.execute(
            "SELECT family_id FROM amendments WHERE amendment_id = ?",
            (amendment_id,),
        ).fetchone()
        assert row is not None, f"{amendment_id} is not in the demo history"
        with connection:
            append_text_version(
                connection,
                family_id=row["family_id"],
                record_kind="amendment",
                record_id=amendment_id,
                text=text,
            )

    return _replace


@pytest.fixture
def drop_reports(connection: sqlite3.Connection):
    """Remove documents from the history so one relative stands alone."""

    def _drop(*document_ids: str) -> None:
        """Delete the named report rows."""
        for document_id in document_ids:
            connection.execute("DELETE FROM reports WHERE document_id = ?", (document_id,))
        connection.commit()

    return _drop


@pytest.fixture
def redate_report(connection: sqlite3.Connection):
    """Move one stored document's date, as a corrected filing date would."""

    def _redate(document_id: str, document_date: date) -> None:
        """Set one report's document date."""
        cursor = connection.execute(
            "UPDATE reports SET document_date = ? WHERE document_id = ?",
            (document_date.isoformat(), document_id),
        )
        assert cursor.rowcount == 1, f"{document_id} is not in the demo history"
        connection.commit()

    return _redate


@pytest.fixture
def move_report(connection: sqlite3.Connection):
    """File one stored document under another relative in the same family."""

    def _move(document_id: str, person_id: str) -> None:
        """Re-file one report under another person."""
        cursor = connection.execute(
            "UPDATE reports SET person_id = ? WHERE document_id = ?",
            (person_id, document_id),
        )
        assert cursor.rowcount == 1, f"{document_id} is not in the demo history"
        connection.commit()

    return _move
