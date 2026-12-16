"""Typed events and evidence references for the KinRecall demo domain.

SQLite stores the original documents verbatim. These models describe the
typed event layer that document extraction fills in later. Every clinical
claim must point back at verbatim evidence in a stored document.
"""

import re
from collections.abc import Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

#: The document kinds the demo stores in `reports`.
DocumentType = Literal[
    "lab_report", "test_result", "discharge_letter", "clinic_note", "letter"
]

#: Fields that assert a clinical fact rather than describe the document.
CLAIM_FIELDS = (
    "variant_key",
    "classification",
    "test_result",
    "plan",
    "stated_reason",
    "uncertainty",
)

#: Fields an amendment asserts. A report reference is metadata, not a claim.
AMENDMENT_CLAIM_FIELDS = (
    "variant_key",
    "previous_classification",
    "revised_classification",
)

#: Fields one additional finding asserts.
FINDING_CLAIM_FIELDS = (
    "variant_key",
    "classification",
)

#: Classifications the amendment gate treats as potentially causal. A second
#: uncertain finding is not settled, so it leaves the single-variant rule.
CAUSAL_CLASSIFICATIONS = (
    "pathogenic",
    "likely pathogenic",
    "variant of uncertain significance",
)

#: Classifications that settle a finding as not causal.
NON_CAUSAL_CLASSIFICATIONS = (
    "benign",
    "likely benign",
)

#: The revision the single-variant workflow triggers on: a finding the report
#: called pathogenic or likely pathogenic, revised to a classification that no
#: longer supports the family screening decision. A change inside either list,
#: such as pathogenic to likely pathogenic, is not this revision.
DOWNGRADE_FROM = ("pathogenic", "likely pathogenic")
DOWNGRADE_TO = ("variant of uncertain significance", "likely benign", "benign")

#: How a report describes findings beyond the one it was issued about.
#: `none_documented` is the report stating that no other causal finding was
#: reported. `not_stated` is silence, which is not the same claim.
AdditionalFindingsStatus = Literal[
    "reported", "none_documented", "not_stated", "ambiguous"
]

#: What the single-variant rule can conclude from one report.
SingleVariantVerdict = Literal[
    "single_variant", "multiple_causal_findings", "specialist_review"
]

#: Whether two records were issued by the same laboratory.
LaboratoryMatch = Literal["same", "different", "unknown"]


def missing_evidence_claims(
    claims: Sequence[str],
    evidence: list["EvidenceRef"],
    claim_evidence: dict[str, list["EvidenceRef"]],
) -> list[str]:
    """Name the stated claims with no evidence reference of their own.

    A claim counts as supported only when its entry in `claim_evidence`
    names references from `evidence`. A pooled list cannot say which
    excerpt carries which claim.
    """
    return [
        name
        for name in claims
        if not claim_evidence.get(name)
        or any(ref not in evidence for ref in claim_evidence[name])
    ]


class Span(BaseModel):
    """A half-open character range in one stored document.

    The range is what the app highlights when a counselor opens the source.
    An empty or reversed range cannot be built.
    """

    start: int = Field(ge=0)
    end: int = Field(ge=0)

    @model_validator(mode="after")
    def end_follows_start(self) -> "Span":
        """Reject an empty or reversed span.

        Returns:
            The validated span.

        Raises:
            ValueError: `end` is not greater than `start`.
        """
        if self.end <= self.start:
            raise ValueError(f"span end {self.end} must follow start {self.start}")
        return self


class EvidenceRef(BaseModel):
    """A verbatim quote tied to one location in one stored document.

    `span` is set by extraction, which derives it from an exact match in the
    stored text. A reference a human writes may leave it out.
    """

    document_id: str
    quote: str
    locator: str
    span: Span | None = None


