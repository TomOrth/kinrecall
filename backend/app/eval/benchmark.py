"""Run the KinRecall engine over the supplied eval archive.

One case goes into a fresh in-memory database, and one prediction comes out per
listed child. The database is new for every run, so no state, no other case and
no earlier prediction can reach the next run. The archive's answers are never
read here; `score.py` reads them in a separate process.

The engine is the app's own: `preview_amendment` runs the gate, and
`app.core.route_engine` routes each relative. This module adds the archive's fifth route,
`outside_trigger`, for a gate that does not qualify, and it refuses a citation
outside the index person and the child that prediction is about.

The archive carries no laboratory field. Its README states the exercise
assumes one laboratory, so the loader supplies that one key as ingestion
metadata instead of letting a missing key stop every gate.

Run from `backend/`:

    uv run python -m app.eval.benchmark --split dev
    uv run python -m app.eval.benchmark --split dev --score
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.core.access import resolve_scope
from app.core.review import preview_amendment
from app.eval.archive import EvalArchive, EvalCase, Split, load_archive
from app.eval.extraction import EvalExtractor, report_reference
from app.storage import db

#: The eval archive's one-laboratory assumption, supplied as stored metadata.
EVAL_LABORATORY_ID = "eval-single-lab"

#: The archive's own document kind mapped to the stored document type.
DOCUMENT_TYPES = {"report": "lab_report", "record": "clinic_note"}

#: The archive's routes, in the order its README lists them.
EvalRoute = Literal[
    "review_discharge",
    "reconcile_active",
    "missing_evidence",
    "manual_review",
    "outside_trigger",
]

#: The engine route used when a qualified amendment routes no relative. The
#: archive's rule 5 makes `missing_evidence` the answer for a record that does
#: not document a qualifying discharge.
NO_ROUTE_FALLBACK: EvalRoute = "missing_evidence"


class EvalScopeError(ValueError):
    """A prediction cited a document outside the index person and its child."""


class Prediction(BaseModel):
    """One line of predictions.jsonl."""

    case_id: str
    person_id: str
    route: EvalRoute
    evidence: list[str]


def load_case(connection: sqlite3.Connection, case: EvalCase) -> None:
    """Write one case's roster and documents into an empty database."""
    with connection:
        connection.execute(
            "INSERT INTO families (family_id) VALUES (?)", (case.family_id,)
        )
        people = [(case.index_person, case.family_id, case.index_person)]
        people += [
            (relative.person_id, case.family_id, relative.person_id)
            for relative in case.relatives
        ]
        connection.executemany(
            "INSERT INTO people (person_id, family_id, display_name) VALUES (?,?,?)",
            people,
        )
        connection.executemany(
            "INSERT INTO roster_links (person_id, relative_person_id, relationship) "
            "VALUES (?,?,?)",
            [
                (relative.person_id, case.index_person, relative.relationship)
                for relative in case.relatives
            ],
        )
        for document in case.documents:
            location = f"eval#{document.doc_id}"
            if document.kind == "amendment":
                connection.execute(
                    "INSERT INTO amendments (amendment_id, family_id, "
                    "names_report_id, status, document_date, original_text, "
                    "source_location, laboratory_id) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        document.doc_id,
                        case.family_id,
                        report_reference(document.text),
                        "staged",
                        document.date.isoformat(),
                        document.text,
                        location,
                        EVAL_LABORATORY_ID,
                    ),
                )
                continue
            connection.execute(
                "INSERT INTO reports (document_id, family_id, person_id, "
                "document_type, document_date, original_text, source_location, "
                "laboratory_id) VALUES (?,?,?,?,?,?,?,?)",
                (
                    document.doc_id,
                    case.family_id,
                    document.person_id,
                    DOCUMENT_TYPES[document.kind],
                    document.date.isoformat(),
                    document.text,
                    location,
                    EVAL_LABORATORY_ID,
                ),
            )


