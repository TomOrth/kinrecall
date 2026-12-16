# Issue #15: ClinVar-inspired synthetic pilot

An expanded 203-family set built on the same provenance and structured-facts
pipeline is recorded separately in `docs/issue-15-expansion.md`. This document
remains the 5-family pilot record.

Goal: pilot a small expanded set of synthetic HCM families from historical
ClinVar reclassification examples, with recorded provenance, structured facts
and expected routes authored before varied notes, paired runs grouped by family
within one split, validated source references and results reported separately
from the supplied and unseen splits.

All results here are local synthetic software tests. The cases are fictional,
and every label is a proposed engineering label that no clinician has reviewed.
Decision counts are not independent patients. Nothing here speaks to real
patient records, clinical safety or benefit.

## Provenance

`eval-clinvar-pilot/provenance.json` records the source archives and dates.
Two monthly `submission_summary` snapshots were streamed and compared at the
SCV base accession with `backend/app/eval/clinvar_archive.py`:

| Snapshot | URL | Release date | Bytes | MD5 |
| --- | --- | --- | --- | --- |
| Before | `https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/archive/2024/submission_summary_2024-01.txt.gz` | 2024-01-04 | 211,364,657 | `3094767f1d0d0f16f87e9f15bc297536` |
| After | `https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/archive/2024/submission_summary_2024-12.txt.gz` | 2024-12-05 | 282,193,602 | `ea57f46765a5e15e5cf1e3230be4c025` |

The comparison kept rows in an HCM-focused 37-gene set and required the same
SCV base accession, VariationID, gene, submitter, submitted phenotype and
reported phenotype in both snapshots. A selected event moved from pathogenic or
likely pathogenic to uncertain significance, likely benign or benign.

| Count | Value |
| --- | --- |
| Matching downgrade events in the HCM gene set | 36 |
| Version-only changes excluded (SCV version moved, classification unchanged) | 67,300 |
| Other changed rows excluded (not a downgrade or a different submitter, condition, gene or finding) | 1,110 |
| Events selected for this pilot | 5 |

Version-only changes were excluded and counted separately. The 67,300 figure is
the number of HCM-gene SCVs present in both snapshots whose version changed
while the classification stayed the same.

| Event | Gene | VariationID | SCV before -> after | Submitter | Condition | Classification before -> after | Date last evaluated (after) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E1 | MYBPC3 | 181127 | SCV000208379.12 -> .13 | GeneDx | not provided | Likely pathogenic -> Uncertain significance | 2024-01-17 |
| E2 | MYBPC3 | 181011 | SCV000208178.9 -> .10 | GeneDx | not provided | Likely pathogenic -> Uncertain significance | 2024-07-26 |
| E3 | MYH7 | 42909 | SCV000059449.6 -> .7 | Laboratory for Molecular Medicine, Mass General Brigham Personalized Medicine | Hypertrophic cardiomyopathy | Likely pathogenic -> Uncertain significance | 2024-02-27 |
| E4 | MYBPC3 | 177677 | SCV002517748.1 -> .2 | Mendelics | Hypertrophic cardiomyopathy 4 | Pathogenic -> Likely benign | 2024-10-31 |
| E5 | MYH7 | 636828 | SCV004013628.1 -> .2 | 3billion | Hypertrophic cardiomyopathy 1 | Likely pathogenic -> Uncertain significance | 2024-07-30 |

Current variant titles were looked up from NCBI E-utilities on 2026-12-15 and
recorded for provenance only. Classification provenance comes from the archived
snapshots, not the current lookup.

Public classifications are kept separate from the fictional laboratory's
amendments. Every synthetic family uses the fictional laboratory key
`harbor-genetics` and an opaque `MOCK-71xx` variant key. Only the gene, the
classification transition and the historical dates inspired the synthetic
scenario; the family, relatives, documents, laboratory actions and routes are
fictional.

## Structured facts before notes

`eval-clinvar-pilot/facts.json` holds the authored layer. It contains no
rendered note text: each document is a fact template with a phrasing key, and
each relative carries an authored expected route, rationale and expected source
references. `backend/app/eval/clinvar.py` validates the facts against the
provenance and then renders the varied notes. Labels therefore do not depend on
the evaluated model or on its output.

The pilot has 5 families, 10 runs and 30 relative decisions. Each family has
three adult children and a pair of runs:

- A `downgrade` run with a lab amendment that revises the finding from the
  historical prior classification to the historical revised classification.
