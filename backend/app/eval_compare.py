"""Compare KinRecall with the keyword baseline and a single model call.

The runner writes each system's predictions in the archive's format, invokes
the supplied scorer on each file, prints the extra measurements issue #11 asks
for, and writes the compact evaluation report issue #14 adds: per-method
errors, latency, tokens and cost (with unavailable measures marked), paired
changes, inspectable failures and split provenance flags.

Prediction generation never reads `answers/`. Answers are loaded only after
prediction files are written, for the comparison tables and the paired case
report. KinRecall and the keyword baseline use deterministic offline code. The
single model call makes one Fireworks request per isolated family case and only
runs when `KINRECALL_FIREWORKS_API_KEY` is set; otherwise its row is marked
unavailable.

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
from app.config import Settings
from app.eval_archive import EvalCase, load_archive, load_split
from app.eval_benchmark import (
    Prediction,
    load_case,
    predict_case,
    write_predictions,
)
from app.eval_extraction import EvalExtractor
from app.eval_keyword import keyword_predictions
from app.eval_model import (
    FireworksRouteModel,
    ModelCallResult,
    ModelPricing,
    RouteModel,
)
from app.eval_report import (
    EvaluationReport,
    Failure,
    FailureCase,
    FailureDocument,
    Measure,
    MethodInfo,
    MethodSplitResult,
    PairedCase,
    PairedCaseRoute,
    PairedChange,
    SplitInfo,
    write_report,
)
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
SPLITS = ("dev", "challenge", "unseen", "fresh", "unseen-3")

#: The three comparators, in the order the report shows them.
METHOD_KEYS = ("kinrecall", "keyword", "model")

METHODS = (
    MethodInfo(
        key="kinrecall",
        label="KinRecall workflow",
        description=(
            "Deterministic gate, routes and typed extraction over family-scoped "
            "records. No model call."
        ),
    ),
    MethodInfo(
        key="keyword",
        label="Keyword baseline",
        description=(
            'Family-scoped search for the index variant key plus the literal '
            'word "negative". No model call.'
        ),
    ),
    MethodInfo(
        key="model",
        label="Single model call",
        description=(
            "One Fireworks chat completion per isolated case with the same "
            "family-scoped documents and five-route schema. No gate or "
            "deterministic checks."
        ),
    ),
)

OFFLINE_TOKENS = "offline deterministic code; no model call, so no token usage"
OFFLINE_COST = "offline deterministic code; no inference cost"
NO_MODEL_KEY = (
    "KINRECALL_FIREWORKS_API_KEY is not set; the single model call "
    "comparator did not run"
)

#: Split provenance. A split that was read or tuned against is never labelled
#: a fresh holdout, and a repeat run of the fresh split is flagged as a repeat.
SPLIT_PROVENANCE = {
    "dev": {
        "label": "Dev",
        "provenance": "iteration",
        "fresh_holdout": False,
        "flags": ("iteration_data",),
        "note": (
            "Wording was iterated against dev. This is a regression number, "
            "not an unbiased estimate."
        ),
    },
    "challenge": {
        "label": "Challenge",
        "provenance": "reused_after_tuning",
        "fresh_holdout": False,
        "flags": ("reused_after_tuning",),
        "note": (
            "The supplied archive ships its labels, and iteration 2 read and "
            "fixed challenge misses. Reused after tuning; not a fresh holdout."
        ),
    },
    "unseen": {
        "label": "Unseen",
        "provenance": "reused_after_reading",
        "fresh_holdout": False,
        "flags": ("reused_after_reading",),
        "note": (
            "Authored after the first freeze, then read while fixing the "
            "iteration 2 gaps. Regression data now, not a fresh holdout."
        ),
    },
    "fresh": {
        "label": "Fresh at iteration-2 freeze",
        "provenance": "fresh_at_freeze",
        "fresh_holdout": False,
        "flags": ("repeat_run_not_fresh_holdout",),
        "note": (
            "Authored after the iteration 2 freeze and scored once by the "
            "frozen rules. This report's runs are repeats, including the "
            "single model call, and are not fresh holdouts."
        ),
    },
    "unseen-3": {
        "label": "Third unseen (fresh at PR 2 freeze)",
        "provenance": "fresh_at_pr2_freeze",
        "fresh_holdout": True,
        "flags": ("fresh_at_pr2_freeze",),
        "note": (
            "Authored after the grouped prompt was frozen and scored once. "
            "This report is that first run; any rerun is a repeat, not a "
            "fresh holdout."
        ),
    },
}


def split_provenance(name: str, rerun: bool = False) -> dict[str, object]:
    """Provenance for one split, flipping the fresh split on a repeat run."""
    meta = dict(SPLIT_PROVENANCE[name])
    if name == "unseen-3" and rerun:
        meta["fresh_holdout"] = False
        meta["flags"] = ("repeat_run_not_fresh_holdout",)
        meta["note"] = (
            "Authored after the grouped prompt was frozen and scored once. "
            "This report is a later repeat run, not a fresh holdout."
        )
    return meta

REPORT_NOTICE = (
    "Local synthetic software tests. Cases are fictional and every label is a "
    "proposed engineering label that no clinician has reviewed. Decision "
    "counts are not independent patients. Nothing here speaks to real patient "
    "records, clinical safety or benefit. Offline methods are deterministic "
    "code; the single model call is one Fireworks request per case."
)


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
    eval_dir: Path,
    unseen_dir: Path,
    fresh_dir: Path,
    fresh2_dir: Path | None = None,
) -> dict[str, SplitData]:
    archive = load_archive(eval_dir)
    unseen_cases = load_split(unseen_dir, "dev")
    fresh_cases = load_split(fresh_dir, "dev")
    if fresh2_dir is None:
        fresh2_dir = fresh_dir.parent / "eval-unseen-3"
    fresh2_cases = load_split(fresh2_dir, "dev")
    return {
        "dev": SplitData("dev", eval_dir, "dev", "dev", archive.dev),
        "challenge": SplitData(
            "challenge", eval_dir, "challenge", "challenge", archive.challenge
        ),
        "unseen": SplitData("unseen", unseen_dir, "dev", "dev", unseen_cases),
        "fresh": SplitData("fresh", fresh_dir, "dev", "dev", fresh_cases),
        "unseen-3": SplitData(
            "unseen-3", fresh2_dir, "dev", "dev", fresh2_cases
        ),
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


def _offline_result(
    method: str,
    split: str,
    cases: tuple[EvalCase, ...],
    predictions: list[Prediction],
    answers: dict[tuple[str, str], dict],
    latency: dict[str, object],
    flags: tuple[str, ...],
) -> MethodSplitResult:
    metrics = route_metrics(cases, predictions, answers)
    return MethodSplitResult(
        method=method,
        split=split,
        available=True,
        decisions=metrics["decisions"],
        correct=metrics["correct"],
        tp=metrics["tp"],
        fp=metrics["fp"],
        fn=metrics["fn"],
        precision=metrics["precision"],
        recall=metrics["recall"],
        errors=metrics["invalid_rows"],
        error_details=(),
        flags=flags,
        latency_samples=latency["samples"],
        latency_median_ms=Measure.measured(latency["median_ms"]),
        latency_max_ms=Measure.measured(latency["max_ms"]),
        prompt_tokens=Measure.unavailable(OFFLINE_TOKENS),
        completion_tokens=Measure.unavailable(OFFLINE_TOKENS),
        total_tokens=Measure.unavailable(OFFLINE_TOKENS),
        cost_usd=Measure.unavailable(OFFLINE_COST),
    )


def _token_total(
    calls: list[ModelCallResult], field: str
) -> Measure:
    values = [getattr(call, field) for call in calls]
    missing = sum(value is None for value in values)
    if not calls or missing:
        return Measure.unavailable(
            f"token usage missing from {missing} of {len(calls)} calls"
        )
    return Measure.measured(sum(value for value in values if value is not None))


def model_split_result(
    method: str,
    split: str,
    cases: tuple[EvalCase, ...],
    predictions: list[Prediction],
    answers: dict[tuple[str, str], dict],
    calls: list[ModelCallResult],
    pricing: ModelPricing | None,
    flags: tuple[str, ...],
) -> MethodSplitResult:
    """Metrics for one model-run method, measured or explicitly unavailable."""
    metrics = route_metrics(cases, predictions, answers)
    errors = [
        f"{case.case_id}: {call.error}"
        for case, call in zip(cases, calls)
        if call.error is not None
    ]
    latencies = [call.latency_ms for call in calls]
    prompt_tokens = _token_total(calls, "prompt_tokens")
    completion_tokens = _token_total(calls, "completion_tokens")
    total_tokens = _token_total(calls, "total_tokens")
    if pricing is None:
        cost = Measure.unavailable(
            "price per token not configured; set both "
            "KINRECALL_FIREWORKS_INPUT_USD_PER_MTOK and "
            "KINRECALL_FIREWORKS_OUTPUT_USD_PER_MTOK"
        )
    elif prompt_tokens.value is None or completion_tokens.value is None:
        cost = Measure.unavailable("token usage missing")
    else:
        amount = pricing.cost_usd(
            int(prompt_tokens.value), int(completion_tokens.value)
        )
        cost = (
            Measure.measured(amount)
            if amount is not None
            else Measure.unavailable("token usage missing")
        )
    return MethodSplitResult(
        method=method,
        split=split,
        available=True,
        decisions=metrics["decisions"],
        correct=metrics["correct"],
        tp=metrics["tp"],
        fp=metrics["fp"],
        fn=metrics["fn"],
        precision=metrics["precision"],
        recall=metrics["recall"],
        errors=len(errors),
        error_details=tuple(errors),
        flags=flags,
        latency_samples=len(latencies),
        latency_median_ms=Measure.measured(statistics.median(latencies)),
        latency_max_ms=Measure.measured(max(latencies)),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        cost_usd=cost,
    )


def _model_result(
    split: str,
    cases: tuple[EvalCase, ...],
    predictions: list[Prediction],
    answers: dict[tuple[str, str], dict],
    calls: list[ModelCallResult],
    pricing: ModelPricing | None,
    flags: tuple[str, ...],
) -> MethodSplitResult:
    return model_split_result(
        "model", split, cases, predictions, answers, calls, pricing, flags
    )


def _unavailable_result(method: str, split: str, reason: str) -> MethodSplitResult:
    return MethodSplitResult(
        method=method,
        split=split,
        available=False,
        unavailable_reason=reason,
        latency_median_ms=Measure.unavailable(reason),
        latency_max_ms=Measure.unavailable(reason),
        prompt_tokens=Measure.unavailable(reason),
        completion_tokens=Measure.unavailable(reason),
        total_tokens=Measure.unavailable(reason),
        cost_usd=Measure.unavailable(reason),
    )


def split_info(
    splits: dict[str, SplitData], rerun: bool = False
) -> tuple[SplitInfo, ...]:
    infos = []
    for name in SPLITS:
        data = splits[name]
        provenance = split_provenance(name, rerun)
        infos.append(
            SplitInfo(
                name=name,
                label=provenance["label"],
                runs=len(data.cases),
                families=len({case.family_id for case in data.cases}),
                decisions=sum(len(case.relatives) for case in data.cases),
                provenance=provenance["provenance"],
                fresh_holdout=provenance["fresh_holdout"],
                flags=provenance["flags"],
                note=provenance["note"],
            )
        )
    return tuple(infos)


def paired_report(
    splits: dict[str, SplitData],
    predictions: dict[str, dict[str, list[Prediction]]],
) -> None:
    """Print each paired change with every system's answers side by side."""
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
                answers_for = []
                for method in METHOD_KEYS:
                    row = next(
                        (
                            row
                            for row in predictions[split_name].get(method, [])
                            if (row.case_id, row.person_id) == key
                        ),
                        None,
                    )
                    answers_for.append(
                        f"{method}={row.route if row is not None else 'unavailable'}"
                    )
                print(
                    f"    {relative.person_id}: gold={gold} "
                    + " ".join(answers_for)
                )


