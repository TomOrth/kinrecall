"""Compare KinRecall with the keyword baseline on the eval archive.

The runner writes both systems' predictions in the archive's format, invokes
the supplied scorer on each file, and prints the extra measurements issue #11
asks for: paired changes, duplicate task probes, scope and cross-family
checks, and upload-to-first-review latency.

Prediction generation never reads `answers/`. Answers are loaded only after
both prediction files are written, for the comparison tables and the paired
case report. Every run uses the archive's deterministic `EvalExtractor`, so
these numbers are offline rule runs, not live model extraction.

Run from `backend/`:

    uv run python -m app.eval_compare
"""

import argparse
import json
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from app import db
from app.eval_archive import EvalCase, load_archive, load_split
from app.eval_benchmark import (
    Prediction,
    load_case,
    predict_case,
    write_predictions,
)
from app.eval_extraction import EvalExtractor
from app.eval_keyword import keyword_predictions
from app.review import assign_review, preview_amendment

#: The archive pairs the README asks to report separately.
PAIRED_CASES = (
    ("K211", "K351"),
    ("K213", "K353"),
    ("K216", "K356"),
    ("K219", "K359"),
    ("K221", "K361"),
)

#: Where each split lives, and the split name its scorer accepts. `fresh` is
#: the second unseen set, authored after the iteration rules were frozen.
SPLITS = ("dev", "challenge", "unseen", "fresh")


@dataclass(frozen=True)
class SplitData:
    name: str
    eval_dir: Path
    scorer_split: str
    #: The prediction file name inside `eval_dir`. Both authored sets use the
    #: `dev` name because the supplied scorer accepts only `dev` and
    #: `challenge`.
    file_prefix: str
    cases: tuple[EvalCase, ...]


def default_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_splits(
    eval_dir: Path, unseen_dir: Path, fresh_dir: Path
) -> dict[str, SplitData]:
    archive = load_archive(eval_dir)
    unseen_cases = load_split(unseen_dir, "dev")
    fresh_cases = load_split(fresh_dir, "dev")
    return {
        "dev": SplitData("dev", eval_dir, "dev", "dev", archive.dev),
        "challenge": SplitData(
            "challenge", eval_dir, "challenge", "challenge", archive.challenge
        ),
        "unseen": SplitData("unseen", unseen_dir, "dev", "dev", unseen_cases),
        "fresh": SplitData("fresh", fresh_dir, "dev", "dev", fresh_cases),
    }


def read_answers(eval_dir: Path, split: str) -> dict[tuple[str, str], dict]:
    path = eval_dir / "answers" / f"{split}.jsonl"
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {(row["case_id"], row["person_id"]): row for row in rows}


def route_metrics(
    cases: tuple[EvalCase, ...],
    predictions: list[Prediction],
    answers: dict[tuple[str, str], dict],
) -> dict[str, object]:
    """Five-route accuracy, binary discharge counts and scope checks."""
    by_key = {(row.case_id, row.person_id): row for row in predictions}
    correct = tp = fp = fn = evidence_supplied = invalid_rows = 0
    invalid_ids = 0
    cited = 0
    for case in cases:
        for relative in case.relatives:
            key = (case.case_id, relative.person_id)
            predicted = by_key[key]
            gold = answers[key]["route"]
            allowed = case.document_ids_for({case.index_person, relative.person_id})
            correct += predicted.route == gold
            tp += gold == predicted.route == "review_discharge"
            fp += gold != "review_discharge" and predicted.route == "review_discharge"
            fn += gold == "review_discharge" and predicted.route != "review_discharge"
            evidence_supplied += bool(predicted.evidence)
            cited += len(predicted.evidence)
            stray = [doc_id for doc_id in predicted.evidence if doc_id not in allowed]
            invalid_ids += len(stray)
            invalid_rows += bool(stray)
    denominator = len(by_key)
    return {
        "decisions": denominator,
        "correct": correct,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "evidence_supplied": evidence_supplied,
        "invalid_rows": invalid_rows,
        "invalid_ids": invalid_ids,
        "cited_ids": cited,
    }


