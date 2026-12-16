"""Find historical ClinVar reclassifications between two archived snapshots.

The archive files are external inputs: large, tab-delimited monthly releases of
``submission_summary``. This module streams one snapshot at a time, keeps only
the genes a caller asks about, and compares two snapshots at the SCV accession.

The comparison enforces the provenance rules from the issue:

- The same SCV accession (base, ignoring the version suffix) appears in both.
- The submitter, condition (both submitted and reported), VariationID and gene
  are unchanged, so the event is one submitter revising one finding.
- The classification moved from pathogenic or likely pathogenic to uncertain,
  likely benign or benign.
- A version-only change, where the SCV version moved but the classification
  stayed the same, is excluded and counted separately.

The module makes no network call. The caller supplies local snapshot paths.
"""

import gzip
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Literal

#: The HCM-focused gene set used for the pilot. A broader expansion can pass
#: another set; the comparison rules are the same.
HCM_GENES: frozenset[str] = frozenset(
    {
        "ACTC1",
        "ACTN2",
        "ALPK3",
        "BAG3",
        "CASQ2",
        "CAV3",
        "CSRP3",
        "DES",
        "FHOD3",
        "FLNC",
        "GLA",
        "JPH2",
        "KCNH2",
        "KCNQ1",
        "KLHL24",
        "LAMP2",
        "MYBPC3",
        "MYH7",
        "MYL2",
        "MYL3",
        "MYOZ2",
        "NEXN",
        "OBSCN",
        "PLN",
        "PRKAG2",
        "RBM20",
        "RYR2",
        "SCN1B",
        "SCN5A",
        "TCAP",
        "TNNI3",
        "TNNT2",
        "TPM1",
        "TRIM63",
        "TTR",
        "TTN",
        "VCL",
    }
)

#: The classifications the pilot treats as a downgrade's starting point.
DOWNGRADE_FROM: frozenset[str] = frozenset(
    {"Pathogenic", "Likely pathogenic", "Pathogenic/Likely pathogenic"}
)

#: The classifications the pilot treats as a downgrade's ending point.
DOWNGRADE_TO: frozenset[str] = frozenset(
    {"Uncertain significance", "Likely benign", "Benign", "Likely benign/Benign"}
)

#: The columns the comparison reads. The rest of each line is ignored.
_COLUMNS = (
    "VariationID",
    "ClinicalSignificance",
    "DateLastEvaluated",
    "SubmittedPhenotypeInfo",
    "ReportedPhenotypeInfo",
    "ReviewStatus",
    "Submitter",
    "SCV",
    "SubmittedGeneSymbol",
)


@dataclass(frozen=True)
class SubmissionRow:
    """One SCV's current submission in one monthly snapshot."""

    variation_id: str
    clinical_significance: str
    date_last_evaluated: str
    submitted_phenotype: str
    reported_phenotype: str
    review_status: str
    submitter: str
    scv: str
    gene: str

    @property
    def scv_base(self) -> str:
        """The SCV accession without its version suffix."""
        return self.scv.split(".", 1)[0]

    @property
    def scv_version(self) -> str | None:
        """The SCV version suffix, or None when the accession carries none."""
        return self.scv.split(".", 1)[1] if "." in self.scv else None


@dataclass(frozen=True)
class Reclassification:
    """One matched SCV whose classification was downgraded between snapshots."""

    scv_before: str
    scv_after: str
    variation_id: str
    gene: str
    submitter: str
    submitted_phenotype: str
    reported_phenotype: str
    classification_before: str
    classification_after: str
    date_last_evaluated_before: str
    date_last_evaluated_after: str
    review_status_after: str


@dataclass(frozen=True)
class ArchiveComparison:
    """The matched events and the counts of what was excluded."""

    events: tuple[Reclassification, ...]
    version_only_changes: int
    other_excluded_changes: int
    version_only_examples: tuple[SubmissionRow, ...]


def _open(path: Path):
    """Open a plain or gzipped snapshot file as UTF-8 text.

    Args:
        path: Snapshot file; a `.gz` suffix is decompressed.

    Returns:
        An open text handle.
    """
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open("r", encoding="utf-8", errors="replace")


def _header(parts: list[str]) -> list[str]:
    """Strip the comment marker from a snapshot header row.

    Args:
        parts: Tab-split header cells.

    Returns:
        Column names without their leading `#`.
    """
    return [name.lstrip("#") for name in parts]


