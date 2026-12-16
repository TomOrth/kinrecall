"""Seed the resettable demo database.

Run from the backend directory.

    uv run python -m app.storage.seed
    uv run python -m app.storage.seed --reset
    uv run python -m app.storage.seed --database /tmp/demo.db

Seeding upserts by primary key, so running it twice leaves identical rows.
--reset deletes the seeded demo rows first, which restores the original
records after local edits.
"""

import argparse
import sqlite3
from pathlib import Path

from app.config import Settings
from app.storage import db
from app.storage.seed_data import DEMO_SEED


def seed_database(connection: sqlite3.Connection, reset: bool = False) -> dict[str, int]:
    """Write the demo fixtures. Returns the row count per table."""
    with connection:
        if reset:
            # A recorded decision references the family, the amendment and the
            # person, so it has to go before any of them.
            for table in (
                "review_tasks",
                "record_versions",
                "amendments",
                "reports",
                "roster_links",
                "people",
                "families",
            ):
                connection.execute(f"DELETE FROM {table}")

        connection.executemany(
            "INSERT INTO families (family_id) VALUES (:family_id) "
            "ON CONFLICT(family_id) DO NOTHING",
            [family.model_dump() for family in DEMO_SEED.families],
        )
        connection.executemany(
            "INSERT INTO people (person_id, family_id, display_name) "
            "VALUES (:person_id, :family_id, :display_name) "
            "ON CONFLICT(person_id) DO UPDATE SET "
            "family_id = excluded.family_id, display_name = excluded.display_name",
            [person.model_dump() for person in DEMO_SEED.people],
        )
        connection.executemany(
            "INSERT INTO roster_links (person_id, relative_person_id, relationship) "
            "VALUES (:person_id, :relative_person_id, :relationship) "
            "ON CONFLICT(person_id, relative_person_id, relationship) DO NOTHING",
            [link.model_dump() for link in DEMO_SEED.roster_links],
        )
        connection.executemany(
            "INSERT INTO reports (document_id, family_id, person_id, document_type, "
            "document_date, original_text, source_location, laboratory_id) "
            "VALUES (:document_id, :family_id, :person_id, :document_type, "
            ":document_date, :original_text, :source_location, :laboratory_id) "
            "ON CONFLICT(document_id) DO UPDATE SET "
            "family_id = excluded.family_id, person_id = excluded.person_id, "
            "document_type = excluded.document_type, "
            "document_date = excluded.document_date, "
            "source_location = excluded.source_location, "
            "laboratory_id = excluded.laboratory_id",
            [_row(report) for report in DEMO_SEED.reports],
        )
        connection.executemany(
            "INSERT INTO amendments (amendment_id, family_id, names_report_id, "
            "status, document_date, original_text, source_location, laboratory_id) "
            "VALUES (:amendment_id, :family_id, :names_report_id, :status, "
            ":document_date, :original_text, :source_location, :laboratory_id) "
            "ON CONFLICT(amendment_id) DO UPDATE SET "
            "family_id = excluded.family_id, "
            "names_report_id = excluded.names_report_id, "
            "status = excluded.status, "
            "document_date = excluded.document_date, "
            "source_location = excluded.source_location, "
            "laboratory_id = excluded.laboratory_id",
            [_row(amendment) for amendment in DEMO_SEED.amendments],
        )

    return {
        "families": _count(connection, "families"),
        "people": _count(connection, "people"),
        "roster_links": _count(connection, "roster_links"),
        "reports": _count(connection, "reports"),
        "amendments": _count(connection, "amendments"),
    }


def _row(model) -> dict[str, str]:
    """Dump a seed model to a row with an ISO date string."""
    row = model.model_dump()
    row["document_date"] = model.document_date.isoformat()
    return row


def _count(connection: sqlite3.Connection, table: str) -> int:
    """Count the rows in one demo table.

    Args:
        connection: Open database connection.
        table: Table name from the seeded schema.

    Returns:
        The row count.
    """
    return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def main(argv: list[str] | None = None) -> int:
    """Seed the database named by `--database` or the settings default.

    Args:
        argv: Command-line arguments; defaults to `sys.argv[1:]`.

    Returns:
        Process exit code, always 0 on success.
    """
    parser = argparse.ArgumentParser(description="Seed the KinRecall demo database.")
    parser.add_argument(
        "--database",
        type=Path,
        default=None,
        help="SQLite file to seed. Defaults to KINRECALL_DATABASE_PATH.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete the seeded demo rows before seeding.",
    )
    args = parser.parse_args(argv)

    database_path = args.database or Settings().database_path
    db.initialize(database_path)
    connection = db.connect(database_path)
    try:
        counts = seed_database(connection, reset=args.reset)
    finally:
        connection.close()

    summary = ", ".join(f"{table}={count}" for table, count in counts.items())
    print(f"Seeded {database_path}: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