def cross_family_counts(
    all_cases: list[EvalCase],
    predictions: list[Prediction],
) -> dict[str, int]:
    """Count citations that name a document from another family."""
    family_of: dict[str, str] = {}
    for case in all_cases:
        for document in case.documents:
            family_of[document.doc_id] = case.family_id
    case_by_key = {case.case_id: case for case in all_cases}
    cited = cross_family = affected = 0
    for prediction in predictions:
        case = case_by_key[prediction.case_id]
        cited += len(prediction.evidence)
        stray = [
            doc_id
            for doc_id in prediction.evidence
            if family_of.get(doc_id) not in (None, case.family_id)
        ]
        cross_family += len(stray)
        affected += bool(stray)
    return {
        "predictions": len(predictions),
        "cited_ids": cited,
        "cross_family_ids": cross_family,
        "affected_predictions": affected,
    }


def duplicate_task_probe(cases: tuple[EvalCase, ...]) -> dict[str, int]:
    """Assign every routed review twice and count any duplicate current row."""
    qualifying_cases = routed_reviews = duplicates = 0
    for case in cases:
        connection = db.open_memory()
        try:
            load_case(connection, case)
            preview = preview_amendment(
                connection,
                amendment_id=case.amendment.doc_id,
                family_id=case.family_id,
                extractor=EvalExtractor(),
            )
            if preview.gate is None or preview.gate.status != "qualifies":
                continue
            qualifying_cases += 1
            for review in preview.reviews:
                routed_reviews += 1
                first = assign_review(
                    connection,
                    amendment_id=case.amendment.doc_id,
                    person_id=review.person_id,
                    review_type=review.route,
                    owner="eval-owner",
                    reviewer="eval-reviewer",
                    decision="assign",
                    extractor=EvalExtractor(),
                )
                second = assign_review(
                    connection,
                    amendment_id=case.amendment.doc_id,
                    person_id=review.person_id,
                    review_type=review.route,
                    owner="eval-owner",
                    reviewer="eval-reviewer",
                    decision="assign",
                    extractor=EvalExtractor(),
                )
                current_rows = connection.execute(
                    "SELECT COUNT(*) FROM review_tasks WHERE family_id = ? "
                    "AND amendment_id = ? AND person_id = ? AND review_type = ? "
                    "AND superseded_at IS NULL",
                    (
                        case.family_id,
                        case.amendment.doc_id,
                        review.person_id,
                        review.route,
                    ),
                ).fetchone()[0]
                if first != second or current_rows != 1:
                    duplicates += 1
        finally:
            connection.close()
    return {
        "qualifying_cases": qualifying_cases,
        "routed_reviews": routed_reviews,
        "duplicates": duplicates,
    }


def latency_probe(
    cases: tuple[EvalCase, ...], repeats: int = 5
) -> dict[str, object]:
    """Time amendment staging plus preview, and the keyword search.

    One warm-up run per case is discarded. The limiter is in-process SQLite
    and deterministic Python extraction; no network or model call runs here.
    """
    kinrecall: list[float] = []
    keyword: list[float] = []
    for case in cases:
        _kinrecall_once(case)
        keyword_predictions(case)
        for _ in range(repeats):
            kinrecall.append(_kinrecall_once(case))
            start = time.perf_counter_ns()
            keyword_predictions(case)
            keyword.append((time.perf_counter_ns() - start) / 1_000_000)

    def summary(samples: list[float]) -> dict[str, object]:
        return {
            "samples": len(samples),
            "median_ms": round(statistics.median(samples), 3),
            "max_ms": round(max(samples), 3),
        }

    return {
        "cases": len(cases),
        "repeats": repeats,
        "kinrecall_upload_to_preview": summary(kinrecall),
        "keyword_search": summary(keyword),
    }


def _kinrecall_once(case: EvalCase) -> float:
    start = time.perf_counter_ns()
    connection = db.open_memory()
    try:
        load_case(connection, case)
        preview_amendment(
            connection,
            amendment_id=case.amendment.doc_id,
            family_id=case.family_id,
            extractor=EvalExtractor(),
        )
    finally:
        connection.close()
    return (time.perf_counter_ns() - start) / 1_000_000


