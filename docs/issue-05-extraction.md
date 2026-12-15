# Issue #5: typed facts with verifiable source excerpts

One authorized document goes in. One typed event comes out, or the issues
that stopped it. Recorded 2026-12-15.

## What the pipeline does

1. `FamilyScope.read_document` or `read_amendment` authorizes the record and
   loads its text. No adapter runs before this.
2. `report_input` or `amendment_input` builds an `ExtractionInput` from the
   stored row. It carries the record ID, kind, type, date and text. Nothing
   else.
3. The adapter returns an `ExtractionDraft`. The draft holds claims, quotes
   and ambiguity notes. It has no identity field, and `extra="forbid"` rejects
   a reply that adds one.
4. `verify_quotes` keeps each quote the stored text contains and records the
   character span. A quote the text does not contain becomes an
   `unverified_quote` issue.
5. The required-field table for the record type adds `missing_field` issues.
   The draft's own ambiguity notes become `ambiguous` issues.
6. The event is built with identity from the stored row and evidence from
   step 4. A draft that asserts a claim with no surviving quote returns no
   event.

The module never writes to the database. Extraction cannot assign a review or
create a task, which `test_extraction_writes_nothing` checks by comparing row
counts for every table before and after extracting the whole family.

## Decisions recorded with the tests

- Identity comes from the stored row, never from the reply. The alternative,
  trusting a model's own `document_id`, would let a reply about another family
  pass the pipeline. `ExtractionDraft` refuses the field outright.
- Quote matching is exact. Case folding or whitespace repair would highlight
  words the document does not contain, which is the failure the app exists to
  prevent. `test_a_reflowed_quote_is_not_verbatim` pins this.
- A span is derived from the match, not supplied by the adapter. One source of
  truth for the highlight, and an impossible range cannot be built because
  `Span` rejects an empty or reversed range.
- A rejected quote is shown to the counselor, not dropped silently. The issue
  detail carries the quote so the words can be compared.
- A failed adapter reply is not a draft that states nothing. The pipeline
  returns no event and one `invalid_response` issue. The first version of the
  code built an empty event plus a `missing_field` issue for every field, and
  the adapter tests caught it.
- A missing required field does not suppress the event. The document may
  legitimately not state a plan, and a counselor needs the claims it does
  state next to the gap.
- The amendment report reference comes from the stored row. When the letter
  names a different report, the difference is surfaced as `ambiguous` instead
  of overwriting the record. #6 turns a reference to a missing report into
  `report_mismatch`.
- Adapter choice is one function, `build_extractor`, reading settings. Auto
  mode uses Fireworks only when `KINRECALL_FIREWORKS_API_KEY` is set, so tests
  and the demo run offline without credentials.
- The Fireworks request pins the draft shape with a JSON schema built from one
  field tuple. `test_the_schema_requires_every_draft_field` keeps the schema
  and the model in step, so a new field cannot be forgotten in `required`.
- `document_type` is now parsed into `DocumentType` at the `DocumentMeta`
  boundary. A stored row with an unknown type fails loudly instead of getting
  no required fields.

## Open for later issues

- One document yields one event. A report that names a second causal variant
  keeps one event for its primary finding, and #6 reads the stored text for
  the multi-variant rule. If #7 needs both findings as typed events, the
  return type becomes a list.
- Nothing calls extraction from a route yet. #6 and #7 consume
  `extract_report` and `extract_amendment` with the app's adapter.
- `FixtureExtractor` is not a fallback for a failed Fireworks call. A demo
  with a key set fails visibly instead of silently reading canned drafts.

## Command

```sh
cd backend && uv run pytest
```

## Result: 51 passed, 10 failed

The 10 failures are the amendment review contract from #3, which is stubbed
until #6 and #7. 61 tests are collected.

| File | Tests | Covers |
| --- | --- | --- |
| `tests/test_extraction.py` | 13 | R2 end to end, identity binding, a fabricated quote, an altered quotation, a reflowed quote, a missing field, ambiguity, an unauthorized record, no writes, A1, a changed report reference, the whole seeded roster |
| `tests/test_fireworks_extractor.py` | 7 | Request shape, structured-output schema, blank field, unparseable reply, a reply that smuggles identity, a failed request, adapter choice |
| `tests/test_domain.py` | 5 | Spans, amendment events, evidence requirement |

To check that the quote tests prove something, `resolve_quote` was replaced
with a version that always returns offset 0. Three tests failed, including
both quotation cases, and the suite was green again after restoring it.
