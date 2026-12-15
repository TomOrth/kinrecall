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


def test_check_reports_unusable_database(tmp_path):
    blocker = tmp_path / "not_a_directory"
    blocker.write_text("blocked")

    assert db.check(blocker / "kinrecall.db") is False
