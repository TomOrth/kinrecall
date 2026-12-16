"""Offline tests for the CLI entry points: seed and the eval commands.

Every test copies the archive it reads into `tmp_path`, so a run never writes
predictions or reports into the repository.
"""

import json
import shutil
from pathlib import Path

import pytest

from app.eval import benchmark, clinvar, clinvar_expand, compare, model_bakeoff
from app.eval.benchmark import NO_ROUTE_FALLBACK, Prediction
from app.eval.model import ModelCallResult
from app.eval.report import read_report
from app.storage import seed

ROOT = Path(__file__).resolve().parents[2]


def copy_archive(name: str, tmp_path: Path) -> Path:
    """Copy one repo eval archive into a temporary directory."""
    target = tmp_path / name
    shutil.copytree(ROOT / name, target)
    return target


def test_the_seed_command_creates_and_resets_the_demo_history(tmp_path: Path):
    database = tmp_path / "seed.db"

    assert seed.main(["--database", str(database)]) == 0
    assert database.is_file()
    assert seed.main(["--database", str(database), "--reset"]) == 0


def test_the_benchmark_command_writes_predictions_and_scores_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("KINRECALL_FIREWORKS_API_KEY", raising=False)
    eval_dir = copy_archive("eval", tmp_path)
    output = tmp_path / "predictions-dev.jsonl"

    code = benchmark.main(
        [
            "--eval-dir",
            str(eval_dir),
            "--split",
            "dev",
            "--output",
            str(output),
            "--score",
        ]
    )

    assert code == 0
    rows = [json.loads(line) for line in output.read_text().splitlines()]
    assert rows, "the dev split must produce predictions"
    assert {row["route"] for row in rows} <= {
        "review_discharge",
        "reconcile_active",
        "missing_evidence",
        "manual_review",
        "outside_trigger",
    }


def test_the_compare_command_writes_the_report_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("KINRECALL_FIREWORKS_API_KEY", raising=False)
    report_path = tmp_path / "eval-report.json"

    code = compare.main(
        [
            "--eval-dir",
            str(copy_archive("eval", tmp_path)),
            "--unseen-dir",
            str(copy_archive("eval-unseen", tmp_path)),
            "--fresh-dir",
            str(copy_archive("eval-unseen-2", tmp_path)),
            "--fresh2-dir",
            str(copy_archive("eval-unseen-3", tmp_path)),
            "--report",
            str(report_path),
            "--skip-model",
        ]
    )

    assert code == 0
    report = read_report(report_path)
    assert report.model_name is None
    assert any(
        result.available for result in report.results if result.method == "kinrecall"
    )
    model_results = [result for result in report.results if result.method == "model"]
    assert model_results and all(not result.available for result in model_results)


def test_the_bakeoff_command_refuses_without_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("KINRECALL_FIREWORKS_API_KEY", raising=False)
    output = tmp_path / "bakeoff.json"

    with pytest.raises(SystemExit) as stopped:
        model_bakeoff.main(
            ["--eval-dir", str(copy_archive("eval", tmp_path)), "--output", str(output)]
        )

    assert stopped.value.code == 2
    assert not output.exists()


class StubRouteModel:
    """An offline stand-in for the model comparator: one fallback route per child."""

    name = "stub"

    def __init__(self, **_: object) -> None:
        pass

    def route(self, case) -> ModelCallResult:
        """Return the catch-all fallback row for every child of a case."""
        return ModelCallResult(
            predictions=tuple(
                Prediction(
                    case_id=case.case_id,
                    person_id=relative.person_id,
                    route=NO_ROUTE_FALLBACK,
                    evidence=[],
                )
                for relative in case.relatives
            ),
            error=None,
            latency_ms=1.0,
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
        )


def test_the_bakeoff_command_runs_the_grid_and_writes_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("KINRECALL_FIREWORKS_API_KEY", "test-key")
    monkeypatch.setattr(model_bakeoff, "FireworksRouteModel", StubRouteModel)
    output = tmp_path / "bakeoff.json"

    code = model_bakeoff.main(
        ["--eval-dir", str(copy_archive("eval", tmp_path)), "--output", str(output)]
    )

    assert code == 0
    report = model_bakeoff.BakeoffReport.model_validate_json(output.read_text())
    assert [variant.variant for variant in report.variants] == [
        "control",
        "grouped",
        "control-default",
        "grouped-default",
    ]
    assert report.chosen_variant == "control"
    assert report.adopted is False


def test_the_clinvar_pilot_command_renders_and_runs(tmp_path: Path):
    pilot_dir = copy_archive("eval-clinvar-pilot", tmp_path)

    code = clinvar.main(["--pilot-dir", str(pilot_dir), "--write", "--run"])

    assert code == 0
    assert (pilot_dir / "inputs" / "dev.jsonl").is_file()
    assert (pilot_dir / "inputs" / "challenge.jsonl").is_file()


def test_the_expanded_clinvar_command_builds_and_runs(tmp_path: Path):
    expanded_dir = copy_archive("eval-clinvar-expanded", tmp_path)

    code = clinvar_expand.main(
        ["--expanded-dir", str(expanded_dir), "--write", "--run"]
    )

    assert code == 0
    assert (expanded_dir / "facts.json").is_file()
    assert (expanded_dir / "inputs" / "dev.jsonl").is_file()