def build_paired(
    splits: dict[str, SplitData],
    predictions: dict[str, dict[str, list[Prediction]]],
    answers_by_split: dict[str, dict[tuple[str, str], dict]],
) -> tuple[PairedChange, ...]:
    cases_by_id = {
        case.case_id: (name, case)
        for name in SPLITS
        for case in splits[name].cases
    }
    changes = []
    for left, right in PAIRED_CASES:
        split_name, left_case = cases_by_id[left]
        _, right_case = cases_by_id[right]
        answers = answers_by_split[split_name]
        cases = []
        for case in (left_case, right_case):
            routes = []
            for relative in case.relatives:
                key = (case.case_id, relative.person_id)
                predicted: dict[str, str | None] = {}
                for method in METHOD_KEYS:
                    row = next(
                        (
                            row
                            for row in predictions[split_name].get(method, [])
                            if (row.case_id, row.person_id) == key
                        ),
                        None,
                    )
                    predicted[method] = row.route if row is not None else None
                routes.append(
                    PairedCaseRoute(
                        person_id=relative.person_id,
                        gold=answers[key]["route"],
                        predictions=predicted,
                    )
                )
            cases.append(
                PairedCase(
                    case_id=case.case_id,
                    amendment_text=case.amendment.text,
                    routes=tuple(routes),
                )
            )
        changes.append(
            PairedChange(
                left=left,
                right=right,
                family_id=left_case.family_id,
                split=split_name,
                cases=tuple(cases),
            )
        )
    return tuple(changes)


