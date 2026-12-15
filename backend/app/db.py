import sqlite3
from contextlib import closing
from pathlib import Path


def connect(database_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS families (
        family_id TEXT PRIMARY KEY
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS people (
        person_id TEXT PRIMARY KEY,
        family_id TEXT NOT NULL REFERENCES families (family_id),
        display_name TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS roster_links (
        person_id TEXT NOT NULL REFERENCES people (person_id),
        relative_person_id TEXT NOT NULL REFERENCES people (person_id),
        relationship TEXT NOT NULL,
        PRIMARY KEY (person_id, relative_person_id, relationship)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reports (
        document_id TEXT PRIMARY KEY,
        family_id TEXT NOT NULL REFERENCES families (family_id),
        person_id TEXT NOT NULL REFERENCES people (person_id),
        document_type TEXT NOT NULL,
        document_date TEXT NOT NULL,
        original_text TEXT NOT NULL,
        source_location TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS amendments (
        amendment_id TEXT PRIMARY KEY,
        family_id TEXT NOT NULL REFERENCES families (family_id),
        -- The report ID the lab document names, if it names one. No foreign key:
        -- a lab can name a report this family does not hold, which is a report
        -- mismatch the app must show, not a constraint to enforce.
        names_report_id TEXT,
        status TEXT NOT NULL CHECK (status IN ('staged', 'uploaded')),
        document_date TEXT NOT NULL,
        original_text TEXT NOT NULL,
        source_location TEXT NOT NULL
    )
    """,
)

SCHEMA_VERSION = "2"


def initialize(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(database_path)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS app_meta ("
            "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO app_meta (key, value) VALUES ('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (SCHEMA_VERSION,),
        )


def check(database_path: Path) -> bool:
    try:
        with closing(connect(database_path)) as connection:
            connection.execute("SELECT 1").fetchone()
        return True
    except sqlite3.Error:
        return False
