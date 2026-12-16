# The eval import and the frozen run

Recorded 2026-12-15. `#8` adds a repeatable adapter for the supplied
`KinRecall-Eval` archive and runs the archive's own scorer on the app's
predictions. The ten demo regressions stay in their own suite and are not part
of this benchmark.

## What the archive is

The archive is vendored at `eval/`: `inputs/{dev,challenge}.jsonl`,
`answers/{dev,challenge}.jsonl`, `score.py` and its `README.md`. It holds 12
fictional families, 17 independent runs and 51 relative-level decisions. Each
run is one family with one index person, three adult children and one
amendment. Five pairs of runs share a family and differ only in the incoming
text, so a family never appears in both splits.

The archive is simulated data for software testing. It is not clinical
evidence, and its labels have not been reviewed by a clinician.

## The data shape

`backend/app/eval/archive.py` is the boundary. It parses each JSON line into an
`EvalCase` with frozen `EvalRelative` and `EvalDocument` values, then rejects a
run that breaks the roster structure:

| Rule | Why |
| --- | --- |
| Every document belongs to the index person or a listed adult child | A document from nobody on the roster has no authorized reader |
| One run holds exactly one amendment, issued by the index person | A preview reads one amendment |
| Every relative is an `adult child` | The worklist is the index person's children |
| No family appears in both splits | All versions of a family stay together |
| Case IDs and document IDs are unique | The scorer keys on the pair |

`tests/test_eval_archive.py` pins the supplied counts, the split confinement,
the five paired families, and the rule that a family in both splits is
rejected. It also imports an inputs-only directory, which proves the loader
never needs `answers/`.

## State reset per run

`predict_case` opens a new in-memory SQLite database with `db.open_memory`,
loads only that case, previews the amendment and closes the connection. A
second run cannot read the first run's rows, and the paired cases cannot see
each other's documents.

Nothing that reaches inference carries a case ID. The stored `source_location`
is `eval#<document id>`, the extractor receives `ExtractionInput` with the
record ID, type, date and text, and the model boundary is not used at all: the
adapter is deterministic code. The loader also writes no answers anywhere.

The archive has no laboratory field. Its README states the exercise assumes one
laboratory, so the loader writes one key, `eval-single-lab`, as ingestion
metadata for every report and amendment. Without it the gate answers
`laboratory_missing` for every run. Mutation check C below shows that.

K210 keeps its historical attribution. Its variant is the real MYBPC3
c.1112C>G change reported by Furqan et al., Table 1 of the SHaRe paper, and
every scenario, date, laboratory action and relative around it is invented.
The import keeps the key verbatim, and the extractor reads `c.1112C>G` as one
token, so the period inside the key is not a sentence boundary.

## The prediction contract

`backend/app/eval/benchmark.py` writes one JSON object per listed child:

```json
{"case_id":"K210","person_id":"P993","route":"review_discharge","evidence":["D20744","D58847","D12242","D94233"]}
```

- The parent is never predicted, because the loop reads `case.relatives`.
- `outside_trigger` is the archive's fifth route and comes from the gate, not
  from `app.routes`. Every relative of a run whose gate does not qualify gets
  it.
- A qualified run whose relative no check routes gets `missing_evidence`, which
  is the archive's rule 5 catch-all.
- `in_scope_citations` refuses a citation outside the index person and that
  child. The app's own routes already satisfy this, so the check is an
  assertion, not a filter. A stray citation raises instead of being dropped.

## What the archive exposed in the engine

The first dev run scored 30/33. Each failure was a gap in the shared
vocabulary, not in the eval adapter, so the fix went into `app.core.domain` and
`app.routes` with a test on the demo side:

| Gap | Fix |
| --- | --- |
| A discharge written "released", "stopped", "discontinued", "no further" or "off the screening list" read as `other` | The discharge terms grew, and a term now matches a whole word, so "ended" no longer matches inside "extended" |
| "consider discharge" read as a discharge the clinic carried out | `consider`, `possible`, `future` and `deferred` are hypothetical terms |
| "not discontinued, remains active" read as a discharge | Those phrases are resume terms |
| "the family variant was excluded" backed no reliance | A reason may point at the finding as "the family variant", "that exclusion" or "the familial result" |
| "Targeted MOCK-9999 was absent" backed a reliance on MOCK-3103 | A reason that names a different key is about that key, so it backs nothing |
| A result and its discharge in one note read as a broken chronology | The result may share the discharge's date |
| Two results that disagree, with no discharge, routed nowhere | Conflicting results are `manual_review` on their own |
| A withdrawal note that names no key routed nowhere | Any withdrawal in a relative's chain is `manual_review` |
| Documented ongoing surveillance with no earlier discharge routed nowhere | A new check answers `reconcile_active` |
| "uncertain significance" did not match "variant of uncertain significance" | One synonym table, shared by the verifier and the adapter |
| "No MOCK-3105 detected" read as a positive | A distant negator now states a negative result |
| "single familial finding" documented no absence | The phrase states that no other finding was reported |
| A two-sentence stated reason was dropped as unsupported | The adapter supplies the exact span it read as its own verbatim quote |

