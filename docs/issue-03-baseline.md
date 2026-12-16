# Issue #3 baseline: ten failing contract tests

Recorded 2026-12-15, before the matching engine exists. `#6` compares its V18
result against the V18 failure below.

> Status after `#6`: cases `02`, `09` and `10` pass, and cases `01` and `03`
> to `08` still fail, now on the per-relative route assertions `#7` owns.
> `docs/issue-06-gate.md` records the current run.

## What the tests pin down

`backend/app/core/review.py` holds the contract. One amendment goes in, one
preview comes out.

| Part | Meaning |
| --- | --- |
| `AmendmentGate.status` | `qualifies` or `outside_trigger` for the single-variant rule |
| `AmendmentGate.reason` | `finding_mismatch`, `report_mismatch`, `no_downgrade`, `multiple_causal_findings` |
| `AmendmentGate.amendment_finding` / `.report_finding` | The two variant keys, so a mismatch is shown rather than inferred |
| `PersonReview.route` | `review_discharge`, `reconcile_active`, `missing_evidence`, `manual_review` |
| `PersonReview.citations` | Document IDs only, each resolvable to stored verbatim text |
| `PersonReview.task_id` | Set when an assignment already exists, so a replay shows work instead of duplicating it |
| `ReviewPreview.reviews` | Empty whenever the gate returns `outside_trigger` |

The gate and the routes are separate functions because #6 and #7 are separate
issues. `preview_amendment` composes them. `assign_review` is the #9 stub.

## Decisions recorded with the tests

- Eli routes to `reconcile_active` and cites `R4` then `R5` in date order.
  He gets no resumption request, because `R5` shows care already resumed.
- A discharge that names another service (orthopedics) routes to
  `missing_evidence`, not `manual_review`. The claim the clinic cannot
  support is the HCM plan, so the missing evidence is the subject.
- A declined test sitting next to a discharge routes to `manual_review`.
  Two stored documents contradict each other and a human must judge them.
- A second potentially causal finding returns `outside_trigger` with
  `multiple_causal_findings` and no per-person routes at all. The
  single-variant rule does not run.
- Route and reason values are string literals in the test assertions, not
  imports of the type aliases, so renaming an alias cannot silently pass.
- Test 8 asserts the F71 marker never appears **and** that Maya still does.
  An empty preview would otherwise satisfy the isolation claim.

## Command

```sh
cd backend && uv run pytest
```

## Result: 10 failed, 15 passed

All ten fail on an unmet assertion, not on import, fixture or setup errors.
The four pre-existing modules (`test_health`, `test_db`, `test_domain`,
`test_seed`) still pass, 15 tests in total.

| Case | Failure at the stub |
| --- | --- |
| 01 Maya, four sources | `assert None is not None` (no gate verdict) |
| 02 V18, same gene | `assert None is not None` (no gate verdict) |
| 03 Replay A1 | `expected one review for Maya before any assignment, got []` |
| 04 Eli, later plan | `expected one entry for Eli, got []` |
| 05 Jo alone | `expected one entry for Jo, got []` |
| 06 Orthopedic discharge | `expected one entry for Maya, got []` |
| 07 Declined test | `expected one entry for Maya, got []` |
| 08 F71 lookalike | `isolation must not break the F17 worklist: Maya is still expected` |
| 09 Formatting-only | `assert None is not None` (no gate verdict) |
| 10 Second finding | `assert None is not None` (no gate verdict) |

## The V18 failure to compare against after #6

```text
$ uv run pytest tests/test_review_contract.py::test_case_02_v18_in_the_same_gene_reports_a_mismatch -q

    def test_case_02_v18_in_the_same_gene_reports_a_mismatch(connection, replace_amendment):
        replace_amendment(AMENDMENT_A1, V18_AMENDMENT)
        preview = preview_amendment(connection, amendment_id=AMENDMENT_A1, family_id=FAMILY_F17)

>       assert preview.gate is not None, "no amendment verdict: the gate is not implemented"
E       AssertionError: no amendment verdict: the gate is not implemented
E       assert None is not None
E        +  where None = ReviewPreview(amendment_id='A1', family_id='F17', gate=None, reviews=[]).gate

tests/test_review_contract.py:65: AssertionError
1 failed in 0.03s
```

After #6 this case must fail differently or pass: `reason == "finding_mismatch"`
with `amendment_finding == "V18"` and `report_finding == "V17"`. A run that
still shows `gate is None` means the gate never ran. A run that shows
`gate.status == "qualifies"` means the engine matched on the gene instead of
the finding, which is the regression the brief asks to keep.
