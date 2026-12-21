# Issue #14: a single model call compared with the full workflow

Goal: add a third comparator that routes one isolated synthetic family case
with one Fireworks call, and show it next to the keyword baseline and the
KinRecall workflow with errors, latency, tokens, cost, paired changes and
inspectable failures. Reused splits are flagged, and repeat runs are never
presented as fresh holdouts.

All results here are local synthetic software tests. The cases are fictional,
and every label is a proposed engineering label that no clinician has
reviewed. Decision counts are not independent patients. Nothing here speaks to
real patient records, clinical safety or benefit.

## Prompt and setting selected on dev

`docs/issue-14-bakeoff.json` records a dev-only 2x2 comparison over prompt
layout and reasoning effort, with the decision rule written before the run.
The model was held fixed at `accounts/fireworks/models/inkling-2-mini` with
`temperature=0` and `response_format=json_schema`.

| Variant | Prompt | Reasoning effort | Dev routes correct | TP/FP/FN | Errors | Median latency | Dev tokens |
| --- | --- | --- | --- | --- | --- | --- | --- |
| control | flat document list | `low` | 15/33 | 0/3/8 | 0 | 3.1 s | 23,488 |
| grouped | shared index records plus per-child records and an ordered checklist | `low` | 32/33 | 8/1/0 | 0 | 2.3 s | 20,828 |
| control-default | flat document list | omitted | 11/33 | 0/2/8 | 6 | 60.0 s | unavailable |
| grouped-default | grouped layout | omitted | 32/33 | 8/1/0 | 0 | 8.8 s | 58,948 |

The grouped layout with `reasoning_effort=low` won on routes correct, then
recall, then tokens, then latency. It is now the default
`KINRECALL_FIREWORKS_PROMPT_VARIANT=grouped` with
`KINRECALL_FIREWORKS_REASONING_EFFORT=low`. The control layout and the bakeoff
runner stay in the repository so the comparison can be rerun on dev.

The prompt carries the case's index person, listed adult children, family-scoped
documents and the five-route definitions from the archive README. The grouped
layout puts the index person's records once under a shared section and each
child's own records under that child's section. Neither layout carries an
answer key, a case ID or a family ID. `backend/tests/test_eval_model.py` asserts
that sentinel case and family IDs never enter either prompt, and that a reply
naming the parent, missing a child, using an unknown route or citing a
sibling's document is rejected. A rejected or failed call becomes an explicit
error plus one `missing_evidence` fallback row per child, so the scorer still
sees every row and the error stays visible.

## Split provenance flags

`docs/eval-report.json` carries the flags, and the Evaluation view renders them
next to each split.

| Split | Provenance | Flag | What it means |
| --- | --- | --- | --- |
| Dev | `iteration` | `iteration_data` | Wording was iterated against dev, and the prompt was selected on dev. A regression number, not an unbiased estimate. |
| Challenge | `reused_after_tuning` | `reused_after_tuning` | The archive ships its labels, and iteration 2 read and fixed challenge misses. Reused after tuning; not a fresh holdout. |
| First unseen | `reused_after_reading` | `reused_after_reading` | Authored after the first freeze, then read while fixing the iteration 2 gaps. Regression data now. |
| Second unseen | `fresh_at_freeze` | `repeat_run_not_fresh_holdout` | Authored after the iteration 2 freeze and scored once by the frozen rules. This report's runs are repeats and not fresh holdouts. |
| Third unseen | `reused_after_reading` | `reused_after_reading` | Authored after the grouped prompt was frozen and scored once, then read while fixing route gaps. Regression data now, not a fresh holdout. |

## Per-method results

Offline latency is in-process SQLite plus deterministic Python extraction,
measured over five repeats per case after one warm-up. Model latency is one
wall-clock sample per case, including the network call. Offline methods have no
model call, so their token and cost measures are marked `unavailable` with that
reason. The model's cost is marked `unavailable` because no price per token was
configured; the report names the two environment variables that would enable
it rather than guessing a price.

| Split | Method | Routes correct | TP/FP/FN | Errors | Latency median / max | Tokens (prompt + completion) | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Dev (11 runs, 33 decisions) | KinRecall | 33/33 | 8/0/0 | 0 | 0.8 ms / 1.4 ms | unavailable (offline) | unavailable (offline) |
| Dev | Keyword | 8/33 | 3/9/5 | 0 | 0.02 ms / 0.03 ms | unavailable (offline) | unavailable (offline) |
| Dev | Single model call | 32/33 | 8/1/0 | 0 | 2.54 s / 3.36 s | 20,751 (9,799 + 10,952) | unavailable (no price configured) |
| Challenge (6 runs, 18 decisions) | KinRecall | 18/18 | 4/0/0 | 0 | 0.9 ms / 1.4 ms | unavailable (offline) | unavailable (offline) |
| Challenge | Keyword | 5/18 | 1/3/3 | 0 | 0.03 ms / 0.04 ms | unavailable (offline) | unavailable (offline) |
| Challenge | Single model call | 18/18 | 4/0/0 | 0 | 2.41 s / 2.83 s | 11,369 (5,477 + 5,892) | unavailable (no price configured) |
| First unseen (4 runs, 12 decisions) | KinRecall | 12/12 | 3/0/0 | 0 | 0.8 ms / 1.2 ms | unavailable (offline) | unavailable (offline) |
| First unseen | Keyword | 1/12 | 0/2/3 | 0 | 0.02 ms / 0.04 ms | unavailable (offline) | unavailable (offline) |
| First unseen | Single model call | 12/12 | 3/0/0 | 0 | 2.24 s / 2.65 s | 7,297 (3,378 + 3,919) | unavailable (no price configured) |
| Second unseen (4 runs, 12 decisions) | KinRecall | 11/12 | 3/0/0 | 0 | 0.8 ms / 1.1 ms | unavailable (offline) | unavailable (offline) |
| Second unseen | Keyword | 4/12 | 0/1/3 | 0 | 0.03 ms / 0.03 ms | unavailable (offline) | unavailable (offline) |
| Second unseen | Single model call | 12/12 | 3/0/0 | 0 | 2.37 s / 2.78 s | 7,270 (3,401 + 3,869) | unavailable (no price configured) |
| Third unseen (4 runs, 12 decisions) | KinRecall | 12/12 | 3/0/0 | 0 | 1.2 ms / 1.5 ms | unavailable (offline) | unavailable (offline) |
| Third unseen | Keyword | 3/12 | 1/4/2 | 0 | 0.02 ms / 0.04 ms | unavailable (offline) | unavailable (offline) |
| Third unseen | Single model call | 12/12 | 3/0/0 | 0 | 2.24 s / 3.44 s | 7,176 (3,401 + 3,775) | unavailable (no price configured) |

