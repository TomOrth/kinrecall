"""Typed extraction for one authorized document.

One document goes in. One typed event comes out, or the issues that stopped
it. Identity (document ID, family, person, type, date) comes from the stored
row and never from the adapter, so a reply cannot claim to describe another
record or another family.

A claim survives only when its quote occurs verbatim in the stored text. The
verified quote keeps the character span the app highlights, so a counselor
opens the exact words rather than a summary. A quote the text does not
contain is rejected and surfaced; it never becomes evidence.

A quote must also state the claim it supports. After quote verification, each
claim field is matched against the surviving quotes for its own value: a
variant identifier as a whole token, a classification as a terminology term,
a test result outside a negation, and every other field as a substring. A
claim no quote states is dropped from the event and reported as
`unsupported_claim`. The check is deterministic, so it proves which words
occur, never that the document means what the claim says; the limits are
documented in `docs/claim-evidence.md`.

A report may state findings beyond the primary one. Each one is verified
against its own quotes and becomes a `Finding` with its own classification and
evidence. The report's own statement that no further causal finding was
reported is a claim too: it survives only when a surviving quote says so, and
the event records `none_documented` only in that case. A report that is silent
is `not_stated`, which the gate must not read as absence.

The issuing laboratory is ingestion metadata. It reaches the adapter as
context and comes back on the event from the stored row, never from the reply.

This module reads the database and never writes to it, so extraction cannot
assign a review or create a task. The adapters live in `app.extraction.fireworks` and
`app.extraction.fixtures`; `app.extraction.model.build_extractor` picks one.
"""

import re
from datetime import date
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.access import Amendment, Document, FamilyScope
from app.core.domain import (
    AMENDMENT_CLAIM_FIELDS,
    CLAIM_FIELDS,
    FINDING_CLAIM_FIELDS,
    AdditionalFindingsStatus,
    AmendmentEvent,
    ClinicalEvent,
    DocumentType,
    EvidenceRef,
    Finding,
    Span,
    normalize_term,
)

#: A record kind the adapter may be given.
RecordType = DocumentType | Literal["amendment"]

#: What a counselor can be shown instead of a silent decision.
IssueCode = Literal[
    "unverified_quote",  # the source does not contain the quote
    "unsupported_claim",  # no surviving quote states the claim's value
    "missing_field",  # the document does not state a field its type must state
    "invalid_response",  # the adapter could not return a usable draft
    "unsupported_fixture",  # no recorded draft matches this document version
    "ambiguous",  # two readings the document leaves open
]

#: The fields a document of each type must state. A field the adapter leaves
#: empty becomes a review issue; extraction never invents one.
REQUIRED_FIELDS: dict[DocumentType, tuple[str, ...]] = {
    "lab_report": ("variant_key", "classification"),
    "test_result": ("variant_key", "test_result"),
    "discharge_letter": ("variant_key", "plan", "stated_reason"),
    "clinic_note": ("plan",),
    "letter": ("plan",),
}

#: The fields an amendment must state.
AMENDMENT_REQUIRED_FIELDS = (
    "variant_key",
    "names_report_id",
    "previous_classification",
    "revised_classification",
)


class ExtractionIssue(BaseModel):
    """One reason a counselor must look, tied to the record that raised it."""

    code: IssueCode
    record_id: str
    field: str | None = None
    detail: str


class ExtractionInput(BaseModel):
    """The one record an adapter may see, and nothing else.

    `laboratory_id` is ingestion metadata read from the stored row. It is
    carried so the adapter can read the letter in context, and it is never
    taken from the reply.
    """

    record_id: str
    record_kind: Literal["report", "amendment"]
    document_type: RecordType
    document_date: date
    text: str
    laboratory_id: str | None = None


#: Meta answers a model writes instead of leaving a field empty.
_PLACEHOLDER_FIELDS = frozenset(
    {
        "not stated",
        "not documented",
        "not specified",
        "not mentioned",
        "not provided",
        "not available",
        "not applicable",
        "none stated",
        "unspecified",
        "unknown",
        "n/a",
        "n.a.",
        "na",
        "null",
    }
)


#: Draft fields whose value is a classification term.
_CLASSIFICATION_FIELDS = (
    "classification",
    "previous_classification",
    "revised_classification",
)


