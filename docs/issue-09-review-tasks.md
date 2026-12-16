# Preview amendments, record decisions

Recorded 2026-12-15. `#9` separates a temporary preview from a durable human
decision. A preview is computed from stored documents and writes nothing. A
task is a row a counselor created, and it keeps who decided, what they
decided, when, and a frozen copy of the source text they were shown.

Depends on `#7`. The preview shape from `#3`, the gate from `#6` and the
routes from `#7` are unchanged; this issue adds the write path and the
history behind it.

## The data shape

One table, `review_tasks`, holds the current decision and its history.

| Column | Meaning |
| --- | --- |
| `record_id` | Row identity, in insertion order |
| `task_id` | Derived from the key, so every decision for one review shares it |
| `family_id`, `amendment_id`, `person_id`, `review_type` | The key |
| `reviewer` | Who made the decision |
| `owner` | Who now owns the work the decision created |
| `decision` | `assign`, `dismiss` or `defer` |
| `source_refs` | The document IDs the counselor was shown, in date order |
| `evidence` | The same citations frozen with their verbatim text and span |
| `action` | `assigned` for a first decision, `replaced` for a later one |
| `recorded_at` | When the decision was recorded |
| `superseded_at` | Set when a later decision replaced this one |

A row is the current decision while `superseded_at` is NULL. A partial unique
index, `review_tasks_one_current`, allows exactly one such row per family,
amendment, person and review type, so uniqueness is a database invariant and
not a check in application code. A later decision inserts a new row and
stamps the earlier one, so the history is the table itself. No decision is
overwritten in place, and the reader is one query either way.

`task_id` is `{amendment}-{person}-{review type}`. It stays the same across
decisions because it names the review, not the decision. Two decisions for
one review therefore share a task ID and differ by `record_id`.

## The decision vocabulary

`ReviewDecision` is a closed set in `app/core/tasks.py`.

| Decision | What it records |
| --- | --- |
| `assign` | The relative's record goes to the review queue |
| `dismiss` | The record needs no review |
| `defer` | A specialist must judge the record first |

The API validates the value with the same Literal, so an unknown decision is
a `422` before any code runs. `assign_review` checks it again because a
Python caller can bypass the HTTP layer.

A decision can only be recorded for a route the preview showed. Assigning a
review type the current input does not route raises `RecordNotFound`, so a
task always corresponds to a route a counselor saw. The same error covers the
source case: the person who holds the report the amendment revises is not a
relative, so `assign_review` refuses it before any task is written.

## Frozen evidence

`evidence_for` copies each cited record's own text through the `FamilyScope`,
with the span that covers the whole quote and the record's date and kind. The
copy is what makes the task auditable: replacing R3 after an assignment
leaves the task's R3 excerpt unchanged, and the test asserts both the frozen
text and that it no longer matches the source.

The excerpt is the whole stored record rather than one sentence. The demo
documents are one short paragraph each, and a sentence-selection rule would
add a heuristic with nothing to verify it against. A counselor opens the
source to read the paragraph, and the span is there when the view needs to
highlight it.

Every read goes through the family scope, so a citation from another family
is rejected before it can be copied into a task.

## Idempotency

`record_decision` reads the current row for the key first.

| State of the key | What happens |
| --- | --- |
| No row | Insert one `assigned` row and freeze the evidence |
| Current row, same reviewer, owner and decision | Return the stored `task_id` and write nothing |
| Current row, any of the three differs | Stamp `superseded_at`, insert one `replaced` row, keep the frozen evidence |

A racing writer can take the key between the read and the insert. The unique
index refuses the second insert, the code rolls back, re-reads and treats the
row that won as a retry. The loop is two attempts, and the second insert only
happens if the winner's row is gone again.

The evidence is frozen once per task, at the first decision. A later decision
is about the same review, so it keeps the sources the reviewer was shown
rather than re-reading a source that may have changed since.

## Replacement and restoration

Replacing the amendment input is not a decision, so it changes no row.
`preview_amendment` now attaches stored tasks on both paths. An amendment
that no longer qualifies returns `outside_trigger` with an empty route list,
and the assigned tasks for it are still listed with the documents they were
assigned with. Restoring the original input shows the same task ID and the
same history.

## What it does not do

A decision writes one internal row. It sends no message, schedules no care
and changes no clinical record. A test snapshots every table except
`review_tasks` before and after an assignment and asserts they are identical.

## Mutation checks

Each patch was applied alone and the suite restored afterwards.

| Patch | Failures |
| --- | --- |
| Drop the same-decision early return | The retry test, the concurrency test and the API round-trip test |
| Make the unique index non-unique | The two-connection concurrency test |
| Return no stored tasks for an `outside_trigger` preview | The replaced-amendment test |
| Freeze a one-character span instead of the whole quote | The verbatim-excerpt test |
| Keep the schema-4 `review_tasks` shape | The schema-version and upgrade tests |

## Command

```sh
cd backend && uv run pytest
```

## Result: 245 passed

Up from 227. `tests/test_review_tasks.py` adds 17, and `tests/test_db.py`
gains the schema-4 upgrade case. The upgrade keeps an earlier task as the
first decision of its history, with the owner as reviewer and `assign` as the
decision, because the earlier schema stored nothing else.

## Open

- The decision vocabulary is three words. A real clinic may want a free-text
  note per decision; nothing here stores one.
- `dismiss` and `defer` still create a task row. That is deliberate, because
  a dismissal is a decision a later reader has to see, but it means "the
  worklist" is the set of current tasks and not the set of `assign` decisions.
- The history is one table read in insertion order. Nothing prunes it, which
  is fine at demo size and is the reason no decision is ever erased.
