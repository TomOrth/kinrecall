# The eval baselines

Recorded 2026-12-15. These are the supplied archive's results with the route
rules frozen, kept so a later change can be compared against them. They are
documented numbers, not test assertions. `tests/test_eval_benchmark.py` pins
the dev regression and the scorer's own arithmetic on a controlled fixture; it
does not score the challenge split, so a legitimate improvement there does not
fail the suite.

## The numbers

| Split | Routes correct | Prior discharge TP / FP / FN | Precision | Recall | Evidence supplied | Out of scope |
| --- | --- | --- | --- | --- | --- | --- |
| Floor, every relative `outside_trigger` | 9/33 dev, 6/18 challenge | 0 / 0 / 8 dev, 0 / 0 / 4 challenge | undefined | 0.0 | 0 | 0 |
| Dev, after iteration | 33/33 | 8 / 0 / 0 | 1.0 | 1.0 | 33 | 0 |
| Challenge, rules frozen | 17/18 | 3 / 0 / 1 | 1.0 | 0.75 | 18 | 0 |

Dev route counts: `review_discharge` 8, `reconcile_active` 4, `manual_review` 4,
`missing_evidence` 8, `outside_trigger` 9. Challenge: 3, 2, 2, 5, 6.

## Reproduce

```sh
cd backend
uv run python -m app.eval_benchmark --split dev --score
uv run python -m app.eval_benchmark --split challenge --score
```

## What each split means

- Dev is the split the wording was iterated against, which the archive README
  allows. The number guards a regression; it is not an unbiased estimate.
- Challenge was run once, after the rules were frozen. It keeps one known miss,
  a discharge written as "stopping", which the plan vocabulary does not read.
- Neither split is held out any more: both have been read during development.
  Fresh unseen examples belong to `#11`, not to a re-run of this archive.

## The one challenge miss

`K221/P178` expected `review_discharge` and got `missing_evidence`. The note
reads "Archived correspondence confirms MYBPC3 MOCK-3111 was not inherited and
that this result was the basis for stopping family HCM follow-up." The plan
vocabulary knows "stopped" and not "stopping", so the note states no discharge.
The general fix is a verb-form rule rather than one more literal. It was not
applied, so the frozen challenge number stays the number the frozen rules
produced.

## When to refresh

Refresh this table only with a fresh run of both splits, and note the change in
`docs/issue-08-eval.md`. A change that moves the challenge number is not a test
failure; record the new number here rather than restoring the old one.