The model call made no invalid requests and cited no out-of-scope document. On
the third unseen split, which was authored after the grouped prompt was frozen,
the model scored 12/12 and KinRecall scored 9/12. The three KinRecall misses
were `V601/P3011` (a discharge reason that points back to an earlier negative
result), `V601/P3012` (ongoing surveillance written as "attends ... yearly"),
and `V603/P3021` (a negative result written as "was not present"). Those
engine gaps were left unchanged after the fresh run, as the freeze requires.

The model's one miss across all 75 decisions is a dev false positive. It gets
all five paired changes right. This is a synthetic comparison with proposed
labels and an archive-supplied route schema in the prompt; it does not make the
model a clinical decision system or replace the app's deterministic gate,
source citations and review assignment.

The latency numbers are not a like-for-like speed comparison. The offline
methods are in-process Python with no network, while the model latency is a
remote inference call with reasoning. The selected setting uses
`reasoning_effort=low`; the omitted setting was much slower and timed out on
six dev calls in the bakeoff.

## Paired changes

Only the incoming amendment changes within a pair, so the expected route set
changes with the trigger and not with the relatives. The report carries every
pair, including the model's route for each relative. On the selected grouped
prompt the model matches the gold route on all five pairs, including the
formatting-only reissue K351 and the upgrade K359. A compact sample:

| Pair | Relative | Gold | KinRecall | Keyword | Single model call |
| --- | --- | --- | --- | --- | --- |
| K219/K359 (challenge) | P125 on K219 / K359 | review_discharge / outside_trigger | review_discharge / outside_trigger | review_discharge / review_discharge | review_discharge / outside_trigger |
| K221/K361 (challenge) | P178 on K221 / K361 | review_discharge / outside_trigger | review_discharge / outside_trigger | missing_evidence / missing_evidence | review_discharge / outside_trigger |
| K211/K351 (dev) | P194 on K211 / K351 | review_discharge / outside_trigger | review_discharge / outside_trigger | review_discharge / review_discharge | review_discharge / outside_trigger |

## Inspectable failures

The report lists 67 decisions where at least one method missed or a call
errored. Each failure names the gold route, each method's predicted route, the
evidence document IDs each method cited and any call error. Its case entry
carries the amendment text and every family-scoped document in date order, so
the Evaluation view can open a failure and show the source records beside the
predictions. KinRecall contributes 4 wrong decisions, the keyword baseline 66
and the model 1. The rows overlap because several methods miss the same
decision.

## Compact evaluation view

`GET /api/eval/report` serves `docs/eval-report.json`. The frontend's
`Evaluation` view reads it and shows split provenance flags, the per-method
table, the paired changes and an expandable list of failures. Unavailable
measures render as `unavailable` with the reason on the element, never as a
zero. The report file is generated by the comparison runner and committed so
the view works offline.

## Limits and open items

- No price per token was configured, so inference cost is unavailable in this
  report. Set both `KINRECALL_FIREWORKS_INPUT_USD_PER_MTOK` and
  `KINRECALL_FIREWORKS_OUTPUT_USD_PER_MTOK` and rerun to populate it.
- The original default model `accounts/fireworks/models/gpt-oss-120b` was not
  callable with the available API key (`404 Model not found, inaccessible,
  and/or not deployed`). The default is now
  `accounts/fireworks/models/inkling-2-mini`, the model that actually ran and
  the one this report records.
- The model comparison is one model, one setting and one run per case. It does
  not estimate variance across models, prompts or trials.
- The grouped prompt was selected on dev. The third unseen split is fresh at
  that freeze, but it was authored by the same developer and is not
  independently blinded.
- The model receives the whole family-scoped case in one call, as issue #14
  asks. A per-relative single call would be a different comparison.
- All splits except the third unseen have been read by the developer. The
  third unseen was read while fixing route gaps and is flagged as reused, not a fresh holdout.

## Verification

```sh
cd backend && uv run pytest
cd backend && uv run python -m app.eval.model_bakeoff --split dev
cd backend && uv run python -m app.eval.compare
cd frontend && pnpm test
cd frontend && pnpm build
cd frontend && pnpm e2e
```

Result: 337 backend tests passed, 43 frontend tests passed, the production
build succeeded, and both Playwright flows passed against the real API,
including the Evaluation view with a real report.
