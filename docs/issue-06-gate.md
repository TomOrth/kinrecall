# The amendment gate: does this amendment trigger review at all

Recorded 2026-12-15. `#6` implements `gate_amendment` in
`backend/app/core/review.py`. The per-relative routes stay stubs for `#7`, so a
preview that qualifies still lists no relatives.

## The question the gate answers

One amendment goes in. The gate says `qualifies` or `outside_trigger` with
one reason. It runs before any relative is read, so an amendment that revises
a different finding, a different report or a different laboratory never opens
a worklist.

The gate reads typed facts from `app.extraction`. It never parses the prose a
second time, so the only place a letter's wording is read is the extractor,
and its issues are already surfaced next to the event.

## The checks, in order

`GATE_CHECKS` is an ordered tuple of pure functions over `GateFacts`. The
first check that answers stops the workflow, so the reason a counselor sees is
the first thing that did not agree.

| Order | Check | Reason when it answers |
| --- | --- | --- |
| 1 | The amendment states a variant, a prior classification and a revised one | `incomplete_extraction` |
| 2 | Extraction and the stored row agree on the report, and a surviving quote states that reference | `conflicting_identity`, `unsupported_evidence` |
| 3 | The amendment is dated after the report | `chronology_mismatch` |
| 4 | One laboratory issued both records, and both say which | `laboratory_mismatch`, `laboratory_missing` |
| 5 | The amendment revises the finding the report states | `finding_mismatch` |
| 6 | The prior classification is the one the report states | `classification_mismatch` |
| 7 | A pathogenic or likely pathogenic classification is revised to uncertain, likely benign or benign | `no_downgrade` |
| 8 | The report settles its other findings | `multiple_causal_findings`, `additional_findings_unknown` |

Check 1 runs first on purpose. A letter that only muses ("if V17 were
reclassified") or only reports what a public database lists states no
completed revision of the laboratory's own report, so the extractor states no
prior or revised classification, and the gate answers
`incomplete_extraction`. The gate does not decide that from the words. The
recorded drafts for those two letters are in `app/extraction/fixtures.py`
(`HYPOTHETICAL_AMENDMENT`, `DATABASE_UPDATE_AMENDMENT`), and the tests assert
the verdict on the typed facts they produce.

Check 2 is why the gate reads extraction's issues and not only its event. The
event carries the report reference from the stored row, so a letter that names
another report would otherwise be matched against the row's report. Extraction
reports that disagreement as `ambiguous` on `names_report_id`, and a reference
no surviving quote states as `unsupported_claim`. The gate turns the first into
`conflicting_identity` and the second into `unsupported_evidence`, so an
unproven report match cannot qualify. `CONFLICTING_REPORT_AMENDMENT` and
`UNREFERENCED_REPORT_AMENDMENT` in `app/extraction/fixtures.py` record the two
letters.

Checks 5 and 6 are what bind the amendment to the exact original finding. A
same-gene amendment to V18 fails check 5, and an amendment that claims to
replace a classification the report never stated fails check 6. Matching on
the gene alone is the regression the brief asks to keep, and removing check 5
is what the mutation table below shows it costs.

## What the answer shows

`AmendmentGate` carries the amendment's finding, the report's finding, the
amendment's prior classification, the report's classification, and both
laboratory keys, plus a `detail` sentence naming what did not agree. A
mismatch is visible in the payload rather than inferred by the reader. Both
new classification fields and the `detail` field are additions to the shape
`#3` fixed; the three new reasons (`classification_mismatch`,
`chronology_mismatch`, `incomplete_extraction`) are additions to `GateReason`.

## Decisions recorded with the tests

- Chronology is strict. An amendment dated the same day as the report is
  `chronology_mismatch`, because a revision issued the same day cannot be
  shown to follow the classification it replaces.
- The trigger revision is data, not a branch: `domain.DOWNGRADE_FROM` and
  `domain.DOWNGRADE_TO`. A change inside either list (pathogenic to likely
  pathogenic) is not the trigger. An unstated or unknown classification on
  either side is not the trigger, so the workflow stays closed.
- Classifications compare after `domain.normalize_term`, the same
  whitespace-collapse and case-fold rule laboratory keys use. One
  normalization rule serves both, so "Likely  Pathogenic" and
  "likely pathogenic" agree.
- The report the amendment names is authorized through the same
  `FamilyScope` the amendment was. A report from another family is a
  `report_mismatch` and never reaches an adapter; the test asserts the
  adapter saw only the amendment's text.
- An amendment from another family raises `ConflictingIdentity` before any
  text is read, which is the family check, not a gate reason.
- A report that is silent about further findings (`not_stated`) and one whose
  copy is unclear (`ambiguous`) both return `additional_findings_unknown`.
  The single-variant rule never runs on a guess.
- A second benign finding still qualifies, because a benign finding is
  settled as not causal. `single_variant_verdict` already decides that; the
  gate reads its answer.
- `gate_amendment` takes an optional extractor and otherwise builds one from
  settings, so a test or a demo pins the adapter and the API passes the one
  its own settings choose.

## Command

```sh
cd backend && uv run pytest
```

## Result: 121 passed, 7 failed

Up from 91 passed and 10 failed. 128 tests are collected, 27 of them new in
`tests/test_amendment_gate.py`.

The 7 remaining failures are the preview contract cases that assert
per-relative routes (`01`, `03` to `08`). They now fail on the route
assertion, not on the gate, which is `#7`'s work. Cases `02` (V18), `09`
(formatting-only) and `10` (second causal finding) pass. `#3`'s baseline
recorded case `02` failing with `gate is None`; it now fails differently, as
`docs/issue-03-baseline.md` asked.

| File | Tests | Covers |
| --- | --- | --- |
| `tests/test_amendment_gate.py` | 27 | A1 qualifies with every fact shown, a benign second finding, a hypothetical letter, a public database update, an unreadable amendment, a reversed date, a same-day date, a disagreeing prior classification, another laboratory, a missing laboratory, a report the family does not hold, a report from another family that is never read, an amendment from another family, a silent report, an ambiguous report, the trigger revision and the revisions that are not it, term normalization |

## Mutation checks

Each patch was applied alone and the suite restored afterwards. The 7
route-level contract failures happen with or without any patch, so they are
not counted here.

| Patch | New failures |
| --- | --- |
| Check 5 always passes (gene-level matching) | contract case `02`, the V18 mismatch |
| Check 6 removed | `test_a_prior_classification_the_report_does_not_state_is_a_mismatch` |
| `is_trigger_downgrade` accepts any stated revision | contract case `09` and the 6 non-trigger parameter cases |
| Check 8 always answers `single_variant` | contract case `10`, the silent report, the ambiguous report |
| Check 4 always answers `same` | the other-laboratory case, the missing-laboratory case |
| Check 3 removed | the reversed-date case, the same-day case |
| Check 2 removed | the conflicting-identity case, the unreferenced-reference case, and the preview that lists no relatives |

## Open for later issues

- `#7` fills `reviews` from the qualified gate. The gate already names the
  report and the amendment, so the route engine can start from the same
  facts.
- Check 1 asks for the three amendment facts, not for the gene. A finding
  still does not model its gene, and the gate matches on the variant key.
- A letter that states a completed revision but is not a formal amendment
  still qualifies. The demo has no typed field for "formal amendment", and
  inventing one from wording would be a second reading of the prose.
- The gate runs extraction on every preview. A replay re-extracts rather than
  caching the event; `#9` owns durable state, so this stays a read.