def _normalized_field(value: object) -> object:
    """Strip a string, treating a blank or meta placeholder as absent.

    Args:
        value: Raw field value from the adapter.

    Returns:
        The stripped string, None when it was blank or a placeholder, or the
        value unchanged.
    """
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or stripped.lower() in _PLACEHOLDER_FIELDS:
            return None
        return stripped
    return value


class FindingDraft(BaseModel):
    """One further finding a report states, with the quotes that state it.

    A finding carries its own quotes, so a quote that supports a second
    finding cannot silently support the primary claim or another finding.
    """

    model_config = ConfigDict(extra="forbid")

    variant_key: str | None = None
    classification: str | None = None
    quotes: list[str] = Field(default_factory=list)

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_absent(cls, value: object) -> object:
        """Treat a blank string or meta placeholder as the field being absent.

        Args:
            value: Raw field value from the adapter.

        Returns:
            The stripped string, None when it was blank or a placeholder, or
            the value unchanged.
        """
        return _normalized_field(value)

    @field_validator("classification", mode="after")
    @classmethod
    def classification_is_canonical(cls, value: str | None) -> str | None:
        """Store a recognized classification as the domain compares it."""
        return canonical_classification(value)

    def claim_fields(self) -> list[str]:
        """The finding claims this draft states."""
        return [
            name for name in FINDING_CLAIM_FIELDS if getattr(self, name) is not None
        ]


class ExtractionDraft(BaseModel):
    """Adapter output, parsed at the boundary.

    The draft carries claims and quotes only. Identity fields are absent on
    purpose, and an adapter that returns one is rejected rather than trusted.
    A blank string means the document does not state the field.
    """

    model_config = ConfigDict(extra="forbid")

    variant_key: str | None = None
    classification: str | None = None
    previous_classification: str | None = None
    revised_classification: str | None = None
    names_report_id: str | None = None
    test_result: Literal["positive", "negative", "not_tested"] | None = None
    plan: str | None = None
    stated_reason: str | None = None
    uncertainty: str | None = None
    #: Findings beyond the primary one. `reported` is not a draft value: a
    #: non-empty list is what states it.
    additional_findings: list[FindingDraft] = Field(default_factory=list)
    #: `none_documented` is the document saying no further causal finding was
    #: reported, and it needs a quote that says so. `ambiguous` is the document
    #: leaving the question open. Blank means the document is silent.
    additional_findings_status: Literal["none_documented", "ambiguous"] | None = None
    quotes: list[str] = Field(default_factory=list)
    ambiguity: list[str] = Field(default_factory=list)

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_absent(cls, value: object) -> object:
        """Treat a blank string or meta placeholder as the field being absent.

        Args:
            value: Raw field value from the adapter.

        Returns:
            The stripped string, None when it was blank or a placeholder, or
            the value unchanged.
        """
        return _normalized_field(value)

    @field_validator(*_CLASSIFICATION_FIELDS, mode="after")
    @classmethod
    def classification_is_canonical(cls, value: str | None) -> str | None:
        """Store a recognized classification as the domain compares it."""
        return canonical_classification(value)

    def claim_fields(self) -> list[str]:
        """The report claims this draft states."""
        return [name for name in CLAIM_FIELDS if getattr(self, name) is not None]

    def amendment_claim_fields(self) -> list[str]:
        """The amendment claims this draft states."""
        return [
            name for name in AMENDMENT_CLAIM_FIELDS if getattr(self, name) is not None
        ]


class ExtractionAdapterError(Exception):
    """An adapter could not return a usable draft."""

    code: IssueCode = "invalid_response"


class UnsupportedFixtureError(ExtractionAdapterError):
    """No recorded draft matches the document ID and content."""

    code: IssueCode = "unsupported_fixture"


class QuoteNotVerbatim(Exception):
    """A quote the stored text does not contain character for character."""


class Extractor(Protocol):
    """One adapter. Given one authorized record, return one draft."""

    name: str

    def extract(self, source: ExtractionInput) -> ExtractionDraft:
        """Return one draft for one authorized record.

        Args:
            source: The record text and metadata to extract from.

        Returns:
            The adapter's draft.
        """
        ...

    def close(self) -> None:
        """Release any resources the adapter holds."""
        ...


