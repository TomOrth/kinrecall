"""The keyword baseline reads authorized records only and emits archive rows."""

from app.eval_archive import EvalCase, load_archive
from app.eval_keyword import keyword_hit, keyword_predictions

from tests.test_eval_benchmark import EVAL_DIR, ARCHIVE

CASE = EvalCase.model_validate(
    {
        "case_id": "T1",
        "family_id": "FT1",
        "index_person": "PI",
        "relatives": [
            {"person_id": "P1", "relationship": "adult child"},
            {"person_id": "P2", "relationship": "adult child"},
            {"person_id": "P3", "relationship": "adult child"},
        ],
        "documents": [
            {
                "doc_id": "D1",
                "person_id": "PI",
                "date": "2019-01-01",
                "kind": "report",
                "text": "Single familial finding MYBPC3 MOCK-5001 classified as likely pathogenic.",
            },
            {
                "doc_id": "D2",
                "person_id": "P1",
                "date": "2020-01-01",
                "kind": "record",
                "text": "MYBPC3 MOCK-5001 was negative.",
            },
            {
                "doc_id": "D3",
                "person_id": "P2",
                "date": "2020-01-01",
                "kind": "record",
                "text": "MYBPC3 MOCK-5001 was absent.",
            },
            {
                "doc_id": "D4",
                "person_id": "P3",
                "date": "2020-01-01",
                "kind": "record",
                "text": "The familial result was negative.",
            },
        ],
    }
)


def test_flags_child_when_authorized_records_hold_variant_and_negative():
    hit, matched = keyword_hit(CASE, "P1")

    assert hit is True
    assert matched == ["D1", "D2"]


def test_absent_does_not_count_as_the_literal_negative():
    hit, matched = keyword_hit(CASE, "P2")

    assert hit is False
    assert matched == ["D1", "D3"]


def test_another_childs_negative_is_outside_this_childs_scope():
    p2_hit, _ = keyword_hit(CASE, "P2")
    p3_hit, p3_matched = keyword_hit(CASE, "P3")

    assert p2_hit is False
    assert p3_hit is True
    assert p3_matched == ["D1", "D4"]


def test_predictions_cover_children_only_and_cite_in_scope_documents():
    predictions = keyword_predictions(CASE)

    assert [row.person_id for row in predictions] == ["P1", "P2", "P3"]
    assert [row.route for row in predictions] == [
        "review_discharge",
        "missing_evidence",
        "review_discharge",
    ]
    assert predictions[0].evidence == ["D1", "D2"]
    assert predictions[1].evidence == []
    assert predictions[2].evidence == ["D1", "D4"]
    assert all(row.person_id != CASE.index_person for row in predictions)


def test_baseline_output_stays_inside_each_case_scope_on_the_archive():
    archive = load_archive(EVAL_DIR)
    for case in archive.dev + archive.challenge:
        predictions = keyword_predictions(case)
        assert len(predictions) == len(case.relatives)
        for row in predictions:
            allowed = case.document_ids_for({case.index_person, row.person_id})
            assert set(row.evidence) <= allowed
