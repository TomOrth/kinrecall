"""Dev-only 2x2 bakeoff for the single model call comparator.

Compares two prompt layouts (control, grouped) against two reasoning settings
(low, model default) on the dev split only. Answers are loaded after every
variant's calls finish, never before and never into a prompt. The runner writes
`docs/issue-14-bakeoff.json` with the metrics and the chosen variant.

Run from `backend/`:

    uv run python -m app.eval.model_bakeoff --split dev
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.config import Settings
from app.eval.archive import EvalCase, load_archive
from app.eval.benchmark import Prediction
from app.eval.compare import model_split_result, pricing_from_settings, read_answers
from app.eval.model import (
    FireworksRouteModel,
    ModelCallResult,
    ModelPricing,
    RouteModel,
)
from app.eval.report import MethodSplitResult

DECISION_RULE = (
    "Pick the variant with the highest dev routes correct. Break ties by "
    "highest prior-discharge recall, then fewest false positives, then fewest "
    "total tokens, then lowest median latency. Reject any variant with a call "
    "error or out-of-scope citation. Adopt only if the winner beats the control "
    "(15/33 routes correct, 0 TP, 3 FP, 8 FN); otherwise keep the control."
)


@dataclass(frozen=True)
class VariantSpec:
    """One cell of the 2x2 bakeoff grid.

    Attributes:
        name: Report key for the variant.
        prompt_variant: Prompt layout, `control` or `grouped`.
        reasoning_effort: Reasoning effort sent to the model, or None for the
            model default.
    """

    name: str
    prompt_variant: str
    reasoning_effort: str | None


#: The 2x2 grid. Model is held fixed by the caller.
VARIANTS = (
    VariantSpec("control", "control", "low"),
    VariantSpec("grouped", "grouped", "low"),
    VariantSpec("control-default", "control", None),
    VariantSpec("grouped-default", "grouped", None),
)


class BakeoffVariant(BaseModel):
    """One bakeoff variant and its scored result on the dev split."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    variant: str
    prompt_variant: str
    reasoning_effort: str | None
    result: MethodSplitResult


