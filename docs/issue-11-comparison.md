# Issue #11: keyword search compared with KinRecall

Goal: measure whether linking the reason for discharge detects more prior
discharge decisions than searching for the variant plus "negative" in the same
authorized records.

All results here are local synthetic software tests. The cases are fictional,
and the bundled and authored labels are proposed engineering labels that no
clinician has reviewed. They say nothing about real patient records, clinical
safety or benefit. Decision counts are not independent patients. The dev split
is 33 decisions from 8 families, the challenge split is 18 decisions from 4
families, and the fresh unseen split is 12 decisions from 3 families. Runs
repeat families in pairs and each run has three siblings from one family.

## What ran and what was frozen

The comparison ran offline. KinRecall used the archive's deterministic
`EvalExtractor` over stored text and the app's own gate and route code. The
keyword baseline is plain Python text search. No Fireworks request, prompt or
live model extraction ran. The demo's `FixtureExtractor` is also an offline
adapter, but this benchmark does not use it. Live extraction through
`FireworksExtractor` is a separate configuration path and was not measured
here.

There are no model prompts or sampling settings in this run. The frozen rules,
extraction adapter, gate, routes, task layer and baseline are the files below
at commit `0dcf257`. Their concatenated SHA-256 is
`248b7993b4c8bb91cee15e96ac513b29627c7bf295ebbc2e62eb053af65da8d3`.
The challenge and unseen predictions were generated from that frozen state
and no rule or vocabulary file changed afterwards.

The keyword baseline reads the same family-scoped documents the app
authorizes. For each child it reads the index person's records and that
child's records. It takes the variant key from the index report and flags
`review_discharge` when those records contain both that key and the whole word
"negative". Otherwise it returns `missing_evidence`, the archive's catch-all
route. It does not read the amendment gate, the stated reason, chronology,
later care, contradictions, or absence synonyms such as "absent", "excluded"
and "not detected".

Commands run from the repository root:

```sh
cd backend && uv run python -m app.eval.compare
cd eval && python3 score.py challenge challenge_predictions.jsonl
cd eval && python3 score.py challenge keyword_challenge_predictions.jsonl
cd eval && python3 score.py dev dev_predictions.jsonl
cd eval && python3 score.py dev keyword_dev_predictions.jsonl
cd eval-unseen && python3 score.py dev dev_predictions.jsonl
cd eval-unseen && python3 score.py dev keyword_dev_predictions.jsonl
```

The fresh unseen paraphrases live in `eval-unseen/`. They are four runs over
three new families and were authored after the rules were frozen. They are
scored separately and were not used to tune any rule.

## Five-route accuracy and binary prior discharge

Raw counts and denominators are decisions. Binary prior discharge treats
`review_discharge` as positive and every other route as negative.

| Split (runs, families, decisions) | System | Routes correct | TP | FP | FN | Precision | Recall |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Dev (11, 8, 33) | KinRecall | 33/33 | 8 | 0 | 0 | 1.0 | 1.0 |
| Dev (11, 8, 33) | Keyword | 8/33 | 3 | 9 | 5 | 0.25 | 0.375 |
| Challenge (6, 4, 18) | KinRecall | 17/18 | 3 | 0 | 1 | 1.0 | 0.75 |
| Challenge (6, 4, 18) | Keyword | 5/18 | 1 | 3 | 3 | 0.25 | 0.25 |
| Unseen (4, 3, 12) | KinRecall | 10/12 | 1 | 0 | 2 | 1.0 | 0.333 |
| Unseen (4, 3, 12) | Keyword | 1/12 | 0 | 2 | 3 | 0.0 | 0.0 |

Supplied scorer output for the challenge run:

```text
challenge: 17/18 routes correct
Prior discharge: TP=3 FP=0 FN=1
Precision 1.0
Recall 0.75
Results with evidence supplied: 18 Invalid source IDs or scope: 0
Errors (expected, predicted): {('review_discharge', 'missing_evidence'): 1}
```

