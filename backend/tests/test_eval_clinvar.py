"""The ClinVar-inspired pilot keeps provenance, facts and labels separate."""

import json
from pathlib import Path

import pytest

from app.eval.archive import load_archive, load_split
from app.eval.benchmark import predict_archive
from app.eval.clinvar import (
    PilotError,
    _validate_pair,
    load_facts,
    load_provenance,
    render_pilot,
    validate_facts,
    validate_provenance,
)

PILOT_DIR = Path(__file__).resolve().parents[2] / "eval-clinvar-pilot"
EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
UNSEEN_DIRS = [
    Path(__file__).resolve().parents[2] / name
    for name in ("eval-unseen", "eval-unseen-2", "eval-unseen-3")
]


def read_jsonl(path: Path) -> list[dict]:
    """Parse a JSONL file into a list of dicts, skipping blank lines."""
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_provenance_events_are_matching_non_version_only_downgrades():
    provenance = load_provenance(PILOT_DIR / "provenance.json")

    validate_provenance(provenance)

    assert len(provenance.events) == 5
    for event in provenance.events:
        assert event.scv_before.split(".", 1)[0] == event.scv_after.split(".", 1)[0]
        assert event.classification_before != event.classification_after
        assert event.classification_before in {
            "Pathogenic",
            "Likely pathogenic",
        }
        assert event.classification_after in {
            "Uncertain significance",
            "Likely benign",
        }
        assert event.source_archive_before != event.source_archive_after
    assert provenance.exclusions.version_only_changes > 0
    assert "version-only" in provenance.exclusions.rule


def test_facts_are_structured_before_rendering_and_validate():
    raw = json.loads((PILOT_DIR / "facts.json").read_text(encoding="utf-8"))
    facts = load_facts(PILOT_DIR / "facts.json")
    provenance = load_provenance(PILOT_DIR / "provenance.json")

    validate_facts(facts, provenance)

    assert len(facts.families) == 5
    for family in raw["families"]:
        assert "expected_route" in json.dumps(family["relatives"])
        for document in family["documents"]:
            assert "text" not in document
            assert set(document) == {
                "doc_id",
                "person_id",
                "date",
                "kind",
                "fact",
                "phrasing",
            }


def test_rendered_pilot_matches_the_committed_inputs_and_answers():
    facts = load_facts(PILOT_DIR / "facts.json")
    cases, answers = render_pilot(facts)

    for split in ("dev", "challenge"):
        committed_inputs = read_jsonl(PILOT_DIR / "inputs" / f"{split}.jsonl")
        assert [case.model_dump(mode="json") for case in cases[split]] == committed_inputs
        assert read_jsonl(PILOT_DIR / "answers" / f"{split}.jsonl") == answers[split]


def test_paired_runs_stay_in_one_split_and_differ_only_in_the_amendment():
    archive = load_archive(PILOT_DIR)
    by_family: dict[str, list] = {}
    for case in archive.dev + archive.challenge:
        by_family.setdefault(case.family_id, []).append(case)

    assert len(by_family) == 5
    for family_id, runs in by_family.items():
        assert len(runs) == 2
        split = archive.dev if runs[0] in archive.dev else archive.challenge
        assert all(run in split for run in runs)
        left, right = sorted(runs, key=lambda case: case.case_id)
        assert left.family_id == right.family_id
        assert left.relatives == right.relatives
        left_docs = {doc.doc_id: doc for doc in left.documents}
        right_docs = {doc.doc_id: doc for doc in right.documents}
        assert set(left_docs) == set(right_docs)
        changed = [
            doc_id
            for doc_id, doc in left_docs.items()
            if doc.text != right_docs[doc_id].text
        ]
        assert len(changed) == 1
        assert left_docs[changed[0]].kind == "amendment"


