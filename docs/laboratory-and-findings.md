# Laboratory identity and multiple causal findings

The typed facts the amendment gate needs before it can run. Recorded
2026-12-15, before #6. This issue changes the domain model, the SQLite schema,
the extraction pipeline and the fixtures. It does not implement the gate.

## What the model carries now

| Field | Where | Meaning |
| --- | --- | --- |
| `laboratory_id` | `reports`, `amendments`, `DocumentMeta`, `AmendmentMeta`, `ExtractionInput`, `ClinicalEvent`, `AmendmentEvent` | The laboratory that issued the record, as an opaque key from ingestion metadata. `NULL` is a record with no laboratory identity |
| `additional_findings` | `ClinicalEvent`, `ExtractionDraft` | The findings the report states beyond the primary one. Each `Finding` has a `variant_key`, a `classification`, and its own `evidence` and `claim_evidence` |
| `additional_findings_status` | `ClinicalEvent` | `reported`, `none_documented`, `not_stated` or `ambiguous` |

The report's primary finding stays on `ClinicalEvent.variant_key` and
`.classification`. A second finding never moves the first one, so the
single-variant path reads the same two fields it always has.

## Silence is not absence

The four statuses are separate values because the gate must not read a missing
answer as a negative one.

| Status | The report | The gate may |
| --- | --- | --- |
| `none_documented` | says no further causal finding was reported | apply the single-variant rule |
| `reported` | states at least one further finding | judge each finding's classification |
| `not_stated` | says nothing about further findings | defer to a specialist |
| `ambiguous` | leaves the question open | defer to a specialist |

`domain.single_variant_verdict` reads the event and answers `single_variant`,
`multiple_causal_findings` or `specialist_review`. A finding the report calls
pathogenic, likely pathogenic or of uncertain significance is potentially
causal. A finding the report calls benign or likely benign is settled as not
causal, so a report that documents one still qualifies. A classification the
domain does not know, a finding whose classification was dropped, and silence
all return `specialist_review`. That is the deferral the issue asks for, and
it never applies the single-variant rule on a guess.

## Laboratory matching

`domain.match_laboratory` answers `same`, `different` or `unknown`. Keys are
compared after whitespace collapse and case folding, because a stable
identifier arrives from several ingestion systems. Two absent keys are
`unknown`, never `same`. A missing identity cannot prove two records agree.

`GateReason` gains `laboratory_mismatch`, `laboratory_missing` and
`additional_findings_unknown`, and `AmendmentGate` gains
`amendment_laboratory` and `report_laboratory` next to the two finding fields.
A mismatch is shown, not inferred.

## Where the identity comes from

Ingestion metadata only. `reports.laboratory_id` and
`amendments.laboratory_id` are read by `FamilyScope`, carried on
`ExtractionInput` so an adapter can read the letter in context, and copied to
the event from the stored row. `ExtractionDraft` forbids the field, so a reply
that invents a laboratory fails parsing instead of binding one.

## Decisions recorded with the tests

- Documented absence is a claim, so it needs a quote. `none_documented`
  survives only when a surviving quote contains both a negator and a subject
  ("no", "none", "not", "without" plus "finding", "variant", "pathogenic",
  "causal"). The check reads words, not meaning: "no further findings" and
  "no change to the classification" both pass the word test. A counselor
  still reads the sentence.
- A finding carries its own quotes. The primary claim is verified against the
  pooled `quotes`, and each finding against its own, so a second finding's
  sentence cannot silently support the primary claim.
- A finding whose classification no quote states keeps the variant and loses
  the classification. Dropping the whole finding would hide a finding the
  report states, and keeping the classification would invent one.
- A draft that documents no further finding and also lists one is
  contradictory. The event records `reported` and surfaces an `ambiguous`
  issue, so the case reaches a human either way.
- `reported` is not a draft value. A non-empty `additional_findings` list is
  what states it, and the domain validator rejects `reported` with no finding.
  The Fireworks schema enum has no `reported` for the same reason.
- The evidence pool on the event is the primary quotes plus each finding's
  quotes, without repeats. A finding that cites a reference outside that pool
  is rejected, so one event cannot point at another document's evidence.
- `laboratory_id` is added at the end of each `CREATE TABLE`, so the row
  indexes the seed tests use stay put. `SCHEMA_VERSION` is `3` and
  `initialize` adds the column to a database created by version `2`, in place
  and without dropping rows.
- The F71 roster carries its own laboratory key. A test extracts every F17
  document and asserts the F71 key never appears in the payload, and that the
  F17 key does, so an empty payload cannot pass the isolation check.

## Command

```sh
cd backend && uv run pytest
```

## Result: 91 passed, 10 failed

The 10 failures are the #3 amendment review contract, which stays stubbed
until #6 and #7. 101 tests are collected, up from 74.

| File | Tests | Covers |
| --- | --- | --- |
| `tests/test_laboratory_findings.py` | 21 | Seeded laboratory identity, metadata and event reads, matching, mismatched and missing laboratories, a draft that cannot set one, documented absence, a second causal finding, a second benign finding, an unsupported absence claim, silence, a finding with an unverifiable quote, a finding with an unsupported classification, a contradictory report, an open reading, causality terms, the three domain rejections, F71 isolation |
| `tests/test_db.py` | 7 | Schema version `3`, the in-place column add on a version `2` database, `NULL` for a record with no laboratory |
| `tests/test_seed.py` | 7 | Seeded laboratory keys per record and per family |
| `tests/test_fireworks_extractor.py` | 10 | The nested finding schema, a reply with a second finding, a reply that sets `reported`, the laboratory in the user prompt |
| `tests/test_family_scope_api.py` | 5 | The export carries the issuing laboratory and never the F71 key |

## Mutation checks

Each patch was applied alone and the suite restored afterwards.

| Patch | Tests that failed |
| --- | --- |
| `match_laboratory` always returns `same` | the mismatch case and the case-and-padding case |
| `single_variant_verdict` always returns `single_variant` | 7, including the second causal finding, the silent report and the dropped classification |
| The absence check accepts any surviving quote | the unsupported absence claim |

## Open for later issues

- #6 implements `gate_amendment` from these facts. The stub documents which
  helper answers which reason.
- A finding does not model its gene. R1 names MYBPC3 and V22 names MYH7, and
  the gate matches on the variant key, so the gene is not needed yet.
- The absence rule is a word check on a fixed list. A report that phrases
  absence in words the list does not know returns `not_stated` and defers,
  which is the safe direction.