class ReportExtraction(BaseModel):
    """Extraction outcome for one report: its typed event or its issues."""

    document_id: str
    event: ClinicalEvent | None
    issues: list[ExtractionIssue] = Field(default_factory=list)


class AmendmentExtraction(BaseModel):
    """Extraction outcome for one amendment: its typed event or its issues."""

    amendment_id: str
    event: AmendmentEvent | None
    issues: list[ExtractionIssue] = Field(default_factory=list)


def resolve_quote(text: str, quote: str) -> Span:
    """Return the span of the first exact occurrence of one quote.

    The comparison is exact. Case folding or whitespace repair would make the
    app highlight words the document does not contain.
    """
    if not quote.strip():
        raise QuoteNotVerbatim("an empty quote is not evidence")
    start = text.find(quote)
    if start < 0:
        raise QuoteNotVerbatim(quote)
    return Span(start=start, end=start + len(quote))


def paragraph_locator(text: str, span: Span) -> str:
    """Name the paragraph a span falls in."""
    return f"paragraph {text.count(chr(10), 0, span.start) + 1}"


def verify_quotes(
    source: ExtractionInput, quotes: list[str]
) -> tuple[list[EvidenceRef], list[ExtractionIssue]]:
    """Keep the quotes the stored text contains and report the rest."""
    references: list[EvidenceRef] = []
    issues: list[ExtractionIssue] = []
    for quote in quotes:
        try:
            span = resolve_quote(source.text, quote)
        except QuoteNotVerbatim:
            issues.append(
                ExtractionIssue(
                    code="unverified_quote",
                    record_id=source.record_id,
                    detail=quote,
                )
            )
            continue
        references.append(
            EvidenceRef(
                document_id=source.record_id,
                quote=quote,
                locator=paragraph_locator(source.text, span),
                span=span,
            )
        )
    return references, issues


#: The words a test result is stated with. A negated occurrence, such as
#: "not negative", supports nothing.
TEST_RESULT_TERMS: dict[str, tuple[str, ...]] = {
    "positive": ("positive", "detected", "inheritance of", "carries"),
    "negative": (
        "negative",
        "absent",
        "excluded",
        "exclusion",
        "not detected",
        "not found",
        "was not found",
        "not present",
        "was not present",
        "did not inherit",
        "not inherited",
        "did not carry",
        "not carry",
        "no evidence of",
    ),
    "not_tested": (
        "not tested",
        "not performed",
        "declined",
        "no specimen",
        "no test on file",
    ),
}

#: A result stated with the negator in front of the verb, such as "no MOCK-3105
#: detected". The negator can sit many words before the verb, so the four
#: character window in `_states_test_result` cannot see it.
_NEGATED_RESULT = re.compile(
    r"\b(?:no|not|without)\b[^.;]{0,60}?"
    r"\b(?:detect|detected|find|found|identify|identified|inherit\w*|carry|carried|present)\b",
    re.IGNORECASE,
)

#: The order a quote's result is read in. A test that was declined or never
#: received is not a negative result, so `not_tested` answers first.
_RESULT_ORDER: tuple[Literal["positive", "negative", "not_tested"], ...] = (
    "not_tested",
    "negative",
    "positive",
)


def _states_test_result(quote: str, value: str) -> bool:
    """Whether one quote states a specific test result value.

    Args:
        quote: Verbatim quote text.
        value: Result value to check for.

    Returns:
        True when the quote states that result without negation.
    """
    lowered = quote.casefold()
    if _NEGATED_RESULT.search(lowered):
        return value == "negative"
    for term in TEST_RESULT_TERMS[value]:
        start = 0
        while (index := lowered.find(term, start)) >= 0:
            window = lowered[max(0, index - 4) : index]
            if not window.endswith(_NEGATORS):
                return True
            start = index + 1
    return False


def stated_test_result(
    quote: str,
) -> Literal["positive", "negative", "not_tested"] | None:
    """The one test result a quote states, or None when it states none."""
    for value in _RESULT_ORDER:
        if _states_test_result(quote, value):
            return value
    return None


#: The classification terms a document may state. A claimed term is checked
#: against the longest one at its match, so "pathogenic" inside a quote that
#: says "likely pathogenic" supports nothing.
CLASSIFICATION_TERMS = (
    "variant of uncertain significance",
    "likely pathogenic",
    "likely benign",
    "pathogenic",
    "benign",
)

