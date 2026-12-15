"""The eval runner: one fresh database per run, one prediction per child.

The scorer tests drive the archive's own `score.py`, so the contract they check
is the one the supplied tool enforces, not a copy of it.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app import db
from app.eval_archive import load_archive
from app.eval_benchmark import (
    EvalScopeError,
    in_scope_citations,
    load_case,
    predict_archive,
    predict_case,
    write_predictions,
)

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
ARCHIVE = load_archive(EVAL_DIR)


def case(case_id: str):
    return next(
        found for found in ARCHIVE.dev + ARCHIVE.challenge if found.case_id == case_id
    )


def run_scorer(split: str, rows: list[dict], tmp_path: Path) -> subprocess.CompletedProcess:
    path = tmp_path / f"{split}.jsonl"
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    return subprocess.run(
        [sys.executable, "score.py", split, str(path)],
        cwd=EVAL_DIR,
        capture_output=True,
        text=True,
        check=False,
    )


def test_predictions_cover_every_child_and_no_parent():
    predictions = predict_archive(ARCHIVE, "dev")
    expected = {
        (found.case_id, relative.person_id)
        for found in ARCHIVE.dev
        for relative in found.relatives
    }

    assert {(row.case_id, row.person_id) for row in predictions} == expected
    assert len(predictions) == 33
    parents = {found.index_person for found in ARCHIVE.dev}
    assert not parents & {row.person_id for row in predictions}


def test_one_run_stores_only_that_cases_rows():
    found = case("K210")

    connection = db.open_memory()
    try:
        load_case(connection, found)
        families = {
            row["family_id"]
            for row in connection.execute("SELECT family_id FROM families")
        }
        people = {
            row["person_id"] for row in connection.execute("SELECT person_id FROM people")
        }
        documents = {
            row["document_id"]
            for row in connection.execute(
                "SELECT document_id FROM reports UNION SELECT amendment_id FROM amendments"
            )
        }
    finally:
        connection.close()

    assert families == {found.family_id}
    assert people == {found.index_person, *(r.person_id for r in found.relatives)}
    assert documents == {document.doc_id for document in found.documents}


def test_a_fresh_database_per_run_keeps_the_paired_cases_apart():
    """K211 and K351 share a family. Only the incoming text differs."""
    first = predict_case(case("K211"))
    second = predict_case(case("K351"))

    assert {row.route for row in first} != {"outside_trigger"}
    assert {row.route for row in second} == {"outside_trigger"}


def test_predicting_one_case_twice_gives_the_same_rows():
    found = case("K215")

    assert predict_case(found) == predict_case(found)


def test_every_citation_belongs_to_the_index_person_or_the_child():
    for prediction in predict_archive(ARCHIVE, "dev") + predict_archive(
        ARCHIVE, "challenge"
    ):
        found = case(prediction.case_id)
        allowed = found.document_ids_for(
            {found.index_person, prediction.person_id}
        )
        assert set(prediction.evidence) <= allowed


def test_a_citation_outside_the_scope_is_refused():
    found = case("K210")
    other = next(
        document.doc_id
        for document in found.documents
        if document.person_id not in {found.index_person, found.relatives[0].person_id}
    )

    with pytest.raises(EvalScopeError, match="outside the index person"):
        in_scope_citations(found, found.relatives[0].person_id, [other])


def test_the_written_file_holds_one_object_per_decision(tmp_path: Path):
    predictions = predict_archive(ARCHIVE, "dev")
    path = tmp_path / "predictions.jsonl"

    written = write_predictions(path, predictions)

    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert written == len(lines) == 33
    assert set(lines[0]) == {"case_id", "person_id", "route", "evidence"}


def test_the_runner_needs_no_answers(tmp_path: Path):
    shutil.copytree(EVAL_DIR / "inputs", tmp_path / "inputs")
    archive = load_archive(tmp_path)

    predictions = predict_archive(archive, "dev")

    assert len(predictions) == 33
    assert not (tmp_path / "answers").exists()


def test_the_scorer_rejects_a_duplicate_row(tmp_path: Path):
    rows = [row.model_dump() for row in predict_archive(ARCHIVE, "dev")]
    result = run_scorer("dev", rows + [rows[0]], tmp_path)

    assert result.returncode != 0
    assert "Duplicate key" in result.stderr


def test_the_scorer_rejects_a_missing_row(tmp_path: Path):
    rows = [row.model_dump() for row in predict_archive(ARCHIVE, "dev")]
    result = run_scorer("dev", rows[1:], tmp_path)

    assert result.returncode != 0
    assert "Mismatched keys" in result.stderr


def test_the_scorer_rejects_an_unknown_route(tmp_path: Path):
    rows = [row.model_dump() for row in predict_archive(ARCHIVE, "dev")]
    rows[0]["route"] = "escalate"
    result = run_scorer("dev", rows, tmp_path)

    assert result.returncode != 0
    assert "invalid route" in result.stderr


def test_the_scorer_counts_evidence_out_of_scope(tmp_path: Path):
    rows = [row.model_dump() for row in predict_archive(ARCHIVE, "dev")]
    rows[0]["evidence"] = ["D99999"]
    result = run_scorer("dev", rows, tmp_path)

    assert result.returncode == 0
    assert "Invalid source IDs or scope: 1" in result.stdout


def test_the_supplied_splits_score_as_recorded(tmp_path: Path):
    """The recorded baseline. Update it only with a fresh run of both splits.

    Dev is the split the wording was iterated on, so its score is not an
    unbiased estimate. Challenge was run once, after the rules were frozen,
    and keeps one known miss: a discharge written as "stopping", which the
    plan vocabulary does not read.
    """
    dev = run_scorer(
        "dev",
        [row.model_dump() for row in predict_archive(ARCHIVE, "dev")],
        tmp_path,
    )
    challenge = run_scorer(
        "challenge",
        [row.model_dump() for row in predict_archive(ARCHIVE, "challenge")],
        tmp_path,
    )

    assert "dev: 33/33 routes correct" in dev.stdout
    assert "Precision 1.0" in dev.stdout
    assert "Recall 1.0" in dev.stdout
    assert "Invalid source IDs or scope: 0" in dev.stdout
    assert "challenge: 17/18 routes correct" in challenge.stdout
    assert "Precision 1.0" in challenge.stdout
    assert "Recall 0.75" in challenge.stdout
    assert "Invalid source IDs or scope: 0" in challenge.stdout
