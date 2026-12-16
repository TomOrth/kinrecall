"""Import and validate the supplied KinRecall-Eval archive.

The archive is an external input: JSON lines written by another process. This
module is the boundary that parses those lines into typed cases, so the rest of
the benchmark reads typed values and never a dict.

Three rules from the archive README are enforced here, before a case is loaded:

- Every document belongs to the index person or to a listed adult child.
- No family appears in both splits, so all versions of a family stay together.
- One run holds one amendment, which is the single input a preview reads.

The loader never opens ``answers/``. Scoring reads the answers in a separate
process, so a prediction cannot be built from the key.
"""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

Split = Literal["dev", "challenge"]
DocumentKind = Literal["report", "record", "amendment"]

#: The only relationship the archive roster uses. The brief's worklist holds
#: the index person's adult children, so another value means the roster is not
#: the one this benchmark was written for.
ADULT_CHILD = "adult child"


class EvalArchiveError(ValueError):
    """The supplied archive does not match the roster structure."""


class EvalRelative(BaseModel):
    """One authorized relative of the index person."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    person_id: str
    relationship: str


class EvalDocument(BaseModel):
    """One stored document, verbatim, with its trusted person and date."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str
    person_id: str
    date: date
    kind: DocumentKind
    text: str


class EvalCase(BaseModel):
    """One independent run: a family, its index person and one amendment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    family_id: str
    index_person: str
    relatives: tuple[EvalRelative, ...]
    documents: tuple[EvalDocument, ...]

    @property
    def amendment(self) -> EvalDocument:
        """The one amendment this run previews."""
        return next(doc for doc in self.documents if doc.kind == "amendment")

    def document_ids_for(self, person_ids: set[str]) -> set[str]:
        """The document IDs that belong to the named people."""
        return {
            document.doc_id
            for document in self.documents
            if document.person_id in person_ids
        }


class ArchiveSummary(BaseModel):
    """What one archive holds, for a run report and a test to pin."""

    runs: int
    families: int
    decisions: int
    families_per_split: dict[Split, int]


@dataclass(frozen=True)
class EvalArchive:
    """Both splits, each already validated against the roster structure."""

    dev: tuple[EvalCase, ...]
    challenge: tuple[EvalCase, ...]
    summary: ArchiveSummary

    def split(self, name: Split) -> tuple[EvalCase, ...]:
        """Return the cases of one named split.

        Args:
            name: Either `dev` or `challenge`.

        Returns:
            The validated cases in that split.
        """
        return self.dev if name == "dev" else self.challenge


def load_split(eval_dir: Path, split: Split) -> tuple[EvalCase, ...]:
    """Read one split's inputs. Answers are never read here."""
    path = eval_dir / "inputs" / f"{split}.jsonl"
    if not path.is_file():
        raise EvalArchiveError(f"{path} is missing")
    cases = tuple(_parse_case(line, path, number) for number, line in _lines(path))
    _reject_duplicate_cases(cases)
    return cases


def load_archive(eval_dir: Path) -> EvalArchive:
    """Read and validate both splits, and refuse a family that spans them."""
    dev = load_split(eval_dir, "dev")
    challenge = load_split(eval_dir, "challenge")
    _reject_split_leak(dev, challenge)
    return EvalArchive(dev=dev, challenge=challenge, summary=_summary(dev, challenge))


def _lines(path: Path) -> list[tuple[int, str]]:
    """Non-blank lines of a JSONL file with their 1-based line numbers.

    Args:
        path: JSONL file to read.

    Returns:
        `(line_number, line)` pairs for every non-blank line.
    """
    return [
        (number, line)
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        )
        if line.strip()
    ]


def _parse_case(line: str, path: Path, number: int) -> EvalCase:
    """Parse and validate one JSONL case line.

    Args:
        line: One JSON line from the inputs file.
        path: File the line came from, used in error messages.
        number: 1-based line number, used in error messages.

    Returns:
        The validated eval case.

    Raises:
        EvalArchiveError: The line is not JSON, fails schema validation, or
            breaks the archive structure.
    """
    try:
        raw = json.loads(line)
    except json.JSONDecodeError as error:
        raise EvalArchiveError(f"{path}:{number}: not JSON ({error})") from error
    try:
        case = EvalCase.model_validate(raw)
    except ValidationError as error:
        raise EvalArchiveError(f"{path}:{number}: {error}") from error
    validate_case(case)
    return case


def validate_case(case: EvalCase) -> None:
    """Reject a run whose roster or documents break the archive's structure."""
    relative_ids = [relative.person_id for relative in case.relatives]
    if not relative_ids:
        raise EvalArchiveError(f"{case.case_id}: no relatives")
    if len(set(relative_ids)) != len(relative_ids):
        raise EvalArchiveError(f"{case.case_id}: a relative is listed twice")
    if case.index_person in relative_ids:
        raise EvalArchiveError(f"{case.case_id}: the index person is also a relative")
    wrong = [
        relative.person_id
        for relative in case.relatives
        if relative.relationship != ADULT_CHILD
    ]
    if wrong:
        raise EvalArchiveError(
            f"{case.case_id}: {wrong} are not listed as {ADULT_CHILD}"
        )

    document_ids = [document.doc_id for document in case.documents]
    if len(set(document_ids)) != len(document_ids):
        raise EvalArchiveError(f"{case.case_id}: a document ID repeats")
    roster = {case.index_person, *relative_ids}
    stray = [
        document.doc_id
        for document in case.documents
        if document.person_id not in roster
    ]
    if stray:
        raise EvalArchiveError(
            f"{case.case_id}: {stray} belong to nobody on the roster"
        )

    amendments = [doc for doc in case.documents if doc.kind == "amendment"]
    if len(amendments) != 1:
        raise EvalArchiveError(
            f"{case.case_id}: {len(amendments)} amendments, expected one"
        )
    if amendments[0].person_id != case.index_person:
        raise EvalArchiveError(
            f"{case.case_id}: the amendment is not the index person's record"
        )


def _reject_duplicate_cases(cases: tuple[EvalCase, ...]) -> None:
    """Reject a split that lists the same case ID twice.

    Args:
        cases: Parsed cases from one split.

    Raises:
        EvalArchiveError: A case ID repeats.
    """
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise EvalArchiveError(f"case {case.case_id} appears twice")
        seen.add(case.case_id)


def _reject_split_leak(
    dev: tuple[EvalCase, ...], challenge: tuple[EvalCase, ...]
) -> None:
    """All versions of a family stay in one split, so no family may appear twice."""
    dev_families = {case.family_id for case in dev}
    shared = dev_families & {case.family_id for case in challenge}
    if shared:
        raise EvalArchiveError(
            f"families {sorted(shared)} appear in both dev and challenge"
        )


def _summary(
    dev: tuple[EvalCase, ...], challenge: tuple[EvalCase, ...]
) -> ArchiveSummary:
    """Count runs, families and decisions across both splits.

    Args:
        dev: Cases in the dev split.
        challenge: Cases in the challenge split.

    Returns:
        The archive summary pinned by reports and tests.
    """
    cases = dev + challenge
    return ArchiveSummary(
        runs=len(cases),
        families=len({case.family_id for case in cases}),
        decisions=sum(len(case.relatives) for case in cases),
        families_per_split={
            "dev": len({case.family_id for case in dev}),
            "challenge": len({case.family_id for case in challenge}),
        },
    )