#: Terms that name one of `CLASSIFICATION_TERMS`. The eval archive writes
#: "uncertain significance" where the demo writes the full phrase, so one
#: table maps every form to the value the domain compares.
CLASSIFICATION_SYNONYMS: dict[str, str] = {
    "uncertain significance": "variant of uncertain significance",
}

_NEGATORS = ("not ", "no ", "n't ")

#: Fields whose value is an identifier and must match a whole token, so V1
#: never matches inside V17 and R1 never matches inside R10.
TOKEN_FIELDS = ("variant_key", "names_report_id")

#: The words a report documents the absence of another finding with. Both a
#: negator and a subject must occur, so a plain finding quote supports nothing.
_ABSENCE_NEGATORS = ("no ", "none", "not ", "without", "n't ")
_ABSENCE_SUBJECTS = ("finding", "variant", "pathogenic", "causal")

#: Phrases that state the report carries one finding and no other. A report
#: that says "single familial finding" documents the absence without a
#: negator, and the claim survives only because this phrase states it.
_SINGLE_FINDING_PHRASES = (
    "single familial finding",
    "single finding",
    "only familial finding",
    "no second",
    "no other",
)


def states_documented_absence(quote: str) -> bool:
    """Whether one quote states that no further causal finding was reported."""
    lowered = quote.casefold()
    if any(phrase in lowered for phrase in _SINGLE_FINDING_PHRASES):
        return True
    return any(negator in lowered for negator in _ABSENCE_NEGATORS) and any(
        subject in lowered for subject in _ABSENCE_SUBJECTS
    )


def _contains_token(quote: str, value: str) -> bool:
    """Whether `value` appears in `quote` as a whole token.

    Args:
        quote: Text to search.
        value: Token to look for.

    Returns:
        True when the token is bounded by non-alphanumeric characters.
    """
    start = 0
    while (index := quote.find(value, start)) >= 0:
        end = index + len(value)
        before, after = quote[index - 1 : index], quote[end : end + 1]
        if not before.isalnum() and not after.isalnum():
            return True
        start = index + 1
    return False


#: Every form a classification may be written as, longest first, with the
#: value it names.
_CLASSIFICATION_FORMS: tuple[tuple[str, str], ...] = tuple(
    sorted(
        [(term, term) for term in CLASSIFICATION_TERMS]
        + list(CLASSIFICATION_SYNONYMS.items()),
        key=lambda form: -len(form[0]),
    )
)


def canonical_classification(value: str | None) -> str | None:
    """One classification as the value the domain compares, or None.

    A stated term may carry an article or surrounding words ("a variant of
    uncertain significance"), so a single recognized mention is mapped to its
    canonical form instead of requiring the field to be the bare term.
    """
    lowered = normalize_term(value)
    if lowered is None:
        return None
    if lowered in CLASSIFICATION_SYNONYMS:
        return CLASSIFICATION_SYNONYMS[lowered]
    mentions = classification_mentions(value) if value is not None else []
    if len(mentions) == 1:
        return mentions[0][1]
    return lowered


def classification_mentions(text: str) -> list[tuple[int, str]]:
    """Every classification one text states, by position, in canonical form.

    A form covered by a longer form at the same place is dropped, so
    "pathogenic" inside "likely pathogenic" is not a separate mention.
    """
    lowered = text.casefold()
    mentions: list[tuple[int, str]] = []
    for form, canonical in _CLASSIFICATION_FORMS:
        start = 0
        while (index := lowered.find(form, start)) >= 0:
            if not _covered_by_longer_form(lowered, index, form):
                mentions.append((index, canonical))
            start = index + 1
    return sorted(mentions)


def _covered_by_longer_form(lowered: str, index: int, form: str) -> bool:
    """Whether a longer classification form covers the match at `index`.

    Args:
        lowered: Case-folded text being scanned.
        index: Start position of the shorter form's match.
        form: The shorter form that matched.

    Returns:
        True when a longer form ends at the same position and starts earlier.
    """
    return any(
        len(other) > len(form)
        and other.endswith(form)
        and lowered[:index].endswith(other[: -len(form)])
        for other, _ in _CLASSIFICATION_FORMS
    )


