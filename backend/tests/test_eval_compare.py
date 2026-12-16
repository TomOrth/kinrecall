"""The comparison runner measures the things issue #11 reports."""

from pathlib import Path

from app.eval.archive import EvalCase, load_split
from app.eval.benchmark import Prediction
from app.eval.compare import (
    cross_family_counts,
    duplicate_task_probe,
    latency_probe,
    load_splits,
    route_metrics,
)

ROOT = Path(__file__).resolve().parents[2]
UNSEEN_DIR = ROOT / "eval-unseen"
FRESH_DIR = ROOT / "eval-unseen-2"
UNSEEN3_DIR = ROOT / "eval-unseen-3"


def make_case(case_id: str = "T1", family: str = "FT1", base: int = 1) -> EvalCase:
    """Build a two-relative eval case with distinct document IDs."""
    d1, d2, d3, d4 = (f"D{base}{n}" for n in range(1, 5))
    return EvalCase.model_validate(
        {
            "case_id": case_id,
            "family_id": family,
            "index_person": "PI",
            "relatives": [
                {"person_id": "P1", "relationship": "adult child"},
                {"person_id": "P2", "relationship": "adult child"},
            ],
            "documents": [
                {
                    "doc_id": d1,
                    "person_id": "PI",
                    "date": "2019-01-01",
                    "kind": "report",
                    "text": "Single familial finding MYBPC3 MOCK-6001 classified as likely pathogenic.",
                },
                {
                    "doc_id": d2,
                    "person_id": "PI",
                    "date": "2026-01-01",
                    "kind": "amendment",
                    "text": f"We revise report {d1}. MYBPC3 MOCK-6001 changed from likely pathogenic to uncertain significance.",
                },
                {
                    "doc_id": d3,
                    "person_id": "P1",
                    "date": "2020-01-01",
                    "kind": "record",
                    "text": "MYBPC3 MOCK-6001 was not detected. Routine HCM screening ended on that basis.",
                },
                {
                    "doc_id": d4,
                    "person_id": "P2",
                    "date": "2020-01-01",
                    "kind": "record",
                    "text": "Echocardiogram normal. No molecular test available.",
                },
            ],
        }
    )


def test_route_metrics_counts_binary_discharge_and_scope_errors():
    case = make_case()
    answers = {
        ("T1", "P1"): {"route": "review_discharge"},
        ("T1", "P2"): {"route": "missing_evidence"},
    }
    predictions = [
        Prediction(
            case_id="T1", person_id="P1", route="review_discharge", evidence=["D11"]
        ),
        Prediction(
            case_id="T1", person_id="P2", route="review_discharge", evidence=["D14", "D13"]
        ),
    ]

    metrics = route_metrics((case,), predictions, answers)

    assert metrics["correct"] == 1
    assert (metrics["tp"], metrics["fp"], metrics["fn"]) == (1, 1, 0)
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 1.0
    assert metrics["invalid_rows"] == 1
    assert metrics["invalid_ids"] == 1


def test_cross_family_counts_finds_a_citation_from_another_family():
    left = make_case("T1", "FAM1", base=1)
    right = make_case("T2", "FAM2", base=2)
    predictions = [
        Prediction(
            case_id="T1", person_id="P1", route="review_discharge", evidence=["D11", "D21"]
        )
    ]

    counts = cross_family_counts([left, right], predictions)

    assert counts["cross_family_ids"] == 1
    assert counts["affected_predictions"] == 1


def test_duplicate_task_probe_reports_no_duplicate_on_a_routed_review():
    case = make_case()

    result = duplicate_task_probe((case,))

    assert result["qualifying_cases"] == 1
    assert result["routed_reviews"] == 1
    assert result["duplicates"] == 0


def test_latency_probe_returns_one_sample_per_case_and_repeat():
    case = make_case()

    result = latency_probe((case,), repeats=2)

    assert result["cases"] == 1
    assert result["kinrecall_upload_to_preview"]["samples"] == 2
    assert result["keyword_search"]["samples"] == 2


def test_unseen_archive_loads_its_fresh_paraphrase_split():
    cases = load_split(UNSEEN_DIR, "dev")

    assert len(cases) == 4
    assert sum(len(case.relatives) for case in cases) == 12
    assert {case.family_id for case in cases} == {"F90001", "F90002", "F90003"}
    assert len({case.case_id for case in cases}) == 4