class Finding(BaseModel):
    """One reported finding beyond the primary one, with its own evidence.

    The report's primary finding stays on the event's own `variant_key` and
    `classification`, so the single-variant path reads the same fields it
    always has. A `Finding` is any other finding the same report states.
    """

    variant_key: str | None = None
    classification: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)
    #: The evidence references that state each claim's own value.
    claim_evidence: dict[str, list[EvidenceRef]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def claims_carry_evidence(self) -> "Finding":
        """Reject a finding that states a claim with no evidence of its own.

        Returns:
            The validated finding.

        Raises:
            ValueError: A stated claim lacks its own evidence reference.
        """
        stated = [
            name for name in FINDING_CLAIM_FIELDS if getattr(self, name) is not None
        ]
        unsupported = missing_evidence_claims(stated, self.evidence, self.claim_evidence)
        if unsupported:
            raise ValueError(
                f"finding {self.variant_key} asserts {', '.join(unsupported)} "
                "with no evidence reference of its own"
            )
        return self


class ClinicalEvent(BaseModel):
    """One typed event extracted from one document.

    The demo documents state different subsets of the clinical fields, so
    they are optional. A document that asserts a claim must reference the
    evidence it asserts it from.
    """

    document_id: str
    family_id: str
    person_id: str
    document_type: str
    event_date: date
    #: The laboratory that issued the document, from ingestion metadata.
    #: None means the stored record carries no laboratory identity.
    laboratory_id: str | None = None
    variant_key: str | None = None
    classification: str | None = None
    test_result: Literal["positive", "negative", "not_tested", None] = None
    plan: str | None = None
    stated_reason: str | None = None
    uncertainty: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)

    #: The evidence references that state each claim's own value. A claim
    #: field with no entry was not supported and extraction dropped it.
    claim_evidence: dict[str, list[EvidenceRef]] = Field(default_factory=dict)

    #: Findings the report states beyond the primary one, each with the
    #: classification the report gives it and the quotes that state it.
    additional_findings: list[Finding] = Field(default_factory=list)
    #: Whether the report documents the absence of another causal finding.
    additional_findings_status: AdditionalFindingsStatus = "not_stated"

    @model_validator(mode="after")
    def claims_carry_evidence(self) -> "ClinicalEvent":
        """Reject a clinical event that states a claim with no evidence of its own.

        Returns:
            The validated event.

        Raises:
            ValueError: A stated claim lacks its own evidence reference.
        """
        stated = [name for name in CLAIM_FIELDS if getattr(self, name) is not None]
        unsupported = missing_evidence_claims(stated, self.evidence, self.claim_evidence)
        if unsupported:
            raise ValueError(
                f"{self.document_id} asserts {', '.join(unsupported)} "
                "with no evidence reference of its own"
            )
        return self

    @model_validator(mode="after")
    def findings_are_consistent(self) -> "ClinicalEvent":
        """`reported` means a finding is present, and every finding is citable."""
        reported = self.additional_findings_status == "reported"
        if bool(self.additional_findings) != reported:
            raise ValueError(
                f"{self.document_id} states additional_findings_status "
                f"{self.additional_findings_status} with "
                f"{len(self.additional_findings)} additional findings"
            )
        stray = [
            reference
            for finding in self.additional_findings
            for reference in finding.evidence
            if reference not in self.evidence
        ]
        if stray:
            raise ValueError(
                f"{self.document_id} cites finding evidence outside its own evidence"
            )
        return self