def _states_classification(quote: str, value: str) -> bool:
    """Whether one quote states a classification in canonical form.

    Args:
        quote: Verbatim quote text.
        value: Claimed classification, canonical or as the document phrases it.

    Returns:
        True when any mention in the quote canonicalizes to `value`.
    """
    wanted = canonical_classification(value)
    if wanted is None:
        return False
    return any(canonical == wanted for _, canonical in classification_mentions(quote))


def _claim_support(quote: str, field: str, value: str) -> bool:
    """Whether one quote states one claim's value."""
    if field in TOKEN_FIELDS:
        return _contains_token(quote, value)
    if field == "test_result":
        return _states_test_result(quote, value)
    if field.endswith("classification"):
        return _states_classification(quote, value)
    return value in quote


def verify_claims(
    source: ExtractionInput,
    claims: ExtractionDraft | FindingDraft,
    references: list[EvidenceRef],
    fields: list[str],
) -> tuple[list[ExtractionIssue], dict[str, list[EvidenceRef]]]:
    """Bind each claim to the references whose quote states its value.

    Returns the issues for the claims no reference states, and the
    claim-to-evidence map for the claims that survived.
    """
    issues: list[ExtractionIssue] = []
    claim_evidence: dict[str, list[EvidenceRef]] = {}
    for field in fields:
        value = getattr(claims, field)
        supported = [
            ref for ref in references if _claim_support(ref.quote, field, value)
        ]
        if supported:
            claim_evidence[field] = supported
            continue
        issues.append(
            ExtractionIssue(
                code="unsupported_claim",
                record_id=source.record_id,
                field=field,
                detail=f'no surviving quote states {field} "{value}"',
            )
        )
    return issues, claim_evidence


def _verified_findings(
    source: ExtractionInput, draft: ExtractionDraft
) -> tuple[list[Finding], list[ExtractionIssue]]:
    """Verify each stated finding against its own quotes.

    A finding with no verbatim quote, or with no quote that states its
    variant, is dropped and surfaced. A finding whose classification no quote
    states keeps the variant and loses the classification, which leaves the
    gate unable to settle it and sends the case to a specialist.
    """
    findings: list[Finding] = []
    issues: list[ExtractionIssue] = []
    for index, stated in enumerate(draft.additional_findings):
        label = f"additional_findings[{index}]"
        references, quote_issues = verify_quotes(source, stated.quotes)
        issues += [issue.model_copy(update={"field": label}) for issue in quote_issues]
        if not references:
            issues.append(
                ExtractionIssue(
                    code="unverified_quote",
                    record_id=source.record_id,
                    field=label,
                    detail=f"{label} kept no verbatim quote, so it was dropped",
                )
            )
            continue
        claim_issues, claim_evidence = verify_claims(
            source, stated, references, stated.claim_fields()
        )
        issues += [
            issue.model_copy(update={"field": f"{label}.{issue.field}"})
            for issue in claim_issues
        ]
        if stated.variant_key is None:
            issues.append(
                ExtractionIssue(
                    code="missing_field",
                    record_id=source.record_id,
                    field=f"{label}.variant_key",
                    detail=f"{label} states no variant_key, so it was dropped",
                )
            )
            continue
        if "variant_key" not in claim_evidence:
            continue
        findings.append(
            Finding(
                variant_key=stated.variant_key,
                classification=(
                    stated.classification
                    if "classification" in claim_evidence
                    else None
                ),
                evidence=references,
                claim_evidence=claim_evidence,
            )
        )
    return findings, issues


def _findings_status(
    source: ExtractionInput,
    draft: ExtractionDraft,
    findings: list[Finding],
    references: list[EvidenceRef],
) -> tuple[AdditionalFindingsStatus, list[ExtractionIssue]]:
    """Resolve what the report says about findings beyond the primary one.

    Documented absence is a claim, so it needs a quote that states it. A
    report that is silent stays `not_stated`, and an adapter that claims
    absence without a quote is surfaced rather than believed.
    """
    if findings:
        if draft.additional_findings_status == "none_documented":
            return "reported", [
                ExtractionIssue(
                    code="ambiguous",
                    record_id=source.record_id,
                    field="additional_findings_status",
                    detail=(
                        "the draft documents no further finding and also reports "
                        f"{len(findings)}, so the report needs a human read"
                    ),
                )
            ]
        return "reported", []
    if draft.additional_findings_status == "ambiguous":
        return "ambiguous", []
    if draft.additional_findings_status == "none_documented":
        if any(states_documented_absence(ref.quote) for ref in references):
            return "none_documented", []
        return "not_stated", [
            ExtractionIssue(
                code="unsupported_claim",
                record_id=source.record_id,
                field="additional_findings_status",
                detail=(
                    "no surviving quote states that no further causal finding "
                    "was reported, so the absence is not documented"
                ),
            )
        ]
    return "not_stated", []


