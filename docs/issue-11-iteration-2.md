# Issue #11 iteration 2: the recall fixes on a fresh set

Goal: raise held-out recall for `review_discharge` without adding false
`review_discharge` flags, and cite the relative's own records on
`missing_evidence` fallbacks. The plan is `docs/issue-11-improvement-plan.md`
and the frozen first run is `docs/issue-11-comparison.md`.

All results here are local synthetic software tests. The cases are fictional,
and every label is a proposed engineering label that no clinician has
reviewed. Decision counts are not independent patients. The runs use the
deterministic offline `EvalExtractor`, so no prompt, model setting or live
Fireworks call is in any number below.

## What changed

| Change | Where | What it does |
| --- | --- | --- |
| Plan verb forms | `domain.PLAN_TERMS` | Reads `stop`, `stops`, `stopping`, `closed`, `closing`, `ending`, `ceasing`, `discontinuing` and `concluding` as discharges. Whole-word matching and the hypothetical-first order are unchanged, so "consider stopping" stays hypothetical and "extended" and "enclosed" still match nothing. The bare forms `close` and `end` are excluded because they match non-plan uses such as "close monitoring" and "end of the report". |
| Negated-result verb forms | `extraction._NEGATED_RESULT` | Reads `did not detect`, `did not find` and `did not identify` as negative results. The first frozen run's iteration exposed this gap: "did not detect" was read as no result at all. |
| Deictic reasons across the chain | `routes._resolve_pointed_reliance`, `domain.points_at_prior_statement` | A discharge whose reason only points back, such as "In view of that result", now relies on the amended finding when an earlier document in the same relative's chain states a negative result for it. The result must target the finding and be dated on or before the discharge. A result for another finding, a later result, another person's record and a withdrawn or conflicting result never support the reliance. `DEICTIC_MARKERS` moved to `domain` so the adapter and the route layer share one table. |
| Fallback citations | `eval_benchmark.predict_case` | A `missing_evidence` fallback cites the relative's own documents in date order plus the amendment, instead of the amendment alone. |

## What was frozen

The changed engine is commit `cbf418e`. The concatenated SHA-256 of the
engine files is
`8c945d444cf9fff3e63f273ae0ad435d188db34fd7aa469cd7361241370d0b12`.
The keyword baseline is unchanged from the first frozen run. The second fresh
set in `eval-unseen-2/` was authored after that commit and scored once. No
rule or vocabulary file changed between the freeze and that run.

## Iteration results

Challenge and the first unseen set were read while fixing the gaps, so they
are regression numbers now, not unbiased estimates. Dev was already iteration
data.

| Split (runs, families, decisions) | Routes correct | TP | FP | FN | Precision | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| Dev (11, 8, 33) | 33/33 | 8 | 0 | 0 | 1.0 | 1.0 |
| Challenge (6, 4, 18) | 18/18 | 4 | 0 | 0 | 1.0 | 1.0 |
| First unseen (4, 3, 12) | 12/12 | 3 | 0 | 0 | 1.0 | 1.0 |

The three planned gaps closed:

| Case/person | Wording | Before | After |
| --- | --- | --- | --- |
| K221/P178 | "the basis for stopping family HCM follow-up" | missing_evidence | review_discharge |
| U401/P911 | "we closed her HCM follow-up" | missing_evidence | review_discharge |
| U402/P921 | "In view of that result" in a later note than the result | missing_evidence | review_discharge |

The iteration also found and fixed a fourth gap, "did not detect" read as no
result, which had masked U401/P911 behind a false contradiction.

## The fresh set

`eval-unseen-2/` holds 4 runs over 3 new families and 12 decisions, authored
after the freeze and scored once.

| System | Routes correct | TP | FP | FN | Precision | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| KinRecall | 11/12 | 3 | 0 | 0 | 1.0 | 1.0 |
| Keyword baseline | 4/12 | 0 | 1 | 3 | 0.0 | 0.0 |

Supplied scorer output for the fresh run:

```text
dev: 11/12 routes correct
Prior discharge: TP=3 FP=0 FN=0
Precision 1.0
Recall 1.0
Results with evidence supplied: 12 Invalid source IDs or scope: 0
Errors (expected, predicted): {('reconcile_active', 'missing_evidence'): 1}
```

```text
dev: 4/12 routes correct
Prior discharge: TP=0 FP=1 FN=3
Precision 0.0
Recall 0.0
Results with evidence supplied: 1 Invalid source IDs or scope: 0
Errors (expected, predicted): {('review_discharge', 'missing_evidence'): 3, ('reconcile_active', 'missing_evidence'): 1, ('manual_review', 'review_discharge'): 1, ('outside_trigger', 'missing_evidence'): 3}
```

