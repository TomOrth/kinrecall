"""The dev-only 2x2 bakeoff, driven by fake models."""

import pytest

from app.eval.archive import EvalCase
from app.eval.benchmark import Prediction
from app.eval.model import ModelCallResult
from app.eval.model_bakeoff import (
    VARIANTS,
    BakeoffVariant,
    build_variants,
    choose_variant,
    collect_calls,
)
from app.eval.report import Measure, MethodSplitResult

CASE = EvalCase.model_validate(
    {
        "case_id": "T1",
        "family_id": "FT1",
        "index_person": "PI",
        "relatives": [
            {"person_id": "P1", "relationship": "adult child"},
            {"person_id": "P2", "relationship": "adult child"},
        ],
        "documents": [
            {
                "doc_id": "D1",
                "person_id": "PI",
                "date": "2019-01-01",
                "kind": "report",
                "text": "Single familial finding MYBPC3 MOCK-6001 classified as likely pathogenic.",
            },
            {
                "doc_id": "D2",
                "person_id": "PI",
                "date": "2026-01-01",
                "kind": "amendment",
                "text": "We revise report D1. MYBPC3 MOCK-6001 changed from likely pathogenic to uncertain significance.",
            },
            {
                "doc_id": "D3",
                "person_id": "P1",
                "date": "2020-01-01",
                "kind": "record",
                "text": "MYBPC3 MOCK-6001 was not detected. Routine HCM screening ended on that basis.",
            },
            {
                "doc_id": "D4",
                "person_id": "P2",
                "date": "2020-01-01",
                "kind": "record",
                "text": "Echocardiogram normal. No molecular test available.",
            },
        ],
    }
)

ANSWERS = {
    ("T1", "P1"): {"route": "review_discharge"},
    ("T1", "P2"): {"route": "missing_evidence"},
}


class FakeModel:
    """Route model stub that returns fixed routes per person and records calls."""

    def __init__(self, routes: dict[str, str], error: str | None = None) -> None:
        self.name = "fake"
        self.routes = routes
        self.error = error
        self.seen: list[str] = []

    def route(self, case: EvalCase) -> ModelCallResult:
        """Return one prediction per relative from the fixed route map."""
        self.seen.append(case.case_id)
        predictions = tuple(
            Prediction(
                case_id=case.case_id,
                person_id=relative.person_id,
                route=self.routes.get(relative.person_id, "missing_evidence"),
                evidence=[],
            )
            for relative in case.relatives
        )
        return ModelCallResult(
            predictions=predictions,
            error=self.error,
            latency_ms=10.0,
            prompt_tokens=100,
            completion_tokens=20,
            total_tokens=120,
        )


def models(routes_by_variant: dict[str, dict[str, str]]) -> dict[str, FakeModel]:
    """One fake model per bakeoff variant, keyed by variant name."""
    return {
        spec.name: FakeModel(routes_by_variant.get(spec.name, {}))
        for spec in VARIANTS
    }


def test_collect_calls_runs_each_variant_once_per_case():
    fake_models = models({})

    calls = collect_calls((CASE,), fake_models)

    assert set(calls) == {spec.name for spec in VARIANTS}
    for spec in VARIANTS:
        assert fake_models[spec.name].seen == ["T1"]
        assert len(calls[spec.name]) == 1


def test_build_variants_and_choose_the_improving_variant():
    fake_models = models(
        {
            "control": {"P1": "missing_evidence", "P2": "missing_evidence"},
            "grouped": {"P1": "review_discharge", "P2": "missing_evidence"},
        }
    )
    calls = collect_calls((CASE,), fake_models)

    variants = build_variants((CASE,), ANSWERS, calls)
    chosen, adopted = choose_variant(variants)

    control = next(item for item in variants if item.variant == "control")
    grouped = next(item for item in variants if item.variant == "grouped")
    assert control.result.correct == 1
    assert grouped.result.correct == 2
    assert chosen == "grouped"
    assert adopted is True


def test_no_improvement_keeps_the_control():
    fake_models = models(
        {
            "control": {"P1": "review_discharge", "P2": "missing_evidence"},
        }
    )
    calls = collect_calls((CASE,), fake_models)

    variants = build_variants((CASE,), ANSWERS, calls)
    chosen, adopted = choose_variant(variants)

    assert chosen == "control"
    assert adopted is False


def test_a_variant_with_a_call_error_is_rejected():
    fake_models = models(
        {
            "control": {"P1": "missing_evidence", "P2": "missing_evidence"},
            "grouped": {"P1": "review_discharge", "P2": "missing_evidence"},
        }
    )
    fake_models["grouped"].error = "HTTPStatusError: 500"
    calls = collect_calls((CASE,), fake_models)

    variants = build_variants((CASE,), ANSWERS, calls)
    chosen, adopted = choose_variant(variants)

    assert chosen == "control"
    assert adopted is False


def test_ties_break_by_recall_then_false_positives_then_tokens():
    def variant(
        name: str, correct: int, tp: int, fp: int, fn: int, tokens: float
    ) -> BakeoffVariant:
        """Build one bakeoff variant with a minimal measured result."""
        return BakeoffVariant(
            variant=name,
            prompt_variant="control",
            reasoning_effort="low",
            result=MethodSplitResult(
                method=name,
                split="dev",
                available=True,
                decisions=2,
                correct=correct,
                tp=tp,
                fp=fp,
                fn=fn,
                precision=1.0,
                recall=round(tp / (tp + fn), 3) if tp + fn else None,
                errors=0,
                error_details=(),
                flags=(),
                latency_samples=2,
                latency_median_ms=Measure.measured(10),
                latency_max_ms=Measure.measured(20),
                prompt_tokens=Measure.measured(1),
                completion_tokens=Measure.measured(1),
                total_tokens=Measure.measured(tokens),
                cost_usd=Measure.unavailable("offline"),
            ),
        )

    variants = [
        variant("control", 1, 0, 0, 1, 10),
        variant("low-tokens", 1, 1, 0, 0, 20),
        variant("few-fp", 1, 1, 0, 0, 10),
    ]

    chosen, adopted = choose_variant(variants)

    assert chosen == "few-fp"
    assert adopted is True
