"""A deterministic extraction adapter for the KinRecall-Eval documents.

The demo uses `FixtureExtractor`, which replays a recorded draft for a known
document version. The eval archive is new text, so it needs a reader that
handles content it has not seen. This adapter is that reader: a fixed rule set
over the document text, with no case identifier, family, person or expected
answer as an input.

It returns an `ExtractionDraft` like any other adapter, so the pipeline still
verifies every quote against the stored text, binds each claim to the sentence
that states it, and drops a claim no quote supports. The adapter never decides
a route, and the route engine never reads this module.

The vocabulary it shares with the verifier lives in `app.extraction`:
`classification_mentions`, `stated_test_result` and
`states_documented_absence`. A word that states a value is therefore defined
once, so a claim this adapter reads cannot be rejected for using the same word.
"""

import re

from app.core.domain import DEICTIC_MARKERS, plan_kind, states_result_withdrawal
from app.extraction import (
    ExtractionDraft,
    ExtractionInput,
    classification_mentions,
    stated_test_result,
    states_documented_absence,
)

#: A gene symbol followed by the variant it names. The eval archive writes
#: mock keys (`MOCK-3105`) and one historical cDNA key (`c.1112C>G`).
GENE_VARIANT = re.compile(r"\b[A-Z][A-Z0-9]{2,}\s+(c\.[^\s,;]+|MOCK-\d+)\b")

#: A report identifier the amendment names.
REPORT_REFERENCE = re.compile(r"\bD\d+\b")

#: Sentence boundary. A period inside a variant key has no space after it, so
#: `c.1112C>G` stays one sentence.
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")

#: A sentence that states a plan the clinic considered, not one it carried
#: out. The adapter skips such a sentence when it reads a result, because the
#: condition is not a test that happened.
HYPOTHETICAL_MARKERS = (
    "future",
    "possible",
    "would",
    "if ",
    "hypothetical",
    "planning",
    "consider",
    "asks whether",
    "may ",
    "might ",
)

#: A result sentence must name the finding it tested. A result word with none
#: of these nearby belongs to another test, such as a normal echocardiogram.
RESULT_CONTEXT = (
    "mybpc3",
    "familial",
    "family variant",
    "family finding",
    "family assay",
    "targeted",
    "molecular",
)

#: A note that reports someone else's result. The negative is real, but it is
#: not this relative's test, so it cannot support this relative's discharge.
OTHER_PERSON_MARKERS = ("sibling", "brother", "sister", "relative")
NO_TEST_MARKERS = ("no test on file", "has no test", "no specimen received")


def sentences(text: str) -> list[str]:
    """The document's sentences, each a verbatim substring of the text."""
    return [sentence for sentence in SENTENCE_BOUNDARY.split(text.strip()) if sentence]


def quotes_for(text: str, *values: str | None) -> list[str]:
    """The sentences, plus the exact span each claim was read from.

    A stated reason can span two sentences, and a withdrawal can span the whole
    note. The verifier binds a claim to one quote, so the adapter supplies the
    span it read as a quote of its own.
    """
    quotes = sentences(text)
    for value in values:
        if value and value in text and value not in quotes:
            quotes.append(value)
    return quotes


def variant_key(text: str) -> str | None:
    """The one variant key the text names, or None."""
    match = GENE_VARIANT.search(text)
    return match.group(1) if match else None


def report_reference(text: str) -> str | None:
    """The first report identifier the text names, or None."""
    match = REPORT_REFERENCE.search(text)
    return match.group(0) if match else None


def is_hypothetical(sentence: str) -> bool:
    """Whether a sentence uses hypothetical wording such as "if" or "would".

    Args:
        sentence: One sentence of document text.

    Returns:
        True when the sentence carries a hypothetical marker.
    """
    lowered = sentence.casefold()
    return any(marker in lowered for marker in HYPOTHETICAL_MARKERS)


def _mentions_finding(sentence: str) -> bool:
    """Whether a sentence names a variant or a result term.

    Args:
        sentence: One sentence of document text.

    Returns:
        True when the sentence holds a variant key or a result context term.
    """
    lowered = sentence.casefold()
    return variant_key(sentence) is not None or any(
        term in lowered for term in RESULT_CONTEXT
    )


def _first_after(
    lowered: str, mentions: list[tuple[int, str]], marker: str
) -> str | None:
    """The first mention that appears after `marker` in the text.

    Args:
        lowered: Case-folded sentence text.
        mentions: `(position, value)` pairs sorted by position.
        marker: Marker whose position anchors the search.

    Returns:
        The first mentioned value after the marker, or None.
    """
    position = lowered.find(marker)
    if position < 0:
        return None
    for index, value in mentions:
        if index > position:
            return value
    return None


def _last_before(
    lowered: str, mentions: list[tuple[int, str]], marker: str
) -> str | None:
    """The last mention that appears before `marker` in the text.

    Args:
        lowered: Case-folded sentence text.
        mentions: `(position, value)` pairs sorted by position.
        marker: Marker whose position anchors the search.

    Returns:
        The last mentioned value before the marker, or None.
    """
    position = lowered.find(marker)
    if position < 0:
        return None
    chosen = None
    for index, value in mentions:
        if index < position:
            chosen = value
    return chosen