- A `format_only` run with the same family and documents, where only the
  amendment text changes to a formatting reissue that preserves the
  classification. Every child is expected to be `outside_trigger`.

Families are grouped into splits so both runs of a family stay together: dev
has 3 families, 6 runs and 18 decisions; challenge has 2 families, 4 runs and 12
decisions. The validator checks that paired runs share one family, one split,
one roster and every document except the amendment text. `load_archive` rejects
a family that spans splits.

Expected routes cover all five routes. Dev has 3 `review_discharge`, 2
`reconcile_active`, 1 `manual_review`, 3 `missing_evidence` and 9
`outside_trigger` decisions. Challenge has 2 `review_discharge`, 1
`reconcile_active`, 1 `manual_review`, 2 `missing_evidence` and 6
`outside_trigger` decisions.

## Validation

`backend/app/eval/clinvar.py` validates both layers before rendering:

- Provenance events must share an SCV base accession and pass the matching
  downgrade rule, with no version-only event selected.
- Each family's gene and classification transition must match its provenance
  event, and its lab key must differ from the public submitter.
- Each family has one report and one amendment held by the index person, the
  amendment follows the report, and every relative record precedes the
  amendment.
- Every expected source reference exists and stays inside the index person and
  that child's documents.
- Paired runs differ only in the amendment text.
- The rendered archive passes the existing `EvalArchive` roster validation and
  split-leak check.

The supplied scorer reported `Invalid source IDs or scope: 0` for both methods
on both splits.

## Results

Commands run from `backend/`:

```sh
uv run python -m app.eval.clinvar --write --run
```

The command writes `eval-clinvar-pilot/report.json` and the prediction files.
Raw counts are decisions; binary prior discharge treats `review_discharge` as
positive and every other route as negative.

| Split (runs, families, decisions) | System | Routes correct | TP | FP | FN | Precision | Recall | Evidence supplied | Invalid scope |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Dev (6, 3, 18) | KinRecall | 18/18 | 3 | 0 | 0 | 1.0 | 1.0 | 18 | 0 |
| Dev (6, 3, 18) | Keyword | 5/18 | 2 | 2 | 1 | 0.5 | 0.667 | 4 | 0 |
| Challenge (4, 2, 12) | KinRecall | 12/12 | 2 | 0 | 0 | 1.0 | 1.0 | 12 | 0 |
| Challenge (4, 2, 12) | Keyword | 1/12 | 0 | 2 | 2 | 0.0 | 0.0 | 2 | 0 |
| Both splits (10, 5, 30) | KinRecall | 30/30 | 5 | 0 | 0 | 1.0 | 1.0 | 30 | 0 |
| Both splits (10, 5, 30) | Keyword | 6/30 | 2 | 4 | 3 | 0.333 | 0.4 | 6 | 0 |

No qualifying discharge was missed and no unnecessary review flag was raised by
KinRecall on the pilot. The keyword baseline raised 4 false prior-discharge
flags (3 of them on format-only controls), missed 3 qualifying discharges, and
ignores the amendment gate.

### Paired changes

Each pair shares one family and differs only in the incoming amendment. On all
five format-only runs, every child's expected route is `outside_trigger`.
KinRecall flipped every child to `outside_trigger` on all five pairs. The
keyword baseline kept `review_discharge` on 3 of the 15 format-only decisions.

## Limits and open work

- This is a 5-family pilot. The issue says to consider 100-250 families only
  after the pilot passes, so no larger expansion was generated.
- Labels are proposed engineering labels authored by the developer. They have
  not been clinically reviewed, and the challenge split is not a blinded
  external evaluation.
- The historical events are public ClinVar classifications from the 2024
  snapshots. They are not current classifications and are not patient-level lab
  amendments.
- Only the deterministic offline KinRecall engine and the keyword baseline ran.
  No Fireworks single-model-call comparison ran on this pilot.
- Event E5 has no prior `DateLastEvaluated` value in the January snapshot; the
  provenance file records that value as `-` rather than inventing a date.

## Tests

`cd backend && uv run pytest` passed 352 tests. The 15 new tests are:

- `tests/test_clinvar_archive.py`: matching downgrade selection, version-only
  exclusion, mismatched condition/submitter/finding exclusion and gene
  filtering.
- `tests/test_eval_clinvar.py`: provenance and fact validation, committed
  inputs and answers matching the renderer, paired runs staying in one split
  and differing only in the amendment, expected evidence staying in scope,
  separation from the other splits and the pilot engine regression.
