# Issue #15: expanded ClinVar-inspired synthetic set

Goal: expand the 5-family pilot to 100-250 synthetic HCM families using the
same historical ClinVar provenance and structured-facts pipeline, with paired
runs grouped by family within one split, validated source references and
results reported separately. No clinician is available to review the labels,
so every label here is a proposed engineering label generated from authored
scenario templates, not clinical review.

All results here are local synthetic software tests. The cases are fictional.
Decision counts are not independent patients. Nothing here speaks to real
patient records, clinical safety or benefit.

## Provenance

`eval-clinvar-expanded/provenance.json` records seven monthly ClinVar
`submission_summary` snapshots and six adjacent comparison windows. The module
`backend/app/eval/clinvar_archive.py` streamed the files, filtered to an HCM-focused
37-gene set, indexed by SCV base accession, and compared each window.

| Window | Matching downgrades | Selected after condition filter | Version-only excluded | Other changed excluded |
| --- | --- | --- | --- | --- |
| 2020-01 -> 2021-01 | 7 | 0 | 14,380 | 3,308 |
| 2021-01 -> 2022-01 | 93 | 91 | 11,592 | 755 |
| 2022-01 -> 2023-01 | 44 | 42 | 25,980 | 373 |
| 2023-01 -> 2024-01 | 5 | 3 | 37,030 | 1,563 |
| 2024-01 -> 2024-12 | 36 | 30 | 67,300 | 1,110 |
| 2024-12 -> 2026-12 | 41 | 37 | 70,317 | 2,929 |
| Total | 226 | 203 | 226,599 | 10,038 |

A row matched when the same SCV base accession, VariationID, gene, submitter,
submitted phenotype and reported phenotype appeared in both snapshots and the
classification moved from pathogenic or likely pathogenic to uncertain
significance, likely benign or benign. Matching rows were then filtered to
conditions naming hypertrophic cardiomyopathy, cardiomyopathy, cardiovascular
phenotype or not provided, so the inspiration stays within a cardiomyopathy
clinic. Version-only changes, where the SCV version moved and the
classification stayed the same, were excluded and counted per window. The
version-only and other-changed counts are summed across the six windows and
may count the same SCV in more than one window.

The 203 selected events have 203 distinct SCV base accessions.

| Classification transition | Events |
| --- | --- |
| Likely pathogenic -> Uncertain significance | 162 |
| Pathogenic -> Uncertain significance | 37 |
| Pathogenic -> Likely benign | 2 |
| Likely pathogenic -> Benign | 1 |
| Likely pathogenic -> Likely benign | 1 |

Top genes are MYH7 (44), SCN5A (30), MYBPC3 (23), TNNT2 (18), KCNQ1 (14) and
KCNH2 (13). GeneDx submitted 162 events; the rest come from 14 other
submitters. The public conditions are mostly not provided (168), with the
remainder hypertrophic cardiomyopathy, other cardiomyopathy, cardiovascular
phenotype or dilated cardiomyopathy. Each event records its SCV before and
after, submitter, submitted and reported phenotype, VariationID, current
variant title, `DateLastEvaluated` before and after, review status, source
archive URLs and window.

The seven snapshot files and their MD5 checksums are recorded in
`provenance.json`. Snapshot labels are the monthly file names. NCBI lists
2021-12-03 for the 2020-01 and 2021-01 archive copies, so those timestamps are
recorded as the directory listing release dates rather than presented as the
original monthly release.

The 5 pilot events are included among the 203 events, so the expanded set is
not independent of the pilot. It adds 198 additional historical events.

Public classifications remain separate from the synthetic lab-issued
amendments. Every synthetic family uses the fictional laboratory key
`harbor-genetics` and an opaque `MOCK-8xxx` variant key. Only the gene, the
classification transition and the historical provenance inspired the synthetic
scenario. The report dates, relative document dates and amendment dates in
`facts.json` are synthetic and deterministic.

## Structured facts and scenarios

`eval-clinvar-expanded/scenarios.json` is the authored layer. It defines 11
child archetypes with structured document facts and expected routes, plus 12
family templates that choose three child archetypes each. `facts.json` is
generated from the provenance and scenarios before any note text exists. Each
concrete document fact carries a fact key and a phrasing key, not note text.

`backend/app/eval/clinvar_expand.py` maps each provenance event to one family
and each family template to three children, then uses the shared renderer in
`backend/app/eval/clinvar.py` to produce the varied notes. Labels do not depend
on the evaluated model or on its output.

The 203 families produce 406 runs and 1,218 decisions:

