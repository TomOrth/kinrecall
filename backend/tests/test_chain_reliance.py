"""A discharge may rest on a result in an earlier document of the chain.

The extraction adapter joins a deictic reason to the sentence before it inside
one document. These tests drive the route engine through the public benchmark
predictor, so the chain, not the document, is what joins a discharge such as
"In view of that result" to the result it points at.
"""

from app.eval.archive import EvalCase
from app.eval.benchmark import predict_case

REPORT = {
    "doc_id": "D1",
    "person_id": "PI",
    "date": "2019-01-01",
    "kind": "report",
    "text": "HCM. Single familial finding MYBPC3 MOCK-7001 classified as likely pathogenic.",
}
AMENDMENT = {
    "doc_id": "D2",
    "person_id": "PI",
    "date": "2026-01-01",
    "kind": "amendment",
    "text": "We revise report D1. MYBPC3 MOCK-7001 changed from likely pathogenic to uncertain significance.",
}


def make_case(
    *child_documents: dict,
    case_id: str = "T1",
    children: tuple[str, ...] = ("P1",),
) -> EvalCase:
    """Build a minimal eval case with one index report and child records."""
    return EvalCase.model_validate(
        {
            "case_id": case_id,
            "family_id": "FT1",
            "index_person": "PI",
            "relatives": [
                {"person_id": person_id, "relationship": "adult child"}
                for person_id in children
            ],
            "documents": [REPORT, AMENDMENT, *child_documents],
        }
    )


def route_for(case: EvalCase, person_id: str = "P1"):
    """The predicted row for one relative of a case."""
    return next(
        row
        for row in predict_case(case)
        if row.person_id == person_id
    )


def test_a_deictic_discharge_uses_an_earlier_result_in_the_chain():
    case = make_case(
        {
            "doc_id": "D3",
            "person_id": "P1",
            "date": "2020-01-01",
            "kind": "record",
            "text": "Targeted analysis showed MYBPC3 MOCK-7001 was not inherited.",
        },
        {
            "doc_id": "D4",
            "person_id": "P1",
            "date": "2022-01-01",
            "kind": "record",
            "text": "In view of that result, routine HCM screening was stopped.",
        },
    )

    prediction = route_for(case)

    assert prediction.route == "review_discharge"
    assert prediction.evidence == ["D1", "D3", "D4", "D2"]


def test_a_deictic_discharge_with_no_earlier_result_is_missing_evidence():
    case = make_case(
        {
            "doc_id": "D4",
            "person_id": "P1",
            "date": "2022-01-01",
            "kind": "record",
            "text": "In view of that result, routine HCM screening was stopped.",
        }
    )

    prediction = route_for(case)

    assert prediction.route == "missing_evidence"


def test_a_deictic_discharge_ignores_a_result_for_another_finding():
    case = make_case(
        {
            "doc_id": "D3",
            "person_id": "P1",
            "date": "2020-01-01",
            "kind": "record",
            "text": "Targeted MYBPC3 MOCK-9999 was not inherited.",
        },
        {
            "doc_id": "D4",
            "person_id": "P1",
            "date": "2022-01-01",
            "kind": "record",
            "text": "In view of that result, routine HCM screening was stopped.",
        },
    )

    prediction = route_for(case)

    assert prediction.route == "missing_evidence"


def test_a_deictic_discharge_ignores_a_result_dated_after_it():
    case = make_case(
        {
            "doc_id": "D4",
            "person_id": "P1",
            "date": "2022-01-01",
            "kind": "record",
            "text": "In view of that result, routine HCM screening was stopped.",
        },
        {
            "doc_id": "D3",
            "person_id": "P1",
            "date": "2023-01-01",
            "kind": "record",
            "text": "Targeted analysis showed MYBPC3 MOCK-7001 was not inherited.",
        },
    )

    prediction = route_for(case)

    assert prediction.route == "missing_evidence"


def test_a_siblings_result_never_backs_a_deictic_discharge():
    case = make_case(
        {
            "doc_id": "D4",
            "person_id": "P1",
            "date": "2022-01-01",
            "kind": "record",
            "text": "In view of that result, routine HCM screening was stopped.",
        },
        {
            "doc_id": "D5",
            "person_id": "P2",
            "date": "2020-01-01",
            "kind": "record",
            "text": "Targeted analysis showed MYBPC3 MOCK-7001 was not inherited.",
        },
        children=("P1", "P2"),
    )

    first = route_for(case, "P1")
    second = route_for(case, "P2")

    assert first.route == "missing_evidence"
    assert "D5" not in first.evidence, "a sibling's result backed this discharge"
    assert second.route != "review_discharge"


def test_a_withdrawn_result_outranks_the_discharge_it_explains():
    case = make_case(
        {
            "doc_id": "D3",
            "person_id": "P1",
            "date": "2020-01-01",
            "kind": "record",
            "text": "Targeted analysis showed MYBPC3 MOCK-7001 was not inherited.",
        },
        {
            "doc_id": "D5",
            "person_id": "P1",
            "date": "2021-01-01",
            "kind": "record",
            "text": "Correction from the lab. Treat the D3 result as withdrawn.",
        },
        {
            "doc_id": "D4",
            "person_id": "P1",
            "date": "2022-01-01",
            "kind": "record",
            "text": "In view of that result, routine HCM screening was stopped.",
        },
    )

    prediction = route_for(case)

    assert prediction.route == "manual_review"


def test_a_discharge_that_names_no_reason_still_states_no_reliance():
    """An earlier negative alone must not turn an unexplained discharge into a review."""
    case = make_case(
        {
            "doc_id": "D3",
            "person_id": "P1",
            "date": "2020-01-01",
            "kind": "record",
            "text": "No MYBPC3 MOCK-7001 detected.",
        },
        {
            "doc_id": "D4",
            "person_id": "P1",
            "date": "2022-01-01",
            "kind": "record",
            "text": "HCM surveillance ended. No reason documented.",
        },
    )

    prediction = route_for(case)

    assert prediction.route == "missing_evidence"


def test_a_fallback_cites_the_relatives_own_records_and_the_amendment():
    case = make_case(
        {
            "doc_id": "D6",
            "person_id": "P1",
            "date": "2020-01-01",
            "kind": "record",
            "text": "Echo normal. No molecular test available.",
        },
        {
            "doc_id": "D7",
            "person_id": "P2",
            "date": "2020-01-01",
            "kind": "record",
            "text": "Echo normal. No molecular test available.",
        },
        children=("P1", "P2"),
    )

    prediction = route_for(case, "P1")

    assert prediction.route == "missing_evidence"
    assert prediction.evidence == ["D6", "D2"]
    assert "D7" not in prediction.evidence