def test_format_only_paired_runs_answer_outside_trigger_for_every_child():
    archive = load_archive(PILOT_DIR)
    answers = {
        (row["case_id"], row["person_id"]): row
        for split in ("dev", "challenge")
        for row in read_jsonl(PILOT_DIR / "answers" / f"{split}.jsonl")
    }
    by_family: dict[str, list] = {}
    for case in archive.dev + archive.challenge:
        by_family.setdefault(case.family_id, []).append(case)

    for runs in by_family.values():
        downgrade, format_only = sorted(runs, key=lambda case: case.case_id)
        assert downgrade.amendment.text != format_only.amendment.text
        for relative in format_only.relatives:
            row = answers[(format_only.case_id, relative.person_id)]
            assert row["route"] == "outside_trigger"
            assert row["evidence"] == [format_only.amendment.doc_id]


def test_pilot_is_separate_from_the_supplied_and_unseen_splits():
    pilot = load_archive(PILOT_DIR)
    others = list(load_archive(EVAL_DIR).dev) + list(load_archive(EVAL_DIR).challenge)
    for directory in UNSEEN_DIRS:
        others.extend(load_split(directory, "dev"))

    pilot_cases = {case.case_id for case in pilot.dev + pilot.challenge}
    pilot_families = {case.family_id for case in pilot.dev + pilot.challenge}
    other_cases = {case.case_id for case in others}
    other_families = {case.family_id for case in others}

    assert pilot_cases & other_cases == set()
    assert pilot_families & other_families == set()


def test_expected_evidence_stays_inside_the_index_person_and_child():
    archive = load_archive(PILOT_DIR)
    answers = {
        (row["case_id"], row["person_id"]): row
        for split in ("dev", "challenge")
        for row in read_jsonl(PILOT_DIR / "answers" / f"{split}.jsonl")
    }

    for case in archive.dev + archive.challenge:
        for relative in case.relatives:
            row = answers[(case.case_id, relative.person_id)]
            allowed = case.document_ids_for({case.index_person, relative.person_id})
            assert set(row["evidence"]) <= allowed


def test_validation_rejects_a_classification_that_does_not_match_provenance():
    facts = load_facts(PILOT_DIR / "facts.json")
    provenance = load_provenance(PILOT_DIR / "provenance.json")
    broken = facts.families[0].model_copy(update={"report_classification": "pathogenic"})
    mutated = facts.model_copy(update={"families": [broken, *facts.families[1:]]})

    with pytest.raises(PilotError, match="prior classification"):
        validate_facts(mutated, provenance)


def test_validation_rejects_expected_evidence_from_a_sibling():
    facts = load_facts(PILOT_DIR / "facts.json")
    provenance = load_provenance(PILOT_DIR / "provenance.json")
    family = facts.families[0]
    relative = family.relatives[0].model_copy(
        update={"expected_evidence": ["D81001", "D81201", "D81099"]}
    )
    broken = family.model_copy(
        update={"relatives": [relative, *family.relatives[1:]]}
    )
    mutated = facts.model_copy(update={"families": [broken, *facts.families[1:]]})

    with pytest.raises(PilotError, match="outside its scope"):
        validate_facts(mutated, provenance)


def test_pair_validation_rejects_a_change_outside_the_amendment():
    facts = load_facts(PILOT_DIR / "facts.json")
    cases, _ = render_pilot(facts)
    family = facts.families[0]
    downgrade = next(case for case in cases[family.split] if case.case_id == "C811")
    format_only = next(case for case in cases[family.split] if case.case_id == "C812")
    altered_docs = tuple(
        doc.model_copy(update={"text": "A different note."})
        if doc.doc_id == "D81101"
        else doc
        for doc in format_only.documents
    )
    altered = format_only.model_copy(update={"documents": altered_docs})

    with pytest.raises(PilotError, match="changed outside the amendment"):
        _validate_pair(family, downgrade, altered)


def test_pilot_engine_routes_match_the_authored_labels():
    archive = load_archive(PILOT_DIR)
    answers = {
        (row["case_id"], row["person_id"]): row["route"]
        for split in ("dev", "challenge")
        for row in read_jsonl(PILOT_DIR / "answers" / f"{split}.jsonl")
    }

    for split in ("dev", "challenge"):
        for prediction in predict_archive(archive, split):
            key = (prediction.case_id, prediction.person_id)
            assert prediction.route == answers[key]