- Dev: 163 families, 326 runs, 978 decisions.
- Challenge: 40 families, 80 runs, 240 decisions.

Each family has a downgrade run and a format-only run with the same family,
roster and documents. Only the amendment text changes in the format-only run,
and every child is expected to be `outside_trigger`. Families are assigned to
one split and both runs stay in that split. The validator checks the pairing,
the roster, one amendment per run, chronology, expected source references and
split confinement.

The 11 child archetypes cover prior discharge with a same-sentence reason,
prior discharge with a deictic reason, resumed care after discharge, ongoing
surveillance, evidence request, hypothetical discharge, unrelated specialty
discharge, conflicting results, withdrawn result, declined test and normal
echocardiogram. Both splits contain all five routes.

## Results

Commands run from `backend/`:

```sh
uv run python -m app.eval.clinvar_expand --write --run
```

The command writes `eval-clinvar-expanded/report.json` and the prediction
files. Raw counts are decisions; binary prior discharge treats
`review_discharge` as positive and every other route as negative.

| Split (runs, families, decisions) | System | Routes correct | TP | FP | FN | Precision | Recall | Evidence supplied | Invalid scope |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Dev (326, 163, 978) | KinRecall | 978/978 | 163 | 0 | 0 | 1.0 | 1.0 | 978 | 0 |
| Dev (326, 163, 978) | Keyword | 122/978 | 41 | 205 | 122 | 0.167 | 0.252 | 246 | 0 |
| Challenge (80, 40, 240) | KinRecall | 240/240 | 40 | 0 | 0 | 1.0 | 1.0 | 240 | 0 |
| Challenge (80, 40, 240) | Keyword | 13/240 | 0 | 26 | 40 | 0.0 | 0.0 | 26 | 0 |
| Both splits (406, 203, 1,218) | KinRecall | 1,218/1,218 | 203 | 0 | 0 | 1.0 | 1.0 | 1,218 | 0 |
| Both splits (406, 203, 1,218) | Keyword | 135/1,218 | 41 | 231 | 162 | 0.151 | 0.202 | 272 | 0 |

Route counts for KinRecall:

| Split | review_discharge | reconcile_active | manual_review | missing_evidence | outside_trigger |
| --- | --- | --- | --- | --- | --- |
| Dev | 163 | 163 | 54 | 109 | 489 |
| Challenge | 40 | 40 | 14 | 26 | 120 |

The supplied scorer reported `Invalid source IDs or scope: 0` for both methods
on both splits.

### Paired changes

All 203 families have one downgrade run and one format-only run. KinRecall
flipped every child to `outside_trigger` on every format-only run. The keyword
baseline kept `review_discharge` on 136 of the 609 format-only decisions
because it does not read the amendment gate.

### What the 100 percent does and does not measure

KinRecall scored 1,218/1,218 because the expanded notes draw their wording from
the same authored phrasing set the deterministic engine's vocabulary already
supports, and the expected routes are generated from authored archetypes
rather than independent clinical judgment. This is a regression check that the
workflow holds across 203 families and 1,218 decisions. It is not an estimate
of generalization to new wording, new clinical scenarios or real records.

The keyword baseline's numbers show the expected gap for a literal search for
the variant key plus the word "negative": it misses absence synonyms, ignores
the amendment gate, and flags contradictory, unrelated and format-only records.

## Limits and open work

- Labels are proposed engineering labels generated from authored scenario
  templates. No clinician reviewed them.
- The challenge split is authored by the same developer with the same
  templates and phrasings, so it is not a blinded external evaluation.
- The expanded set includes the 5 pilot events and uses the same supported
  phrasing set, so it is not a fresh wording holdout.
- Public ClinVar classifications are historical provenance, not current
  classifications and not patient-level lab amendments.
- Only the deterministic offline KinRecall engine and the keyword baseline ran.
  No Fireworks single-model-call comparison ran on this expanded set.
- The 2020-01 -> 2021-01 window contributed no selected events after the
  condition filter, but its excluded counts remain recorded.

## Tests

`cd backend && uv run pytest` passed 360 tests. The 8 new tests in
`tests/test_eval_clinvar_expand.py` check the 203-family provenance range and
window counts, that committed facts match the authored scenarios and contain
no note text, that rendered files match the renderer, that paired runs stay in
one split and differ only in the amendment, that both splits cover all routes
with in-scope evidence, that the expanded split is separate from the pilot and
other splits, that the engine routes match the authored labels, and that an
unknown archetype is rejected.
