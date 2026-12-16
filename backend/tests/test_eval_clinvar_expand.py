"""The expanded ClinVar-inspired set stays structured, paired and in scope."""

import json
from collections import Counter
from pathlib import Path

import pytest

from app.eval.archive import load_archive, load_split
from app.eval.benchmark import predict_archive
from app.eval.clinvar import load_facts, load_provenance, render_pilot, validate_facts
from app.eval.clinvar_expand import (
    ExpandedError,
    build_facts,
    load_scenarios,
    validate_scenarios,
)

EXPANDED_DIR = Path(__file__).resolve().parents[2] / "eval-clinvar-expanded"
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


def test_expanded_provenance_is_within_range_and_every_event_is_a_downgrade():
    provenance = load_provenance(EXPANDED_DIR / "provenance.json")

    assert len(provenance.events) == 203
    assert 100 <= len(provenance.events) <= 250
    assert len(provenance.windows) == 6
    assert len(provenance.archives) == 7
    assert sum(window.matching_events for window in provenance.windows) == 226
    assert sum(window.selected_events for window in provenance.windows) == 203
    assert provenance.exclusions.version_only_changes > 0
    assert provenance.exclusions.other_excluded_changes > 0
    bases = [event.scv_before.split(".", 1)[0] for event in provenance.events]
    assert len(set(bases)) == 203
    assert all(event.window for event in provenance.events)
    assert all(event.variant_title for event in provenance.events)


def test_expanded_facts_match_the_authored_scenarios_and_have_no_note_text():
    provenance = load_provenance(EXPANDED_DIR / "provenance.json")
    scenarios = load_scenarios(EXPANDED_DIR / "scenarios.json")
    facts = load_facts(EXPANDED_DIR / "facts.json")
    raw = json.loads((EXPANDED_DIR / "facts.json").read_text(encoding="utf-8"))

    validate_scenarios(scenarios)
    validate_facts(facts, provenance)
    assert facts == build_facts(provenance, scenarios)
    assert len(facts.families) == 203
    for family in raw["families"]:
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


def test_rendered_expanded_files_match_the_facts_renderer():
    facts = load_facts(EXPANDED_DIR / "facts.json")
    cases, answers = render_pilot(facts)

    for split in ("dev", "challenge"):
        committed_inputs = read_jsonl(EXPANDED_DIR / "inputs" / f"{split}.jsonl")
        assert [case.model_dump(mode="json") for case in cases[split]] == committed_inputs
        assert read_jsonl(EXPANDED_DIR / "answers" / f"{split}.jsonl") == answers[split]


def test_expanded_pairs_stay_in_one_split_and_differ_only_in_the_amendment():
    archive = load_archive(EXPANDED_DIR)
    by_family: dict[str, list] = {}
    for case in archive.dev + archive.challenge:
        by_family.setdefault(case.family_id, []).append(case)

    assert len(by_family) == 203
    for runs in by_family.values():
        assert len(runs) == 2
        split = archive.dev if runs[0] in archive.dev else archive.challenge
        assert all(run in split for run in runs)
        left, right = sorted(runs, key=lambda case: case.case_id)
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


def test_both_splits_cover_all_routes_and_expected_evidence_is_in_scope():
    archive = load_archive(EXPANDED_DIR)
    for split in ("dev", "challenge"):
        answers = read_jsonl(EXPANDED_DIR / "answers" / f"{split}.jsonl")
        assert {row["route"] for row in answers} == {
            "review_discharge",
            "reconcile_active",
            "missing_evidence",
            "manual_review",
            "outside_trigger",
        }
        cases = archive.split(split)
        by_key = {(row["case_id"], row["person_id"]): row for row in answers}
        for case in cases:
            for relative in case.relatives:
                row = by_key[(case.case_id, relative.person_id)]
                allowed = case.document_ids_for({case.index_person, relative.person_id})
                assert set(row["evidence"]) <= allowed


def test_expanded_split_is_separate_from_the_pilot_and_other_splits():
    expanded = load_archive(EXPANDED_DIR)
    others = list(load_archive(PILOT_DIR).dev) + list(load_archive(PILOT_DIR).challenge)
    others += list(load_archive(EVAL_DIR).dev) + list(load_archive(EVAL_DIR).challenge)
    for directory in UNSEEN_DIRS:
        others.extend(load_split(directory, "dev"))

    expanded_cases = {case.case_id for case in expanded.dev + expanded.challenge}
    expanded_families = {case.family_id for case in expanded.dev + expanded.challenge}
    other_cases = {case.case_id for case in others}
    other_families = {case.family_id for case in others}

    assert expanded_cases & other_cases == set()
    assert expanded_families & other_families == set()


def test_expanded_engine_routes_match_the_authored_labels():
    archive = load_archive(EXPANDED_DIR)
    answers = {
        (row["case_id"], row["person_id"]): row["route"]
        for split in ("dev", "challenge")
        for row in read_jsonl(EXPANDED_DIR / "answers" / f"{split}.jsonl")
    }

    for split in ("dev", "challenge"):
        predictions = predict_archive(archive, split)
        for prediction in predictions:
            key = (prediction.case_id, prediction.person_id)
            assert prediction.route == answers[key]


def test_scenario_validation_rejects_an_unknown_child_archetype():
    scenarios = load_scenarios(EXPANDED_DIR / "scenarios.json")
    broken_template = scenarios.family_templates[0].model_copy(
        update={"children": ["unknown", *scenarios.family_templates[0].children[1:]]}
    )
    broken = scenarios.model_copy(
        update={
            "family_templates": [broken_template, *scenarios.family_templates[1:]]
        }
    )

    with pytest.raises(ExpandedError, match="unknown archetype"):
        validate_scenarios(broken)