def _pooled_evidence(
    references: list[EvidenceRef], findings: list[Finding]
) -> list[EvidenceRef]:
    """One evidence pool for the event, without repeating a reference."""
    pooled = list(references)
    for finding in findings:
        pooled += [ref for ref in finding.evidence if ref not in pooled]
    return pooled


def _verify_draft_claims(
    source: ExtractionInput,
    draft: ExtractionDraft,
    references: list[EvidenceRef],
    issues: list[ExtractionIssue],
    fields: list[str],
    remaining,
) -> tuple[ExtractionDraft, dict[str, list[EvidenceRef]], ExtractionIssue | None]:
    """Verify each stated claim, drop unsupported ones, and name a terminal gap.

    Report and amendment extraction share this pipeline: a claim survives only
    when a surviving quote states it, and a draft with no surviving claim
    becomes an explicit issue instead of an empty event.
    """
    claim_evidence: dict[str, list[EvidenceRef]] = {}
    if fields and references:
        claim_issues, claim_evidence = verify_claims(source, draft, references, fields)
        issues += claim_issues
        draft = draft.model_copy(
            update={field: None for field in fields if field not in claim_evidence}
        )
    if fields and not references:
        return (
            draft,
            claim_evidence,
            ExtractionIssue(
                code="unverified_quote",
                record_id=source.record_id,
                detail="no quote survived verification, so no claim was kept",
            ),
        )
    if fields and not remaining(draft):
        return (
            draft,
            claim_evidence,
            ExtractionIssue(
                code="unsupported_claim",
                record_id=source.record_id,
                detail=(
                    "no claim was supported by a surviving quote, so no claim was kept"
                ),
            ),
        )
    return draft, claim_evidence, None


def extract_report(
    scope: FamilyScope,
    document_id: str,
    *,
    extractor: Extractor,
    version_id: int | None = None,
) -> ReportExtraction:
    """Extract one report. The scope authorizes it before any text is read."""
    document = scope.read_document(document_id, version_id=version_id)
    source = report_input(document)
    draft, issues = _draft(extractor, source)
    if draft is None:
        return ReportExtraction(document_id=document_id, event=None, issues=issues)
    references, quote_issues = verify_quotes(source, draft.quotes)
    issues += quote_issues
    findings, finding_issues = _verified_findings(source, draft)
    issues += finding_issues
    findings_status, status_issues = _findings_status(
        source, draft, findings, references
    )
    issues += status_issues
    issues += _missing_fields(source, REQUIRED_FIELDS[document.document_type], draft)
    issues += _ambiguity(source, draft)

    claim_fields = draft.claim_fields()
    draft, claim_evidence, terminal = _verify_draft_claims(
        source,
        draft,
        references,
        issues,
        claim_fields,
        lambda candidate: candidate.claim_fields(),
    )
    if terminal is not None:
        return ReportExtraction(
            document_id=document_id, event=None, issues=[*issues, terminal]
        )

    return ReportExtraction(
        document_id=document_id,
        event=ClinicalEvent(
            document_id=document.document_id,
            family_id=document.family_id,
            person_id=document.person_id,
            document_type=document.document_type,
            event_date=document.document_date,
            laboratory_id=document.laboratory_id,
            variant_key=draft.variant_key,
            classification=draft.classification,
            test_result=draft.test_result,
            plan=draft.plan,
            stated_reason=draft.stated_reason,
            uncertainty=draft.uncertainty,
            evidence=_pooled_evidence(references, findings),
            claim_evidence=claim_evidence,
            additional_findings=findings,
            additional_findings_status=findings_status,
        ),
        issues=issues,
    )


