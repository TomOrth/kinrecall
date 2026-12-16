"""Seeding is idempotent, resettable and keeps the F71 isolation marker."""

import sqlite3
import subprocess
import sys
import sysconfig
from contextlib import closing
from pathlib import Path

from app.core.access import resolve_scope
from app.storage import db
from app.storage.seed import seed_database
from app.storage.seed_data import DEMO_LABORATORY, F71_LABORATORY, F71_LEAKAGE_MARKER


def seeded_rows(database_path: Path, table: str) -> list[tuple]:
    """Every row of one table, ordered by its first column."""
    connection = sqlite3.connect(database_path)
    try:
        return connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
    finally:
        connection.close()


def test_seed_loads_f17_reports_and_stages_amendment(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(db.connect(database_path)) as connection, connection:
        counts = seed_database(connection)

    assert counts == {
        "families": 2,
        "people": 5,
        "roster_links": 3,
        "reports": 7,
        "amendments": 1,
    }

    rows = seeded_rows(database_path, "reports")
    f17_reports = [row for row in rows if row[1] == "F17"]
    assert [row[0] for row in f17_reports] == ["R1", "R2", "R3", "R4", "R5", "R6"]

    r1 = next(row for row in f17_reports if row[0] == "R1")
    assert r1[5] == (
        "HCM panel. Our finding V17 in MYBPC3 is classified as likely pathogenic. "
        "No second pathogenic or likely pathogenic finding was reported."
    )
    assert r1[4] == "2019-03-05"

    amendments = seeded_rows(database_path, "amendments")
    assert [row[0] for row in amendments] == ["A1"]
    assert amendments[0][3] == "staged"
    assert amendments[0][2] == "R1"


def test_seed_binds_the_issuing_laboratory(tmp_path):
    """Laboratory identity is ingestion metadata, kept per record and per family."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection)

    connection = sqlite3.connect(database_path)
    try:
        reports = {
            row[0]: row[1]
            for row in connection.execute(
                "SELECT document_id, laboratory_id FROM reports"
            )
        }
        amendment = connection.execute(
            "SELECT laboratory_id FROM amendments WHERE amendment_id = 'A1'"
        ).fetchone()
    finally:
        connection.close()

    assert reports["R1"] == DEMO_LABORATORY
    assert reports["R2"] == DEMO_LABORATORY
    assert reports["R6"] is None, "a clinic letter carries no laboratory"
    assert reports["R71-1"] == F71_LABORATORY
    assert amendment == (DEMO_LABORATORY,)
    assert F71_LABORATORY not in {
        reports[document_id] for document_id in ("R1", "R2", "R3", "R4", "R5", "R6")
    }, "an F71 laboratory must not label an F17 document"


def test_seed_is_idempotent(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection)
    before = [
        seeded_rows(database_path, table)
        for table in ("families", "people", "roster_links", "reports", "amendments")
    ]

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection)
    after = [
        seeded_rows(database_path, table)
        for table in ("families", "people", "roster_links", "reports", "amendments")
    ]

    assert after == before


def test_reset_restores_edited_history(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection)
    before = [
        seeded_rows(database_path, table)
        for table in ("families", "people", "roster_links", "reports", "amendments")
    ]

    connection = db.connect(database_path)
    from app.core.records import replace_text

    replace_text(
        resolve_scope(connection, family_id="F17"),
        record_id="R4",
        text="edited",
    )
    connection.close()

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection, reset=True)
    after = [
        seeded_rows(database_path, table)
        for table in ("families", "people", "roster_links", "reports", "amendments")
    ]

    assert after == before


def test_reset_clears_a_recorded_decision(tmp_path):
    """A task references its family, amendment and person, so a reset that left
    it behind would fail on the foreign keys it holds."""
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection)
        connection.execute(
            "INSERT INTO review_tasks (task_id, amendment_id, family_id, person_id, "
            "review_type, reviewer, owner, decision, source_refs, evidence, action, "
            "recorded_at) VALUES ('A1-F17-P2-review_discharge', 'A1', 'F17', "
            "'F17-P2', 'review_discharge', 'Dr Ada Chen', 'Inherited heart service', "
            "'assign', '[]', '[]', 'assigned', '2026-12-15T10:00:00+00:00')"
        )
        connection.commit()

    with closing(db.connect(database_path)) as connection, connection:
        counts = seed_database(connection, reset=True)
        remaining = connection.execute("SELECT COUNT(*) FROM review_tasks").fetchone()[
            0
        ]

    assert counts["people"] == 5
    assert remaining == 0


def test_f71_roster_stays_out_of_f17(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection)

    f71_rows = [
        row
        for table in ("reports", "amendments", "people")
        for row in seeded_rows(database_path, table)
        if "F71" in tuple(row)
    ]
    assert f71_rows, "expected the F71 isolation roster to be seeded"
    assert any(F71_LEAKAGE_MARKER in str(row) for row in f71_rows)
    assert not any(
        F71_LEAKAGE_MARKER in str(row) for row in f71_rows if "F71" not in tuple(row)
    )

    f17_rows = [
        row
        for table in ("reports", "amendments", "people", "roster_links")
        for row in seeded_rows(database_path, table)
        if "F17" in tuple(row)
    ]
    assert f17_rows
    assert not any(F71_LEAKAGE_MARKER in str(row) for row in f17_rows)
    assert not any("V71" in str(row) for row in f17_rows)


def test_roster_links_use_person_ids(tmp_path):
    database_path = tmp_path / "kinrecall.db"
    db.initialize(database_path)

    with closing(db.connect(database_path)) as connection, connection:
        seed_database(connection)

    links = seeded_rows(database_path, "roster_links")
    maya = next(link for link in links if link[0] == "F17-P2")
    assert maya[1] == "F17-P1"
    assert maya[2] == "child_of"
    assert all("Maya" not in str(link) and "Parent" not in str(link) for link in links)


def test_seed_command_runs_against_empty_database(tmp_path):
    database_path = tmp_path / "nested" / "demo.db"
    result = subprocess.run(
        [sys.executable, "-m", "app.storage.seed", "--database", str(database_path)],
        capture_output=True,
        text=True,
        check=True,
    )

    assert "reports=7" in result.stdout
    rows = seeded_rows(database_path, "reports")
    assert [row[0] for row in rows if row[1] == "F17"] == [
        "R1",
        "R2",
        "R3",
        "R4",
        "R5",
        "R6",
    ]
