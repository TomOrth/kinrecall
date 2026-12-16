"""Render and run the ClinVar-inspired synthetic pilot split.

The pilot has two authored layers:

- ``provenance.json`` records real historical ClinVar reclassification events
  (SCV, submitter, condition, finding, dates, archive URLs) used only as
  inspiration. Public classifications are never presented as a fictional
  laboratory's amendment to a patient.
- ``facts.json`` holds structured family facts, document fact templates and
  expected routes. It contains no rendered note text, so the labels and facts
  are authored before the renderer produces varied wording.

``app.eval.clinvar`` validates both layers, renders the pilot inputs and
answers, and runs the same deterministic KinRecall engine and keyword baseline
used by the other splits. The pilot results stay in ``eval-clinvar-pilot/`` and
are reported separately from the supplied archive and the unseen splits.

Run from ``backend/``:

    uv run python -m app.eval.clinvar --write --run
"""

import argparse
import json
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.eval.archive import EvalCase, Split, load_archive, validate_case
from app.eval.benchmark import EvalRoute, Prediction, predict_archive, write_predictions
from app.eval.clinvar_archive import (
    DOWNGRADE_FROM,
    DOWNGRADE_TO,
    Reclassification,
    classify_event,
)
from app.eval.keyword import keyword_predictions

Route = Literal[
    "review_discharge",
    "reconcile_active",
    "missing_evidence",
    "manual_review",
    "outside_trigger",
]

#: The classification wording in the facts file, mapped to the domain's
#: canonical form and the public archive's wording.
CLASSIFICATION_CANONICAL: dict[str, str] = {
    "Pathogenic": "pathogenic",
    "Likely pathogenic": "likely pathogenic",
    "Pathogenic/Likely pathogenic": "pathogenic",
    "Uncertain significance": "variant of uncertain significance",
    "Likely benign": "likely benign",
    "Benign": "benign",
    "Likely benign/Benign": "likely benign",
}


class PilotError(ValueError):
    """The pilot provenance, facts or rendered split breaks a rule."""


class ProvenanceEvent(BaseModel):
    """One real historical ClinVar reclassification used as inspiration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    gene: str
    variation_id: str
    variant_title: str
    scv_before: str
    scv_after: str
    submitter: str
    submitted_phenotype: str
    reported_phenotype: str
    classification_before: str
    classification_after: str
    date_last_evaluated_before: str
    date_last_evaluated_after: str
    review_status_after: str
    source_archive_before: str
    source_archive_after: str
    inspiration: str
    window: str = ""

    def as_reclassification(self) -> Reclassification:
        """View this event as the archive's matched reclassification record.

        Returns:
            The same fields in the archive comparison's dataclass.
        """
        return Reclassification(
            scv_before=self.scv_before,
            scv_after=self.scv_after,
            variation_id=self.variation_id,
            gene=self.gene,
            submitter=self.submitter,
            submitted_phenotype=self.submitted_phenotype,
            reported_phenotype=self.reported_phenotype,
            classification_before=self.classification_before,
            classification_after=self.classification_after,
            date_last_evaluated_before=self.date_last_evaluated_before,
            date_last_evaluated_after=self.date_last_evaluated_after,
            review_status_after=self.review_status_after,
        )


class ArchiveSnapshot(BaseModel):
    """One ClinVar monthly archive snapshot the provenance cites."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    url: str
    release_date: str
    bytes: int
    md5: str


class ExclusionSummary(BaseModel):
    """Counts of archive changes excluded from selection, and the rule used."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version_only_changes: int
    other_excluded_changes: int
    version_only_examples: list[dict[str, str]]
    rule: str


class PilotSelection(BaseModel):
    """The pilot's size and the note explaining how it was selected."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    families: int
    runs: int
    decisions: int
    note: str