def extract_amendment(
    scope: FamilyScope,
    amendment_id: str,
    *,
    extractor: Extractor,
    version_id: int | None = None,
) -> AmendmentExtraction:
    """Extract one amendment. The scope authorizes it before any text is read."""
    amendment = scope.read_amendment(amendment_id, version_id=version_id)
    source = amendment_input(amendment)
    draft, issues = _draft(extractor, source)
    if draft is None:
        return AmendmentExtraction(amendment_id=amendment_id, event=None, issues=issues)
    references, quote_issues = verify_quotes(source, draft.quotes)
    issues += quote_issues
    issues += _missing_fields(source, AMENDMENT_REQUIRED_FIELDS, draft)
    issues += _ambiguity(source, draft)

    if (
        draft.names_report_id is not None
        and draft.names_report_id != amendment.names_report_id
    ):
        issues.append(
            ExtractionIssue(
                code="ambiguous",
                record_id=amendment_id,
                field="names_report_id",
                detail=(
                    f"the letter names {draft.names_report_id}; "
                    f"the stored record names {amendment.names_report_id}"
                ),
            )
        )

    if (
        references
        and draft.names_report_id is not None
        and not any(
            _contains_token(ref.quote, draft.names_report_id) for ref in references
        )
    ):
        issues.append(
            ExtractionIssue(
                code="unsupported_claim",
                record_id=amendment_id,
                field="names_report_id",
                detail=(
                    f"no surviving quote states names_report_id "
                    f'"{draft.names_report_id}"'
                ),
            )
        )

    claim_fields = draft.amendment_claim_fields()
    draft, claim_evidence, terminal = _verify_draft_claims(
        source,
        draft,
        references,
        issues,
        claim_fields,
        lambda candidate: candidate.amendment_claim_fields(),
    )
    if terminal is not None:
        return AmendmentExtraction(
            amendment_id=amendment_id, event=None, issues=[*issues, terminal]
        )

    return AmendmentExtraction(
        amendment_id=amendment_id,
        event=AmendmentEvent(
            amendment_id=amendment.amendment_id,
            family_id=amendment.family_id,
            names_report_id=amendment.names_report_id,
            laboratory_id=amendment.laboratory_id,
            event_date=amendment.document_date,
            variant_key=draft.variant_key,
            previous_classification=draft.previous_classification,
            revised_classification=draft.revised_classification,
            evidence=references,
            claim_evidence=claim_evidence,
        ),
        issues=issues,
    )


def report_input(document: Document) -> ExtractionInput:
    """What an adapter sees for one authorized report."""
    return ExtractionInput(
        record_id=document.document_id,
        record_kind="report",
        document_type=document.document_type,
        document_date=document.document_date,
        text=document.original_text,
        laboratory_id=document.laboratory_id,
    )


def amendment_input(amendment: Amendment) -> ExtractionInput:
    """What an adapter sees for one authorized amendment."""
    return ExtractionInput(
        record_id=amendment.amendment_id,
        record_kind="amendment",
        document_type="amendment",
        document_date=amendment.document_date,
        text=amendment.original_text,
        laboratory_id=amendment.laboratory_id,
    )


def _draft(
    extractor: Extractor, source: ExtractionInput
) -> tuple[ExtractionDraft | None, list[ExtractionIssue]]:
    """Ask one adapter. A failed reply is not a draft that states nothing."""
    try:
        return extractor.extract(source), []
    except ExtractionAdapterError as error:
        return None, [
            ExtractionIssue(
                code=error.code,
                record_id=source.record_id,
                detail=str(error),
            )
        ]


def _missing_fields(
    source: ExtractionInput, required: tuple[str, ...], draft: ExtractionDraft
) -> list[ExtractionIssue]:
    """One missing-field issue for each required field the draft leaves absent.

    Args:
        source: The record the draft was extracted from.
        required: Field names the document type must state.
        draft: The parsed extraction draft.

    Returns:
        An issue per missing required field.
    """
    return [
        ExtractionIssue(
            code="missing_field",
            record_id=source.record_id,
            field=name,
            detail=f"Extraction did not identify {name} in this {source.document_type}.",
        )
        for name in required
        if getattr(draft, name) is None
    ]


