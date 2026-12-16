# The routes: what each relative's record shows

Recorded 2026-12-15. `#7` implements the per-relative routes in
`backend/app/routes.py` and wires them into `preview_amendment`. A qualified
amendment now lists one route per relative whose record makes a claim about
the amended finding.

## The question each route answers

The gate says whether the amendment triggers review at all (`#6`). A route
says what one relative's stored documents show, so a counselor knows what to
read next. It is a description of the record, never clinical advice, a
screening schedule or a message to a relative.

| Route | What the record shows |
| --- | --- |
| `review_discharge` | A targeted negative for the amended finding and a discharge from HCM surveillance that rested on it, before the amendment, with no later plan |
| `reconcile_active` | The same discharge, and a later note showing care already resumed |
| `missing_evidence` | A claim about the finding the clinic cannot back with a stored document |
| `manual_review` | Conflicting, withdrawn or misidentified evidence a human must judge |

## The data shape

One relative, one chain. `RelativeChain` holds that relative's documents as
`RelativeEvent` values in date order, plus the document IDs extraction could
not read. A `RelativeEvent` decides every word a route cares about once:
`plan_kind`, `mentions_hcm`, `relies_on_finding`, `states_withdrawal`,
`targets_finding` and `test_result`.

`plan_kind` is the only place a plan's wording is read, and it is a fixed
vocabulary in `app.core.domain` (`PLAN_TERMS`), not model output. A model reply
supplies the plan text; the route kind comes from code, so no inference
decides a route.

## The checks, in order

`ROUTE_CHECKS` is an ordered tuple of pure functions over one chain, the same
shape as the gate's. The first check that answers decides the route.

| Order | Check | Route when it answers |
| --- | --- | --- |
| 1 | A record could not be read, a withdrawal anywhere in the chain, two results that disagree, a discharge rests on a declined or positive result, the only result is for another finding, or the result is dated after its discharge | `manual_review` |
| 2 | A discharge that relied on the finding, and a later HCM note showing care resumed, where that resumption is the latest HCM plan before the amendment | `reconcile_active` |
| 3 | Documented ongoing HCM surveillance as the latest HCM plan before the amendment, with or without an earlier discharge | `reconcile_active` |
| 4 | A discharge that relied on the finding and names the HCM service, dated before the amendment | `review_discharge` |
| 5 | A record that asks for the original report, a plan the clinic only considered, a discharge that names no HCM service, or an HCM discharge that states no reason tied to the finding | `missing_evidence` |

`#8` added the conflicting-results and withdrawal-anywhere cases to check 1
and added check 3, because the eval archive contains a relative under ongoing
surveillance with no earlier discharge. `docs/issue-08-eval.md` records the
change and the run that found it.

A relative no check answers is not on the worklist. A record that makes no
claim about the amended finding gives a counselor nothing to review, and a
relative with no documents at all makes no claim.

## The latest care plan wins

Checks 2 and 3 both read `_latest_care_plan`, which is the latest HCM plan on
record before the amendment. A plan dated after the amendment is a fresh
decision and stays out of the history the review reads. Comparing plans by date
is what keeps the temporal answer honest: a resumption dated January 2020 does
not show that care continues when a discharge followed it in February 2021. The
later discharge is what the record now says, so check 4 answers
`review_discharge` instead.

The same rule gives Eli his seeded answer. His discharge (`R4`, 2021) is
followed by a resumption (`R5`, 2025) and nothing later, so the resumption is
the latest plan and he reconciles.

## Decisions recorded with the tests

- The source case is not a relative, and the exclusion is explicit. The
  parent holds the report the amendment revises, so `RouteContext` carries its
  `source_person_id` and `route_family` skips that person even when their own
  record states a plan. `assign_review` applies the same rule, so a source
  patient cannot receive a relative's review through the write path either.
- A discharge letter that states the finding was absent documents the
  targeted negative itself. Requiring a separate result document would flag
  Eli as missing evidence when his own letter says "Familial V17 was absent",
  which is the false flag the brief asks the run to count.
- An orthopedic discharge is `missing_evidence`, not `manual_review`. The
  subject the clinic cannot support is the HCM plan, so the missing evidence
  is the finding to show.
- A declined test next to a discharge is `manual_review`. Two stored
  documents contradict each other, and only a reader can say which is wrong.
  A result for another finding, and a result dated after its own discharge,
  are contradictions of the same kind.