class CurrentVariantLookup(BaseModel):
    """A current-status lookup of the selected variants and its source."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str
    looked_up_on: str
    note: str
    variants: dict[str, dict]


class ArchiveWindow(BaseModel):
    """One date window of archive snapshots and its matching event counts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    before: str
    after: str
    matching_events: int
    selected_events: int = 0
    version_only_changes: int
    other_excluded_changes: int


class Provenance(BaseModel):
    """The provenance layer: sources, rules, events, exclusions and windows."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pilot: str
    retrieved_on: date
    purpose: str
    method: str
    selection_rules: list[str]
    archives: list[ArchiveSnapshot]
    current_variant_lookup: CurrentVariantLookup
    events: list[ProvenanceEvent]
    exclusions: ExclusionSummary
    pilot_selection: PilotSelection
    windows: list[ArchiveWindow] = Field(default_factory=list)


class DocumentFact(BaseModel):
    """One document fact template: its role, date offset, fact and phrasings."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str
    person_id: str
    date: date
    kind: Literal["report", "record", "amendment"]
    fact: str
    phrasing: str


class RunFact(BaseModel):
    """One rendered run for a family: its mode and expected trigger outcome."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_key: str
    case_id: str
    amendment_mode: Literal["downgrade", "format_only"]
    expected_all_outside_trigger: bool


class RelativeFact(BaseModel):
    """One relative's expected route, rationale and evidence document IDs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    person_id: str
    expected_route: Route
    expected_rationale: str
    expected_evidence: list[str]


class FamilyFact(BaseModel):
    """One family's structured facts: variant, documents, runs and relatives."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    family_id: str
    provenance_event_id: str
    split: Split
    lab_key: str
    gene: str
    variant_key: str
    index_person: str
    report_classification: str
    amendment_classification: str
    documents: list[DocumentFact]
    runs: list[RunFact]
    relatives: list[RelativeFact]


class PilotFacts(BaseModel):
    """The complete facts layer for the pilot or expanded synthetic set."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pilot: str
    note: str
    families: list[FamilyFact]


def load_provenance(path: Path) -> Provenance:
    """Parse the provenance layer at the boundary.

    Args:
        path: Path to `provenance.json`.

    Returns:
        The typed provenance document.
    """
    return Provenance.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_facts(path: Path) -> PilotFacts:
    """Parse the structured facts layer at the boundary.

    Args:
        path: Path to `facts.json`.

    Returns:
        The typed facts document.
    """
    return PilotFacts.model_validate(json.loads(path.read_text(encoding="utf-8")))


def validate_provenance(provenance: Provenance) -> None:
    """Reject an event that is not a matching, non-version-only downgrade."""
    if not provenance.events:
        raise PilotError("provenance holds no events")
    seen: set[str] = set()
    for event in provenance.events:
        if event.event_id in seen:
            raise PilotError(f"duplicate provenance event {event.event_id}")
        seen.add(event.event_id)
        if classify_event(event.as_reclassification()) != "downgrade":
            raise PilotError(
                f"{event.event_id} is not a matching non-version-only downgrade"
            )
        if event.classification_before not in DOWNGRADE_FROM:
            raise PilotError(
                f"{event.event_id} starts at {event.classification_before}"
            )
        if event.classification_after not in DOWNGRADE_TO:
            raise PilotError(
                f"{event.event_id} ends at {event.classification_after}"
            )
        if event.scv_before.split(".", 1)[0] != event.scv_after.split(".", 1)[0]:
            raise PilotError(f"{event.event_id} changes SCV accession")


def _documents_by_kind(family: FamilyFact, kind: str) -> list[DocumentFact]:
    """The family's document facts of one kind.

    Args:
        family: Family whose documents to filter.
        kind: Document kind, such as `report` or `amendment`.

    Returns:
        Matching document facts in stored order.
    """
    return [doc for doc in family.documents if doc.kind == kind]


