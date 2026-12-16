"""The ClinVar snapshot comparison keeps matching reclassifications only."""

import gzip
from pathlib import Path

from app.eval.clinvar_archive import (
    HCM_GENES,
    classify_event,
    compare_files,
    iter_submissions,
)

HEADER = (
    "#VariationID\tClinicalSignificance\tDateLastEvaluated\tDescription\t"
    "SubmittedPhenotypeInfo\tReportedPhenotypeInfo\tReviewStatus\t"
    "CollectionMethod\tOriginCounts\tSubmitter\tSCV\tSubmittedGeneSymbol\t"
    "ExplanationOfInterpretation\n"
)


def row(
    *,
    variation_id: str,
    classification: str,
    submitter: str,
    scv: str,
    gene: str = "MYBPC3",
    submitted_phenotype: str = "Orphanet:ORPHA217569",
    reported_phenotype: str = "C0007194:Hypertrophic cardiomyopathy",
    date: str = "Jan 01, 2024",
) -> str:
    """Build one tab-separated submission row for a snapshot file."""
    return "\t".join(
        [
            variation_id,
            classification,
            date,
            "-",
            submitted_phenotype,
            reported_phenotype,
            "criteria provided, single submitter",
            "clinical testing",
            "germline:1",
            submitter,
            scv,
            gene,
            "-",
        ]
    ) + "\n"


def write_snapshot(path: Path, rows: list[str]) -> Path:
    """Write a gzipped snapshot file with the header and given rows."""
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write("##Overview\n")
        handle.write("#VariationID: a comment line that is not the header\n")
        handle.write(HEADER)
        handle.writelines(rows)
    return path


def test_a_matching_downgrade_is_selected(tmp_path: Path):
    before = write_snapshot(
        tmp_path / "before.txt.gz",
        [
            row(
                variation_id="181127",
                classification="Likely pathogenic",
                submitter="Lab A",
                scv="SCV000208379.12",
                date="Jan 26, 2017",
            )
        ],
    )
    after = write_snapshot(
        tmp_path / "after.txt.gz",
        [
            row(
                variation_id="181127",
                classification="Uncertain significance",
                submitter="Lab A",
                scv="SCV000208379.13",
                date="Jan 17, 2024",
            )
        ],
    )

    comparison = compare_files(before, after, {"MYBPC3"})

    assert len(comparison.events) == 1
    event = comparison.events[0]
    assert event.scv_before == "SCV000208379.12"
    assert event.scv_after == "SCV000208379.13"
    assert event.variation_id == "181127"
    assert event.classification_before == "Likely pathogenic"
    assert event.classification_after == "Uncertain significance"
    assert event.date_last_evaluated_after == "Jan 17, 2024"
    assert classify_event(event) == "downgrade"
    assert comparison.version_only_changes == 0


def test_a_version_only_change_is_excluded_and_counted(tmp_path: Path):
    before = write_snapshot(
        tmp_path / "before.txt.gz",
        [
            row(
                variation_id="3126",
                classification="Pathogenic",
                submitter="OMIM",
                scv="SCV000023432.1",
                gene="KCNQ1",
            )
        ],
    )
    after = write_snapshot(
        tmp_path / "after.txt.gz",
        [
            row(
                variation_id="3126",
                classification="Pathogenic",
                submitter="OMIM",
                scv="SCV000023432.2",
                gene="KCNQ1",
            )
        ],
    )

    comparison = compare_files(before, after, {"KCNQ1"})

    assert comparison.events == ()
    assert comparison.version_only_changes == 1
    assert [example.scv for example in comparison.version_only_examples] == [
        "SCV000023432.1"
    ]


def test_a_changed_condition_or_submitter_is_not_one_finding(tmp_path: Path):
    before = write_snapshot(
        tmp_path / "before.txt.gz",
        [
            row(
                variation_id="1",
                classification="Likely pathogenic",
                submitter="Lab A",
                scv="SCV000000001.1",
                reported_phenotype="C0007194:Hypertrophic cardiomyopathy",
            ),
            row(
                variation_id="2",
                classification="Likely pathogenic",
                submitter="Lab A",
                scv="SCV000000002.1",
            ),
            row(
                variation_id="3",
                classification="Uncertain significance",
                submitter="Lab A",
                scv="SCV000000003.1",
            ),
        ],
    )
    after = write_snapshot(
        tmp_path / "after.txt.gz",
        [
            row(
                variation_id="1",
                classification="Uncertain significance",
                submitter="Lab A",
                scv="SCV000000001.2",
                reported_phenotype="C0007193:Primary dilated cardiomyopathy",
            ),
            row(
                variation_id="2",
                classification="Uncertain significance",
                submitter="Lab B",
                scv="SCV000000002.2",
            ),
            row(
                variation_id="3",
                classification="Likely pathogenic",
                submitter="Lab A",
                scv="SCV000000003.2",
            ),
        ],
    )

    comparison = compare_files(before, after, {"MYBPC3"})

    assert comparison.events == ()
    assert comparison.version_only_changes == 0
    assert comparison.other_excluded_changes == 3


def test_only_the_requested_genes_are_indexed(tmp_path: Path):
    path = write_snapshot(
        tmp_path / "snapshot.txt.gz",
        [
            row(
                variation_id="1",
                classification="Pathogenic",
                submitter="Lab A",
                scv="SCV000000001.1",
                gene="MYBPC3",
            ),
            row(
                variation_id="2",
                classification="Pathogenic",
                submitter="Lab A",
                scv="SCV000000002.1",
                gene="BRCA1",
            ),
        ],
    )

    rows = list(iter_submissions(path))

    assert len(rows) == 2
    assert rows[0].gene == "MYBPC3"
    assert "MYBPC3" in HCM_GENES
    assert "BRCA1" not in HCM_GENES