def iter_submissions(path: Path) -> Iterator[SubmissionRow]:
    """Yield every submission row in one snapshot, in file order."""
    with _open(path) as handle:
        header: list[str] | None = None
        for line in handle:
            if line.startswith("#") and not line.startswith("#VariationID\t"):
                continue
            parts = line.rstrip("\n").split("\t")
            if header is None:
                header = _header(parts)
                continue
            row = dict(zip(header, parts))
            if not all(column in row for column in _COLUMNS):
                continue
            yield SubmissionRow(
                variation_id=row["VariationID"],
                clinical_significance=row["ClinicalSignificance"],
                date_last_evaluated=row["DateLastEvaluated"],
                submitted_phenotype=row["SubmittedPhenotypeInfo"],
                reported_phenotype=row["ReportedPhenotypeInfo"],
                review_status=row["ReviewStatus"],
                submitter=row["Submitter"],
                scv=row["SCV"],
                gene=row["SubmittedGeneSymbol"],
            )


def index_submissions(
    path: Path, genes: Iterable[str] = HCM_GENES
) -> dict[str, SubmissionRow]:
    """Read one snapshot into SCV base accession -> row for the chosen genes."""
    wanted = frozenset(genes)
    rows: dict[str, SubmissionRow] = {}
    for row in iter_submissions(path):
        if row.gene not in wanted or not row.scv_base:
            continue
        rows[row.scv_base] = row
    return rows


def _same_finding(before: SubmissionRow, after: SubmissionRow) -> bool:
    """The submitter, condition, finding and gene all stayed the same."""
    return (
        before.variation_id == after.variation_id
        and before.gene == after.gene
        and before.submitter == after.submitter
        and before.submitted_phenotype == after.submitted_phenotype
        and before.reported_phenotype == after.reported_phenotype
    )


def compare_snapshots(
    before: dict[str, SubmissionRow], after: dict[str, SubmissionRow]
) -> ArchiveComparison:
    """Compare two indexed snapshots at the SCV base accession."""
    events: list[Reclassification] = []
    version_only = 0
    version_only_examples: list[SubmissionRow] = []
    other_changed = 0
    for base in sorted(set(before) & set(after)):
        old, new = before[base], after[base]
        same_classification = (
            old.clinical_significance == new.clinical_significance
        )
        if same_classification:
            if old.scv != new.scv:
                version_only += 1
                if len(version_only_examples) < 5:
                    version_only_examples.append(old)
            continue
        if not _same_finding(old, new):
            other_changed += 1
            continue
        if (
            old.clinical_significance in DOWNGRADE_FROM
            and new.clinical_significance in DOWNGRADE_TO
        ):
            events.append(
                Reclassification(
                    scv_before=old.scv,
                    scv_after=new.scv,
                    variation_id=new.variation_id,
                    gene=new.gene,
                    submitter=new.submitter,
                    submitted_phenotype=new.submitted_phenotype,
                    reported_phenotype=new.reported_phenotype,
                    classification_before=old.clinical_significance,
                    classification_after=new.clinical_significance,
                    date_last_evaluated_before=old.date_last_evaluated,
                    date_last_evaluated_after=new.date_last_evaluated,
                    review_status_after=new.review_status,
                )
            )
        else:
            other_changed += 1
    return ArchiveComparison(
        events=tuple(events),
        version_only_changes=version_only,
        other_excluded_changes=other_changed,
        version_only_examples=tuple(version_only_examples),
    )


def compare_files(
    before_path: Path,
    after_path: Path,
    genes: Iterable[str] = HCM_GENES,
) -> ArchiveComparison:
    """Stream two snapshot files and compare them at the SCV accession."""
    return compare_snapshots(
        index_submissions(before_path, genes),
        index_submissions(after_path, genes),
    )


def classify_event(
    event: Reclassification,
) -> Literal["downgrade", "excluded"]:
    """A named gate for one candidate, used by the provenance validator."""
    if event.classification_before == event.classification_after:
        return "excluded"
    if (
        event.classification_before in DOWNGRADE_FROM
        and event.classification_after in DOWNGRADE_TO
        and event.scv_before.split(".", 1)[0] == event.scv_after.split(".", 1)[0]
    ):
        return "downgrade"
    return "excluded"