def sentence_revision(sentence: str) -> tuple[str, str] | None:
    """The prior and revised classification one sentence states, or None.

    Four forms cover the archive: "from X to Y", "previously X" with the new
    value before it, "former X ... revised to Y", and "remains X". A sentence
    that describes a future or possible change states no completed revision.
    """
    mentions = classification_mentions(sentence)
    if not mentions or is_hypothetical(sentence):
        return None
    lowered = sentence.casefold()

    if " from " in lowered and " to " in lowered:
        previous = _last_before(lowered, mentions, " to ")
        revised = _first_after(lowered, mentions, " to ")
        if previous and revised:
            return previous, revised

    for marker in ("previously", "former", "prior"):
        if marker not in lowered:
            continue
        previous = _first_after(lowered, mentions, marker)
        revised = _first_after(lowered, mentions, "revised to") or _last_before(
            lowered, mentions, marker
        )
        if previous and revised:
            return previous, revised

    if "remains" in lowered:
        current = _first_after(lowered, mentions, "remains")
        if current:
            return current, current
    return None


def revision(text: str) -> tuple[str | None, str | None]:
    """The first completed revision the amendment states."""
    for sentence in sentences(text):
        found = sentence_revision(sentence)
        if found is not None:
            return found
    return None, None


def amendment_draft(text: str) -> ExtractionDraft:
    """One amendment read into the finding it revises and both classifications."""
    previous, revised = revision(text)
    return ExtractionDraft(
        variant_key=variant_key(text),
        names_report_id=report_reference(text),
        previous_classification=previous,
        revised_classification=revised,
        quotes=sentences(text),
    )


def report_draft(text: str) -> ExtractionDraft:
    """One index-person report: its finding, classification and finding count."""
    mentions = classification_mentions(text)
    return ExtractionDraft(
        variant_key=variant_key(text),
        classification=mentions[0][1] if mentions else None,
        additional_findings_status=(
            "none_documented"
            if any(states_documented_absence(sentence) for sentence in sentences(text))
            else None
        ),
        quotes=sentences(text),
    )


def read_test_result(text: str) -> str | None:
    """The first result the note states for the family finding, or None."""
    for sentence in sentences(text):
        if is_hypothetical(sentence):
            continue
        result = stated_test_result(sentence)
        if result is None:
            continue
        if result != "not_tested" and not _mentions_finding(sentence):
            continue
        return result
    return None


#: The plan kinds a route reads. A sentence the vocabulary does not know is
#: `other`, which no route acts on, so the adapter does not report it as the
#: note's plan.
MEANINGFUL_PLAN_KINDS = ("hypothetical", "resume", "evidence_request", "discharge")


def plan(text: str) -> str | None:
    """The first sentence that states a plan, by the domain's own vocabulary."""
    for sentence in sentences(text):
        if plan_kind(sentence) in MEANINGFUL_PLAN_KINDS:
            return sentence
    return None


def stated_reason(text: str) -> str | None:
    """The sentence a discharge rests on, with the sentence it points back at.

    Only a discharge reads this field. A deictic reason ("On that basis ...")
    names nothing on its own, so the sentence before it is included.
    """
    document = sentences(text)
    for index, sentence in enumerate(document):
        if plan_kind(sentence) != "discharge":
            continue
        lowered = sentence.casefold()
        if index > 0 and any(marker in lowered for marker in DEICTIC_MARKERS):
            return f"{document[index - 1]} {sentence}"
        return sentence
    return None


def uncertainty(text: str) -> str | None:
    """The note's statement that a result it issued was withdrawn, or None."""
    return text if states_result_withdrawal(text) else None


def reports_another_persons_result(text: str) -> bool:
    """Whether the note attributes the result to someone else and holds none."""
    lowered = text.casefold()
    return any(marker in lowered for marker in OTHER_PERSON_MARKERS) and any(
        marker in lowered for marker in NO_TEST_MARKERS
    )


def record_draft(text: str) -> ExtractionDraft:
    """One relative's note: its result, its plan and the reason for the plan."""
    if reports_another_persons_result(text):
        # The note describes a sibling's test and says this patient has none.
        note_plan, note_uncertainty = plan(text), uncertainty(text)
        return ExtractionDraft(
            variant_key=variant_key(text),
            test_result="not_tested",
            plan=note_plan,
            uncertainty=note_uncertainty,
            quotes=quotes_for(text, note_plan, note_uncertainty),
        )
    note_plan, reason, note_uncertainty = (
        plan(text),
        stated_reason(text),
        uncertainty(text),
    )
    return ExtractionDraft(
        variant_key=variant_key(text),
        test_result=read_test_result(text),
        plan=note_plan,
        stated_reason=reason,
        uncertainty=note_uncertainty,
        quotes=quotes_for(text, note_plan, reason, note_uncertainty),
    )


class EvalExtractor:
    """Read one eval document from its text alone."""

    name = "eval"

    def extract(self, source: ExtractionInput) -> ExtractionDraft:
        """Read one document from its text alone, by kind and type.

        Args:
            source: The document text and metadata to extract from.

        Returns:
            The extraction draft for the record kind and document type.
        """
        if source.record_kind == "amendment":
            return amendment_draft(source.text)
        if source.document_type == "lab_report":
            return report_draft(source.text)
        return record_draft(source.text)