def build_failures(
    splits: dict[str, SplitData],
    predictions: dict[str, dict[str, list[Prediction]]],
    answers_by_split: dict[str, dict[tuple[str, str], dict]],
    model_errors: dict[str, dict[str, str | None]],
) -> tuple[tuple[FailureCase, ...], tuple[Failure, ...]]:
    """Every decision where any available method missed or a call errored."""
    failure_cases: list[FailureCase] = []
    failures: list[Failure] = []
    for name in SPLITS:
        data = splits[name]
        answers = answers_by_split[name]
        by_method = {
            method: {
                (row.case_id, row.person_id): row
                for row in predictions[name].get(method, [])
            }
            for method in METHOD_KEYS
        }
        for case in data.cases:
            case_has_failure = False
            for relative in case.relatives:
                key = (case.case_id, relative.person_id)
                gold = answers[key]["route"]
                routes: dict[str, str | None] = {}
                evidence: dict[str, tuple[str, ...]] = {}
                errors: dict[str, str | None] = {}
                failed = False
                for method in METHOD_KEYS:
                    row = by_method[method].get(key)
                    routes[method] = row.route if row is not None else None
                    evidence[method] = tuple(row.evidence) if row is not None else ()
                    error = (
                        model_errors.get(name, {}).get(case.case_id)
                        if method == "model"
                        else None
                    )
                    errors[method] = error
                    if row is not None and row.route != gold:
                        failed = True
                    if error is not None:
                        failed = True
                if not failed:
                    continue
                case_has_failure = True
                failures.append(
                    Failure(
                        split=name,
                        case_id=case.case_id,
                        person_id=relative.person_id,
                        gold_route=gold,
                        predictions=routes,
                        evidence=evidence,
                        errors=errors,
                    )
                )
            if not case_has_failure:
                continue
            documents = sorted(
                case.documents, key=lambda doc: (doc.date, doc.doc_id)
            )
            failure_cases.append(
                FailureCase(
                    case_id=case.case_id,
                    split=name,
                    family_id=case.family_id,
                    index_person=case.index_person,
                    relatives=tuple(
                        relative.person_id for relative in case.relatives
                    ),
                    amendment_text=case.amendment.text,
                    documents=tuple(
                        FailureDocument(
                            doc_id=document.doc_id,
                            person_id=document.person_id,
                            date=document.date.isoformat(),
                            kind=document.kind,
                            text=document.text,
                        )
                        for document in documents
                    ),
                )
            )
    return tuple(failure_cases), tuple(failures)


