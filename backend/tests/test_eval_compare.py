"""The comparison runner measures the things issue #11 reports."""

from pathlib import Path

from app.eval_archive import EvalCase, load_split
from app.eval_benchmark import Prediction
from app.eval_compare import (
    cross_family_counts,
    duplicate_task_probe,
    latency_probe,
    load_splits,
    route_metrics,
)

ROOT = Path(__file__).resolve().parents[2]
UNSEEN_DIR = ROOT / "eval-unseen"
FRESH_DIR = ROOT / "eval-unseen-2"


def make_case(case_id: str = "T1", family: str = "FT1", base: int = 1) -> EvalCase:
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


def test_unseen_families_do_not_overlap_the_supplied_archive():
    splits = load_splits(ROOT / "eval", UNSEEN_DIR, FRESH_DIR)
    supplied = {
        case.family_id for case in splits["dev"].cases + splits["challenge"].cases
    }
    unseen = {case.family_id for case in splits["unseen"].cases}
    fresh = {case.family_id for case in splits["fresh"].cases}

    assert not supplied & unseen
    assert not supplied & fresh
    assert not unseen & fresh