def validate_facts(facts: PilotFacts, provenance: Provenance) -> None:
    """Validate the structured facts before any note text is rendered."""
    events = {event.event_id: event for event in provenance.events}
    family_ids: set[str] = set()
    case_ids: set[str] = set()
    doc_ids: set[str] = set()
    for family in facts.families:
        if family.family_id in family_ids:
            raise PilotError(f"duplicate family {family.family_id}")
        family_ids.add(family.family_id)
        event = events.get(family.provenance_event_id)
        if event is None:
            raise PilotError(
                f"{family.family_id} names unknown provenance {family.provenance_event_id}"
            )
        if family.gene != event.gene:
            raise PilotError(
                f"{family.family_id} gene {family.gene} does not match provenance {event.gene}"
            )
        if family.report_classification != CLASSIFICATION_CANONICAL.get(
            event.classification_before
        ):
            raise PilotError(
                f"{family.family_id} prior classification does not match provenance"
            )
        if family.amendment_classification != CLASSIFICATION_CANONICAL.get(
            event.classification_after
        ):
            raise PilotError(
                f"{family.family_id} revised classification does not match provenance"
            )
        if not family.lab_key or family.lab_key == event.submitter.casefold():
            raise PilotError(
                f"{family.family_id} needs a fictional lab key separate from the public submitter"
            )
        relative_ids = [relative.person_id for relative in family.relatives]
        if not relative_ids or len(set(relative_ids)) != len(relative_ids):
            raise PilotError(f"{family.family_id} needs unique relatives")
        if family.index_person in relative_ids:
            raise PilotError(f"{family.family_id} index person is also a relative")
        roster = {family.index_person, *relative_ids}
        for doc in family.documents:
            if doc.doc_id in doc_ids:
                raise PilotError(f"document {doc.doc_id} repeats across the pilot")
            doc_ids.add(doc.doc_id)
            if doc.person_id not in roster:
                raise PilotError(
                    f"{family.family_id}/{doc.doc_id} belongs to nobody on the roster"
                )
        reports = _documents_by_kind(family, "report")
        amendments = _documents_by_kind(family, "amendment")
        if len(reports) != 1 or len(amendments) != 1:
            raise PilotError(
                f"{family.family_id} needs exactly one report and one amendment"
            )
        if reports[0].person_id != family.index_person:
            raise PilotError(f"{family.family_id} report is not the index person's")
        if amendments[0].person_id != family.index_person:
            raise PilotError(f"{family.family_id} amendment is not the index person's")
        if amendments[0].date <= reports[0].date:
            raise PilotError(f"{family.family_id} amendment is not after the report")
        for doc in family.documents:
            if doc.kind == "record" and doc.date >= amendments[0].date:
                raise PilotError(
                    f"{family.family_id}/{doc.doc_id} is not before the amendment"
                )
        if len(family.runs) != 2:
            raise PilotError(f"{family.family_id} needs exactly two paired runs")
        modes = {run.amendment_mode for run in family.runs}
        if modes != {"downgrade", "format_only"}:
            raise PilotError(
                f"{family.family_id} needs one downgrade and one format_only run"
            )
        for run in family.runs:
            if run.case_id in case_ids:
                raise PilotError(f"case {run.case_id} repeats")
            case_ids.add(run.case_id)
            should_be_outside = run.amendment_mode == "format_only"
            if run.expected_all_outside_trigger != should_be_outside:
                raise PilotError(
                    f"{family.family_id}/{run.case_id} expected trigger does not match its mode"
                )
        for relative in family.relatives:
            if not relative.expected_evidence:
                raise PilotError(
                    f"{family.family_id}/{relative.person_id} has no expected evidence"
                )
            allowed = {
                doc.doc_id
                for doc in family.documents
                if doc.person_id in (family.index_person, relative.person_id)
            }
            stray = [
                doc_id
                for doc_id in relative.expected_evidence
                if doc_id not in allowed
            ]
            if stray:
                raise PilotError(
                    f"{family.family_id}/{relative.person_id} cites {stray} outside its scope"
                )