`docs/issue-07-routes.md` and `docs/claim-evidence.md` record the updated
route order and matching rules.

## Results

Run from `backend/`:

```sh
uv run python -m app.eval.benchmark --split dev --score
uv run python -m app.eval.benchmark --split challenge --score
```

| Split | Routes correct | Prior discharge TP / FP / FN | Precision | Recall | Evidence supplied | Out of scope |
| --- | --- | --- | --- | --- | --- | --- |
| Floor, every relative `outside_trigger` | 9/33 dev, 6/18 challenge | 0 / 0 / 8 dev, 0 / 0 / 4 challenge | undefined | 0.0 | 0 | 0 |
| Dev, after iteration | 33/33 | 8 / 0 / 0 | 1.0 | 1.0 | 33 | 0 |
| Challenge, rules frozen | 17/18 | 3 / 0 / 1 | 1.0 | 0.75 | 18 | 0 |

Dev route counts: `review_discharge` 8, `reconcile_active` 4, `manual_review` 4,
`missing_evidence` 8, `outside_trigger` 9. Challenge: 3, 2, 2, 5, 6.

The dev number is not an unbiased estimate. The wording was iterated against
dev, which the archive README allows, and every rule in the table above is a
general phrase rule with no case ID in it. Challenge was run once, after the
rules were frozen.

### The one challenge miss

`K221/P178` expected `review_discharge` and got `missing_evidence`. The note
reads "Archived correspondence confirms MYBPC3 MOCK-3111 was not inherited and
that this result was the basis for stopping family HCM follow-up." The plan
vocabulary knows "stopped" and not "stopping", so the note states no discharge.
The general fix is a verb-form rule rather than one more literal. It was not
applied, so the frozen challenge number above stays the number the frozen rules
produced. `docs/eval-baseline.md` holds both recorded runs as a documented
baseline. The suite does not assert the challenge number: dev is pinned as a
regression, and a fresh unseen split belongs to `#11`.

## The supplied scorer

`score.py` rejects a missing row, an extra row, a duplicate key and an unknown
route, and it counts an evidence ID outside the index person and the child
without failing the run. `tests/test_eval_benchmark.py` drives the supplied
script itself for all four, and it also runs it over a controlled fixture of
three children with known answers. That fixture pins the scorer's arithmetic
(`TP`, `FP`, `FN`, precision, recall and the out-of-scope count) without
reading either supplied split's answers. These mutations of a good prediction
file check the script's rejection paths:

| Mutation of a good prediction file | Scorer answer |
| --- | --- |
| Repeat one row | Exit 1, `Duplicate key or invalid route` |
| Drop one row | Exit 1, `Expected exactly one result per person` |
| Route one row `escalate` | Exit 1, `Duplicate key or invalid route` |
| Cite `D99999` | Exit 0, `Invalid source IDs or scope: 1` |

## Mutation checks

Each patch was applied alone and the suite restored afterwards.

| Patch | Failures |
| --- | --- |
| Reuse one in-memory database across runs | 10 benchmark tests |
| Skip `in_scope_citations` | The out-of-scope citation test |
| Write no laboratory identity | The paired-case test and the dev regression score |

## Command

```sh
cd backend && uv run pytest
```

## Result: 227 passed

Up from 160 passed. `tests/test_eval_archive.py` adds 12, `tests/test_eval_extraction.py`
adds 17, `tests/test_eval_benchmark.py` adds 13, and the shared engine gained
tests for the vocabulary, the ongoing-surveillance route, conflicting results
and a withdrawal that names no key.

## Open

- The gerund gap above. Fixing it changes the frozen challenge number, so the
  recorded number has to move with the fix.
- The archive's labels are proposed engineering labels. No route changes
  patient care, and none of these numbers estimates performance on real notes.
- `eval/answers/` ships in the repository because the archive ships it. The
  runner never opens it; only `score.py` does, in a separate process.
