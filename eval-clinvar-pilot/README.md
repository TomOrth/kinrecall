# ClinVar-inspired synthetic pilot

Five fictional HCM families, ten runs and 30 relative-level decisions, inspired
by five historical ClinVar reclassification events. This set is separate from
the supplied `eval/` archive and from `eval-unseen/`, `eval-unseen-2/` and
`eval-unseen-3/`. It is reported on its own in `docs/issue-15-clinvar-pilot.md`.

The cases are synthetic. The labels are proposed engineering labels for
software testing only and have not been reviewed by a clinician. They say
nothing about real patient records, clinical safety or benefit. The real
public ClinVar classifications live in `provenance.json` as inspiration and
are kept separate from the fictional laboratory's amendments in the rendered
notes.

## Files

| File | Holds |
| --- | --- |
| `provenance.json` | Archive URLs, release dates, checksums, selection rules, the five historical events and the excluded version-only count |
| `facts.json` | Structured family facts, document fact templates and expected routes, authored before any note text |
| `inputs/{dev,challenge}.jsonl` | Rendered cases, written by `app.eval_clinvar` |
| `answers/{dev,challenge}.jsonl` | Rendered expected routes and source references |
| `report.json` | Raw counts, paired changes and scorer output for this pilot |
| `score.py` | A copy of the supplied scorer, used with the split names `dev` and `challenge` |

## Regenerate and run

From `backend/`:

```sh
uv run python -m app.eval_clinvar --write --run
```

`--write` validates the provenance and structured facts, renders the inputs and
answers, and checks that paired runs share a family and one split. `--run`
predicts with the deterministic KinRecall engine and the keyword baseline and
runs `score.py` on each prediction file.

The files can also be scored directly from this directory:

```sh
python3 score.py dev dev_predictions.jsonl
python3 score.py dev keyword_dev_predictions.jsonl
python3 score.py challenge challenge_predictions.jsonl
python3 score.py challenge keyword_challenge_predictions.jsonl
```