- Only a record dated before the amendment can have relied on the old
  classification, so checks 2 to 4 read earlier records only. A discharge
  dated after the amendment is a fresh decision, not a stale one, and stays
  off the worklist.
- A record the extractor cannot read becomes `manual_review` with that
  document cited. Dropping it would hide a record a counselor may need, which
  is the "missed qualifying discharge" failure the brief counts.
- `reconcile_active` cites only the discharge and the later note, in date
  order, and raises no resumption request. `review_discharge` cites the
  amended report first, the relative's own documents next and the amendment
  last. `missing_evidence` cites the records that make the claim plus the
  amendment.
- One amendment, person and review type is one task. `assign_review` derives
  a stable task ID and inserts with `ON CONFLICT DO NOTHING`, so a replay
  returns the stored ID and keeps the first owner and sources. A task the
  current input no longer routes is still listed, with the documents it was
  assigned with, so a replay never silently erases a counselor's work.
- Changing an owner, recording the reviewer's decision and the assignment UI
  stay in `#9`. This issue stores the owner, the sources and a timestamp
  because the replay contract needs them.

## Command

```sh
cd backend && uv run pytest
```

## Result: 160 passed

Up from 121 passed and 7 failed. All ten cases in
`tests/test_review_contract.py` pass, including case `03`, which needed the
idempotent assignment. `tests/test_review_routes.py` adds 12 tests and
`tests/test_domain.py` 16 parametrized cases for the plan vocabulary.

| File | Tests | Covers |
| --- | --- | --- |
| `tests/test_review_routes.py` | 12 | A hypothetical plan, a normal scan, a withdrawn result, a result for another finding, a broken chronology, a discharge after the amendment, a sibling's result, an unreadable record, a relative with no claim, every citation resolving, and an assigned review surviving changed input |
| `tests/test_domain.py` | 16 new | `plan_kind` over the vocabulary, a conditional plan never a discharge, `mentions_hcm`, `states_finding_absence` including the V1/V17 token boundary, `states_result_withdrawal` |
| `tests/test_family_scope_api.py` | 1 changed | The preview endpoint serves the routes, not only the gate verdict |

The seeded preview is the brief's expected one:

| Relative | Route | Citations |
| --- | --- | --- |
| Maya | `review_discharge` | `R1`, `R2`, `R3`, `A1` |
| Eli | `reconcile_active` | `R4`, `R5` |
| Jo | `missing_evidence` | `R6`, `A1` |
| Parent | not on the worklist | |

One extraction test changed with the new fixtures. `V18_RESULT_R2` is now a
recorded draft, so the "unknown content" example in
`test_unknown_fixture_content_is_an_explicit_issue` moved to V19.

## Mutation checks

Each patch was applied alone and the suite restored afterwards.

| Patch | Failures |
| --- | --- |
| Drop check 1 (contradiction) | contract `07`, the withdrawn, misidentified, chronology and unreadable cases (5) |
| Drop check 2 (resumption) | contract `04`, the sibling case (2) |
| Read any resumption instead of the latest HCM plan | the later-discharge-supersedes case |
| Route the source patient like any other person | the source-patient route and assignment cases |
| Check 4 ignores the HCM service | contract `06`, the preserved-assignment case (2) |
| Check 4 ignores the amendment date | the discharge-after-the-amendment case (1) |
| Check 5 flags any stored record | contract `01`, the no-claim case, the citations case, the discharge-after-the-amendment case (4) |
| Assignment inserts a second task | contract `03` (1) |

## Open for later issues

- A plan the vocabulary does not know is `other`, so an unfamiliar sentence
  cannot open or close a review. `#7` has no route for "other plan, no
  discharge": the relative stays off the worklist.
- An evidence request is read as a gap whatever it asks for. The demo has no
  typed field for what the request is about, and inventing one from wording
  would be a second reading of the prose.
- The preview re-extracts every document on every call. `#9` owns durable
  state; this stays a read.
- Routes describe one finding. A report that states a second causal finding
  leaves the single-variant rule at the gate, before any relative is read.
- An extraction issue that still yields an event is not carried on the route.
  The cited document is what a counselor opens, and a document whose facts
  did not survive verification leaves the route with nothing to rely on, so
  it lands on `missing_evidence` or `manual_review`.
