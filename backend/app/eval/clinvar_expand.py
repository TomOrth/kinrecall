"""Build the expanded ClinVar-inspired synthetic set from authored scenarios.

The expanded set keeps the same two-layer contract as the 5-family pilot:

- ``provenance.json`` records the real historical ClinVar events.
- ``scenarios.json`` holds authored child archetypes, document fact templates
  and expected routes.
- ``facts.json`` is the concrete structured family layer generated from the
  provenance and scenarios. It contains no rendered note text.
- The renderer in ``app.eval.clinvar`` produces the varied notes, inputs and
  answers from ``facts.json``.

Every family is paired into a downgrade run and a format-only run, and both
runs of a family stay in one split. Labels are proposed engineering labels for
software testing only and are not clinician reviewed.

Run from ``backend/``:

    uv run python -m app.eval.clinvar_expand --write --run
"""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.eval.clinvar import (
    CLASSIFICATION_CANONICAL,
    DocumentFact,
    FamilyFact,
    PilotFacts,
    Provenance,
    RelativeFact,
    Route,
    RunFact,
    load_provenance,
    run_pilot,
    validate_facts,
    validate_provenance,
    write_pilot,
)


class ExpandedError(ValueError):
    """The scenario book or expanded facts break a rule."""


class ArchetypeDocument(BaseModel):
    """One document role in a child archetype, with its phrasing variants."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: str
    day_offset: int
    fact: str
    phrasings: list[str]


class ChildArchetype(BaseModel):
    """An authored child pattern: expected route, rationale and documents."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    expected_route: Route
    expected_rationale: str
    documents: list[ArchetypeDocument]
    evidence_roles: list[str]


class FamilyTemplate(BaseModel):
    """One family shape: the three child archetype keys it instantiates."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    children: list[str]


class ScenarioBook(BaseModel):
    """The authored scenarios: child archetypes and family templates."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pilot: str
    note: str
    child_archetypes: list[ChildArchetype]
    family_templates: list[FamilyTemplate]


def load_scenarios(path: Path) -> ScenarioBook:
    """Parse and validate the authored scenario book at the boundary.

    Args:
        path: Path to `scenarios.json`.

    Returns:
        The typed scenario book.
    """
    return ScenarioBook.model_validate(json.loads(path.read_text(encoding="utf-8")))


def validate_scenarios(scenarios: ScenarioBook) -> None:
    """Reject a scenario book that repeats keys, roles or phrasings.

    Args:
        scenarios: The scenario book to check.

    Raises:
        ExpandedError: A key or role repeats, a template has the wrong number
            of children, or a reference is unknown.
    """
    archetypes = {archetype.key: archetype for archetype in scenarios.child_archetypes}
    if len(archetypes) != len(scenarios.child_archetypes):
        raise ExpandedError("a child archetype key repeats")
    if not scenarios.family_templates:
        raise ExpandedError("no family templates")
    template_keys: set[str] = set()
    for template in scenarios.family_templates:
        if template.key in template_keys:
            raise ExpandedError(f"family template {template.key} repeats")
        template_keys.add(template.key)
        if len(template.children) != 3:
            raise ExpandedError(
                f"family template {template.key} has {len(template.children)} children, expected 3"
            )
        for child_key in template.children:
            if child_key not in archetypes:
                raise ExpandedError(
                    f"family template {template.key} names unknown archetype {child_key}"
                )
    for archetype in scenarios.child_archetypes:
        roles = [document.role for document in archetype.documents]
        if len(set(roles)) != len(roles):
            raise ExpandedError(f"archetype {archetype.key} repeats a document role")
        if not archetype.documents:
            raise ExpandedError(f"archetype {archetype.key} has no documents")
        for document in archetype.documents:
            if not document.phrasings:
                raise ExpandedError(
                    f"archetype {archetype.key}/{document.role} has no phrasings"
                )
        stray = [role for role in archetype.evidence_roles if role not in roles]
        if stray:
            raise ExpandedError(
                f"archetype {archetype.key} cites unknown roles {stray}"
            )


