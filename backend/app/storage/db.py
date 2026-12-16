"""SQLModel engines, sessions, schema and in-place upgrades for the demo database.

A database file is created or upgraded by `initialize`; every request opens
its own session through `open_session`. The schema is idempotent to apply, so a
file from an earlier version gains missing tables, columns and triggers
without losing rows.

Table shapes come from the SQLModel models in `app.storage.models`. Triggers,
the partial unique index and the legacy upgrade steps stay here as SQL because
SQLModel has no way to declare them.
"""

import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Connection, Engine, MetaData, create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool, StaticPool
from sqlmodel import Session, SQLModel, select

from app.storage import models  # noqa: F401  # registers tables on SQLModel.metadata

TRIGGER_STATEMENTS = (
    """
    CREATE TRIGGER IF NOT EXISTS reports_initial_version
    AFTER INSERT ON reports
    BEGIN
        INSERT INTO record_versions (record_kind, record_id, family_id, text, created_at)
        VALUES ('report', NEW.document_id, NEW.family_id, NEW.original_text,
                strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS amendments_initial_version
    AFTER INSERT ON amendments
    BEGIN
        INSERT INTO record_versions (record_kind, record_id, family_id, text, created_at)
        VALUES ('amendment', NEW.amendment_id, NEW.family_id, NEW.original_text,
                strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS reports_text_is_immutable
    BEFORE UPDATE OF original_text ON reports
    WHEN NEW.original_text IS NOT OLD.original_text
    BEGIN
        SELECT RAISE(ABORT, 'report text is immutable; append a version instead');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS amendments_text_is_immutable
    BEFORE UPDATE OF original_text ON amendments
    WHEN NEW.original_text IS NOT OLD.original_text
    BEGIN
        SELECT RAISE(ABORT, 'amendment text is immutable; append a version instead');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS reports_id_not_in_amendments
    BEFORE INSERT ON reports
    WHEN EXISTS (SELECT 1 FROM amendments WHERE amendment_id = NEW.document_id)
    BEGIN
        SELECT RAISE(ABORT, 'record ID already names an amendment');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS amendments_id_not_in_reports
    BEFORE INSERT ON amendments
    WHEN EXISTS (SELECT 1 FROM reports WHERE document_id = NEW.amendment_id)
    BEGIN
        SELECT RAISE(ABORT, 'record ID already names a report');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS reports_delete_versions
    AFTER DELETE ON reports
    BEGIN
        DELETE FROM record_versions
        WHERE record_kind = 'report' AND record_id = OLD.document_id;
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS amendments_delete_versions
    AFTER DELETE ON amendments
    BEGIN
        DELETE FROM record_versions
        WHERE record_kind = 'amendment' AND record_id = OLD.amendment_id;
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS review_tasks_task_key_is_unique
    BEFORE INSERT ON review_tasks
    WHEN EXISTS (
        SELECT 1 FROM review_tasks
        WHERE task_id = NEW.task_id
          AND (family_id != NEW.family_id
               OR amendment_id != NEW.amendment_id
               OR person_id != NEW.person_id
               OR review_type != NEW.review_type)
    )
    BEGIN
        SELECT RAISE(ABORT, 'task_id already names another review');
    END
    """,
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
    """
    CREATE INDEX IF NOT EXISTS record_versions_by_record
        ON record_versions (record_kind, record_id, version_id)
    """,
)

SCHEMA_VERSION = "6"

#: The table a schema upgrade builds before it replaces `review_tasks`.
REVIEW_TASKS_NEXT = "review_tasks_next"

#: Columns added after the first release. `initialize` adds any a database
#: created by an earlier version is missing, so an existing file upgrades in
#: place instead of losing its rows.
ADDED_COLUMNS = (
    ("reports", "laboratory_id", "TEXT"),
    ("amendments", "laboratory_id", "TEXT"),
)

_ENGINES: dict[Path, Engine] = {}
_ENGINES_LOCK = threading.Lock()


def _enable_foreign_keys(engine: Engine) -> None:
    """Turn on foreign-key enforcement for every connection the engine opens."""

    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()


def _file_engine(database_path: Path) -> Engine:
    """The engine for one database file, created once per path."""
    path = database_path.resolve()
    with _ENGINES_LOCK:
        engine = _ENGINES.get(path)
        if engine is None:
            engine = create_engine(
                URL.create("sqlite", database=str(path)),
                connect_args={"check_same_thread": False},
                poolclass=NullPool,
            )
            _enable_foreign_keys(engine)
            _ENGINES[path] = engine
        return engine


def open_session(database_path: Path) -> Session:
    """One session for one caller, safe to use across threadpool threads.

    FastAPI runs a request in a worker thread, and the dependency that closes
    the session can run on a different one, so the SQLite thread check is
    disabled. The session is still per request and never shared, so no two
    threads use it at the same time.
    """
    return Session(_file_engine(database_path))


@contextmanager
def session_scope(database_path: Path) -> Iterator[Session]:
    """One session that commits on success, rolls back on error and closes."""
    session = open_session(database_path)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def transaction(session: Session) -> Iterator[Session]:
    """Commit the session's pending work, or roll it back on any error."""
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    else:
        session.commit()


def execute_rows(session: Session, statement, rows: Sequence[dict]) -> None:
    """Run one statement for every row, skipping an empty batch."""
    if rows:
        session.execute(statement, list(rows))


class _MemorySession(Session):
    """A session whose close also disposes its private in-memory engine."""

    def close(self) -> None:
        engine = self.get_bind()
        super().close()
        if isinstance(engine, Engine):
            engine.dispose()


