import sqlite3

from app import db


def test_initialize_creates_database(tmp_path):
    database_path = tmp_path / "nested" / "kinrecall.db"
    db.initialize(database_path)
    db.initialize(database_path)

    assert database_path.exists()
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT value FROM app_meta WHERE key = 'schema_version'"
        ).fetchone()
    assert row is not None
    assert row[0] == "2"


def test_initialize_creates_domain_tables(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with sqlite3.connect(database_path) as connection:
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
    } <= tables


def test_staged_document_may_revise_no_report(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with db.connect(database_path) as connection:
        connection.execute("INSERT INTO families (family_id) VALUES ('F17')")
        connection.execute(
            "INSERT INTO amendments (amendment_id, family_id, names_report_id, status, "
            "document_date, original_text, source_location) "
            "VALUES ('A2', 'F17', NULL, 'staged', '2026-12-14', 'Report unchanged.', 'seed/f17#A2')"
        )

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT names_report_id FROM amendments WHERE amendment_id = 'A2'"
        ).fetchone()
    assert row == (None,)


def test_staged_document_may_name_an_absent_report(tmp_path):
    """A lab amendment can name a report this family does not hold."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with db.connect(database_path) as connection:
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
