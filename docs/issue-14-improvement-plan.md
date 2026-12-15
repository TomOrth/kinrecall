# Issue #14 improvement plan

Goal: make the single model call comparator a credible baseline by choosing a
prompt and reasoning setting on dev only, freezing the choice, then rescoring
the existing splits and one new unseen split. The KinRecall workflow and the
keyword baseline do not change. The plan is the deliverable; execution starts
on the operator's explicit go.

Status: implemented. Evidence is in `docs/issue-14-bakeoff.json` and
`docs/eval-report.json`; the results and limits are in
`docs/issue-14-evaluation.md`.

All results are local synthetic software tests. Labels are proposed
engineering labels that no clinician has reviewed. Nothing here speaks to real
patient records, clinical safety or benefit.

## What changes

The single model call currently scores 36/75 routes correct and 0 true
positives for `review_discharge` across the 75 decisions, with 6 false
positives and 18 false negatives. That result may come from the prompt, from
`reasoning_effort=low`, or from the model itself. This plan tests the first two
before changing anything in the report.

The premise to test: "the single model call is weak at routing." The experiment
below separates prompt structure from reasoning effort so we do not add a fix
that assumes one cause.

## PR map

| PR | Branch | Depends on | One change | Files it may touch |
| --- | --- | --- | --- | --- |
| PR 1 | `issue-14-bakeoff` | trunk | Add a dev-only 2x2 prompt/setting bakeoff for the single model call | `backend/app/eval_model.py`, `backend/app/eval_model_bakeoff.py` (new), `backend/tests/test_eval_model.py`, `backend/tests/test_eval_model_bakeoff.py` (new), `docs/issue-14-bakeoff.json` (new) |
| PR 2 | `issue-14-winner` | PR 1 | Adopt the winning prompt/setting and regenerate the evaluation report on the existing splits | `backend/app/eval_model.py`, `backend/app/config.py` (only if the default effort changes), `backend/tests/test_eval_model.py`, `docs/eval-report.json`, `docs/issue-14-evaluation.md`, `README.md` |
| PR 3 | `issue-14-fresh-set` | PR 2 (freeze) | Author one new unseen split after the freeze and score it once | `eval-unseen-3/` (new), `backend/app/eval_compare.py`, `backend/tests/test_eval_compare.py`, `docs/eval-report.json`, `docs/issue-14-evaluation.md`, `README.md` |

Dependency graph: PR 1 -> PR 2 -> PR 3. PR 1 branches from trunk and is
independent. PR 2 waits for PR 1. PR 3 waits for PR 2. No parallel PRs.

Review-gated set: PR 2 needs operator sign-off on the chosen variant before
merge. PR 3 needs operator sign-off on the authored split before scoring, so
the labels stay independent of the model. PR 1 changes no product interaction.

## PR 1: dev-only 2x2 bakeoff

Depends on: nothing.

Files: `backend/app/eval_model.py`, new
`backend/app/eval_model_bakeoff.py`, `backend/tests/test_eval_model.py`, new
`backend/tests/test_eval_model_bakeoff.py`, new
`docs/issue-14-bakeoff.json`.

One change: add a prompt variant and a dev-only runner that compares four
variants on the 11 dev runs. No report numbers and no default prompt change in
this PR.

Variants, all on `accounts/fireworks/models/inkling-2-mini` with temperature 0
and the same five-route JSON schema:

| Variant | Prompt | Reasoning effort |
| --- | --- | --- |
| control | current `SYSTEM_PROMPT` and flat document list | `low` |
| grouped | index person's records shared, then each child's own records in date order, plus an explicit ordered checklist: gate first, `manual_review`, `reconcile_active`, `review_discharge`, `missing_evidence` | `low` |
| control-default | current prompt | omitted (model default) |
| grouped-default | grouped prompt | omitted (model default) |

Run rules:

- Use dev only. Do not score challenge, first unseen or second unseen in this
  PR.
- One call per case, 4 variants x 11 cases = 44 calls.
- Answers are loaded only after predictions are written, never into a prompt.
- The prompt keeps excluding case IDs, family IDs and answer keys.
- Write per-variant metrics to `docs/issue-14-bakeoff.json`: routes correct,
  prior-discharge TP/FP/FN, precision, recall, errors, latency median/max and
  sample count, prompt/completion/total tokens, and cost if prices are set.

Decision rule, written before the run:

- Pick the variant with the highest dev routes correct.
- Break ties by highest prior-discharge recall, then fewest false positives,
  then fewest total tokens, then lowest median latency.
- Reject any variant with a call error that changes a route or with an
  out-of-scope citation.
- If no variant beats the control's dev result (15/33 routes correct, 0 TP, 3
  FP, 8 FN), stop after PR 1 and keep the current prompt. Report the weak
  baseline as is.

Operator preference gate before PR 2: confirm the acceptable cost of the
comparator. Default cap for a candidate is median latency at most 15 seconds
per case and total dev tokens at most 75,000. The current control is 3.6
seconds median and 23,918 dev tokens.

Verification:

- [x] Unit: both prompt variants exclude sentinel case and family IDs and
  answer text.
