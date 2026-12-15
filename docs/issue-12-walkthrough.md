# Usability walkthrough of the F17 scenario

Recorded 2026-12-15 for issue #12. Goal: test whether a reviewer can explain
why Maya appeared, why Eli differs and what is missing for Jo using only the
app and its stored sources, and whether a missing reason stays visible and no
output reads as a diagnosis.

No counselor and no genetics-naive participant were available for this pass.
The walkthrough below is author-led, read from the rendered app against the
seeded API in a real browser. The access assumptions and the comprehension
result are recorded as unanswered, not as findings from a participant.

## Unanswered: what a clinic would actually hold

These are the assumptions the demo relies on. None was confirmed with a
counselor.

- The clinic roster links each relative to the parent through trusted
  metadata, not names. The demo uses explicit `roster_links` rows.
- The clinic holds the parent's original report R1 and the lab amendment A1.
- The clinic holds Maya's targeted result R2 and her discharge letter R3, and
  Eli's discharge letter R4 and later clinic note R5.
- The clinic holds Jo's letter R6, which recalls a normal test elsewhere and
  asks for the original report. Whether that outside report could be obtained
  is unknown.
- Discharge letters stay retrievable after the relative is discharged from
  routine surveillance. If a clinic archives or loses them, the worklist
  would have nothing to link.
- An amendment arrives from the laboratory to the clinic with enough identity
  to name R1 and the finding. The demo takes that from ingestion metadata.
- The clinic can find relatives released on this basis without searching
  unrelated charts. The demo reads only the selected family.

## First pass, before revision

Read from the rendered app with F17 selected and A1 in the preview.

**Why Maya appeared.** The change band shows V17 revised from `likely
pathogenic` at R1 on 2019-03-05 to `variant of uncertain significance` at A1
on 2026-12-14, and says `Triggers family review`. Maya's card reads `Review
prior discharge`, with the reason "the record states the amended finding was
absent and a discharge from HCM surveillance that rested on it, with no later
plan", and cites R1, R2, R3 and A1. Opening each citation shows the stored
text with verified quotes highlighted.

**Why Eli differs.** Eli's card reads `Reconcile existing care` and cites R4
and R5 in date order. The first-pass reason read "care already resumed after
the discharge, so the review stays open and no resumption request is needed".
The phrase "the review stays open" was unclear. It did not say which review,
and it read as unresolved work beside a card that already says no resumption
request is needed.

**What is missing for Jo.** Jo's card reads `Request evidence` and cites R6
and A1. R6 says "Family recalls a normal test elsewhere. We have requested the
original report." The first-pass reason read "the record asks for the original
report, so the result it describes is not stored". It named the missing
document but not what the clinic cannot check without it.

**Other observations.**

- An orthopedic discharge showed "the causal HCM discharge is not documented".
  "Causal" is jargon and added nothing to the missing plan.
- Clinic letters with no laboratory identity showed "no laboratory" in the
  source metadata. On a clinic letter that reads like missing data.
- A discharge that names routine HCM surveillance but states no reason was
  reachable in tests and the eval set, but not from the screen. A counselor
  could not replay that state to see whether the missing reason stayed
  visible.
- Nothing on screen read as a diagnosis. Every reason described a record and
  named stored documents. The notice states that a clinician reviews every
  match.

## Changes made from the first pass

| Unclear label or gap | Change |
| --- | --- |
| "so the review stays open and no resumption request is needed" | "so no request to resume care is raised", on both the resumed-care and ongoing-surveillance paths |
| "the result it describes is not stored" | "the test, its target and any discharge decision are not documented" |
| "the causal HCM discharge is not documented" | "a discharge from HCM surveillance is not documented" |
| "no laboratory" on clinic letters | "laboratory not recorded" |
| Missing-reason state not reachable on screen | Added the recorded R3 wording `No reason documented`, which routes to `Request evidence` and keeps the sentence "the HCM discharge states no reason tied to the amended finding, so the reliance is not documented" on the card |

The route names and the change band keep the brief's own vocabulary. The
reason sentences still describe the record and never prescribe care.

## Second pass, after revision

Read again from the rendered app, with the API restarted on the changed code.

**Why Maya appeared.** `Review prior discharge`, reason unchanged, sources
R1, R2, R3 and A1. Timeline runs R1 2019-03-05, R2 2020-07-13, R3 2020-08-04,
A1 2026-12-14.

**Why Eli differs.** `Reconcile existing care`, reason "care already resumed
after the discharge, so no request to resume care is raised". Sources R4 and
R5. Timeline shows R4 on 2021-02-18 and R5 on 2025-04-09.

**What is missing for Jo.** `Request evidence`, reason "the record asks for
the original report, so the test, its target and any discharge decision are
not documented". Sources R6 and A1.

**Missing reason stays visible.** Replaying R3 as `No reason documented` turns
Maya's card into `Request evidence` with the reason "the HCM discharge states
no reason tied to the amended finding, so the reliance is not documented" and
cites R2, R3 and A1. Restoring `As stored · HCM discharge` restores `Review
prior discharge`.

## Still unanswered

- No counselor has walked through the scenario, so the record-access
  assumptions above remain unconfirmed.
- No genetics-naive participant has been asked to explain the three answers
  in their own words. This pass shows the rendered text is self-consistent; it
  does not show a first-time reader can use it.
- Whether `Assign review` is the right action label on Eli's `Reconcile
  existing care` card was not tested with a counselor.
- Whether `Request evidence` reads as an app action rather than a counselor
  task was not tested with a counselor. The app sends no message.

## Verification

| Check | Result |
| --- | --- |
| `cd backend && uv run pytest` | 310 passed |
| `cd frontend && pnpm test` | 41 passed, including the missing-reason card and no diagnosis wording |
| `cd frontend && pnpm build` | TypeScript and production build pass |
| `cd frontend && pnpm e2e` | The browser flow passes, including the `No reason documented` replay and restore |

The new backend test asserts that an unexplained discharge routes to
`missing_evidence`, keeps the missing reason in its sentence, cites R3 and A1,
and that no route reason across the seeded scenarios contains diagnosis or
advice wording.