class BakeoffReport(BaseModel):
    """The stored bakeoff outcome: every variant, the winner and adoption."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: str
    split: str
    runs: int
    decisions: int
    decision_rule: str
    variants: tuple[BakeoffVariant, ...]
    chosen_variant: str
    adopted: bool
    note: str


def collect_calls(
    cases: tuple[EvalCase, ...], models: dict[str, RouteModel]
) -> dict[str, list[ModelCallResult]]:
    """Run every variant on every case before any answer file is read."""
    return {
        spec.name: [models[spec.name].route(case) for case in cases]
        for spec in VARIANTS
    }


def _rank_key(variant: BakeoffVariant) -> tuple[float, ...]:
    """Sort key implementing the written decision rule's ranking.

    Higher is better: correct routes, prior-discharge recall, then fewer false
    positives, fewer tokens and lower median latency. Unavailable measures sort
    last.

    Args:
        variant: The variant to rank.

    Returns:
        A tuple comparable with `max`.
    """
    result = variant.result
    tokens = (
        result.total_tokens.value
        if result.total_tokens.value is not None
        else float("inf")
    )
    latency = (
        result.latency_median_ms.value
        if result.latency_median_ms.value is not None
        else float("inf")
    )
    recall = result.recall if result.recall is not None else -1.0
    return (
        float(result.correct or 0),
        float(recall),
        -float(result.fp or 0),
        -float(tokens),
        -float(latency),
    )


def _beats_control(candidate: BakeoffVariant, control: BakeoffVariant) -> bool:
    """Whether the candidate strictly beats the control on the decision rule.

    Args:
        candidate: The variant to test.
        control: The baseline variant.

    Returns:
        True when the candidate wins on correct routes, then true positives,
        then fewer false positives.
    """
    c = control.result
    b = candidate.result
    if (b.correct or 0) > (c.correct or 0):
        return True
    if (b.correct or 0) < (c.correct or 0):
        return False
    if (b.tp or 0) != (c.tp or 0):
        return (b.tp or 0) > (c.tp or 0)
    return (b.fp or 0) < (c.fp or 0)


def choose_variant(
    variants: list[BakeoffVariant] | tuple[BakeoffVariant, ...],
) -> tuple[str, bool]:
    """Apply the written decision rule and say whether to adopt the winner."""
    control = next(
        variant for variant in variants if variant.variant == "control"
    )
    eligible = [
        variant
        for variant in variants
        if variant.result.available and (variant.result.errors or 0) == 0
    ]
    if not eligible:
        return "control", False
    best = max(eligible, key=_rank_key)
    if best.variant == "control" or not _beats_control(best, control):
        return "control", False
    return best.variant, True


def build_variants(
    cases: tuple[EvalCase, ...],
    answers: dict[tuple[str, str], dict],
    calls_by_variant: dict[str, list[ModelCallResult]],
    pricing: ModelPricing | None = None,
    split: str = "dev",
) -> list[BakeoffVariant]:
    """Score each variant's collected calls into a report row.

    Args:
        cases: Cases the variants ran on.
        answers: Gold answers keyed by `(case_id, person_id)`.
        calls_by_variant: Model call results keyed by variant name.
        pricing: Optional token prices for the cost measure.
        split: Split name recorded on each result.

    Returns:
        One scored variant per entry in `VARIANTS`.
    """
    variants: list[BakeoffVariant] = []
    for spec in VARIANTS:
        calls = calls_by_variant[spec.name]
        predictions: list[Prediction] = [
            row for call in calls for row in call.predictions
        ]
        result = model_split_result(
            spec.name, split, cases, predictions, answers, calls, pricing, ()
        )
        variants.append(
            BakeoffVariant(
                variant=spec.name,
                prompt_variant=spec.prompt_variant,
                reasoning_effort=spec.reasoning_effort,
                result=result,
            )
        )
    return variants


def write_bakeoff_report(path: Path, report: BakeoffReport) -> None:
    """Write the bakeoff report as indented JSON, creating parent directories.

    Args:
        path: Destination JSON file.
        report: The report to serialize.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """Run the four dev variants, pick a winner and write the report.

    Args:
        argv: Command-line arguments; defaults to `sys.argv[1:]`.

    Returns:
        Process exit code, always 0 on success.
    """
    parser = argparse.ArgumentParser(
        description="Run the dev-only 2x2 bakeoff for the single model call."
    )
    parser.add_argument(
        "--split",
        choices=("dev",),
        default="dev",
        help="The bakeoff only runs on dev.",
    )
    parser.add_argument("--eval-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parents[3]
    eval_dir = args.eval_dir or root / "eval"
    output = args.output or root / "docs" / "issue-14-bakeoff.json"
    settings = Settings()
    if not settings.fireworks_api_key:
        parser.error("KINRECALL_FIREWORKS_API_KEY is not set")

    cases = load_archive(eval_dir).dev
    models: dict[str, RouteModel] = {
        spec.name: FireworksRouteModel(
            api_key=settings.fireworks_api_key,
            model=settings.fireworks_model,
            reasoning_effort=spec.reasoning_effort,
            prompt_variant=spec.prompt_variant,
        )
        for spec in VARIANTS
    }
    calls_by_variant = collect_calls(cases, models)
    answers = read_answers(eval_dir, "dev")
    pricing = pricing_from_settings(settings)
    variants = build_variants(cases, answers, calls_by_variant, pricing)
    chosen, adopted = choose_variant(variants)
    report = BakeoffReport(
        model_name=settings.fireworks_model,
        split="dev",
        runs=len(cases),
        decisions=sum(len(case.relatives) for case in cases),
        decision_rule=DECISION_RULE,
        variants=tuple(variants),
        chosen_variant=chosen,
        adopted=adopted,
        note=(
            "Dev only. Answers were loaded after all variant calls finished. "
            "No challenge, unseen or fresh case was scored."
        ),
    )
    write_bakeoff_report(output, report)

    print(f"model: {report.model_name}")
    print(f"{'variant':<18} {'correct':>8} {'TP/FP/FN':>10} {'errors':>6} "
          f"{'median':>9} {'tokens':>9}")
    for variant in variants:
        result = variant.result
        median = (
            f"{result.latency_median_ms.value:.0f} ms"
            if result.latency_median_ms.value is not None
            else "unavailable"
        )
        tokens = (
            f"{int(result.total_tokens.value)}"
            if result.total_tokens.value is not None
            else "unavailable"
        )
        print(
            f"{variant.variant:<18} "
            f"{(result.correct or 0):>3}/{result.decisions or 0:<4} "
            f"{(result.tp or 0)}/{(result.fp or 0)}/{(result.fn or 0):<4} "
            f"{(result.errors or 0):>6} {median:>9} {tokens:>9}"
        )
    print(f"chosen: {chosen} (adopt={adopted})")
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