def _synthetic_report_date(index: int) -> date:
    """Deterministic report date for the family at 1-based `index`.

    Args:
        index: 1-based family number.

    Returns:
        A date between 2018 and 2020.
    """
    return date(2018, 1, 1) + timedelta(days=(index * 37) % 900)


def _synthetic_amendment_date(index: int) -> date:
    """Deterministic amendment date for the family at 1-based `index`.

    Args:
        index: 1-based family number.

    Returns:
        A date in December 2026.
    """
    return date(2026, 12, 1) + timedelta(days=index % 20)


def build_facts(provenance: Provenance, scenarios: ScenarioBook) -> PilotFacts:
    """Turn each provenance event into one structured family fact set."""
    validate_scenarios(scenarios)
    archetypes = {archetype.key: archetype for archetype in scenarios.child_archetypes}
    report_phrasings = ("single_familial", "only_familial", "no_second")
    amendment_phrasings = (
        "from_to",
        "changed_from_to",
        "revised_from_to",
        "pathogenic_to_likely_benign",
    )
    families: list[FamilyFact] = []
    for index, event in enumerate(provenance.events, start=1):
        template = scenarios.family_templates[
            (index - 1) % len(scenarios.family_templates)
        ]
        family_id = f"F{95000 + index:05d}"
        index_person = f"P{900000 + index * 10:06d}"
        variant_key = f"MOCK-{8000 + index}"
        report_doc_id = f"D{900000 + index * 100:06d}"
        amendment_doc_id = f"D{900000 + index * 100 + 99:06d}"
        report_date = _synthetic_report_date(index)
        amendment_date = _synthetic_amendment_date(index)
        split = "challenge" if index % 5 == 0 else "dev"

        documents = [
            DocumentFact(
                doc_id=report_doc_id,
                person_id=index_person,
                date=report_date,
                kind="report",
                fact="index_report",
                phrasing=report_phrasings[(index - 1) % len(report_phrasings)],
            ),
            DocumentFact(
                doc_id=amendment_doc_id,
                person_id=index_person,
                date=amendment_date,
                kind="amendment",
                fact="amendment",
                phrasing=amendment_phrasings[(index - 1) % len(amendment_phrasings)],
            ),
        ]
        relatives: list[RelativeFact] = []
        for child_number, child_key in enumerate(template.children, start=1):
            archetype = archetypes[child_key]
            person_id = f"P{900000 + index * 10 + child_number:06d}"
            child_base = report_date + timedelta(
                days=400 + (child_number - 1) * 120 + (index % 30)
            )
            role_to_doc_id: dict[str, str] = {}
            for doc_number, archetype_document in enumerate(
                archetype.documents, start=1
            ):
                doc_id = (
                    f"D{900000 + index * 100 + child_number * 10 + doc_number:06d}"
                )
                role_to_doc_id[archetype_document.role] = doc_id
                phrasing = archetype_document.phrasings[
                    (index + child_number + doc_number)
                    % len(archetype_document.phrasings)
                ]
                documents.append(
                    DocumentFact(
                        doc_id=doc_id,
                        person_id=person_id,
                        date=child_base + timedelta(days=archetype_document.day_offset),
                        kind="record",
                        fact=archetype_document.fact,
                        phrasing=phrasing,
                    )
                )
            expected_evidence = (
                [report_doc_id]
                + [role_to_doc_id[role] for role in archetype.evidence_roles]
                + [amendment_doc_id]
            )
            relatives.append(
                RelativeFact(
                    person_id=person_id,
                    expected_route=archetype.expected_route,
                    expected_rationale=archetype.expected_rationale,
                    expected_evidence=expected_evidence,
                )
            )
        families.append(
            FamilyFact(
                family_id=family_id,
                provenance_event_id=event.event_id,
                split=split,
                lab_key="harbor-genetics",
                gene=event.gene,
                variant_key=variant_key,
                index_person=index_person,
                report_classification=CLASSIFICATION_CANONICAL[
                    event.classification_before
                ],
                amendment_classification=CLASSIFICATION_CANONICAL[
                    event.classification_after
                ],
                documents=documents,
                runs=[
                    RunFact(
                        run_key="downgrade",
                        case_id=f"C{9000 + index}D",
                        amendment_mode="downgrade",
                        expected_all_outside_trigger=False,
                    ),
                    RunFact(
                        run_key="format_only",
                        case_id=f"C{9000 + index}F",
                        amendment_mode="format_only",
                        expected_all_outside_trigger=True,
                    ),
                ],
                relatives=relatives,
            )
        )
    return PilotFacts(
        pilot=provenance.pilot,
        note=(
            "Expanded structured family facts generated from provenance.json and "
            "scenarios.json before rendering. Contains no rendered note text. "
            "Labels are proposed engineering labels generated from authored "
            "scenario templates and are not clinician reviewed."
        ),
        families=families,
    )