def _report_document(family: FamilyFact) -> DocumentFact:
    """The family's single report document fact.

    Args:
        family: Family whose report to find.

    Returns:
        The first document fact of kind `report`.
    """
    return _documents_by_kind(family, "report")[0]


def _amendment_document(family: FamilyFact) -> DocumentFact:
    """The family's single amendment document fact.

    Args:
        family: Family whose amendment to find.

    Returns:
        The first document fact of kind `amendment`.
    """
    return _documents_by_kind(family, "amendment")[0]


def render_report(family: FamilyFact, doc: DocumentFact) -> str:
    """Render the index report text for one phrasing.

    Args:
        family: Family whose variant and classification to state.
        doc: The report fact template.

    Returns:
        The rendered report text.

    Raises:
        PilotError: The template names an unknown phrasing.
    """
    gene, key, prior = family.gene, family.variant_key, family.report_classification
    templates = {
        "single_familial": (
            f"HCM panel. Single familial finding {gene} {key} is classified as {prior}. "
            "No second pathogenic or likely pathogenic finding was reported."
        ),
        "only_familial": (
            f"HCM. Only familial finding {gene} {key} was classified as {prior}. "
            "No other pathogenic or likely pathogenic variant was found."
        ),
        "no_second": (
            f"Genetic testing for HCM identified {gene} {key} as a familial finding, "
            f"classified {prior}. No second pathogenic or likely pathogenic finding "
            "was reported."
        ),
    }
    if doc.phrasing not in templates:
        raise PilotError(f"unknown report phrasing {doc.phrasing}")
    return templates[doc.phrasing]


def render_amendment(
    family: FamilyFact, doc: DocumentFact, mode: Literal["downgrade", "format_only"]
) -> str:
    """Render the amendment text for one mode and phrasing.

    Args:
        family: Family whose variant and classifications to state.
        doc: The amendment fact template.
        mode: `downgrade` revises the classification; `format_only` keeps it.

    Returns:
        The rendered amendment text.

    Raises:
        PilotError: The template names an unknown phrasing.
    """
    gene, key = family.gene, family.variant_key
    prior, revised = family.report_classification, family.amendment_classification
    report_id = _report_document(family).doc_id
    report_date = _report_document(family).date.isoformat()
    if mode == "format_only":
        templates = {
            "from_to": (
                f"Reissue of {report_id}. The classification of {gene} {key} remains "
                f"{prior}. Formatting correction only."
            ),
            "changed_from_to": (
                f"Formatting reissue of {report_id}. {gene} {key} remains classified "
                f"as {prior}. No classification change."
            ),
            "revised_from_to": (
                f"Administrative reissue of {report_id} for {gene} {key}: the "
                f"classification remains {prior}. This corrects the clinic address only."
            ),
            "pathogenic_to_likely_benign": (
                f"Reissue of {report_id}. The classification of {gene} {key} remains "
                f"{prior}. Formatting correction only."
            ),
        }
    else:
        templates = {
            "from_to": (
                f"Amendment to {report_id}. For family {family.family_id}, {gene} {key} "
                f"is revised from {prior} to {revised}. This replaces the classification "
                f"issued {report_date}."
            ),
            "changed_from_to": (
                f"We revise report {report_id}. The classification of {gene} {key} has "
                f"changed from {prior} to {revised}."
            ),
            "revised_from_to": (
                f"Reissue of {report_id} for {gene} {key}: the finding is revised from "
                f"{prior} to {revised}."
            ),
            "pathogenic_to_likely_benign": (
                f"Amendment to {report_id}. For family {family.family_id}, {gene} {key} "
                f"is revised from {prior} to {revised}. This replaces the classification "
                f"issued {report_date}."
            ),
        }
    if doc.phrasing not in templates:
        raise PilotError(f"unknown amendment phrasing {doc.phrasing}")
    return templates[doc.phrasing]