def test_fresh_split_loads_four_new_runs():
    cases = load_split(FRESH_DIR, "dev")

    assert len(cases) == 4
    assert sum(len(case.relatives) for case in cases) == 12
    assert {case.family_id for case in cases} == {"F91001", "F91002", "F91003"}
    assert len({case.case_id for case in cases}) == 4


def test_unseen3_split_loads_four_new_runs_over_three_families():
    cases = load_split(UNSEEN3_DIR, "dev")

    assert len(cases) == 4
    assert sum(len(case.relatives) for case in cases) == 12
    assert {case.family_id for case in cases} == {"F92001", "F92002", "F92003"}
    assert len({case.case_id for case in cases}) == 4


def test_unseen_families_do_not_overlap_the_supplied_archive():
    splits = load_splits(ROOT / "eval", UNSEEN_DIR, FRESH_DIR, UNSEEN3_DIR)
    supplied = {
        case.family_id for case in splits["dev"].cases + splits["challenge"].cases
    }
    unseen = {case.family_id for case in splits["unseen"].cases}
    fresh = {case.family_id for case in splits["fresh"].cases}
    unseen3 = {case.family_id for case in splits["unseen-3"].cases}

    assert not supplied & unseen
    assert not supplied & fresh
    assert not supplied & unseen3
    assert not unseen & fresh
    assert not unseen & unseen3
    assert not fresh & unseen3


def test_unavailable_model_row_marks_every_measure_explicitly():
    from app.eval.compare import _unavailable_result

    result = _unavailable_result("model", "dev", "no key")

    assert result.available is False
    assert result.unavailable_reason == "no key"
    for measure in (
        result.latency_median_ms,
        result.latency_max_ms,
        result.prompt_tokens,
        result.completion_tokens,
        result.total_tokens,
        result.cost_usd,
    ):
        assert measure.value is None
        assert measure.reason == "no key"


def test_model_row_counts_errors_and_marks_unconfigured_cost_unavailable():
    from app.eval.benchmark import Prediction
    from app.eval.compare import _model_result
    from app.eval.model import ModelCallResult

    case = make_case()
    answers = {
        ("T1", "P1"): {"route": "review_discharge"},
        ("T1", "P2"): {"route": "missing_evidence"},
    }
    predictions = [
        Prediction(case_id="T1", person_id="P1", route="missing_evidence", evidence=[]),
        Prediction(case_id="T1", person_id="P2", route="missing_evidence", evidence=[]),
    ]
    calls = [
        ModelCallResult(
            predictions=tuple(predictions),
            error="invalid_response: bad reply",
            latency_ms=12.5,
            prompt_tokens=100,
            completion_tokens=20,
            total_tokens=120,
        )
    ]

    result = _model_result("dev", (case,), predictions, answers, calls, None, ())

    assert result.available is True
    assert result.correct == 1
    assert result.errors == 1
    assert "invalid_response" in result.error_details[0]
    assert result.prompt_tokens.value == 100
    assert result.total_tokens.value == 120
    assert result.cost_usd.value is None
    assert "price" in (result.cost_usd.reason or "")
    assert result.latency_median_ms.value == 12.5


def test_split_info_flags_challenge_reuse_and_fresh_repeats():
    from app.eval.compare import split_info

    infos = {info.name: info for info in split_info(load_splits(ROOT / "eval", UNSEEN_DIR, FRESH_DIR))}

    assert infos["dev"].provenance == "iteration"
    assert infos["challenge"].provenance == "reused_after_tuning"
    assert "reused_after_tuning" in infos["challenge"].flags
    assert infos["challenge"].fresh_holdout is False
    assert "reused_after_reading" in infos["unseen"].flags
    assert "repeat_run_not_fresh_holdout" in infos["fresh"].flags
    assert infos["fresh"].fresh_holdout is False
    assert "scored once" in infos["fresh"].note
    assert infos["unseen-3"].fresh_holdout is False
    assert "reused_after_reading" in infos["unseen-3"].flags
    rerun = {info.name: info for info in split_info(load_splits(ROOT / "eval", UNSEEN_DIR, FRESH_DIR, UNSEEN3_DIR), rerun=True)}
    assert rerun["unseen-3"].fresh_holdout is False
    assert "repeat_run_not_fresh_holdout" in rerun["unseen-3"].flags