def write_expanded(expanded_dir: Path) -> dict[str, int]:
    """Build facts from the scenario book, then render inputs and answers.

    Args:
        expanded_dir: Directory holding `provenance.json` and `scenarios.json`.

    Returns:
        Row counts from `write_pilot` for the rendered set.
    """
    provenance = load_provenance(expanded_dir / "provenance.json")
    scenarios = load_scenarios(expanded_dir / "scenarios.json")
    validate_provenance(provenance)
    validate_scenarios(scenarios)
    facts = build_facts(provenance, scenarios)
    validate_facts(facts, provenance)
    (expanded_dir / "facts.json").write_text(
        json.dumps(facts.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    return write_pilot(expanded_dir, facts, provenance)


def default_expanded_dir() -> Path:
    """The repo's `eval-clinvar-expanded` directory."""
    return Path(__file__).resolve().parents[3] / "eval-clinvar-expanded"


def main(argv: list[str] | None = None) -> int:
    """Write and/or run the expanded synthetic set from the command line.

    With neither `--write` nor `--run`, does both.

    Args:
        argv: Command-line arguments; defaults to `sys.argv[1:]`.

    Returns:
        Process exit code, always 0 on success.
    """
    parser = argparse.ArgumentParser(
        description="Build and run the expanded ClinVar-inspired synthetic set."
    )
    parser.add_argument("--expanded-dir", type=Path, default=None)
    parser.add_argument("--write", action="store_true", help="Build facts and render inputs and answers.")
    parser.add_argument("--run", action="store_true", help="Run predictions and score.")
    args = parser.parse_args(argv)
    expanded_dir = args.expanded_dir or default_expanded_dir()
    do_write = args.write or not (args.write or args.run)
    do_run = args.run or not (args.write or args.run)
    if do_write:
        counts = write_expanded(expanded_dir)
        print(
            "rendered expanded set: "
            f"{counts['families']} families, {counts['runs']} runs, "
            f"{counts['decisions']} decisions "
            f"(dev {counts['dev_families']} families, "
            f"challenge {counts['challenge_families']} families)"
        )
    if do_run:
        report = run_pilot(
            expanded_dir, label="clinvar-historical-reclassification-expanded"
        )
        for split, data in report["splits"].items():
            print(
                f"{split}: {data['runs']} runs, {data['families']} families, "
                f"{data['decisions']} decisions"
            )
            for method in ("kinrecall", "keyword"):
                metrics = data[method]
                print(
                    f"  {method}: {metrics['correct']}/{metrics['decisions']} routes correct, "
                    f"TP={metrics['tp']} FP={metrics['fp']} FN={metrics['fn']}, "
                    f"invalid scope={metrics['invalid_ids']}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
