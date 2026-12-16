# Expanded ClinVar-inspired synthetic set

203 fictional HCM clinic families, 406 runs and 1,218 relative-level decisions,
inspired by 203 historical ClinVar reclassification events from seven monthly
snapshots. This set is separate from the supplied `eval/` archive, the unseen
splits and the 5-family pilot in `eval-clinvar-pilot/`. It is reported on its
own in `docs/issue-15-expansion.md`.

The cases are synthetic. The labels are proposed engineering labels generated
from authored scenario templates for software testing only and have not been
reviewed by a clinician. They say nothing about real patient records, clinical
safety or benefit. Real public ClinVar classifications live in
`provenance.json` as inspiration and are kept separate from the fictional
laboratory's amendments in the rendered notes.

## Files

| File | Holds |
| --- | --- |
| `provenance.json` | Archive URLs, release dates, checksums, per-window counts, the 203 historical events and exclusion totals |
| `scenarios.json` | Authored child archetypes, document fact templates, expected routes and family templates |
| `facts.json` | Concrete structured family facts and expected routes generated from the provenance and scenarios, with no rendered note text |
| `inputs/{dev,challenge}.jsonl` | Rendered cases, written by `app.eval.clinvar_expand` through the shared renderer |
| `answers/{dev,challenge}.jsonl` | Rendered expected routes and source references |
| `report.json` | Raw counts, paired changes and scorer output for this expanded set |
| `score.py` | A copy of the supplied scorer, used with the split names `dev` and `challenge` |

## Regenerate and run

From `backend/`:

```sh
uv run python -m app.eval.clinvar_expand --write --run
```

`--write` validates the provenance and scenarios, rebuilds `facts.json`, renders
the inputs and answers, and checks that paired runs share a family and one
split. `--run` predicts with the deterministic KinRecall engine and the keyword
baseline and runs `score.py` on each prediction file.

The files can also be scored directly from this directory:

```sh
python3 score.py dev dev_predictions.jsonl
python3 score.py dev keyword_dev_predictions.jsonl
python3 score.py challenge challenge_predictions.jsonl
python3 score.py challenge keyword_challenge_predictions.jsonl
```
