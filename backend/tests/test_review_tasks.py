"""The durable decision layer from issue #9.

A preview is temporary and writes nothing. An explicit assignment records
the reviewer, the decision, the owner, the time and a frozen copy of every
source excerpt. One amendment, person and review type is one task, so a
retry, a second connection or a restart converges on the same row, and a
later decision keeps the earlier one in the history.

Every test runs offline against the seeded F17 fixtures. No network call, no
model call, and no wall clock in an expected value.
"""

import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.access import RecordNotFound, resolve_scope
from app.core.review import assign_review, preview_amendment
from app.core.tasks import list_tasks, read_task, record_decision, task_id_for
from app.main import create_app
from app.storage import db
from app.storage.seed import seed_database
from app.storage.seed_data import DEMO_SEED, F71_LEAKAGE_MARKER

AMENDMENT_A1 = "A1"
FAMILY_F17 = "F17"
MAYA = "F17-P2"
ELI = "F17-P3"
F71_PERSON = "F71-P1"

#: The amendment the fixture seeds, kept so a test can put it back.
A1_TEXT = next(
    amendment.original_text
    for amendment in DEMO_SEED.amendments
    if amendment.amendment_id == AMENDMENT_A1
)
V18_TEXT = (
    "Amendment to R1. For family F17, MYBPC3 finding V18 is revised from likely "
    "pathogenic to a variant of uncertain significance. This replaces the "
    "classification issued 2019-03-05."
)


def assign(
    connection: sqlite3.Connection,
    *,
    person_id: str = MAYA,
    review_type: str = "review_discharge",
    reviewer: str = "counselor.demo",
    owner: str = "counselor.demo",
    decision: str = "assign",
) -> str:
    """Record one review decision for the F17 fixture amendment."""
    return assign_review(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
        person_id=person_id,
        review_type=review_type,
        reviewer=reviewer,
        owner=owner,
        decision=decision,
    )


def stored_rows(connection: sqlite3.Connection) -> list[dict]:
    """Every review task row as a dict, ordered by record ID."""
    return [
        dict(row)
        for row in connection.execute("SELECT * FROM review_tasks ORDER BY record_id")
    ]


def test_a_preview_creates_no_task(connection):
    """Dropping an amendment in front of a counselor writes nothing."""
    preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )
    preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    assert stored_rows(connection) == []
    assert list_tasks(resolve_scope(connection, family_id=FAMILY_F17)) == []


def test_a_replaced_amendment_hides_no_decision_and_changes_no_row(
    connection, replace_amendment
):
    """Previewing V18 after an assignment leaves the task and its history intact."""
    task_id = assign(connection)
    before = stored_rows(connection)
    replace_amendment(AMENDMENT_A1, V18_TEXT)

    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    assert preview.gate.status == "outside_trigger"
    assert preview.gate.reason == "finding_mismatch"
    maya = [review for review in preview.reviews if review.person_id == MAYA]
    assert len(maya) == 1, "an assigned review must stay visible after a replacement"
    assert maya[0].task_id == task_id
    assert maya[0].citations == ["R1", "R2", "R3", "A1"], (
        "the task is shown with the documents it was assigned with"
    )
    assert stored_rows(connection) == before, "a preview must not modify a task"


def test_restoring_the_amendment_shows_the_same_task_and_history(
    connection, replace_amendment
):
    """Replace the input, restore it, and the one task is still the one task."""
    task_id = assign(connection)
    replace_amendment(AMENDMENT_A1, V18_TEXT)
    preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )
    replace_amendment(AMENDMENT_A1, A1_TEXT)

    preview = preview_amendment(
        resolve_scope(connection, family_id=FAMILY_F17),
        amendment_id=AMENDMENT_A1,
    )

    assert preview.gate.status == "qualifies"
    maya = [review for review in preview.reviews if review.person_id == MAYA]
    assert [review.task_id for review in maya] == [task_id]
    task = read_task(resolve_scope(connection, family_id=FAMILY_F17), task_id=task_id)
    assert len(task.history) == 1, "restoring the input must not add a decision"
    assert len(stored_rows(connection)) == 1


