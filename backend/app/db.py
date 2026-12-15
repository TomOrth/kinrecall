import sqlite3
from contextlib import closing
from pathlib import Path


def connect(database_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def open_memory() -> sqlite3.Connection:
    """One connection to an empty in-memory database with this schema.

    A caller that needs no state to survive a run uses this instead of a file,
    so one run cannot read another run's rows.
    """
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    apply_schema(connection)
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
        source_location TEXT NOT NULL,
        -- The laboratory that issued the document, from ingestion metadata.
        -- NULL is a record with no laboratory identity, which is not the same
        -- as a record from another laboratory.
        laboratory_id TEXT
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
        source_location TEXT NOT NULL,
        -- The laboratory that issued the amendment. Matching it against the
        -- named report's laboratory is what binds an amendment to its origin.
        laboratory_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS review_tasks (
        task_id TEXT PRIMARY KEY,
        amendment_id TEXT NOT NULL REFERENCES amendments (amendment_id),
        family_id TEXT NOT NULL REFERENCES families (family_id),
        person_id TEXT NOT NULL REFERENCES people (person_id),
        review_type TEXT NOT NULL,
        owner TEXT NOT NULL,
        -- The document IDs the counselor was shown when the task was assigned.
        source_refs TEXT NOT NULL,
        created_at TEXT NOT NULL,
        -- One amendment, person and review type is one task, so a replay
        -- returns the stored task instead of creating a second one.
        UNIQUE (amendment_id, person_id, review_type)
    )
    """,
)

SCHEMA_VERSION = "4"

#: Columns added after the first release. `initialize` adds any a database
#: created by an earlier version is missing, so an existing file upgrades in
#: place instead of losing its rows.
ADDED_COLUMNS = (
    ("reports", "laboratory_id", "TEXT"),
    ("amendments", "laboratory_id", "TEXT"),
)


def initialize(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(database_path)) as connection, connection:
        apply_schema(connection)


def apply_schema(connection: sqlite3.Connection) -> None:
    """Create or upgrade the schema on one open connection."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS app_meta ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    for statement in SCHEMA_STATEMENTS:
        connection.execute(statement)
    _add_missing_columns(connection)
    connection.execute(
        "INSERT INTO app_meta (key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCHEMA_VERSION,),
    )


def _add_missing_columns(connection: sqlite3.Connection) -> None:
    """Bring a database created by an earlier version up to this schema."""
    for table, column, kind in ADDED_COLUMNS:
        existing = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def check(database_path: Path) -> bool:
    try:
        with closing(connect(database_path)) as connection:
            connection.execute("SELECT 1").fetchone()
        return True
    except sqlite3.Error:
        return False