def render_record(family: FamilyFact, doc: DocumentFact) -> str:
    """Render one child record text from its fact and phrasing.

    Args:
        family: Family whose variant to name in the text.
        doc: The record fact template.

    Returns:
        The rendered record text.

    Raises:
        PilotError: The fact or phrasing is unknown.
    """
    gene, key = family.gene, family.variant_key
    by_fact: dict[str, dict[str, str]] = {
        "negative_result": {
            "negative": f"Targeted familial analysis for {gene} {key} was negative.",
            "absent": f"Familial {gene} {key} was absent.",
            "not_detected": f"{gene} {key} was not detected.",
            "did_not_inherit": f"She did not inherit familial finding {gene} {key}.",
            "did_not_carry": f"He did not carry {gene} {key}.",
        },
        "discharge_reliance": {
            "did_not_inherit_discharged": (
                f"As she did not inherit familial finding {gene} {key}, we have "
                "discharged her from routine HCM surveillance."
            ),
            "absent_ended": (
                f"Because {gene} {key} was absent, the clinic ended her HCM surveillance."
            ),
            "deictic_on_that_basis": (
                "On that basis, we ended her routine HCM surveillance."
            ),
            "absent_released": (
                f"Given that familial {gene} {key} was excluded, she was released from "
                "family screening."
            ),
            "absent_stopped": (
                f"Because {gene} {key} was absent, the clinic stopped HCM surveillance."
            ),
            "excluded_released": (
                f"As familial {gene} {key} was excluded, she was released from routine "
                "HCM surveillance."
            ),
            "absent_discontinued": (
                f"Because {gene} {key} was absent, HCM surveillance was discontinued."
            ),
        },
        "resume_care": {
            "resumed": (
                "She has since resumed regular HCM surveillance with our inherited "
                "heart service."
            ),
            "ongoing_remains_active": (
                "Her HCM surveillance remains active at the inherited heart service."
            ),
            "returned_to": (
                "He returned to the inherited heart clinic for ongoing HCM surveillance."
            ),
        },
        "evidence_request": {
            "requested_original": (
                "Family recalls a normal test elsewhere. We have requested the original "
                "report."
            ),
        },
        "hypothetical_discharge": {
            "consider_if_negative": (
                f"If negative for {gene} {key}, consider discharge from HCM screening."
            ),
        },
        "unrelated_discharge": {
            "orthopedics": "Discharged from orthopedics after knee surgery.",
        },
        "conflicting_positive": {
            "repeat_detected": (
                f"Repeat analysis detected {gene} {key}. Discrepancy unresolved."
            ),
        },
        "withdrawal": {
            "issued_in_error": (
                f"The earlier {gene} {key} result was issued in error and has been "
                "withdrawn."
            ),
        },
        "declined_test": {
            "declined": f"Genetic testing for familial {gene} {key} was declined.",
        },
        "normal_echo": {
            "normal_echo": "Normal echocardiogram. Genetic testing was not performed.",
        },
    }
    templates = by_fact.get(doc.fact)
    if templates is None or doc.phrasing not in templates:
        raise PilotError(f"unknown record fact/phrasing {doc.fact}/{doc.phrasing}")
    return templates[doc.phrasing]


def render_document(
    family: FamilyFact, doc: DocumentFact, amendment_mode: str
) -> str:
    """Render one document fact by dispatching on its kind.

    Args:
        family: Family the document belongs to.
        doc: The document fact template.
        amendment_mode: Mode used when the document is the amendment.

    Returns:
        The rendered document text.
    """
    if doc.kind == "report":
        return render_report(family, doc)
    if doc.kind == "amendment":
        return render_amendment(family, doc, amendment_mode)  # type: ignore[arg-type]
    return render_record(family, doc)