def test_failures_carry_the_case_documents_for_inspection():
    from app.eval.benchmark import Prediction
    from app.eval.compare import build_failures, load_splits

    loaded = load_splits(ROOT / "eval", UNSEEN_DIR, FRESH_DIR, UNSEEN3_DIR)
    case = make_case()
    splits = {
        name: type(data)(name, data.eval_dir, data.scorer_split, data.file_prefix, ())
        for name, data in loaded.items()
    }
    splits["dev"] = type(loaded["dev"])(
        "dev", loaded["dev"].eval_dir, "dev", "dev", (case,)
    )
    answers = {
        "dev": {
            ("T1", "P1"): {"route": "review_discharge"},
            ("T1", "P2"): {"route": "missing_evidence"},
        },
        "challenge": {},
        "unseen": {},
        "fresh": {},
        "unseen-3": {},
    }
    predictions = {
        "dev": {
            "kinrecall": [
                Prediction(case_id="T1", person_id="P1", route="missing_evidence", evidence=[]),
                Prediction(case_id="T1", person_id="P2", route="missing_evidence", evidence=[]),
            ],
            "keyword": [
                Prediction(case_id="T1", person_id="P1", route="review_discharge", evidence=["D11"]),
                Prediction(case_id="T1", person_id="P2", route="missing_evidence", evidence=[]),
            ],
            "model": [],
        },
        "challenge": {"kinrecall": [], "keyword": [], "model": []},
        "unseen": {"kinrecall": [], "keyword": [], "model": []},
        "fresh": {"kinrecall": [], "keyword": [], "model": []},
        "unseen-3": {"kinrecall": [], "keyword": [], "model": []},
    }

    failure_cases, failures = build_failures(
        splits, predictions, answers, {"dev": {"T1": "call failed"}}
    )

    assert [failure.person_id for failure in failures] == ["P1", "P2"]
    failure = failures[0]
    assert failure.predictions["kinrecall"] == "missing_evidence"
    assert failure.predictions["keyword"] == "review_discharge"
    assert failure.predictions["model"] is None
    assert failure.errors["model"] == "call failed"
    assert len(failure_cases) == 1
    assert failure_cases[0].case_id == "T1"
    assert failure_cases[0].amendment_text.startswith("We revise report")
    assert [doc.doc_id for doc in failure_cases[0].documents] == ["D11", "D13", "D14", "D12"]


def test_offline_result_exposes_operational_counts_and_latency_scope():
    from app.eval.compare import _offline_result

    case = make_case()
    answers = {
        ("T1", "P1"): {"route": "review_discharge"},
        ("T1", "P2"): {"route": "missing_evidence"},
    }
    predictions = [
        Prediction(case_id="T1", person_id="P1", route="review_discharge", evidence=["D11"]),
        Prediction(case_id="T1", person_id="P2", route="missing_evidence", evidence=[]),
    ]
    result = _offline_result(
        "kinrecall",
        "dev",
        (case,),
        predictions,
        answers,
        {"samples": 2, "median_ms": 1.0, "max_ms": 2.0},
        (),
        cross_family={"cross_family_ids": 0, "affected_predictions": 0},
        duplicates={"routed_reviews": 1, "duplicates": 0},
        latency_measure="upload_to_preview",
    )

    assert result.evidence_supplied == 1
    assert result.cited_ids == 1
    assert result.invalid_ids == 0
    assert result.invalid_rows == 0
    assert result.cross_family_ids == 0
    assert result.cross_family_predictions == 0
    assert result.routed_reviews == 1
    assert result.duplicate_tasks == 0
    assert result.latency_measure == "upload_to_preview"


def test_unseen3_is_reused_after_reading_not_a_fresh_holdout():
    from app.eval.compare import split_info

    infos = {
        info.name: info
        for info in split_info(load_splits(ROOT / "eval", UNSEEN_DIR, FRESH_DIR, UNSEEN3_DIR))
    }
    assert infos["unseen-3"].fresh_holdout is False
    assert infos["unseen-3"].provenance == "reused_after_reading"