def test_an_assignment_records_who_decided_what_and_when(connection):
    """The durable record holds the reviewer, the decision, the owner and a time."""
    task_id = assign(
        connection, reviewer="reviewer.a", owner="counselor.b", decision="defer"
    )

    task = read_task(resolve_scope(connection, family_id=FAMILY_F17), task_id=task_id)

    assert task.task_id == task_id_for(AMENDMENT_A1, MAYA, "review_discharge")
    assert task.reviewer == "reviewer.a"
    assert task.owner == "counselor.b"
    assert task.decision == "defer"
    assert task.review_type == "review_discharge"
    assert task.created_at == task.updated_at
    assert task.source_refs == ["R1", "R2", "R3", "A1"]


def test_every_citation_is_frozen_with_its_own_verbatim_text(connection):
    """Each excerpt is the stored source's own text, at the span it came from."""
    task_id = assign(connection)
    task = read_task(resolve_scope(connection, family_id=FAMILY_F17), task_id=task_id)

    assert [snapshot.reference.document_id for snapshot in task.evidence] == (
        task.source_refs
    )
    for snapshot in task.evidence:
        reference = snapshot.reference
        source = connection.execute(
            "SELECT original_text FROM reports WHERE document_id = ? "
            "UNION ALL SELECT original_text FROM amendments WHERE amendment_id = ?",
            (reference.document_id, reference.document_id),
        ).fetchone()
        assert reference.quote == source["original_text"], (
            f"{reference.document_id} excerpt is not the stored text"
        )
        assert reference.span is not None
        assert (
            source["original_text"][reference.span.start : reference.span.end]
            == reference.quote
        ), "the span must select the quoted text"


def test_an_excerpt_survives_the_source_being_replaced(connection, replace_report):
    """The frozen copy is what makes the task auditable later."""
    task_id = assign(connection)
    original = read_task(
        resolve_scope(connection, family_id=FAMILY_F17),
        task_id=task_id,
    )
    frozen_r3 = next(
        snapshot
        for snapshot in original.evidence
        if snapshot.reference.document_id == "R3"
    )

    replace_report("R3", "Discharged from orthopedics after a knee review.")
    after = read_task(resolve_scope(connection, family_id=FAMILY_F17), task_id=task_id)
    kept_r3 = next(
        snapshot
        for snapshot in after.evidence
        if snapshot.reference.document_id == "R3"
    )

    assert kept_r3.reference.quote == frozen_r3.reference.quote
    assert "routine HCM surveillance" in kept_r3.reference.quote
    current_r3 = connection.execute(
        "SELECT text FROM record_versions WHERE record_kind = 'report' "
        "AND record_id = 'R3' ORDER BY version_id DESC LIMIT 1"
    ).fetchone()["text"]
    assert kept_r3.reference.quote != current_r3


def test_repeating_a_decision_writes_no_second_record(connection):
    """A retry, a double click or a replayed preview converges on one row."""
    first = assign(connection)
    second = assign(connection)

    assert second == first
    task = read_task(resolve_scope(connection, family_id=FAMILY_F17), task_id=first)
    assert len(task.history) == 1
    assert len(stored_rows(connection)) == 1


def test_a_later_decision_supersedes_and_keeps_the_earlier_one(connection):
    """Changing the decision keeps both records, oldest first."""
    task_id = assign(connection, reviewer="reviewer.a", owner="counselor.a")
    again = assign(
        connection, reviewer="reviewer.b", owner="counselor.b", decision="dismiss"
    )

    assert again == task_id, "a decision change is the same task, not a new one"
    task = read_task(resolve_scope(connection, family_id=FAMILY_F17), task_id=task_id)
    assert task.reviewer == "reviewer.b"
    assert task.owner == "counselor.b"
    assert task.decision == "dismiss"
    assert [record.action for record in task.history] == ["assigned", "replaced"]
    assert [record.decision for record in task.history] == ["assign", "dismiss"]
    assert task.history[0].superseded_at is not None
    assert task.history[1].superseded_at is None
    assert task.history[0].source_refs == task.history[1].source_refs, (
        "a later decision keeps the evidence the reviewer was shown"
    )
    assert task.created_at <= task.updated_at