def render_run(
    family: FamilyFact, run: RunFact
) -> tuple[EvalCase, list[dict[str, object]]]:
    """Render one run from the structured facts and the amendment mode."""
    documents = []
    for doc in sorted(family.documents, key=lambda item: (item.date, item.doc_id)):
        documents.append(
            {
                "doc_id": doc.doc_id,
                "person_id": doc.person_id,
                "date": doc.date.isoformat(),
                "kind": doc.kind,
                "text": render_document(family, doc, run.amendment_mode),
            }
        )
    case = EvalCase.model_validate(
        {
            "case_id": run.case_id,
            "family_id": family.family_id,
            "index_person": family.index_person,
            "relatives": [
                {"person_id": relative.person_id, "relationship": "adult child"}
                for relative in family.relatives
            ],
            "documents": documents,
        }
    )
    validate_case(case)
    amendment_id = _amendment_document(family).doc_id
    answers: list[dict[str, object]] = []
    for relative in family.relatives:
        if run.expected_all_outside_trigger:
            answers.append(
                {
                    "case_id": run.case_id,
                    "person_id": relative.person_id,
                    "route": "outside_trigger",
                    "rationale": (
                        "The incoming letter keeps the classification unchanged, so "
                        "the audit does not trigger."
                    ),
                    "evidence": [amendment_id],
                }
            )
            continue
        answers.append(
            {
                "case_id": run.case_id,
                "person_id": relative.person_id,
                "route": relative.expected_route,
                "rationale": relative.expected_rationale,
                "evidence": relative.expected_evidence,
            }
        )
    return case, answers


def render_pilot(facts: PilotFacts) -> tuple[dict[str, list[EvalCase]], dict[str, list[dict]]]:
    """Render every family's paired runs into cases and answers per split.

    Args:
        facts: The validated facts layer.

    Returns:
        `(cases, answers)` dictionaries keyed by split name.
    """
    cases: dict[str, list[EvalCase]] = {"dev": [], "challenge": []}
    answers: dict[str, list[dict]] = {"dev": [], "challenge": []}
    for family in facts.families:
        rendered = {}
        for run in family.runs:
            case, rows = render_run(family, run)
            cases[family.split].append(case)
            answers[family.split].extend(rows)
            rendered[run.amendment_mode] = case
        _validate_pair(family, rendered["downgrade"], rendered["format_only"])
    return cases, answers


def _validate_pair(family: FamilyFact, downgrade: EvalCase, format_only: EvalCase) -> None:
    """Paired runs share one family and every non-amendment document."""
    if downgrade.family_id != format_only.family_id:
        raise PilotError(f"{family.family_id} paired runs have different families")
    if downgrade.case_id == format_only.case_id:
        raise PilotError(f"{family.family_id} paired runs share a case ID")
    if downgrade.relatives != format_only.relatives:
        raise PilotError(f"{family.family_id} paired runs have different rosters")
    left = {doc.doc_id: doc for doc in downgrade.documents}
    right = {doc.doc_id: doc for doc in format_only.documents}
    if set(left) != set(right):
        raise PilotError(f"{family.family_id} paired runs have different document IDs")
    changed = []
    for doc_id, doc in left.items():
        other = right[doc_id]
        if (doc.person_id, doc.date, doc.kind) != (
            other.person_id,
            other.date,
            other.kind,
        ):
            raise PilotError(f"{family.family_id}/{doc_id} pair metadata differs")
        if doc.text != other.text:
            changed.append(doc_id)
            if doc.kind != "amendment":
                raise PilotError(
                    f"{family.family_id}/{doc_id} changed outside the amendment"
                )
    if len(changed) != 1:
        raise PilotError(
            f"{family.family_id} paired runs differ in {len(changed)} documents, expected the amendment only"
        )