- [x] Unit: the grouped prompt puts index-person documents once under the
  shared section and each child's documents under that child's own section.
- [x] Unit: the route schema and reply parser are unchanged and still reject
  missing people, extra people, unknown routes and sibling citations.
- [x] Unit: the bakeoff runner, driven by a fake model, runs four variants on a
  tiny case set, computes metrics after predictions, and writes no answer text
  into a prompt.
- [x] Live: run `cd backend && uv run python -m app.eval_model_bakeoff --split dev`
  with the Fireworks key. Pass predicate: 44 calls attempted, 0 out-of-scope
  citations, all four variants have a metrics row, and the control reproduces
  the trunk dev baseline within one run's spread.
- [x] Perf: record median latency, max latency and total dev tokens for each
  variant. Pass predicate: every variant has a number or an explicit
  unavailable reason, and each rejected variant names the cap it exceeded.
- [x] Evidence: `docs/issue-14-bakeoff.json` is committed with the variant
  table and the chosen variant named.

## PR 2: adopt the winner and rescore the existing splits

Depends on: PR 1 merged.

Files: `backend/app/eval_model.py`, `backend/app/config.py` (only if the
default reasoning effort changes), `backend/tests/test_eval_model.py`,
`docs/eval-report.json`, `docs/issue-14-evaluation.md`, `README.md`.

One change: make the winning prompt and setting the default single model call
comparator, then regenerate the report once on the four existing splits.

Work:

- Set the winning prompt as the default in `eval_model.py`; keep the losing
  variant only if a test or the bakeoff runner needs it.
- If the winner uses the model default reasoning effort, set the default in
  `config.py`; if it uses `low`, keep `low`.
- Run `cd backend && uv run python -m app.eval_compare` once with the model and
  setting recorded in the report.
- Keep the existing provenance flags. All four splits have been read, so every
  model row stays a repeat run and none is presented as a fresh holdout.
- Update `docs/issue-14-evaluation.md` with the new per-method table, paired
  changes, failure counts and the dev-only selection rule.
- If the operator supplies both price variables, record the measured cost;
  otherwise keep cost explicitly unavailable.

Verification:

- [x] Unit: tests pin the default prompt variant and reasoning setting, and
  still assert that case IDs, family IDs and answer text never enter a prompt.
- [x] Unit: report and API tests pass with the regenerated report shape.
- [x] Live: `eval_compare` writes `docs/eval-report.json`, the report shows the
  model row as available with its error count, and out-of-scope citations are
  0. Pass predicate: all 25 cases attempted and every failed call is listed in
  `error_details`.
- [x] Live: `cd frontend && pnpm test && pnpm build && pnpm e2e` passes against
  the regenerated report, and the Evaluation view renders the new numbers and
  provenance flags.
- [x] Perf: record model median latency, max latency and total tokens per split.
  Pass predicate: the dev numbers match the bakeoff run for the chosen variant
  within run-to-run spread, and no split exceeds the operator cap.
- [x] Review gate: operator confirms the chosen variant and the new dev result
  before merge.

## PR 3: one new unseen split after the freeze

Depends on: PR 2 merged and the report frozen.

Files: `eval-unseen-3/` (new), `backend/app/eval_compare.py`,
`backend/tests/test_eval_compare.py`, `docs/eval-report.json`,
`docs/issue-14-evaluation.md`, `README.md`.

One change: author a new unseen split after the PR 2 freeze and score it once,
so the improved comparator has one genuinely fresh number.

Work:

- Author 4 new runs over 3 new families, 12 decisions, in the same archive
  shape as `eval-unseen-2/`. Do not reuse wording from PR 2 failures to tune
  the engine or the prompt. The labels are written before the run.
- Add the split to `eval_compare.SPLITS` with a distinct name and a provenance
  entry that marks the first run as fresh at the PR 2 freeze. Any later rerun
  must flip that flag to a repeat run, not a fresh holdout.
- Run `eval_compare` once and commit that report as the frozen first run.
- Score the new split separately with its own `score.py`.
- Report the new split separately from the reused splits.

Verification:

- [x] Unit: the new split loads the expected runs, families and decisions, has
  no family overlap with dev, challenge, unseen or fresh, and the loader never
  reads answers.
- [x] Unit: report tests pin the new split's provenance flag and note.
- [x] Live: one `eval_compare` run scores the new split, the report and API
  serve it, and the Evaluation view shows it with its flag. Pass predicate: 12
  decisions scored, 0 out-of-scope citations, and every failed model call is
  listed.
- [x] Perf: record the new split's model median latency and total tokens.
  Pass predicate: within the operator cap confirmed in PR 1.
- [x] Review gate: operator reviews the authored inputs and labels before the
  single scoring run.

## What stays unproven

- The labels are synthetic and clinically unreviewed.
- The comparison is one model, one setting and one run per case. It does not
  estimate variance across models, prompts or trials.
- Inference cost stays unavailable unless both Fireworks price variables are
  set.
- No claim that the improved comparator generalizes to a genuinely unseen set
  until PR 3 is scored once.
- No claim that the full workflow generalizes to real patient records.