def predict_case(case: EvalCase) -> list[Prediction]:
    """One prediction per listed child, from a database built for this run only."""
    connection = db.open_memory()
    try:
        load_case(connection, case)
        preview = preview_amendment(
            resolve_scope(connection, family_id=case.family_id),
            amendment_id=case.amendment.doc_id,
            extractor=EvalExtractor(),
        )
    finally:
        connection.close()

    if preview.gate is None or preview.gate.status != "qualifies":
        return [
            Prediction(
                case_id=case.case_id,
                person_id=relative.person_id,
                route="outside_trigger",
                evidence=[case.amendment.doc_id],
            )
            for relative in case.relatives
        ]

    routed = {review.person_id: review for review in preview.reviews}
    predictions = []
    for relative in case.relatives:
        review = routed.get(relative.person_id)
        if review is None:
            #: The archive's catch-all answer still has to show the counselor
            #: this relative's own records, so the fallback cites them in date
            #: order next to the amendment, never another person's documents.
            documents = [
                document.doc_id
                for document in sorted(
                    (
                        doc
                        for doc in case.documents
                        if doc.person_id == relative.person_id
                    ),
                    key=lambda doc: (doc.date, doc.doc_id),
                )
            ]
            predictions.append(
                Prediction(
                    case_id=case.case_id,
                    person_id=relative.person_id,
                    route=NO_ROUTE_FALLBACK,
                    evidence=in_scope_citations(
                        case,
                        relative.person_id,
                        documents + [case.amendment.doc_id],
                    ),
                )
            )
            continue
        predictions.append(
            Prediction(
                case_id=case.case_id,
                person_id=relative.person_id,
                route=review.route,
                evidence=in_scope_citations(case, relative.person_id, review.citations),
            )
        )
    return predictions


def in_scope_citations(
    case: EvalCase, person_id: str, citations: list[str]
) -> list[str]:
    """Refuse a citation the index person and this child do not both authorize."""
    allowed = case.document_ids_for({case.index_person, person_id})
    stray = [citation for citation in citations if citation not in allowed]
    if stray:
        raise EvalScopeError(
            f"{case.case_id}/{person_id} cites {stray} outside the index person "
            "and this child"
        )
    return citations


def predict_archive(archive: EvalArchive, split: Split) -> list[Prediction]:
    """Every run in one split, each from its own database."""
    return [
        prediction for case in archive.split(split) for prediction in predict_case(case)
    ]


def write_predictions(path: Path, predictions: list[Prediction]) -> int:
    """Write one JSON object per line, and return how many lines were written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for prediction in predictions:
            handle.write(prediction.model_dump_json() + "\n")
    return len(predictions)


def score(eval_dir: Path, split: Split, predictions_path: Path) -> int:
    """Run the archive's own scorer on a prediction file."""
    return subprocess.run(
        [sys.executable, "score.py", split, str(predictions_path)],
        cwd=eval_dir,
        check=False,
    ).returncode


def default_eval_dir() -> Path:
    """The vendored archive, unless `KINRECALL_EVAL_DIR` names another one."""
    configured = os.environ.get("KINRECALL_EVAL_DIR")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[3] / "eval"


def main(argv: list[str] | None = None) -> int:
    """Run the engine over one split and write its predictions.

    Args:
        argv: Command-line arguments; defaults to `sys.argv[1:]`.

    Returns:
        Process exit code; the score command's result when `--score` is set.
    """
    parser = argparse.ArgumentParser(
        description="Run the KinRecall engine over the eval archive."
    )
    parser.add_argument("--eval-dir", type=Path, default=None)
    parser.add_argument("--split", choices=("dev", "challenge"), default="dev")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--score",
        action="store_true",
        help="Run the archive's score.py on the predictions afterwards.",
    )
    args = parser.parse_args(argv)

    eval_dir = args.eval_dir or default_eval_dir()
    output = args.output or Path(f"predictions-{args.split}.jsonl")
    archive = load_archive(eval_dir)
    summary = archive.summary
    print(
        f"archive: {summary.families} families, {summary.runs} runs, "
        f"{summary.decisions} decisions "
        f"(dev {summary.families_per_split['dev']} families, "
        f"challenge {summary.families_per_split['challenge']})"
    )

    predictions = predict_archive(archive, args.split)
    written = write_predictions(output, predictions)
    counts = Counter(prediction.route for prediction in predictions)
    print(f"{args.split}: wrote {written} predictions to {output}")
    for route, count in sorted(counts.items()):
        print(f"  {route}: {count}")

    if not args.score:
        return 0
    return score(eval_dir, args.split, output.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
