"""The supplied archive parses into typed cases, and its structure holds.

These tests read the archive that ships in `eval/`. They never read
`answers/`, so they prove the import path works without the key.
"""

import json
import shutil
from pathlib import Path

import pytest

from app.eval.archive import (
    EvalArchiveError,
    EvalCase,
    load_archive,
    load_split,
    validate_case,
)

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"


def write_split(directory: Path, split: str, cases: list[dict]) -> None:
    """Write one split's input cases as JSONL under `directory/inputs`."""
    (directory / "inputs").mkdir(parents=True, exist_ok=True)
    (directory / "inputs" / f"{split}.jsonl").write_text(
        "".join(json.dumps(case) + "\n" for case in cases), encoding="utf-8"
    )


def case(**overrides) -> dict:
    """One minimal run that satisfies the roster structure."""
    base = {
        "case_id": "K001",
        "family_id": "F1",
        "index_person": "P1",
        "relatives": [{"person_id": "P2", "relationship": "adult child"}],
        "documents": [
            {
                "doc_id": "D1",
                "person_id": "P1",
                "date": "2019-02-11",
                "kind": "report",
                "text": "HCM. Single familial finding MYBPC3 MOCK-1 classified as "
                "likely pathogenic.",
            },
            {
                "doc_id": "D2",
                "person_id": "P1",
                "date": "2026-06-05",
                "kind": "amendment",
                "text": "We revise report D1. The classification of MYBPC3 MOCK-1 has "
                "changed from likely pathogenic to uncertain significance.",
            },
        ],
    }
    base.update(overrides)
    return base


def test_the_supplied_archive_matches_the_published_counts():
    archive = load_archive(EVAL_DIR)

    assert archive.summary.runs == 17
    assert archive.summary.families == 12
    assert archive.summary.decisions == 51
    assert archive.summary.families_per_split == {"dev": 8, "challenge": 4}
    assert len(archive.dev) == 11
    assert len(archive.challenge) == 6


def test_every_family_stays_in_one_split():
    archive = load_archive(EVAL_DIR)

    dev = {case.family_id for case in archive.dev}
    challenge = {case.family_id for case in archive.challenge}

    assert dev & challenge == set()
    assert len(dev | challenge) == archive.summary.families


def test_paired_runs_of_one_family_land_in_the_same_split():
    """Changing only the incoming text must change the audit, not the family."""
    archive = load_archive(EVAL_DIR)
    pairs = [
        ("K211", "K351"),
        ("K213", "K353"),
        ("K216", "K356"),
        ("K219", "K359"),
        ("K221", "K361"),
    ]
    by_id = {case.case_id: case for case in archive.dev + archive.challenge}

    for first, second in pairs:
        assert by_id[first].family_id == by_id[second].family_id
        split = archive.dev if by_id[first] in archive.dev else archive.challenge
        assert by_id[second] in split


def test_the_loader_reads_no_answers(tmp_path: Path):
    """A directory with inputs and no answers still imports."""
    shutil.copytree(EVAL_DIR / "inputs", tmp_path / "inputs")

    archive = load_archive(tmp_path)

    assert archive.summary.runs == 17
    assert not (tmp_path / "answers").exists()


def test_a_family_in_both_splits_is_rejected(tmp_path: Path):
    write_split(tmp_path, "dev", [case()])
    write_split(tmp_path, "challenge", [case(case_id="K002")])

    with pytest.raises(EvalArchiveError, match="both dev and challenge"):
        load_archive(tmp_path)


def test_a_document_for_a_stranger_is_rejected():
    broken = case(
        documents=[
            *case()["documents"],
            {
                "doc_id": "D3",
                "person_id": "P9",
                "date": "2020-09-18",
                "kind": "record",
                "text": "No MYBPC3 MOCK-1 detected.",
            },
        ]
    )

    with pytest.raises(EvalArchiveError, match="belong to nobody"):
        validate_case(EvalCase.model_validate(broken))


@pytest.mark.parametrize(
    "documents, message",
    [
        ([], "0 amendments, expected one"),
        (
            [
                {
                    "doc_id": "D2",
                    "person_id": "P1",
                    "date": "2026-06-05",
                    "kind": "amendment",
                    "text": "One.",
                },
                {
                    "doc_id": "D3",
                    "person_id": "P1",
                    "date": "2026-06-06",
                    "kind": "amendment",
                    "text": "Two.",
                },
            ],
            "2 amendments, expected one",
        ),
    ],
)
def test_a_run_must_hold_exactly_one_amendment(documents, message):
    broken = case(documents=documents)

    with pytest.raises(EvalArchiveError, match=message):
        validate_case(EvalCase.model_validate(broken))


def test_the_amendment_must_be_the_index_persons_record():
    documents = [
        *case()["documents"][:1],
        {
            "doc_id": "D2",
            "person_id": "P2",
            "date": "2026-06-05",
            "kind": "amendment",
            "text": "We revise report D1.",
        },
    ]

    with pytest.raises(EvalArchiveError, match="not the index person"):
        validate_case(EvalCase.model_validate(case(documents=documents)))


def test_a_relative_who_is_not_an_adult_child_is_rejected():
    broken = case(relatives=[{"person_id": "P2", "relationship": "sibling"}])

    with pytest.raises(EvalArchiveError, match="adult child"):
        validate_case(EvalCase.model_validate(broken))


def test_an_unknown_document_kind_is_rejected(tmp_path: Path):
    broken = case(
        documents=[
            *case()["documents"],
            {
                "doc_id": "D3",
                "person_id": "P2",
                "date": "2020-09-18",
                "kind": "email",
                "text": "No MYBPC3 MOCK-1 detected.",
            },
        ]
    )
    write_split(tmp_path, "dev", [broken])
    write_split(tmp_path, "challenge", [])

    with pytest.raises(EvalArchiveError, match="kind"):
        load_archive(tmp_path)


def test_k210_keeps_the_historical_variant_and_its_invented_context():
    """K210 borrows one real historical change. The text must survive import."""
    k210 = next(
        case for case in load_archive(EVAL_DIR).dev if case.case_id == "K210"
    )
    report = next(doc for doc in k210.documents if doc.kind == "report")
    amendment = k210.amendment

    assert "MYBPC3 c.1112C>G" in report.text
    assert "likely pathogenic" in report.text
    assert report.doc_id in amendment.text
    assert amendment.date > report.date
    assert {doc.person_id for doc in k210.documents} <= {
        k210.index_person,
        *(relative.person_id for relative in k210.relatives),
    }