def open_memory() -> Session:
    """One session to an empty in-memory database with this schema.

    A caller that needs no state to survive a run uses this instead of a file,
    so one run cannot read another run's rows. Closing the session disposes
    its private engine, which also closes the in-memory connection.
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    _enable_foreign_keys(engine)
    apply_schema(engine)
    return _MemorySession(engine)


def initialize(database_path: Path) -> None:
    """Create the database file if needed and apply the current schema.

    Args:
        database_path: SQLite file to open or create; parent directories are
            created as needed.
    """
    database_path.parent.mkdir(parents=True, exist_ok=True)
    apply_schema(_file_engine(database_path))


def apply_schema(engine: Engine) -> None:
    """Create or upgrade the schema on one engine."""
    SQLModel.metadata.create_all(engine)
    with engine.begin() as connection:
        _upgrade_review_tasks(connection)
        for statement in TRIGGER_STATEMENTS:
            connection.exec_driver_sql(statement)
        _backfill_record_versions(connection)
        for statement in INDEX_STATEMENTS:
            connection.exec_driver_sql(statement)
        _add_missing_columns(connection)
        connection.execute(
            text(
                "INSERT INTO app_meta (key, value) VALUES ('schema_version', :version) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            ),
            {"version": SCHEMA_VERSION},
        )


def _backfill_record_versions(connection: Connection) -> None:
    """Give every stored record an initial version, once.

    A database created before the version table existed keeps its current text
    as the first version, so the append-only history starts from what it held.
    """
    for kind, table, key in (
        ("report", "reports", "document_id"),
        ("amendment", "amendments", "amendment_id"),
    ):
        connection.execute(
            text(
                "INSERT INTO record_versions "
                "(record_kind, record_id, family_id, text, created_at) "
                f"SELECT :kind, t.{key}, t.family_id, t.original_text, "
                "strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                f"FROM {table} t WHERE NOT EXISTS ("
                "SELECT 1 FROM record_versions v "
                f"WHERE v.record_kind = :kind AND v.record_id = t.{key})"
            ),
            {"kind": kind},
        )


def _table_exists(connection: Connection, name: str) -> bool:
    """Whether the schema holds a table with this name.

    Args:
        connection: Open database connection.
        name: Table name to look for.

    Returns:
        True when the table exists.
    """
    return (
        connection.execute(
            text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = :name"),
            {"name": name},
        ).first()
        is not None
    )


def _has_column(connection: Connection, table: str, column: str) -> bool:
    """Whether a table holds a column with this name.

    Args:
        connection: Open database connection.
        table: Table to inspect.
        column: Column name to look for.

    Returns:
        True when the column exists.
    """
    return column in {
        row["name"]
        for row in connection.exec_driver_sql(f"PRAGMA table_info({table})").mappings()
    }


def _create_next_review_tasks(connection: Connection) -> None:
    """Build the current `review_tasks` shape under the upgrade table name."""
    metadata = MetaData()
    for table in SQLModel.metadata.sorted_tables:
        if table.name == "review_tasks":
            table.to_metadata(metadata, name=REVIEW_TASKS_NEXT)
        else:
            table.to_metadata(metadata)
    metadata.tables[REVIEW_TASKS_NEXT].create(connection)


def _upgrade_review_tasks(connection: Connection) -> None:
    """Bring a `review_tasks` table from schema 4 to the decision history.

    The earlier table held one row per task and overwrote nothing, so its
    rows become the first decision of their history. Every step is safe to
    repeat: a run that stopped after building the new table finds it and
    finishes the swap instead of copying the rows twice.
    """
    if _table_exists(connection, REVIEW_TASKS_NEXT):
        connection.exec_driver_sql("DROP TABLE IF EXISTS review_tasks")
        connection.exec_driver_sql(
            f"ALTER TABLE {REVIEW_TASKS_NEXT} RENAME TO review_tasks"
        )
        return
    if not _table_exists(connection, "review_tasks"):
        return
    if _has_column(connection, "review_tasks", "record_id"):
        return

    _create_next_review_tasks(connection)
    connection.exec_driver_sql(
        f"INSERT INTO {REVIEW_TASKS_NEXT} (task_id, amendment_id, family_id, "
        "person_id, review_type, reviewer, owner, decision, source_refs, evidence, "
        "action, recorded_at) "
        "SELECT task_id, amendment_id, family_id, person_id, review_type, owner, "
        "owner, 'assign', source_refs, '[]', 'assigned', created_at "
        "FROM review_tasks"
    )
    connection.exec_driver_sql("DROP TABLE review_tasks")
    connection.exec_driver_sql(f"ALTER TABLE {REVIEW_TASKS_NEXT} RENAME TO review_tasks")


def _add_missing_columns(connection: Connection) -> None:
    """Bring a database created by an earlier version up to this schema."""
    for table, column, kind in ADDED_COLUMNS:
        existing = {
            row["name"]
            for row in connection.exec_driver_sql(
                f"PRAGMA table_info({table})"
            ).mappings()
        }
        if column not in existing:
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN {column} {kind}"
            )


def check(database_path: Path) -> bool:
    """Whether the database file can be opened and queried.

    Args:
        database_path: SQLite file to probe.

    Returns:
        True when a trivial query succeeds, False on any SQLAlchemy error.
    """
    try:
        session = open_session(database_path)
        try:
            session.exec(select(1)).one()
        finally:
            session.close()
        return True
    except SQLAlchemyError:
        return False
