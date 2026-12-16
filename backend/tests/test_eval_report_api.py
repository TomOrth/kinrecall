"""The evaluation report endpoint and its stored shape."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.eval.report import (
    EvaluationReport,
    Measure,
    MethodInfo,
    MethodSplitResult,
    SplitInfo,
    write_report,
)
from app.main import create_app


def sample_report() -> EvaluationReport:
    """A small valid evaluation report for the API tests."""
    return EvaluationReport(
        notice="Local synthetic software tests.",
        methods=(
            MethodInfo(key="kinrecall", label="KinRecall workflow", description="Rules."),
            MethodInfo(key="keyword", label="Keyword baseline", description="Search."),
            MethodInfo(key="model", label="Single model call", description="One call."),
        ),
        splits=(
            SplitInfo(
                name="challenge",
                label="Challenge",
                runs=1,
                families=1,
                decisions=1,
                provenance="reused_after_tuning",
                fresh_holdout=False,
                flags=("reused_after_tuning",),
                note="Reused after tuning; not a fresh holdout.",
            ),
        ),
        results=(
            MethodSplitResult(
                method="model",
                split="challenge",
                available=False,
                unavailable_reason="KINRECALL_FIREWORKS_API_KEY is not set",
                latency_median_ms=Measure.unavailable("no key"),
                latency_max_ms=Measure.unavailable("no key"),
                prompt_tokens=Measure.unavailable("no key"),
                completion_tokens=Measure.unavailable("no key"),
                total_tokens=Measure.unavailable("no key"),
                cost_usd=Measure.unavailable("no key"),
            ),
        ),
        paired=(),
        failure_cases=(),
        failures=(),
    )


def test_the_report_endpoint_serves_the_stored_report(tmp_path: Path):
    path = tmp_path / "eval-report.json"
    write_report(path, sample_report())
    settings = Settings(
        database_path=tmp_path / "kinrecall.db", eval_report_path=path
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/eval/report")

    assert response.status_code == 200
    body = response.json()
    assert [method["key"] for method in body["methods"]] == [
        "kinrecall",
        "keyword",
        "model",
    ]
    assert body["splits"][0]["provenance"] == "reused_after_tuning"
    assert body["results"][0]["available"] is False
    assert body["results"][0]["cost_usd"]["reason"] == "no key"


def test_a_missing_report_names_the_command_that_writes_it(tmp_path: Path):
    settings = Settings(
        database_path=tmp_path / "kinrecall.db",
        eval_report_path=tmp_path / "missing.json",
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/eval/report")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert "app.eval.compare" in response.json()["detail"]


def test_a_malformed_report_is_refused_at_the_boundary(tmp_path: Path):
    path = tmp_path / "eval-report.json"
    path.write_text("{not json", encoding="utf-8")
    settings = Settings(
        database_path=tmp_path / "kinrecall.db", eval_report_path=path
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/eval/report")

    assert response.status_code == 503
    assert response.json()["code"] == "invalid_report"


def test_a_measure_needs_a_value_or_an_unavailable_reason():
    with pytest.raises(ValueError):
        Measure()
    with pytest.raises(ValueError):
        Measure(value=1.0, reason="both")