def test_two_connections_racing_on_one_assignment_leave_one_task(database_path: Path):
    """Concurrent submissions converge on one current row and one task ID."""
    results: list[str] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def submit() -> None:
        """Open a connection, wait for the barrier and record one decision."""
        connection = db.connect(database_path)
        try:
            barrier.wait()
            results.append(assign(connection))
        except BaseException as error:  # pragma: no cover - reported below
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len(set(results)) == 1, f"two task IDs for one key: {results}"
    reader = db.connect(database_path)
    try:
        rows = stored_rows(reader)
    finally:
        reader.close()
    assert len(rows) == 1
    assert rows[0]["superseded_at"] is None


def test_a_task_survives_a_restart(database_path: Path):
    """A decision read back from a new connection is the same decision."""
    writer = db.connect(database_path)
    try:
        task_id = assign(writer, reviewer="reviewer.a", owner="counselor.a")
    finally:
        writer.close()

    reader = db.connect(database_path)
    try:
        task = read_task(resolve_scope(reader, family_id=FAMILY_F17), task_id=task_id)
    finally:
        reader.close()

    assert task.reviewer == "reviewer.a"
    assert task.owner == "counselor.a"
    assert len(task.history) == 1
    assert task.evidence, "the frozen excerpts must survive the restart"


def test_distinct_keys_are_distinct_tasks(connection):
    """Uniqueness is one row per amendment, person and review type, not per person."""
    maya = assign(connection)
    eli = assign(connection, person_id=ELI, review_type="reconcile_active")
    jo = assign(connection, person_id="F17-P4", review_type="missing_evidence")

    assert len({maya, eli, jo}) == 3
    assert len(list_tasks(resolve_scope(connection, family_id=FAMILY_F17))) == 3


def test_an_assignment_changes_nothing_outside_the_task_table(connection):
    """No message, no care action: the decision is one internal row."""
    tables = [
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT IN ('review_tasks', 'sqlite_sequence')"
        )
    ]

    def snapshot() -> dict[str, list[tuple]]:
        """Every row of the watched tables, in insertion order."""
        return {
            table: connection.execute(
                f"SELECT * FROM {table} ORDER BY rowid"
            ).fetchall()
            for table in tables
        }

    before = snapshot()
    assign(connection)
    after = snapshot()

    assert after == before, "an assignment must not touch a clinical record"
    assert "outreach" not in " ".join(tables)
    assert "message" not in " ".join(tables)


def test_an_unrouted_review_cannot_be_assigned(connection):
    """A decision always corresponds to a route the preview showed."""
    with pytest.raises(RecordNotFound):
        assign(connection, review_type="manual_review")
    assert stored_rows(connection) == []


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    """Test client over a freshly seeded temporary database."""
    settings = Settings(database_path=tmp_path / "kinrecall-api.db")
    db.initialize(settings.database_path)
    with closing(db.connect(settings.database_path)) as connection, connection:
        seed_database(connection)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def assignment(**overrides) -> dict:
    """A valid assignment request body with optional field overrides."""
    body = {
        "amendment_id": AMENDMENT_A1,
        "person_id": MAYA,
        "review_type": "review_discharge",
        "reviewer": "reviewer.a",
        "owner": "counselor.b",
        "decision": "assign",
    }
    body.update(overrides)
    return body