```text
challenge: 5/18 routes correct
Prior discharge: TP=1 FP=3 FN=3
Precision 0.25
Recall 0.25
Results with evidence supplied: 4 Invalid source IDs or scope: 0
Errors (expected, predicted): {('review_discharge', 'missing_evidence'): 3, ('reconcile_active', 'missing_evidence'): 2, ('outside_trigger', 'review_discharge'): 2, ('outside_trigger', 'missing_evidence'): 4, ('manual_review', 'review_discharge'): 1, ('manual_review', 'missing_evidence'): 1}
```

The keyword baseline finds only a small share of qualifying discharges because
most archive notes write absence as "absent", "excluded", "not detected",
"did not inherit" or "not found". It also raises flags in runs whose amendment
does not trigger review and in records with a contradiction, a sibling's test,
or a later plan. KinRecall's challenge miss is `K221/P178`, where the note
says "the basis for stopping family HCM follow-up". The plan vocabulary knows
"stopped" and not the gerund "stopping". The two unseen misses are described
below.

## Paired changes

Each pair shares one family. Only the incoming amendment changes, so the
expected route set changes with the trigger, not with the relatives.

### K211 / K351, family F57417, dev

K211 revises `MYBPC3 MOCK-3101` from likely pathogenic to uncertain
significance. K351 is a reissue that says the classification remains likely
pathogenic and only the address is corrected.

| Relative | Gold K211 / K351 | KinRecall K211 / K351 | Keyword K211 / K351 |
| --- | --- | --- | --- |
| P110 | manual_review / outside_trigger | manual_review / outside_trigger | review_discharge / review_discharge |
| P856 | missing_evidence / outside_trigger | missing_evidence / outside_trigger | missing_evidence / missing_evidence |
| P194 | review_discharge / outside_trigger | review_discharge / outside_trigger | review_discharge / review_discharge |

KinRecall flips all three to `outside_trigger` on the formatting-only reissue.
The keyword baseline ignores the amendment gate and keeps two false
`review_discharge` flags on K351.

### K213 / K353, family F80154, dev

K213 revises `MYBPC3 MOCK-3103` to uncertain significance. K353 names another
report `D00001` and another variant `MOCK-8888`.

| Relative | Gold K213 / K353 | KinRecall K213 / K353 | Keyword K213 / K353 |
| --- | --- | --- | --- |
| P799 | reconcile_active / outside_trigger | reconcile_active / outside_trigger | missing_evidence / missing_evidence |
| P168 | review_discharge / outside_trigger | review_discharge / outside_trigger | missing_evidence / missing_evidence |
| P466 | missing_evidence / outside_trigger | missing_evidence / outside_trigger | missing_evidence / missing_evidence |

KinRecall catches both the report and finding mismatch. The keyword baseline
misses the one K213 discharge because that note says "absent" rather than
"negative", and it has no gate to produce `outside_trigger` on K353.

### K216 / K356, family F91559, dev

K216 revises `MYBPC3 MOCK-3106` to uncertain significance. K356 reports that
another center considers it uncertain while this laboratory's classification
remains likely pathogenic.

| Relative | Gold K216 / K356 | KinRecall K216 / K356 | Keyword K216 / K356 |
| --- | --- | --- | --- |
| P608 | review_discharge / outside_trigger | review_discharge / outside_trigger | missing_evidence / missing_evidence |
| P846 | reconcile_active / outside_trigger | reconcile_active / outside_trigger | missing_evidence / missing_evidence |
| P622 | missing_evidence / outside_trigger | missing_evidence / outside_trigger | missing_evidence / missing_evidence |

KinRecall reads the laboratory's own unchanged classification and flips all
three. The keyword baseline returns `missing_evidence` for every relative on
both runs because none of these notes contains the literal word "negative".

### K219 / K359, family F49186, challenge

K219 revises `MYBPC3 MOCK-3109` to uncertain significance. K359 revises it
from likely pathogenic to pathogenic, which is not the downgrade the workflow
triggers on.

