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

from app.eval.archive import load_archive
from app.eval.benchmark import (
    EvalScopeError,
    in_scope_citations,
    load_case,
    predict_archive,
    predict_case,
    write_predictions,
)
from app.storage import db

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
ARCHIVE = load_archive(EVAL_DIR)

#: A controlled archive for the supplied scorer. It has three children and
#: three answers, and no relationship to the supplied splits, so the numbers
#: the scorer prints are known from this fixture alone. `score.py` accepts only
#: the split names `dev` and `challenge`, so the fixture uses `dev` with its own
#: inputs and answers next to a copy of the script.
CONTROLLED_CASE = {
    "case_id": "C1",
    "index_person": "P1",
    "relatives": [
        {"person_id": "P2", "relationship": "adult child"},
        {"person_id": "P3", "relationship": "adult child"},
        {"person_id": "P4", "relationship": "adult child"},
    ],
    "documents": [
        {"doc_id": "D1", "person_id": "P1", "kind": "report", "text": "index"},
        {"doc_id": "D2", "person_id": "P2", "kind": "record", "text": "child"},
        {"doc_id": "D3", "person_id": "P3", "kind": "record", "text": "child"},
        {"doc_id": "D4", "person_id": "P4", "kind": "record", "text": "child"},
    ],
}
CONTROLLED_ANSWERS = [
    {"case_id": "C1", "person_id": "P2", "route": "review_discharge", "evidence": ["D1", "D2"]},
    {"case_id": "C1", "person_id": "P3", "route": "reconcile_active", "evidence": ["D3"]},
    {"case_id": "C1", "person_id": "P4", "route": "review_discharge", "evidence": ["D4"]},
]


def case(case_id: str):
    """The archive case with this ID, from either split."""
    return next(
        found for found in ARCHIVE.dev + ARCHIVE.challenge if found.case_id == case_id
    )


def run_scorer(split: str, rows: list[dict], tmp_path: Path) -> subprocess.CompletedProcess:
    """Write predictions and run the supplied `score.py` on them."""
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


def run_controlled_scorer(
    tmp_path: Path, rows: list[dict]
) -> subprocess.CompletedProcess:
    """Score controlled predictions against controlled answers."""
    root = tmp_path / "controlled-eval"
    (root / "inputs").mkdir(parents=True)
    (root / "answers").mkdir()
    shutil.copy(EVAL_DIR / "score.py", root / "score.py")
    (root / "inputs" / "dev.jsonl").write_text(
        json.dumps(CONTROLLED_CASE) + "\n", encoding="utf-8"
    )
    (root / "answers" / "dev.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in CONTROLLED_ANSWERS),
        encoding="utf-8",
    )
    path = tmp_path / "controlled-predictions.jsonl"
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    return subprocess.run(
        [sys.executable, "score.py", "dev", str(path)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(("split", "expected"), [("dev", 33), ("challenge", 18)])
def test_predictions_cover_every_child_and_no_parent(split: str, expected: int):
    predictions = predict_archive(ARCHIVE, split)
    cases = ARCHIVE.split(split)

    assert {(row.case_id, row.person_id) for row in predictions} == {
        (found.case_id, relative.person_id)
        for found in cases
        for relative in found.relatives
    }
    assert len(predictions) == expected
    parents = {found.index_person for found in cases}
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


def test_the_scorer_computes_its_metrics_from_a_controlled_fixture(
    tmp_path: Path,
):
    """The scorer's correctness is pinned by known rows, not by the archive."""
    rows = [
        # A correct prior-discharge answer.
        {"case_id": "C1", "person_id": "P2", "route": "review_discharge", "evidence": ["D1", "D2"]},
        # A false positive: reconcile_active predicted as a discharge review.
        {"case_id": "C1", "person_id": "P3", "route": "review_discharge", "evidence": ["D3"]},
        # A miss, with evidence the scorer must count as out of scope.
        {"case_id": "C1", "person_id": "P4", "route": "missing_evidence", "evidence": ["D99999"]},
    ]

    result = run_controlled_scorer(tmp_path, rows)

    assert result.returncode == 0, result.stderr
    assert "dev: 1/3 routes correct" in result.stdout
    assert "Prior discharge: TP=1 FP=1 FN=1" in result.stdout
    assert "Precision 0.5" in result.stdout
    assert "Recall 0.5" in result.stdout
    assert "Invalid source IDs or scope: 1" in result.stdout


def test_the_dev_split_scores_as_recorded(tmp_path: Path):
    """The dev regression baseline, from a fresh run of the supplied scorer.

    Dev is the split the wording was iterated on, so this number guards a
    regression rather than estimating performance. Challenge is not scored
    here: its recorded result is the documented baseline in
    `docs/eval-baseline.md`, so a legitimate improvement there does not fail
    the suite. Fresh unseen examples belong to #11.
    """
    dev = run_scorer(
        "dev",
        [row.model_dump() for row in predict_archive(ARCHIVE, "dev")],
        tmp_path,
    )

    assert "dev: 33/33 routes correct" in dev.stdout
    assert "Precision 1.0" in dev.stdout
    assert "Recall 1.0" in dev.stdout
    assert "Invalid source IDs or scope: 0" in dev.stdout