def _ambiguity(
    source: ExtractionInput, draft: ExtractionDraft
) -> list[ExtractionIssue]:
    """One ambiguous issue for each ambiguity note the draft carries.

    Args:
        source: The record the draft was extracted from.
        draft: The parsed extraction draft.

    Returns:
        An issue per ambiguity note.
    """
    return [
        ExtractionIssue(code="ambiguous", record_id=source.record_id, detail=note)
        for note in draft.ambiguity
    ]


class EvidenceQuote(BaseModel):
    """One verified quote in a stored record, and the claims it states.

    `start` and `end` are the half-open character range in the record's own
    text, so the app highlights the words the document contains. `locator` is
    the paragraph label extraction computed, so the pane can show where the
    quote sits. `claims` is empty for a quote that only proves a reference,
    such as the report an amendment names.
    """

    start: int
    end: int
    quote: str
    locator: str = "document"
    claims: list[str] = Field(default_factory=list)


class RecordEvidence(BaseModel):
    """One stored record as the source view reads it.

    The text is verbatim. Every quote in `quotes` was verified against it, and
    `issues` is what extraction could not prove, so a record with no quotes
    still shows the counselor why.
    """

    record_id: str
    record_kind: Literal["report", "amendment"]
    document_type: RecordType
    record_date: date
    person_id: str | None = None
    laboratory_id: str | None = None
    source_location: str = ""
    text: str
    quotes: list[EvidenceQuote] = Field(default_factory=list)
    issues: list[ExtractionIssue] = Field(default_factory=list)


def _claim_names(
    event: ClinicalEvent | AmendmentEvent,
) -> dict[tuple[int, int], list[str]]:
    """Which claims each verified quote states, keyed by its character span."""
    names: dict[tuple[int, int], list[str]] = {}
    sources = [event.claim_evidence]
    sources += [
        finding.claim_evidence for finding in getattr(event, "additional_findings", [])
    ]
    for claim_evidence in sources:
        for claim, references in claim_evidence.items():
            for reference in references:
                if reference.span is None:
                    continue
                key = (reference.span.start, reference.span.end)
                listed = names.setdefault(key, [])
                if claim not in listed:
                    listed.append(claim)
    return names


def _quotes(event: ClinicalEvent | AmendmentEvent) -> list[EvidenceQuote]:
    """Every verified quote in one event, in the order the text states it."""
    names = _claim_names(event)
    quotes: list[EvidenceQuote] = []
    seen: set[tuple[int, int]] = set()
    for reference in event.evidence:
        if reference.span is None:
            continue
        key = (reference.span.start, reference.span.end)
        if key in seen:
            continue
        seen.add(key)
        quotes.append(
            EvidenceQuote(
                start=reference.span.start,
                end=reference.span.end,
                quote=reference.quote,
                locator=reference.locator,
                claims=names.get(key, []),
            )
        )
    return sorted(quotes, key=lambda quote: quote.start)


def record_evidence(
    scope: FamilyScope,
    record_id: str,
    *,
    extractor: Extractor,
    version_id: int | None = None,
) -> RecordEvidence:
    """One stored record with its verified quote spans, for the source view.

    The scope authorizes the record before any text is read. The canonical
    `read_record` picks the report or amendment table, so one route serves both
    kinds a citation can name.
    """
    record = scope.read_record(record_id, version_id=version_id)
    if record.record_kind == "amendment":
        extraction = extract_amendment(
            scope, record_id, extractor=extractor, version_id=version_id
        )
        return RecordEvidence(
            record_id=record_id,
            record_kind="amendment",
            document_type="amendment",
            record_date=record.record_date,
            laboratory_id=record.laboratory_id,
            source_location=record.source_location,
            text=record.text,
            quotes=_quotes(extraction.event) if extraction.event else [],
            issues=extraction.issues,
        )
    extraction = extract_report(
        scope, record_id, extractor=extractor, version_id=version_id
    )
    return RecordEvidence(
        record_id=record_id,
        record_kind="report",
        document_type=record.document_type,
        record_date=record.record_date,
        person_id=record.person_id,
        laboratory_id=record.laboratory_id,
        source_location=record.source_location,
        text=record.text,
        quotes=_quotes(extraction.event) if extraction.event else [],
        issues=extraction.issues,
    )