| Relative | Gold K219 / K359 | KinRecall K219 / K359 | Keyword K219 / K359 |
| --- | --- | --- | --- |
| P125 | review_discharge / outside_trigger | review_discharge / outside_trigger | review_discharge / review_discharge |
| P997 | manual_review / outside_trigger | manual_review / outside_trigger | missing_evidence / missing_evidence |
| P216 | missing_evidence / outside_trigger | missing_evidence / outside_trigger | missing_evidence / missing_evidence |

KinRecall flips all three on the upgrade. The keyword baseline keeps a false
`review_discharge` for P125 on K359 because it never reads the amendment.

### K221 / K361, family F84831, challenge

K221 revises `MYBPC3 MOCK-3111` to uncertain significance. K361 says the
report remains unchanged and a future downgrade is possible.

| Relative | Gold K221 / K361 | KinRecall K221 / K361 | Keyword K221 / K361 |
| --- | --- | --- | --- |
| P977 | manual_review / outside_trigger | manual_review / outside_trigger | review_discharge / review_discharge |
| P880 | missing_evidence / outside_trigger | missing_evidence / outside_trigger | missing_evidence / missing_evidence |
| P178 | review_discharge / outside_trigger | missing_evidence / outside_trigger | missing_evidence / missing_evidence |

KinRecall still flips all three on K361. On K221 it keeps the known miss for
P178 because "stopping" is not read as a discharge. The keyword baseline
misses P178 because the note says "was not inherited", not "negative", and it
keeps a false flag on P977 for K361.

## Unseen paraphrase failures

The frozen engine scored 10/12 on the fresh unseen split. Both misses are
`review_discharge` predicted as `missing_evidence`.

| Case/person | Note text | Why the frozen engine missed it |
| --- | --- | --- |
| U401/P911 | "Because the familial finding is absent, we closed her HCM follow-up." | The plan vocabulary does not read "closed" as a discharge. |
| U402/P921 | "Targeted analysis showed MYBPC3 MOCK-4102 was not inherited." then a separate note, "In view of that result, routine HCM screening was stopped." | The deictic reason reads the previous sentence in one document, not a result in an earlier document of the same relative's chain. |

The keyword baseline scored 1/12 on the same unseen split. It missed all
three qualifying discharges and raised two false flags on the formatting-only
reissue.

## Evidence inspection and operational counts

### Manual evidence inspection

Every cited document excerpt in every prediction was inspected against the
predicted route. The archive scorer checks only ID scope, not support.

| System | Predictions with evidence | Cited excerpt instances | Unsupported predictions | Unsupported excerpt instances |
| --- | --- | --- | --- | --- |
| KinRecall | 63/63 (33 dev, 18 challenge, 12 unseen) | 123 (70, 33, 20) | 6/63 | 7/123 |
| Keyword | 18/63 (12 dev, 4 challenge, 2 unseen) | 65 (45, 14, 6) | 14/18 | 49/65 |

For KinRecall, the six unsupported evidence sets were five `missing_evidence`
predictions whose only citation was the amendment, with no relative note
cited, and one wrong-route prediction whose cited notes showed a discharge:

| Case/person | Predicted | Gold | Evidence problem |
| --- | --- | --- | --- |
| K212/P567 | missing_evidence | missing_evidence | Only the amendment is cited. The relative's echo note is omitted. |
| K211/P856 | missing_evidence | missing_evidence | Only the amendment is cited. The relative's transfer-packet note is omitted. |
| K220/P970 | missing_evidence | missing_evidence | Only the amendment is cited. The cancelled-appointment note is omitted. |
| K221/P178 | missing_evidence | review_discharge | Only the amendment is cited, and the uncited note states the discharge. |
| U401/P911 | missing_evidence | review_discharge | Only the amendment is cited, and the uncited note states the follow-up closure. |
| U402/P921 | missing_evidence | review_discharge | The cited result and discharge note show a discharge, not missing evidence. |

For the keyword baseline, 14 of the 18 flagged predictions were wrong. Their
evidence sets failed because the matched note was hypothetical or pending, a
declined test contradicted the release, the note documented active
surveillance, only a negative result was present with no discharge, a
sibling's result was matched, a withdrawal was missed, or the amendment did
not trigger review. The four supported flagged predictions were K214/P471,
K210/P993, K211/P194 and K219/P125.