class AmendmentEvent(BaseModel):
    """One typed amendment: the finding it revises and both classifications.

    The report reference comes from the stored row. A letter that names a
    different report is surfaced by extraction, not written over the record.
    """

    amendment_id: str
    family_id: str
    names_report_id: str | None = None
    #: The laboratory that issued the amendment, from ingestion metadata.
    laboratory_id: str | None = None
    event_date: date
    variant_key: str | None = None
    previous_classification: str | None = None
    revised_classification: str | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)
    #: The evidence references that state each claim's own value.
    claim_evidence: dict[str, list[EvidenceRef]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def claims_carry_evidence(self) -> "AmendmentEvent":
        """Reject an amendment that states a claim with no evidence of its own.

        Returns:
            The validated amendment.

        Raises:
            ValueError: A stated claim lacks its own evidence reference.
        """
        stated = [
            name
            for name in AMENDMENT_CLAIM_FIELDS
            if getattr(self, name) is not None
        ]
        unsupported = missing_evidence_claims(stated, self.evidence, self.claim_evidence)
        if unsupported:
            raise ValueError(
                f"{self.amendment_id} asserts {', '.join(unsupported)} "
                "with no evidence reference of its own"
            )
        return self


def normalize_term(value: str | None) -> str | None:
    """One stated term as it compares, or None when the record states nothing.

    Laboratory keys and classifications both arrive from several systems with
    padding and casing differences, so one normalization rule serves both. A
    blank string is absence, never a value that could match another blank.
    """
    if value is None:
        return None
    return " ".join(value.split()).casefold() or None


def is_trigger_downgrade(*, previous: str | None, revised: str | None) -> bool:
    """Whether one revision is the downgrade the single-variant rule triggers on.

    Both classifications must be stated. An unknown term is not a downgrade,
    so an amendment the domain cannot read leaves the workflow closed.
    """
    return (
        normalize_term(previous) in DOWNGRADE_FROM
        and normalize_term(revised) in DOWNGRADE_TO
    )


def match_laboratory(
    *, amendment: str | None, report: str | None
) -> LaboratoryMatch:
    """Whether an amendment and the report it revises share one laboratory.

    Two absent keys are `unknown`, not `same`. A missing identity cannot
    prove the records agree, and the gate must defer rather than assume it.
    """
    left, right = normalize_term(amendment), normalize_term(report)
    if left is None or right is None:
        return "unknown"
    return "same" if left == right else "different"


def classification_causality(
    classification: str | None,
) -> Literal["causal", "non_causal", "unknown"]:
    """What one stated classification settles about a finding.

    A classification the domain does not know is `unknown`, so a finding it
    cannot settle leaves the single-variant rule for a specialist.
    """
    if classification is None:
        return "unknown"
    normalized = " ".join(classification.split()).casefold()
    if normalized in CAUSAL_CLASSIFICATIONS:
        return "causal"
    if normalized in NON_CAUSAL_CLASSIFICATIONS:
        return "non_causal"
    return "unknown"


#: The kinds of plan one stored record states. The route engine reads this
#: instead of the plan wording, so one table maps words to a kind and the
#: routing logic never parses a sentence twice.
PlanKind = Literal["discharge", "resume", "evidence_request", "hypothetical", "other"]

#: Ordered terms for each plan kind. The first kind whose terms occur wins, so
#: a conditional plan ("would have discharged") is `hypothetical` and never a
#: discharge the clinic carried out. A term matches a whole word or phrase, so
#: "ended" never matches inside "extended".
PLAN_TERMS: tuple[tuple[PlanKind, tuple[str, ...]], ...] = (
    (
        "hypothetical",
        (
            "would have",
            "would be",
            "if the",
            "hypothetical",
            "planning note",
            "consider",
            "possible",
            "future",
            "deferred",
            "asks whether",
        ),
    ),
    (
        "resume",
        (
            "resumed",
            "resume",
            "restarted",
            "returned to",
            "re-entered",
            "reopened",
            "re-enrolled",
            "reinstated",
            "recommenced",
            "remains active",
            "remains current",
            "remains under",
            "not discontinued",
            "ongoing",
            "continues under",
            "continues with",
            "continues in",
            "continues regular",
            "continues annual",
            "continues surveillance",
            "continues hcm",
            "continues to attend",
            "attends the",
            "attends our",
            "attends clinic",
            "attends yearly",
            "yearly for hcm",
        ),
    ),
    (
        "evidence_request",
        (
            "requested the original",
            "request the original",
            "awaiting the original",
            "requested the report",
            "requested",
        ),
    ),
    (
        "discharge",
        (
            "discharged",
            "discharge",
            "released",
            "screening ended",
            "surveillance ended",
            "no longer under",
            "no longer scheduled",
            "no longer",
            "stop",
            "stops",
            "stopped",
            "stopping",
            "closed",
            "closing",
            "ended",
            "ending",
            "ceased",
            "ceasing",
            "cessation",
            "discontinued",
            "discontinuing",
            "concluded",
            "concluding",
            "no further",
            "off the screening list",
            "removed from the recall list",
            "without further",
        ),
    ),
)

#: The words that name the clinic's own HCM service. A discharge that names
#: none of them is not the causal HCM discharge a route may rely on.
HCM_TERMS = (
    "hcm",
    "hypertrophic cardiomyopathy",
    "family screening",
    "surveillance",
    "inherited heart",
    "cardiac screening",
)

#: The words a stated reason uses to say the finding was not inherited.
FINDING_ABSENCE_TERMS = (
    "did not inherit",
    "not inherit",
    "absent",
    "absence",
    "negative",
    "no evidence of",
    "was not found",
    "not found",
    "not detected",
    "excluded",
    "exclusion",
    "did not carry",
    "not carry",
    "not present",
    "was not present",
)

#: The phrases a note uses to point at the family finding without repeating its
#: key. A note may say "the family variant" or "owing to that exclusion".
FINDING_REFERENCE_TERMS = (
    "family variant",
    "familial variant",
    "family finding",
    "familial finding",
    "family assay",
    "familial assay",
    "family study",
    "familial study",
    "family change",
    "familial change",
    "family result",
    "familial result",
    "family test",
    "familial test",
    "that exclusion",
    "this exclusion",
    "the exclusion",
    "that result",
    "this result",
    "the result",
    "that finding",
    "this finding",
    "the finding",
    "the assay",
    "the above",
)

#: Any identifier that names one finding. A reason that names a different one
#: is about that finding, so it cannot support this one.
VARIANT_TOKEN = re.compile(r"\b(?:c\.[^\s,;]+|MOCK-\d+|V\d+)\b", re.IGNORECASE)

#: The phrases a stated reason uses to point at an earlier statement without
#: repeating it, such as "in view of that result" or "on that basis". The
#: extraction adapter uses them to join two sentences in one document, and the
#: route layer uses them to join a discharge to an earlier document in the
#: same relative's chain.
DEICTIC_MARKERS = (
    "on that basis",
    "on this basis",
    "on the basis of that",
    "on the basis of this",
    "given that",
    "given this",
    "based on that",
    "based on this",
    "for that reason",
    "for this reason",
    "owing to that",
    "because of that",
    "this is why",
    "given the above",
    "in view of that",
    "following that",
    "as a result",
    "due to the",
)

#: The words a record uses to withdraw a result it issued.
WITHDRAWAL_TERMS = (
    "withdrawn",
    "withdrew",
    "issued in error",
    "in error",
    "retracted",
    "void",
    "no longer valid",
)


def _contains_word(text: str, word: str) -> bool:
    """Whether one whole token occurs, so V1 never matches inside V17."""
    start = 0
    while (index := text.find(word, start)) >= 0:
        end = index + len(word)
        before, after = text[index - 1 : index], text[end : end + 1]
        if not before.isalnum() and not after.isalnum():
            return True
        start = index + 1
    return False


def plan_kind(plan: str | None) -> PlanKind | None:
    """Which kind of plan one record states, or None when it states none.

    A plan the vocabulary does not know is `other`, never the kind a route
    needs, so an unfamiliar sentence cannot open or close a review. Terms
    match whole words, so "ended" never matches inside "extended".
    """
    lowered = normalize_term(plan)
    if lowered is None:
        return None
    for kind, terms in PLAN_TERMS:
        if any(_contains_word(lowered, term) for term in terms):
            return kind
    return "other"


def mentions_hcm(statement: str | None) -> bool:
    """Whether one statement names the clinic's own HCM service."""
    lowered = normalize_term(statement)
    return lowered is not None and any(term in lowered for term in HCM_TERMS)


def states_finding_absence(reason: str | None, variant_key: str | None) -> bool:
    """Whether one stated reason says the finding was not inherited or absent.

    The reason must carry an absence term and identify the finding. It may name
    the finding's own key, or point at it as "the family variant". A reason
    that names a different finding is about that finding, so it supports
    nothing here.
    """
    lowered = normalize_term(reason)
    finding = normalize_term(variant_key)
    if lowered is None or finding is None:
        return False
    if not any(term in lowered for term in FINDING_ABSENCE_TERMS):
        return False
    named = {token.casefold() for token in VARIANT_TOKEN.findall(lowered)}
    if named:
        return finding in named
    return any(term in lowered for term in FINDING_REFERENCE_TERMS)


def points_at_prior_statement(reason: str | None) -> bool:
    """Whether one stated reason points at an earlier statement it does not repeat.

    A discharge whose reason only points back states no absence of its own, so
    the chain it belongs to, not the sentence, has to supply the result the
    reason points at.
    """
    lowered = normalize_term(reason)
    return lowered is not None and any(marker in lowered for marker in DEICTIC_MARKERS)


def states_result_withdrawal(*statements: str | None) -> bool:
    """Whether one record states that a result it issued was withdrawn."""
    return any(
        lowered is not None
        and any(term in lowered for term in WITHDRAWAL_TERMS)
        for lowered in map(normalize_term, statements)
    )


def single_variant_verdict(event: ClinicalEvent) -> SingleVariantVerdict:
    """What the single-variant rule can conclude from one report.

    The report qualifies only when it documents the absence of another causal
    finding, or states findings whose classifications are all benign. Silence
    and a classification the domain cannot settle both need a specialist, so
    the rule never runs on a guess.
    """
    causality = [
        classification_causality(finding.classification)
        for finding in event.additional_findings
    ]
    if "causal" in causality:
        return "multiple_causal_findings"
    if "unknown" in causality or event.additional_findings_status == "ambiguous":
        return "specialist_review"
    if event.additional_findings_status in ("none_documented", "reported"):
        return "single_variant"
    return "specialist_review"