def write_pilot(
    pilot_dir: Path, facts: PilotFacts, provenance: Provenance
) -> dict[str, int]:
    """Validate the layers and write inputs and answers for both splits.

    Args:
        pilot_dir: Directory to write `inputs/` and `answers/` into.
        facts: The structured facts layer.
        provenance: The provenance layer the facts cite.

    Returns:
        Family, run and decision counts for the written set.
    """
    validate_provenance(provenance)
    validate_facts(facts, provenance)
    cases, answers = render_pilot(facts)
    for split in ("dev", "challenge"):
        inputs_dir = pilot_dir / "inputs"
        answers_dir = pilot_dir / "answers"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        answers_dir.mkdir(parents=True, exist_ok=True)
        (inputs_dir / f"{split}.jsonl").write_text(
            "".join(case.model_dump_json() + "\n" for case in cases[split]),
            encoding="utf-8",
        )
        (answers_dir / f"{split}.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in answers[split]),
            encoding="utf-8",
        )
    archive = load_archive(pilot_dir)
    return {
        "families": archive.summary.families,
        "runs": archive.summary.runs,
        "decisions": archive.summary.decisions,
        "dev_families": archive.summary.families_per_split["dev"],
        "challenge_families": archive.summary.families_per_split["challenge"],
    }


def _read_answers(path: Path) -> dict[tuple[str, str], dict]:
    """Read one answers JSONL file into rows keyed by case and person.

    Args:
        path: Answers file for one split.

    Returns:
        Answer rows keyed by `(case_id, person_id)`.
    """
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {(row["case_id"], row["person_id"]): row for row in rows}


def _metrics(
    cases: tuple[EvalCase, ...],
    predictions: list[Prediction],
    answers: dict[tuple[str, str], dict],
) -> dict[str, object]:
    """Route accuracy, error counts and scope checks for one method.

    Args:
        cases: Cases in the split.
        predictions: The method's predictions.
        answers: Gold answers keyed by `(case_id, person_id)`.

    Returns:
        Metric dictionary stored in the pilot report.
    """
    by_key = {(row.case_id, row.person_id): row for row in predictions}
    correct = tp = fp = fn = evidence_supplied = invalid_rows = invalid_ids = 0
    for case in cases:
        for relative in case.relatives:
            key = (case.case_id, relative.person_id)
            predicted = by_key[key]
            gold = answers[key]["route"]
            allowed = case.document_ids_for({case.index_person, relative.person_id})
            correct += predicted.route == gold
            tp += gold == predicted.route == "review_discharge"
            fp += gold != "review_discharge" and predicted.route == "review_discharge"
            fn += gold == "review_discharge" and predicted.route != "review_discharge"
            evidence_supplied += bool(predicted.evidence)
            stray = [doc_id for doc_id in predicted.evidence if doc_id not in allowed]
            invalid_ids += len(stray)
            invalid_rows += bool(stray)
    return {
        "decisions": len(by_key),
        "correct": correct,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "evidence_supplied": evidence_supplied,
        "invalid_rows": invalid_rows,
        "invalid_ids": invalid_ids,
        "route_counts": dict(
            sorted(Counter(row.route for row in predictions).items())
        ),
        "errors": {
            f"{gold}->{predicted}": count
            for (gold, predicted), count in sorted(
                Counter(
                    (
                        answers[(row.case_id, row.person_id)]["route"],
                        row.route,
                    )
                    for row in predictions
                    if answers[(row.case_id, row.person_id)]["route"] != row.route
                ).items()
            )
        },
    }


def _paired_flips(
    cases: tuple[EvalCase, ...],
    predictions: list[Prediction],
    answers: dict[tuple[str, str], dict],
) -> list[dict[str, object]]:
    """Show each paired family's routes on both incoming documents."""
    by_case = {case.case_id: case for case in cases}
    by_family: dict[str, list[str]] = {}
    for case in cases:
        by_family.setdefault(case.family_id, []).append(case.case_id)
    predicted = {(row.case_id, row.person_id): row.route for row in predictions}
    flips: list[dict[str, object]] = []
    for family_id, case_ids in sorted(by_family.items()):
        if len(case_ids) != 2:
            continue
        left, right = sorted(case_ids)
        routes = []
        for case_id in (left, right):
            case = by_case[case_id]
            routes.append(
                {
                    "case_id": case_id,
                    "relatives": [
                        {
                            "person_id": relative.person_id,
                            "gold": answers[(case_id, relative.person_id)]["route"],
                            "predicted": predicted[(case_id, relative.person_id)],
                        }
                        for relative in case.relatives
                    ],
                }
            )
        flips.append({"family_id": family_id, "runs": routes})
    return flips


