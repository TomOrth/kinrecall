"""The compact evaluation report the comparison runner writes and the UI reads.

The report holds only local synthetic software results. A measure is either a
number or an explicit reason it is unavailable, so a missing token count or
price never renders as a zero. Split provenance travels with the numbers so a
reused split is never presented as a fresh holdout.
"""

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, model_validator


class Measure(BaseModel):
    """A number, or why it could not be measured."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: float | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def one_of_value_or_reason(self) -> "Measure":
        if self.value is None and not self.reason:
            raise ValueError("a measure needs a value or an unavailable reason")
        if self.value is not None and self.reason is not None:
            raise ValueError("a measure cannot be both measured and unavailable")
        return self

    @classmethod
    def measured(cls, value: float | int) -> "Measure":
        return cls(value=float(value))

    @classmethod
    def unavailable(cls, reason: str) -> "Measure":
        return cls(reason=reason)


class MethodInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    label: str
    description: str


class SplitInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    label: str
    runs: int
    families: int
    decisions: int
    provenance: str
    fresh_holdout: bool
    flags: tuple[str, ...]
    note: str


class MethodSplitResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    method: str
    split: str
    available: bool
    unavailable_reason: str | None = None
    decisions: int | None = None
    correct: int | None = None
    tp: int | None = None
    fp: int | None = None
    fn: int | None = None
    precision: float | None = None
    recall: float | None = None
    errors: int | None = None
    error_details: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    #: Raw operational counts the brief asks for. None means unavailable.
    evidence_supplied: int | None = None
    cited_ids: int | None = None
    invalid_rows: int | None = None
    invalid_ids: int | None = None
    cross_family_ids: int | None = None
    cross_family_predictions: int | None = None
    routed_reviews: int | None = None
    duplicate_tasks: int | None = None
    latency_samples: int | None = None
    latency_median_ms: Measure
    latency_max_ms: Measure
    prompt_tokens: Measure
    completion_tokens: Measure
    total_tokens: Measure
    cost_usd: Measure
    #: What the latency numbers time: upload_to_preview, keyword_search,
    #: model_call or unavailable.
    latency_measure: str = "upload_to_preview"


class SplitOperational(BaseModel):
    """Per-split operational counts, independent of route accuracy."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    split: str
    qualifying_cases: int
    routed_reviews: int
    duplicate_tasks: int
    upload_to_preview_median_ms: Measure
    upload_to_preview_max_ms: Measure
    cross_family_ids: dict[str, int] = {}
    cross_family_predictions: dict[str, int] = {}


class PairedCaseRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    person_id: str
    gold: str
    predictions: dict[str, str | None]


class PairedCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    amendment_text: str
    routes: tuple[PairedCaseRoute, ...]


class PairedChange(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    left: str
    right: str
    family_id: str
    split: str
    cases: tuple[PairedCase, ...]


class FailureDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str
    person_id: str
    date: str
    kind: str
    text: str


class FailureCase(BaseModel):
    """One case's family-scoped inputs, for inspecting any failure in it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    split: str
    family_id: str
    index_person: str
    relatives: tuple[str, ...]
    amendment_text: str
    documents: tuple[FailureDocument, ...]


class Failure(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    split: str
    case_id: str
    person_id: str
    gold_route: str
    predictions: dict[str, str | None]
    evidence: dict[str, tuple[str, ...]]
    errors: dict[str, str | None]


class EvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    notice: str
    model_name: str | None = None
    model_settings: tuple[str, ...] = ()
    methods: tuple[MethodInfo, ...]
    splits: tuple[SplitInfo, ...]
    results: tuple[MethodSplitResult, ...]
    paired: tuple[PairedChange, ...]
    failure_cases: tuple[FailureCase, ...]
    failures: tuple[Failure, ...]
    operational: tuple[SplitOperational, ...] = ()


def write_report(path: Path, report: EvaluationReport) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")


def read_report(path: Path) -> EvaluationReport:
    """Parse the stored report at the boundary, so the UI gets typed values."""
    return EvaluationReport.model_validate(json.loads(path.read_text(encoding="utf-8")))
