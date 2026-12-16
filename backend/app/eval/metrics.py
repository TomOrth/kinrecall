"""Operational measurements for the comparison runner.

Route accuracy, invalid or cross-family citations, duplicate-task replay and
latency probes live here so `eval_compare` stays focused on report assembly.
"""

import statistics
import time

from sqlmodel import select

from app.core.access import resolve_scope
from app.core.review import assign_review, preview_amendment
from app.eval.archive import EvalCase
from app.eval.benchmark import Prediction, load_case
from app.eval.extraction import EvalExtractor
from app.eval.keyword import keyword_predictions
from app.storage import db, models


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
        session = db.open_memory()
        try:
            load_case(session, case)
            scope = resolve_scope(session, family_id=case.family_id)
            preview = preview_amendment(
                scope,
                amendment_id=case.amendment.doc_id,
                extractor=EvalExtractor(),
            )
            if preview.gate is None or preview.gate.status != "qualifies":
                continue
            qualifying_cases += 1
            for review in preview.reviews:
                routed_reviews += 1
                first = assign_review(
                    scope,
                    amendment_id=case.amendment.doc_id,
                    person_id=review.person_id,
                    review_type=review.route,
                    owner="eval-owner",
                    reviewer="eval-reviewer",
                    decision="assign",
                    extractor=EvalExtractor(),
                )
                second = assign_review(
                    scope,
                    amendment_id=case.amendment.doc_id,
                    person_id=review.person_id,
                    review_type=review.route,
                    owner="eval-owner",
                    reviewer="eval-reviewer",
                    decision="assign",
                    extractor=EvalExtractor(),
                )
                current_rows = len(
                    session.exec(
                        select(models.ReviewTask).where(
                            models.ReviewTask.family_id == case.family_id,
                            models.ReviewTask.amendment_id == case.amendment.doc_id,
                            models.ReviewTask.person_id == review.person_id,
                            models.ReviewTask.review_type == review.route,
                            models.ReviewTask.superseded_at.is_(None),
                        )
                    ).all()
                )
                if first != second or current_rows != 1:
                    duplicates += 1
        finally:
            session.close()
    return {
        "qualifying_cases": qualifying_cases,
        "routed_reviews": routed_reviews,
        "duplicates": duplicates,
    }


def latency_probe(cases: tuple[EvalCase, ...], repeats: int = 5) -> dict[str, object]:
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
        """Summarize one latency sample list for the report.

        Args:
            samples: Latency measurements in milliseconds.

        Returns:
            Sample count, median and maximum in milliseconds.
        """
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
    """Time one in-memory load plus amendment preview for a case.

    Args:
        case: The eval case to replay.

    Returns:
        Elapsed milliseconds for the load and preview.
    """
    start = time.perf_counter_ns()
    session = db.open_memory()
    try:
        load_case(session, case)
        preview_amendment(
            resolve_scope(session, family_id=case.family_id),
            amendment_id=case.amendment.doc_id,
            extractor=EvalExtractor(),
        )
    finally:
        session.close()
    return (time.perf_counter_ns() - start) / 1_000_000