def score_file(eval_dir: Path, split: str, filename: str) -> int:
    return subprocess.run(
        [sys.executable, "score.py", split, filename],
        cwd=eval_dir,
        check=False,
    ).returncode


def pricing_from_settings(settings: Settings) -> ModelPricing | None:
    """Return the configured price pair, or None when either side is unset."""
    input_price = settings.fireworks_input_usd_per_mtok
    output_price = settings.fireworks_output_usd_per_mtok
    if input_price is None or output_price is None:
        return None
    return ModelPricing(input_price, output_price)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare KinRecall, keyword search and a single model call."
    )
    parser.add_argument("--eval-dir", type=Path, default=None)
    parser.add_argument("--unseen-dir", type=Path, default=None)
    parser.add_argument("--fresh-dir", type=Path, default=None)
    parser.add_argument("--fresh2-dir", type=Path, default=None)
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Where to write the compact evaluation report JSON.",
    )
    parser.add_argument(
        "--skip-model",
        action="store_true",
        help="Do not call the model comparator even when an API key is set.",
    )
    parser.add_argument(
        "--rerun",
        action="store_true",
        help="Mark the unseen-3 split as a repeat run, not a fresh holdout.",
    )
    args = parser.parse_args(argv)

    root = default_root()
    eval_dir = args.eval_dir or root / "eval"
    unseen_dir = args.unseen_dir or root / "eval-unseen"
    fresh_dir = args.fresh_dir or root / "eval-unseen-2"
    fresh2_dir = args.fresh2_dir or root / "eval-unseen-3"
    splits = load_splits(eval_dir, unseen_dir, fresh_dir, fresh2_dir)
    settings = Settings()

    model: RouteModel | None = None
    model_reason: str | None = NO_MODEL_KEY
    if not args.skip_model and settings.fireworks_api_key:
        model = FireworksRouteModel(
            api_key=settings.fireworks_api_key,
            model=settings.fireworks_model,
            reasoning_effort=settings.fireworks_reasoning_effort,
            prompt_variant=settings.fireworks_prompt_variant,
        )
        model_reason = None
    elif args.skip_model:
        model_reason = "model comparator skipped with --skip-model"

    predictions: dict[str, dict[str, list[Prediction]]] = {}
    model_calls: dict[str, list[ModelCallResult]] = {}
    latency_by_split: dict[str, dict[str, object]] = {}
    for name in SPLITS:
        data = splits[name]
        kinrecall = [row for case in data.cases for row in predict_case(case)]
        keyword = [
            row for case in data.cases for row in keyword_predictions(case)
        ]
        predictions[name] = {"kinrecall": kinrecall, "keyword": keyword, "model": []}
        kin_name = f"{data.file_prefix}_predictions.jsonl"
        keyword_name = f"keyword_{data.file_prefix}_predictions.jsonl"
        write_predictions(data.eval_dir / kin_name, kinrecall)
        write_predictions(data.eval_dir / keyword_name, keyword)

        if model is not None:
            calls = [model.route(case) for case in data.cases]
            model_calls[name] = calls
            model_rows = [row for call in calls for row in call.predictions]
            predictions[name]["model"] = model_rows
            model_name = f"model_{data.file_prefix}_predictions.jsonl"
            write_predictions(data.eval_dir / model_name, model_rows)

        answers = read_answers(data.eval_dir, data.scorer_split)
        print(f"\n=== {name} ({len(data.cases)} runs) ===")
        for system, rows in (
            ("kinrecall", kinrecall),
            ("keyword", keyword),
            ("model", predictions[name]["model"]),
        ):
            if system == "model" and model is None:
                print(f"model metrics: unavailable ({model_reason})")
                continue
            metrics = route_metrics(data.cases, rows, answers)
            print(f"{system} metrics: {metrics}")
        score_file(data.eval_dir, data.scorer_split, kin_name)
        score_file(data.eval_dir, data.scorer_split, keyword_name)
        if model is not None:
            score_file(
                data.eval_dir,
                data.scorer_split,
                f"model_{data.file_prefix}_predictions.jsonl",
            )
        latency_by_split[name] = latency_probe(data.cases)

    all_cases = [case for name in SPLITS for case in splits[name].cases]
    print("\n=== duplicate task probe (all splits) ===")
    print(duplicate_task_probe(tuple(all_cases)))
    for name in SPLITS:
        print(f"\n=== latency ({name}) ===")
        print(latency_by_split[name])
    print("\n=== cross-family disclosures ===")
    for name in SPLITS:
        for system in METHOD_KEYS:
            if system == "model" and model is None:
                continue
            print(
                f"{name}/{system}: "
                f"{cross_family_counts(all_cases, predictions[name][system])}"
            )
    paired_report(splits, predictions)

    answers_by_split = {
        name: read_answers(data.eval_dir, data.scorer_split)
        for name, data in splits.items()
    }
    pricing = pricing_from_settings(settings)
    results: list[MethodSplitResult] = []
    for name in SPLITS:
        data = splits[name]
        answers = answers_by_split[name]
        latency = latency_by_split[name]
        flags = split_provenance(name, args.rerun)["flags"]
        results.append(
            _offline_result(
                "kinrecall",
                name,
                data.cases,
                predictions[name]["kinrecall"],
                answers,
                latency["kinrecall_upload_to_preview"],
                flags,
            )
        )
        results.append(
            _offline_result(
                "keyword",
                name,
                data.cases,
                predictions[name]["keyword"],
                answers,
                latency["keyword_search"],
                flags,
            )
        )
        if model is not None:
            results.append(
                _model_result(
                    name,
                    data.cases,
                    predictions[name]["model"],
                    answers,
                    model_calls[name],
                    pricing,
                    flags,
                )
            )
        else:
            results.append(
                _unavailable_result("model", name, model_reason or NO_MODEL_KEY)
            )

    model_errors: dict[str, dict[str, str | None]] = {}
    if model is not None:
        for name in SPLITS:
            model_errors[name] = {
                case.case_id: call.error
                for case, call in zip(splits[name].cases, model_calls[name])
            }
    failure_cases, failures = build_failures(
        splits, predictions, answers_by_split, model_errors
    )
    model_settings = [
        "temperature=0",
        "response_format=json_schema",
        f"prompt_variant={settings.fireworks_prompt_variant}",
    ]
    if settings.fireworks_reasoning_effort is not None:
        model_settings.append(
            f"reasoning_effort={settings.fireworks_reasoning_effort}"
        )
    report = EvaluationReport(
        notice=REPORT_NOTICE,
        model_name=settings.fireworks_model if model is not None else None,
        model_settings=tuple(model_settings) if model is not None else (),
        methods=METHODS,
        splits=split_info(splits, rerun=args.rerun),
        results=tuple(results),
        paired=build_paired(splits, predictions, answers_by_split),
        failure_cases=failure_cases,
        failures=failures,
    )
    report_path = args.report or settings.eval_report_path
    write_report(report_path, report)
    print(f"\n=== evaluation report ===")
    print(f"wrote {report_path}")
    print(
        f"model comparator: {settings.fireworks_model}"
        if model is not None
        else f"model comparator: unavailable ({model_reason})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