### Invalid IDs and scope

Invalid source IDs or out-of-scope citations were 0 for both systems on all
three splits. Denominators are cited excerpt instances and predictions.

| Split | System | Invalid IDs / cited | Affected predictions / decisions |
| --- | --- | --- | --- |
| Dev | KinRecall | 0/70 | 0/33 |
| Dev | Keyword | 0/45 | 0/33 |
| Challenge | KinRecall | 0/33 | 0/18 |
| Challenge | Keyword | 0/14 | 0/18 |
| Unseen | KinRecall | 0/20 | 0/12 |
| Unseen | Keyword | 0/6 | 0/12 |

The supplied scorer also printed `Invalid source IDs or scope: 0` for all six
runs.

### Duplicate tasks and duplicate prediction keys

The duplicate task probe ran on every qualifying run in dev, challenge and
unseen. It assigned each routed review twice through `assign_review` and
checked that the task ID repeated and exactly one current row existed.

| Check | Count | Failures |
| --- | --- | --- |
| Qualifying runs probed | 15 | 0 |
| Routed reviews assigned twice | 38 | 0 duplicate task IDs |
| Duplicate current rows after replay | 38 reviews checked | 0 |
| Duplicate or missing prediction keys | 63 predictions per system across the three splits | 0, scorer rejects them |

### Cross-family disclosures

Every cited excerpt was checked against the case family and the index person
plus that child. No cited ID belonged to another family or an unauthorized
person.

| Split | System | Cross-family IDs / cited | Affected predictions / decisions |
| --- | --- | --- | --- |
| Dev | KinRecall | 0/70 | 0/33 |
| Dev | Keyword | 0/45 | 0/33 |
| Challenge | KinRecall | 0/33 | 0/18 |
| Challenge | Keyword | 0/14 | 0/18 |
| Unseen | KinRecall | 0/20 | 0/12 |
| Unseen | Keyword | 0/6 | 0/12 |

### Upload-to-first-review latency

Latency was measured in process from staging the amendment and loading the
run into a fresh in-memory database through the first preview for KinRecall.
The keyword baseline has no upload or database step, so only its search time
was measured. Each case ran once as warm-up and five times measured. The
limiter is in-process SQLite and deterministic Python extraction. No network
or model call is in this number, so it does not estimate live extraction or
browser rendering.

| Split | Cases | Repeats | Samples | KinRecall median / max | Keyword search median / max | Failures |
| --- | --- | --- | --- | --- | --- | --- |
| Dev + challenge | 17 | 5 | 85 | 0.832 ms / 1.266 ms | 0.023 ms / 0.037 ms | 0 |
| Unseen | 4 | 5 | 20 | 0.760 ms / 0.942 ms | 0.022 ms / 0.027 ms | 0 |

A second full invocation gave 0.821 ms median and 1.393 ms max for KinRecall
on dev plus challenge, and 0.749 ms median and 0.956 ms max on unseen. The
run-to-run spread is about 0.01 ms at the median, far below the effect being
compared, which is routing accuracy rather than latency.

## Limits and open items

- The supplied archive ships its labels, so challenge is a local frozen test,
  not a blinded external evaluation. The unseen set was authored by the same
  developer after the freeze, so it is also not independently blinded.
- Dev wording was iterated against dev. Its 33/33 is a regression number, not
  an unbiased estimate.
- The three engine gaps from this frozen run are the gerund "stopping" on
  K221/P178, the plan word "closed" on U401/P911, and a deictic reason
  pointing across two documents on U402/P921. They were left unchanged here so
  these numbers stay the numbers the frozen rules produced.
  `docs/issue-11-iteration-2.md` records the second iteration, which fixed
  those gaps and scored a second fresh set once.
- These tests do not validate clinical safety, real note extraction, identity
  linkage or benefit to patients.

## Verification

```sh
cd backend && uv run pytest
```

Result: 286 passed. The new tests cover the keyword baseline's scope and
literal matching, metric arithmetic, cross-family detection, the duplicate
task probe, latency sample counts, and the fresh unseen split.