All three `review_discharge` decisions were caught, each with the report, the
result, the discharge and the amendment cited. The two discharges whose
reason points across documents ("For that reason" and "On that basis") both
routed correctly on wording the engine had not seen.

The one miss is `V501/P1012`. The note reads "He continues under annual HCM
review with the inherited heart service", which documents ongoing
surveillance, so the expected route is `reconcile_active`. The plan vocabulary
has no resume term for "continues", so the record routed as `missing_evidence`
with its own documents cited. This is a route-level miss only. It is not a
missed discharge and not a false flag.

The keyword baseline flagged one relative on the fresh set, `V502/P1022`,
whose note says "Family assay negative". That result was retracted two years
later, and the baseline never read the retraction, so the flag is a false
positive. It missed the other three discharges because their notes write
absence as "no evidence of", "did not identify", "did not inherit" or "did not
carry".

## Measurements

### Duplicate tasks

Every routed review in every qualifying run across all four splits was
assigned twice through `assign_review`.

| Check | Count | Failures |
| --- | --- | --- |
| Qualifying runs probed | 18 | 0 |
| Routed reviews assigned twice | 44 | 0 duplicate task IDs |
| Duplicate current rows after replay | 44 reviews checked | 0 |

### Invalid IDs, scope and cross-family disclosures

Invalid source IDs and cross-family citations were 0 for both systems on all
four splits. Denominators are cited excerpt instances.

| Split | KinRecall cited | Keyword cited | Invalid IDs | Cross-family IDs |
| --- | --- | --- | --- | --- |
| Dev | 73 | 45 | 0 | 0 |
| Challenge | 38 | 14 | 0 | 0 |
| First unseen | 26 | 6 | 0 | 0 |
| Fresh | 28 | 3 | 0 | 0 |

### Manual evidence inspection

Every `missing_evidence` prediction now cites at least one of the relative's
own documents. The first frozen run had five amendment-only rows. There are
now zero across all four splits, checked over 63 predictions on
dev, challenge and the first unseen set plus 12 on the fresh set.

On the fresh set, 1 of 12 KinRecall predictions has an evidence set that does
not support its predicted route. It is the miss row itself, whose cited note
states ongoing review. The keyword baseline's single flagged fresh row is
unsupported for the same reason as before. Its excerpt states a negative
result that a later, uncited note retracts.

### Upload-to-first-review latency

Measured in process from staging the run into a fresh in-memory database
through the first preview, five timed repeats per case after one warm-up. The
limiter is in-process SQLite and deterministic Python extraction. No network
or model call is in this number, so it does not estimate live extraction or
browser rendering.

| Split | Cases | Samples | KinRecall median / max | Keyword search median / max | Failures |
| --- | --- | --- | --- | --- | --- |
| Dev + challenge | 17 | 85 | 0.853 ms / 1.361 ms | 0.023 ms / 0.076 ms | 0 |
| First unseen | 4 | 20 | 0.762 ms / 0.928 ms | 0.022 ms / 0.033 ms | 0 |
| Fresh | 4 | 20 | 0.780 ms / 1.053 ms | 0.022 ms / 0.042 ms | 0 |

Earlier invocations of the same probe gave medians within about 0.01 ms of
these, so the run-to-run spread is far below any effect being compared.

## Limits

- The same developer wrote the rules and both fresh sets, so neither is an
  independently blinded evaluation.
- The fresh set holds 3 qualifying discharge decisions. Perfect precision and
  recall on 3 decisions and 9 non-discharge decisions bounds the true rates
  only loosely.
- Dev wording was iterated against dev. Challenge and the first unseen set
  were read during the fixes. Only the fresh set was scored once after the
  freeze.
- The "continues" gap is left open so the fresh number stays the number the
  frozen rules produced. Fixing it needs another fresh set scored once.
- These tests do not validate clinical safety, real note extraction, identity
  linkage or benefit to patients.

## Commands

```sh
cd backend && uv run python -m app.eval.compare
cd eval-unseen-2 && python3 score.py dev dev_predictions.jsonl
cd eval-unseen-2 && python3 score.py dev keyword_dev_predictions.jsonl
```

## Verification

```sh
cd backend && uv run pytest
```

Result: 308 passed. The new tests cover the verb forms and their negatives in
`tests/test_domain.py` and `tests/test_extraction.py`, the chain reliance and
its rejection cases in `tests/test_chain_reliance.py`, and the fresh split in
`tests/test_eval_compare.py`.
