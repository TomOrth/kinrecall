# Claim evidence verification

Extraction checks each claim against the quotes that survived verbatim
verification. This page records what that check proves and what it cannot.

## The rules

For each claim field the adapter returns, `verify_claims` in
`backend/app/extraction/__init__.py` searches the surviving quotes for the claim's
value. The match depends on the field.

- `variant_key` and `names_report_id` match as whole tokens. V1 inside V17
  supports nothing.
- `classification`, `previous_classification` and `revised_classification`
  match against the classification forms in `CLASSIFICATION_TERMS` and
  `CLASSIFICATION_SYNONYMS`, compared in canonical form. A claim of
  "pathogenic" is not supported by a quote that says "likely pathogenic".
  "uncertain significance" and "variant of uncertain significance" name the
  same value, so either form supports that claim.
- `test_result` matches the terms in `TEST_RESULT_TERMS`. A negator in front of
  the verb states a negative result even when it sits words away, so "No
  MOCK-3105 detected" supports `negative` and not `positive`. An occurrence
  preceded by "not ", "no " or "n't " supports nothing.
- Every other claim field matches as a substring of the quote.

One more claim needs a rule of its own. A report that documents no further
causal finding returns `additional_findings_status = none_documented`, and it
survives only when a surviving quote states the absence. Two forms state it: a
negator (`no`, `none`, `not`, `without`, `n't`) with a subject (`finding`,
`variant`, `pathogenic`, `causal`), or a phrase in
`_SINGLE_FINDING_PHRASES` such as "single familial finding". An adapter that
claims absence from a quote that only states the primary finding is flagged
`unsupported_claim`, and the event records `not_stated` instead.

A claim with no matching quote is dropped from the event and reported as an
`unsupported_claim` issue. The claims that do match stay on the event. If
none match, no event is returned. The event's `claim_evidence` maps each
surviving claim to the references that state it, and the domain validator
rejects a stated claim with no entry of its own.

## What the check proves

The check proves that the words a claim needs occur in a verbatim quote. It
stops a reply whose claims contradict or ignore the quoted text, such as a
positive result claimed on a document that says negative.

## What it cannot prove

The check is deterministic. It reads strings, not clinical meaning.

- A quote can state the right words about a different person, date or
  finding. The check does not resolve which subject a sentence refers to.
- A paraphrase that changes no clinical meaning still fails the substring
  rule for free-text fields such as `plan`. The claim is flagged for review
  instead of kept.
- Negation handling covers a short fixed list of negators and one pattern for
  a negator before a result verb. Wording such as "no evidence of a negative
  result" can defeat it.
- The classification term list is fixed. A term the list does not know is
  checked as a plain substring.
- A document that states two different results for the same finding can
  support both claims. The check does not pick between them.
- The absence rule is a word check. "No change to the classification" passes
  it as readily as "No second pathogenic finding was reported". A wording the
  list does not know returns `not_stated` and defers to a specialist, which
  is the safe direction but still needs a human to confirm.

A counselor must read the flagged claim against the source document. No
claim that failed the check reaches automated matching, and no claim that
passed it is a clinical conclusion. Human interpretation stays required.