def run_pilot(
    pilot_dir: Path, label: str = "clinvar-historical-reclassification"
) -> dict[str, object]:
    """Run KinRecall and the keyword baseline on both splits and score them.

    Args:
        pilot_dir: Directory holding the rendered inputs and answers.
        label: Pilot name recorded at the top of the report.

    Returns:
        The report dictionary, also written to `report.json` in `pilot_dir`.
    """
    archive = load_archive(pilot_dir)
    report: dict[str, object] = {"pilot": label, "splits": {}}
    for split in ("dev", "challenge"):
        cases = archive.split(split)
        answers = _read_answers(pilot_dir / "answers" / f"{split}.jsonl")
        kin_predictions = predict_archive(archive, split)
        keyword_rows = [
            prediction
            for case in cases
            for prediction in keyword_predictions(case)
        ]
        kin_path = pilot_dir / f"{split}_predictions.jsonl"
        keyword_path = pilot_dir / f"keyword_{split}_predictions.jsonl"
        write_predictions(kin_path, kin_predictions)
        write_predictions(keyword_path, keyword_rows)
        scores = {}
        for method, path in (("kinrecall", kin_path), ("keyword", keyword_path)):
            completed = subprocess.run(
                [sys.executable, "score.py", split, str(path)],
                cwd=pilot_dir,
                capture_output=True,
                text=True,
                check=False,
            )
            scores[method] = {
                "returncode": completed.returncode,
                "stdout": completed.stdout.strip(),
                "stderr": completed.stderr.strip(),
            }
        report["splits"][split] = {
            "runs": len(cases),
            "families": len({case.family_id for case in cases}),
            "decisions": len(answers),
            "kinrecall": _metrics(cases, kin_predictions, answers),
            "keyword": _metrics(cases, keyword_rows, answers),
            "paired": _paired_flips(cases, kin_predictions, answers),
            "scorer": scores,
        }
    (pilot_dir / "report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


def default_pilot_dir() -> Path:
    """The repo's `eval-clinvar-pilot` directory."""
    return Path(__file__).resolve().parents[3] / "eval-clinvar-pilot"


def main(argv: list[str] | None = None) -> int:
    """Render and/or run the ClinVar-inspired pilot from the command line.

    With neither `--write` nor `--run`, does both.

    Args:
        argv: Command-line arguments; defaults to `sys.argv[1:]`.

    Returns:
        Process exit code, always 0 on success.
    """
    parser = argparse.ArgumentParser(
        description="Render and run the ClinVar-inspired synthetic pilot split."
    )
    parser.add_argument("--pilot-dir", type=Path, default=None)
    parser.add_argument("--write", action="store_true", help="Render inputs and answers.")
    parser.add_argument("--run", action="store_true", help="Run predictions and score.")
    args = parser.parse_args(argv)
    pilot_dir = args.pilot_dir or default_pilot_dir()
    do_write = args.write or not (args.write or args.run)
    do_run = args.run or not (args.write or args.run)
    if do_write:
        facts = load_facts(pilot_dir / "facts.json")
        provenance = load_provenance(pilot_dir / "provenance.json")
        counts = write_pilot(pilot_dir, facts, provenance)
        print(
            "rendered pilot: "
            f"{counts['families']} families, {counts['runs']} runs, "
            f"{counts['decisions']} decisions "
            f"(dev {counts['dev_families']} families, "
            f"challenge {counts['challenge_families']} families)"
        )
    if do_run:
        report = run_pilot(pilot_dir)
        for split, data in report["splits"].items():
            print(f"{split}: {data['runs']} runs, {data['families']} families, {data['decisions']} decisions")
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