def test_the_api_records_then_serves_one_task(client: TestClient):
    created = client.post(f"/api/families/{FAMILY_F17}/reviews", json=assignment())
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["reviewer"] == "reviewer.a"
    assert task["decision"] == "assign"
    assert task["source_refs"] == ["R1", "R2", "R3", "A1"]
    assert [snapshot["reference"]["document_id"] for snapshot in task["evidence"]] == (
        task["source_refs"]
    )

    repeated = client.post(f"/api/families/{FAMILY_F17}/reviews", json=assignment())
    assert repeated.json()["task_id"] == task["task_id"]

    listed = client.get(f"/api/families/{FAMILY_F17}/reviews")
    assert [entry["task_id"] for entry in listed.json()] == [task["task_id"]]
    one = client.get(f"/api/families/{FAMILY_F17}/reviews/{task['task_id']}")
    assert one.json()["history"] == task["history"]


def test_the_api_rejects_a_decision_about_another_family(client: TestClient):
    response = client.post(
        f"/api/families/{FAMILY_F17}/reviews",
        json=assignment(person_id=F71_PERSON),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "conflicting_ids"
    assert F71_LEAKAGE_MARKER not in response.text


def test_the_api_rejects_a_decision_the_preview_did_not_route(client: TestClient):
    response = client.post(
        f"/api/families/{FAMILY_F17}/reviews",
        json=assignment(review_type="manual_review"),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert client.get(f"/api/families/{FAMILY_F17}/reviews").json() == []


def test_the_api_rejects_a_decision_outside_the_vocabulary(client: TestClient):
    response = client.post(
        f"/api/families/{FAMILY_F17}/reviews", json=assignment(decision="approve")
    )

    assert response.status_code == 422


def test_an_unknown_decision_is_refused(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=FAMILY_F17)

    with pytest.raises(ValueError):
        assign_review(
            scope,
            amendment_id=AMENDMENT_A1,
            person_id=MAYA,
            review_type="review_discharge",
            owner="counselor.demo",
            reviewer="counselor.demo",
            decision="approve",
        )
    with pytest.raises(ValueError):
        record_decision(
            scope,
            amendment_id=AMENDMENT_A1,
            person_id=MAYA,
            review_type="review_discharge",
            reviewer="counselor.demo",
            owner="counselor.demo",
            decision="approve",
        )


def test_a_decision_without_cited_evidence_cannot_be_recorded(
    connection: sqlite3.Connection,
):
    scope = resolve_scope(connection, family_id=FAMILY_F17)

    with pytest.raises(ValueError):
        record_decision(
            scope,
            amendment_id=AMENDMENT_A1,
            person_id=MAYA,
            review_type="review_discharge",
            reviewer="counselor.demo",
            owner="counselor.demo",
            citations=None,
        )
    assert stored_rows(connection) == []


def test_a_task_id_owned_by_another_review_is_not_reused(
    connection: sqlite3.Connection,
):
    """A task ID belongs to one review key; a collision is refused, not merged."""
    scope = resolve_scope(connection, family_id=FAMILY_F17)
    owned = task_id_for(AMENDMENT_A1, MAYA, "review_discharge")
    with connection:
        connection.execute(
            "INSERT INTO review_tasks (task_id, amendment_id, family_id, person_id, "
            "review_type, reviewer, owner, decision, source_refs, evidence, action, "
            "recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                owned,
                AMENDMENT_A1,
                FAMILY_F17,
                ELI,
                "reconcile_active",
                "counselor.demo",
                "counselor.demo",
                "assign",
                "[]",
                "[]",
                "assigned",
                "2026-01-01T00:00:00+00:00",
            ),
        )

    with pytest.raises(sqlite3.IntegrityError):
        record_decision(
            scope,
            amendment_id=AMENDMENT_A1,
            person_id=MAYA,
            review_type="review_discharge",
            reviewer="counselor.demo",
            owner="counselor.demo",
            citations=["R1"],
        )
    assert len(stored_rows(connection)) == 1


def test_a_task_outside_the_family_is_not_found(connection: sqlite3.Connection):
    scope = resolve_scope(connection, family_id=FAMILY_F17)

    with pytest.raises(RecordNotFound):
        read_task(scope, task_id=task_id_for(AMENDMENT_A1, MAYA, "review_discharge"))
