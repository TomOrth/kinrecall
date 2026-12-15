# Issue #11 improvement plan

Status: implemented in `docs/issue-11-iteration-2.md`.

Goal: raise held-out recall for `review_discharge` without adding false
`review_discharge` flags, and improve the evidence cited on `missing_evidence`
fallbacks.

The current frozen baseline is in `docs/issue-11-comparison.md`. It has 4
true positives, 0 false positives and 3 false negatives on the 7 held-out
`review_discharge` decisions from challenge plus unseen. All 3 misses were
caused by wording the frozen rules do not read. Five `missing_evidence`
predictions also cited only the amendment and omitted the relative's own
note.

## Constraints

- Keep the frozen comparison report as the baseline. Do not rewrite its
  numbers after a rule change.
- Do not add case IDs, family IDs or document IDs to engine rules.
- Use dev for iteration. Challenge and unseen have now been read, so treat
  them as regression data after this work, not as unbiased held-out evidence.
- Freeze the changed rules before scoring a fresh unseen set. Author the fresh
  set after the freeze and score it once.
- Keep the keyword baseline unchanged. The comparison is against the frozen
  keyword search.
- Do not add live model extraction to this plan. Live extraction is a separate
  measurement.

## Phase 1: Read verb forms in the plan vocabulary

The misses `K221/P178` and `U401/P911` come from `domain.plan_kind` knowing
"stopped" but not "stopping", and not knowing "closed".

Work:

1. Add an explicit surface-form table for the fixed plan vocabulary. Cover
   forms such as stop, stopped, stopping, close, closed, closing, end, ended,
   ending, cease, ceased, ceasing, discontinue, discontinued, discontinuing,
   release, released, releasing, conclude, concluded, concluding.
2. Keep whole-word matching. Do not add a generic suffix rule that lets a
   short term match inside an unrelated word.
3. Keep the existing check order. A phrase such as "consider stopping" must
   stay `hypothetical`, not become a discharge.
4. Add tests for the new forms, for a hypothetical form, and for a word that
   must not match such as "extended".

Done when the plan vocabulary reads the new forms in unit tests and the
existing route and gate tests still pass.

## Phase 2: Resolve deictic reasons across a relative's dated chain

The miss `U402/P921` has a negative result in one note and "In view of that
result, routine HCM screening was stopped" in a later note. The current
`stated_reason` only looks at the previous sentence in the same document.

Work:

1. Keep extraction responsible for reading one document. Do not make the
   extractor read other records.
2. Resolve a deictic discharge reason in the route layer after
   `build_chain` has read the relative's documents in date order.
3. A discharge can rely on the amended finding when its reason points back
   and an earlier event in the same relative's chain is a negative result for
   the amended finding. The result must be dated on or before the discharge.
4. Reject a match when the earlier result names another finding, belongs to
   another person, arrives after the discharge, or is withdrawn. A sibling's
   result must never support this relative's discharge.
5. Add tests for a two-document chain, a missing earlier result, a different
   finding, a later result, a sibling's result and a withdrawn result.

Done when the route tests cover the two-document chain and every rejection
case, and when the family isolation tests still pass.

## Phase 3: Cite the relative's records on fallback `missing_evidence`

The manual evidence inspection found five `missing_evidence` predictions that
cited only the amendment. The relative's own note was missing.

Work:

1. Keep the app's route behavior unchanged. The workbench still lists only
   relatives whose record makes a claim.
2. In `eval_benchmark`, when no route answers and the archive's catch-all
   `missing_evidence` is used, cite the relative's documents in date order
   plus the amendment.
3. Keep the existing `in_scope_citations` check. A fallback must never cite
   another person's or another family's document.
4. Add a test that a fallback cites the relative's own documents and the
   amendment, and never cites another relative's document.

Done when the fallback evidence test passes and the manual evidence
inspection no longer finds amendment-only `missing_evidence` rows.

## Phase 4: Re-measure and freeze a fresh held-out set

Work:

1. Run `uv run pytest`.
2. Run `uv run python -m app.eval_compare` and record dev, challenge and
   unseen as iteration results.
3. Record the new engine file hashes and commit the frozen rules.
4. Author a fresh unseen split with new families and paraphrases. Do not copy
   the existing unseen cases or the challenge cases.
5. Score the fresh split once with the supplied scorer. Report five-route
   accuracy, binary discharge TP, FP, FN, precision and recall, paired
   changes if present, manual evidence inspection, invalid IDs, duplicate
   tasks, cross-family disclosures and latency.
6. Add a new section to `docs/issue-11-comparison.md` or a new comparison
   document. Keep the original frozen baseline numbers and label the new
   numbers as a second iteration.
7. Update `README.md` with the new command or split if the commands change.

Done when the fresh unseen split has raw counts, denominators and failures
recorded, and the original baseline is still present.

## Acceptance criteria

- `stopping` and `closed` route as discharges in general tests, and
  hypothetical or unrelated words do not.
- A deictic reason in a later note can use an earlier negative result for the
  same relative and finding. It cannot use another person's result, a
  different finding, a later result or a withdrawn result.
- Fallback `missing_evidence` predictions cite the relative's own records and
  the amendment.
- `cd backend && uv run pytest` passes.
- The fresh unseen split is scored once after the freeze and reported with raw
  counts and denominators.
- The report states that all cases are synthetic, the labels are clinically
  unreviewed, and the runs use offline deterministic extraction, not live
  model calls.

## Risks

- A broad verb-form rule can turn unrelated words into discharges. Test
  negative words and keep whole-word matching.
- Cross-document reason resolution can link the wrong document. Test
  chronology, person scope, finding scope and withdrawal before adding the
  positive case.
- Reusing challenge or unseen to tune rules would make those numbers look
  better without measuring generalization. Keep the old report frozen and
  use a fresh unseen set for the final claim.
- The fresh unseen set is still authored by the same developer and is not
  clinically reviewed. It is a local software test, not clinical validation.