def paired_report(
    splits: dict[str, SplitData],
    predictions: dict[str, dict[str, list[Prediction]]],
) -> None:
    """Print each paired change with both systems' answers side by side."""
    answers_by_split = {
        name: read_answers(data.eval_dir, data.scorer_split)
        for name, data in splits.items()
    }
    cases_by_id = {
        case.case_id: case
        for data in splits.values()
        for case in data.cases
    }
    for left, right in PAIRED_CASES:
        left_case, right_case = cases_by_id[left], cases_by_id[right]
        split_name = next(
            name
            for name, data in splits.items()
            if left_case in data.cases and right_case in data.cases
        )
        answers = answers_by_split[split_name]
        print(f"\nPAIR {left}/{right} family {left_case.family_id} ({split_name})")
        for case in (left_case, right_case):
            print(f"  {case.case_id} amendment: {case.amendment.text}")
            for relative in case.relatives:
                key = (case.case_id, relative.person_id)
                gold = answers[key]["route"]
                kin = next(
                    row.route
                    for row in predictions[split_name]["kinrecall"]
                    if (row.case_id, row.person_id) == key
                )
                keyword = next(
                    row.route
                    for row in predictions[split_name]["keyword"]
                    if (row.case_id, row.person_id) == key
                )
                print(
                    f"    {relative.person_id}: gold={gold} "
                    f"kinrecall={kin} keyword={keyword}"
                )


def score_file(eval_dir: Path, split: str, filename: str) -> int:
    return subprocess.run(
        [sys.executable, "score.py", split, filename],
        cwd=eval_dir,
        check=False,
    ).returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare KinRecall with the keyword baseline."
    )
    parser.add_argument("--eval-dir", type=Path, default=None)
    parser.add_argument("--unseen-dir", type=Path, default=None)
    parser.add_argument("--fresh-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    root = default_root()
    eval_dir = args.eval_dir or root / "eval"
    unseen_dir = args.unseen_dir or root / "eval-unseen"
    fresh_dir = args.fresh_dir or root / "eval-unseen-2"
    splits = load_splits(eval_dir, unseen_dir, fresh_dir)

    predictions: dict[str, dict[str, list[Prediction]]] = {}
    for name in SPLITS:
        data = splits[name]
        kinrecall = [row for case in data.cases for row in predict_case(case)]
        keyword = [
            row for case in data.cases for row in keyword_predictions(case)
        ]
        predictions[name] = {"kinrecall": kinrecall, "keyword": keyword}
        kin_name = f"{data.file_prefix}_predictions.jsonl"
        keyword_name = f"keyword_{data.file_prefix}_predictions.jsonl"
        write_predictions(data.eval_dir / kin_name, kinrecall)
        write_predictions(data.eval_dir / keyword_name, keyword)

        answers = read_answers(data.eval_dir, data.scorer_split)
        print(f"\n=== {name} ({len(data.cases)} runs) ===")
        for system, rows in (("kinrecall", kinrecall), ("keyword", keyword)):
            metrics = route_metrics(data.cases, rows, answers)
            print(f"{system} metrics: {metrics}")
        score_file(data.eval_dir, data.scorer_split, kin_name)
        score_file(data.eval_dir, data.scorer_split, keyword_name)

    all_cases = [case for name in SPLITS for case in splits[name].cases]
    print("\n=== duplicate task probe (all splits) ===")
    print(duplicate_task_probe(tuple(all_cases)))
    print("\n=== latency (dev + challenge) ===")
    print(latency_probe(splits["dev"].cases + splits["challenge"].cases))
    print("\n=== latency (unseen) ===")
    print(latency_probe(splits["unseen"].cases))
    print("\n=== latency (fresh) ===")
    print(latency_probe(splits["fresh"].cases))
    print("\n=== cross-family disclosures ===")
    for name in SPLITS:
        for system in ("kinrecall", "keyword"):
            print(
                f"{name}/{system}: "
                f"{cross_family_counts(all_cases, predictions[name][system])}"
            )
    paired_report(splits, predictions)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
