import sqlite3
from contextlib import closing
from pathlib import Path


def connect(database_path: Path) -> sqlite3.Connection:
    """One connection for one caller, safe to use across threadpool threads.

    FastAPI runs a request in a worker thread, and the dependency that closes
    the connection can run on a different one, so the default thread check
    would raise on teardown under a real server. The connection is still per
    request and never shared, so no two threads use it at the same time.
    """
    connection = sqlite3.connect(database_path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def open_memory() -> sqlite3.Connection:
    """One connection to an empty in-memory database with this schema.

    A caller that needs no state to survive a run uses this instead of a file,
    so one run cannot read another run's rows.
    """
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    apply_schema(connection)
    return connection


def review_tasks_ddl(table: str) -> str:
    """The decision history table, under one name.

    A schema upgrade builds the same table under a temporary name before it
    replaces the old one, so the name is a parameter and the shape is not
    repeated. One row is one recorded human decision. A row is the current
    decision while `superseded_at` is NULL, and the partial unique index
    below allows exactly one such row per family, amendment, person and
    review type. A later decision inserts a new row and stamps the earlier
    one, so the table is its own history and no decision is overwritten.
    """
    return f"""
    CREATE TABLE IF NOT EXISTS {table} (
        record_id INTEGER PRIMARY KEY AUTOINCREMENT,
        -- Derived from the key, so every decision for one review shares it.
        task_id TEXT NOT NULL,
        amendment_id TEXT NOT NULL REFERENCES amendments (amendment_id),
        family_id TEXT NOT NULL REFERENCES families (family_id),
        person_id TEXT NOT NULL REFERENCES people (person_id),
        review_type TEXT NOT NULL,
        -- Who made the decision, and who now owns the work it created.
        reviewer TEXT NOT NULL,
        owner TEXT NOT NULL,
        decision TEXT NOT NULL CHECK (decision IN ('assign', 'dismiss', 'defer')),
        -- The document IDs the counselor was shown, in date order.
        source_refs TEXT NOT NULL,
        -- The same citations frozen with their verbatim text and span, so the
        -- task still shows what the reviewer read after the source changes.
        evidence TEXT NOT NULL,
        action TEXT NOT NULL CHECK (action IN ('assigned', 'replaced')),
        recorded_at TEXT NOT NULL,
        superseded_at TEXT
    )
"""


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
    review_tasks_ddl("review_tasks"),
)

INDEX_STATEMENTS = (
    """
    CREATE UNIQUE INDEX IF NOT EXISTS review_tasks_one_current
        ON review_tasks (family_id, amendment_id, person_id, review_type)
        WHERE superseded_at IS NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS review_tasks_by_task
        ON review_tasks (task_id, record_id)
    """,
)

SCHEMA_VERSION = "5"

#: The table a schema upgrade builds before it replaces `review_tasks`.
REVIEW_TASKS_NEXT = "review_tasks_next"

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
    _upgrade_review_tasks(connection)
    for statement in INDEX_STATEMENTS:
        connection.execute(statement)
    _add_missing_columns(connection)
    connection.execute(
        "INSERT INTO app_meta (key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCHEMA_VERSION,),
    )


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    return (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        is not None
    )


def _has_column(connection: sqlite3.Connection, table: str, column: str) -> bool:
    return column in {
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
    }


def _upgrade_review_tasks(connection: sqlite3.Connection) -> None:
    """Bring a `review_tasks` table from schema 4 to the decision history.

    The earlier table held one row per task and overwrote nothing, so its
    rows become the first decision of their history. Every step is safe to
    repeat: a run that stopped after building the new table finds it and
    finishes the swap instead of copying the rows twice.
    """
    if _table_exists(connection, REVIEW_TASKS_NEXT):
        connection.execute("DROP TABLE IF EXISTS review_tasks")
        connection.execute(f"ALTER TABLE {REVIEW_TASKS_NEXT} RENAME TO review_tasks")
        return
    if not _table_exists(connection, "review_tasks"):
        return
    if _has_column(connection, "review_tasks", "record_id"):
        return

    connection.execute(review_tasks_ddl(REVIEW_TASKS_NEXT))
    connection.execute(
        f"INSERT INTO {REVIEW_TASKS_NEXT} (task_id, amendment_id, family_id, "
        "person_id, review_type, reviewer, owner, decision, source_refs, evidence, "
        "action, recorded_at) "
        "SELECT task_id, amendment_id, family_id, person_id, review_type, owner, "
        "owner, 'assign', source_refs, '[]', 'assigned', created_at "
        "FROM review_tasks"
    )
    connection.execute("DROP TABLE review_tasks")
    connection.execute(f"ALTER TABLE {REVIEW_TASKS_NEXT} RENAME TO review_tasks")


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
