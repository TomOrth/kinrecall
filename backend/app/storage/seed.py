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
from pathlib import Path

from sqlalchemy import delete, func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select

from app.config import Settings
from app.storage import db, models
from app.storage.seed_data import DEMO_SEED


def seed_database(session: Session, reset: bool = False) -> dict[str, int]:
    """Write the demo fixtures. Returns the row count per table."""
    with db.transaction(session):
        if reset:
            # A recorded decision references the family, the amendment and the
            # person, so it has to go before any of them.
            for model in (
                models.ReviewTask,
                models.RecordVersion,
                models.Amendment,
                models.Report,
                models.RosterLink,
                models.Person,
                models.Family,
            ):
                session.execute(delete(model))

        session.execute(
            sqlite_insert(models.Family)
            .values(
                [{"family_id": family.family_id} for family in DEMO_SEED.families]
            )
            .on_conflict_do_nothing()
        )
        people = sqlite_insert(models.Person)
        db.execute_rows(
            session,
            people.on_conflict_do_update(
                index_elements=["person_id"],
                set_={
                    "family_id": people.excluded.family_id,
                    "display_name": people.excluded.display_name,
                },
            ),
            [person.model_dump() for person in DEMO_SEED.people],
        )
        links = sqlite_insert(models.RosterLink)
        db.execute_rows(
            session,
            links.on_conflict_do_nothing(
                index_elements=["person_id", "relative_person_id", "relationship"]
            ),
            [link.model_dump() for link in DEMO_SEED.roster_links],
        )
        reports = sqlite_insert(models.Report)
        db.execute_rows(
            session,
            reports.on_conflict_do_update(
                index_elements=["document_id"],
                set_={
                    "family_id": reports.excluded.family_id,
                    "person_id": reports.excluded.person_id,
                    "document_type": reports.excluded.document_type,
                    "document_date": reports.excluded.document_date,
                    "source_location": reports.excluded.source_location,
                    "laboratory_id": reports.excluded.laboratory_id,
                },
            ),
            [_row(report) for report in DEMO_SEED.reports],
        )
        amendments = sqlite_insert(models.Amendment)
        db.execute_rows(
            session,
            amendments.on_conflict_do_update(
                index_elements=["amendment_id"],
                set_={
                    "family_id": amendments.excluded.family_id,
                    "names_report_id": amendments.excluded.names_report_id,
                    "status": amendments.excluded.status,
                    "document_date": amendments.excluded.document_date,
                    "source_location": amendments.excluded.source_location,
                    "laboratory_id": amendments.excluded.laboratory_id,
                },
            ),
            [_row(amendment) for amendment in DEMO_SEED.amendments],
        )

    return {
        "families": _count(session, models.Family),
        "people": _count(session, models.Person),
        "roster_links": _count(session, models.RosterLink),
        "reports": _count(session, models.Report),
        "amendments": _count(session, models.Amendment),
    }


def _row(model) -> dict[str, str]:
    """Dump a seed model to a row with an ISO date string."""
    row = model.model_dump()
    row["document_date"] = model.document_date.isoformat()
    return row


def _count(session: Session, model) -> int:
    """Count the rows in one demo table.

    Args:
        session: Open database session.
        model: SQLModel table to count.

    Returns:
        The row count.
    """
    return session.exec(select(func.count()).select_from(model)).one()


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
    with db.session_scope(database_path) as session:
        counts = seed_database(session, reset=args.reset)

    summary = ", ".join(f"{table}={count}" for table, count in counts.items())
    print(f"Seeded {database_path}: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
