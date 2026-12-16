"""Schema creation, in-place upgrades and session behavior for the database."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from sqlmodel import select

from app.storage import db


def test_initialize_creates_database(tmp_path):
    database_path = tmp_path / "nested" / "kinrecall.db"
    db.initialize(database_path)
    db.initialize(database_path)

    assert database_path.exists()
    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT value FROM app_meta WHERE key = 'schema_version'"
        ).fetchone()
    assert row is not None
    assert row[0] == "6"


def test_initialize_creates_domain_tables(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(sqlite3.connect(database_path)) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert {
        "families",
        "people",
        "roster_links",
        "reports",
        "amendments",
        "review_tasks",
    } <= tables


def test_initialize_adds_laboratory_identity_to_an_older_database(tmp_path):
    """A database from the previous schema gains the column and keeps its rows."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    # Rebuild both tables in their pre-laboratory shape instead of dropping
    # the column with ALTER TABLE. SQLite before 3.46 rejects DROP COLUMN on
    # a table whose stored definition carries `--` comments, which this
    # schema's DDL does, and Python links whatever SQLite the system built.
    # A database from the previous release has no such column to remove, so
    # creating the old shape directly is also the truer setup.
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("DROP TABLE reports")
        connection.execute(
            "CREATE TABLE reports ("
            "document_id TEXT PRIMARY KEY,"
            "family_id TEXT NOT NULL REFERENCES families (family_id),"
            "person_id TEXT NOT NULL REFERENCES people (person_id),"
            "document_type TEXT NOT NULL,"
            "document_date TEXT NOT NULL,"
            "original_text TEXT NOT NULL,"
            "source_location TEXT NOT NULL)"
        )
        connection.execute("DROP TABLE amendments")
        connection.execute(
            "CREATE TABLE amendments ("
            "amendment_id TEXT PRIMARY KEY,"
            "family_id TEXT NOT NULL REFERENCES families (family_id),"
            "names_report_id TEXT,"
            "status TEXT NOT NULL CHECK (status IN ('staged', 'uploaded')),"
            "document_date TEXT NOT NULL,"
            "original_text TEXT NOT NULL,"
            "source_location TEXT NOT NULL)"
        )
        connection.execute(
            "UPDATE app_meta SET value = '2' WHERE key = 'schema_version'"
        )
        connection.execute("INSERT INTO families (family_id) VALUES ('F17')")

    db.initialize(database_path)

    with closing(sqlite3.connect(database_path)) as connection:
        for table in ("reports", "amendments"):
            columns = {
                row[1]
                for row in connection.execute(f"PRAGMA table_info({table})")
            }
            assert "laboratory_id" in columns
        version = connection.execute(
            "SELECT value FROM app_meta WHERE key = 'schema_version'"
        ).fetchone()
        families = connection.execute("SELECT COUNT(*) FROM families").fetchone()

    assert version == ("6",)
    assert families == (1,), "the upgrade must not drop existing rows"


def test_initialize_keeps_an_earlier_review_task_as_its_first_decision(tmp_path):
    """A task from schema 4 becomes the first decision of its history."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(sqlite3.connect(database_path)) as connection:
        connection.executescript(
            "DROP TABLE review_tasks;"
            "CREATE TABLE review_tasks ("
            "  task_id TEXT PRIMARY KEY,"
            "  amendment_id TEXT NOT NULL,"
            "  family_id TEXT NOT NULL,"
            "  person_id TEXT NOT NULL,"
            "  review_type TEXT NOT NULL,"
            "  owner TEXT NOT NULL,"
            "  source_refs TEXT NOT NULL,"
            "  created_at TEXT NOT NULL,"
            "  UNIQUE (amendment_id, person_id, review_type));"
            "INSERT INTO families (family_id) VALUES ('F17');"
            "INSERT INTO people (person_id, family_id, display_name) "
            "VALUES ('F17-P2', 'F17', 'Maya');"
            "INSERT INTO amendments (amendment_id, family_id, status, "
            "document_date, original_text, source_location) "
            "VALUES ('A1', 'F17', 'staged', '2026-12-14', 'Text.', 'seed#A1');"
            "INSERT INTO review_tasks VALUES ('A1-F17-P2-review_discharge', 'A1', "
            "'F17', 'F17-P2', 'review_discharge', 'counselor.demo', "
            "'[\"R1\", \"R2\"]', '2026-12-15T10:00:00Z');"
        )
        connection.commit()

    db.initialize(database_path)

    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT reviewer, owner, decision, source_refs, action, evidence "
            "FROM review_tasks"
        ).fetchone()
        columns = {
            column["name"]
            for column in connection.execute("PRAGMA table_info(review_tasks)")
        }

    assert "record_id" in columns
    assert dict(row) == {
        "reviewer": "counselor.demo",
        "owner": "counselor.demo",
        "decision": "assign",
        "source_refs": '["R1", "R2"]',
        "action": "assigned",
        "evidence": "[]",
    }, "the earlier row keeps its owner and sources as its first decision"


def test_a_report_without_a_laboratory_is_stored_as_null(tmp_path):
    """A missing laboratory is NULL, not an empty string or another lab."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("INSERT INTO families (family_id) VALUES ('F17')")
        connection.execute(
            "INSERT INTO people (person_id, family_id, display_name) "
            "VALUES ('F17-P1', 'F17', 'Parent')"
        )
        connection.execute(
            "INSERT INTO reports (document_id, family_id, person_id, document_type, "
            "document_date, original_text, source_location) "
            "VALUES ('R9', 'F17', 'F17-P1', 'letter', '2021-12-01', 'Text.', 'tests#R9')"
        )
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT laboratory_id FROM reports WHERE document_id = 'R9'"
        ).fetchone()

    assert row["laboratory_id"] is None


def test_staged_document_may_revise_no_report(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("INSERT INTO families (family_id) VALUES ('F17')")
        connection.execute(
            "INSERT INTO amendments (amendment_id, family_id, names_report_id, status, "
            "document_date, original_text, source_location) "
            "VALUES ('A2', 'F17', NULL, 'staged', '2026-12-14', 'Report unchanged.', 'seed/f17#A2')"
        )

    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT names_report_id FROM amendments WHERE amendment_id = 'A2'"
        ).fetchone()
    assert row == (None,)


def test_staged_document_may_name_an_absent_report(tmp_path):
    """A lab amendment can name a report this family does not hold."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("INSERT INTO families (family_id) VALUES ('F17')")
        connection.execute(
            "INSERT INTO amendments (amendment_id, family_id, names_report_id, status, "
            "document_date, original_text, source_location) "
            "VALUES ('A3', 'F17', 'D00001', 'staged', '2026-12-14', "
            "'Amendment to another report D00001.', 'seed/f17#A3')"
        )
        match = connection.execute(
            "SELECT COUNT(*) FROM reports WHERE document_id = 'D00001'"
        ).fetchone()[0]

    assert match == 0


def test_check_reports_unusable_database(tmp_path):
    blocker = tmp_path / "not_a_directory"
    blocker.write_text("blocked")

    assert db.check(blocker / "kinrecall.db") is False


def test_a_request_session_can_be_closed_on_another_thread(tmp_path):
    """FastAPI opens a request's connection in one worker thread and closes it
    in another, which the default sqlite thread check refuses. The session is
    per request, so it is never used by two threads at once."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    session = db.open_session(database_path)
    session.connection()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(session.exec, select(1)).result()
        pool.submit(session.close).result()
