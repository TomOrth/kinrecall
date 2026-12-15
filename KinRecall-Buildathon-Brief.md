# KinRecall

**Fireworks Ultra-fast Buildathon · Indie track · December 14–20, 2026**  
Concept and build plan for one developer. All cases and identifiers below are invented. This prototype would require clinical review before real-world use.

> A lab changes its interpretation of one genetic finding. Which relatives were told they could stop heart screening because of the old interpretation?

Build a worklist for a genetic counselor in a hypertrophic cardiomyopathy (HCM) clinic. Given a lab amendment and a set of authorized, already-linked family records, find the earlier decisions that relied on that finding. Show the exact evidence for each match and let the counselor assign the review.

## Why this case matters

Imagine a parent with HCM whose lab identified a likely disease-causing genetic variant. Their daughter tested negative for that specific variant. The clinic documented that this result was the reason to stop routine family screening. Years later, the lab downgrades the variant to **uncertain significance**. The daughter's test result is still negative. What changed is how much that negative result tells the family.

The [2024 multisociety HCM guideline, Genetics and Family Screening, recommendation 13 and supporting text](https://www.ahajournals.org/doi/pdf/10.1161/CIR.0000000000001250#page=24) addresses this scenario directly. It calls for notifying relatives released on that basis and recommending renewed clinical screening. A counselor reviews the records and determines what applies. A downgrade alone does not establish a diagnosis.

In [a 2026 study of 2,154 people with HCM who were the first in their family studied](https://pubmed.ncbi.nlm.nih.gov/42839025/), reclassification changed genetic status for 86 people, including 47 who lost pathogenic or likely pathogenic status. These are figures for the people studied, not a count of missed relatives or an estimate of the product's impact. In an [earlier US and Canadian counselor survey](https://pubmed.ncbi.nlm.nih.gov/34570930/), 20 of 87 respondents to the relevant question reported a formal procedure for managing amended reports. That survey spans specialties.

**Biggest assumption to test** — Can the clinic actually retrieve the linked relatives' test results and the letters explaining why screening ended? Ask a counselor to walk through an invented example and identify which records they would have. If the reason is missing, make the missing evidence visible. Never infer family relationships from names or search unrelated charts.

## The first 90 seconds on screen

This is a suggested pacing exercise. Check the current video rules before recording.

| Time   | Show                                                                                                 | Point to make                                                                              |
| ------ | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| 0–12s  | A dated letter saying family heart checks ended, next to a later amendment                           | “The person we need to find tested negative.”                                              |
| 12–27s | Load the family below, then drop the amendment into the running app                                  | The family timeline rewinds to reveal the original decision.                               |
| 27–47s | Select Maya. Highlight the lab's old and new wording, her negative test and the reason for discharge | A counselor can verify every link without trusting a generated summary.                    |
| 47–62s | Select Eli and Jo                                                                                    | One already has documented follow-up. The other is missing evidence. Show why they differ. |
| 62–75s | Replace the amendment with the same gene but a different variant identifier                          | The proposed match disappears in the preview. The prior audit history remains intact.      |
| 75–90s | Restore the correct input, assign the review, then show the failed and fixed Nexus test              | End on the actual regression result and explain the Nexus feature that helped.             |

## A complete synthetic test family

Use a family roster for F17 supplied by the demo, with explicit record IDs for the parent and three adult children. Include a separate family F71 for isolation tests. The identifiers below are opaque mock lab keys. The prototype supports only one relevant family variant, one laboratory and one condition.

| Document       | Date       | Invented input text                                                                                                                                                                 |
| -------------- | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| R1 · Parent    | 2019-03-05 | “HCM panel. Our finding V17 in MYBPC3 is classified as likely pathogenic. No second pathogenic or likely pathogenic finding was reported.”                                          |
| R2 · Maya      | 2020-07-13 | “Targeted familial analysis for V17 was negative.”                                                                                                                                  |
| R3 · Maya      | 2020-08-04 | “As she did not inherit familial finding V17, we have discharged her from routine HCM surveillance.”                                                                                |
| R4 · Eli       | 2021-02-18 | “Familial V17 was absent. Routine family screening ended on this basis.”                                                                                                            |
| R5 · Eli       | 2025-04-09 | “He has since resumed regular HCM surveillance with our inherited heart service.”                                                                                                   |
| R6 · Jo        | 2021-12-01 | “Family recalls a normal test elsewhere. We have requested the original report.”                                                                                                    |
| A1 · Amendment | 2026-12-14 | “Amendment to R1. For family F17, MYBPC3 finding V17 is revised from likely pathogenic to a variant of uncertain significance. This replaces the classification issued 2019-03-05.” |

**Expected preview**

- **Maya — review prior discharge.** Link R1, R2, R3 and A1. Let the counselor assign an internal review with those excerpts attached.
- **Eli — reconcile existing care.** Show R4 and R5 in date order. Preserve amendment review and flag the later plan. Suppress a duplicate request to resume care.
- **Jo — request evidence.** A normal result recalled by family does not identify the test, its target or any discharge decision.
- **Parent — source case.** Keep the amendment available for clinical review. The worklist above focuses on relatives with prior discharge decisions.
- **F71 — excluded.** No F71 names or notes enter the model context, exports, or F17 view.

## What to implement

1. **One local web app.** Use React, a simple SVG family tree, FastAPI, Pydantic and SQLite. Three panes are enough for the amendment, family and evidence. Start with selectable text or text-based PDFs. Show the original page or paragraph on click.
2. **Extract facts per document.** Use [Fireworks structured outputs](https://docs.fireworks.ai/structured-responses/structured-response-formatting) if runtime API access is available. Extract document ID, date, variant key, lab classification, test result, plan, stated reason, uncertainty, and verbatim evidence. Attach person and family IDs from trusted metadata. Verify quotes occur in the source. An exact quote still needs human review for meaning.
3. **Link the evidence in code.** Require the family, original report and exact lab finding to match. Check the chronology and whether the discharge explicitly relied on the negative result. Surface later care, contradictions and missing evidence separately. Never classify DNA or let model output trigger outreach.
4. **Make amendments replayable.** Preview each amendment against an immutable history. Deduplicate by amendment, person and review type. Save the reviewer's decision, owner, source references and timestamp. Treat replacement inputs as separate previews. Never silently erase an assigned task.
5. **Stop at review.** No automatic messages, risk scores, screening schedules, real patient data, live EHR access, cross-hospital identity matching or new model training.

## Show the engineering works

Compare a baseline that searches for the variant plus “negative” with the full workflow. Give both the same family-scoped documents. Keep expected answers separate from model prompts. Test at least these ten scenarios. Add unseen paraphrases after development and report those results separately.

| Test | Input change                                                              | Expected behavior                                                |
| ---- | ------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| 1    | Use Maya's original records                                               | One review with all four source references                       |
| 2    | Change the amendment to V18 in the same gene                              | No V17 discharge match. Show a report mismatch                   |
| 3    | Repeat A1 after assigning the task                                        | No duplicate task                                                |
| 4    | Use Eli's complete history                                                | Reconcile the later plan without a duplicate resumption request  |
| 5    | Use Jo's history alone with the parent and amendment                      | Request original evidence                                        |
| 6    | Replace R3 with “discharged from orthopedics”                             | No documented HCM discharge. Flag the missing plan               |
| 7    | Change R2 to “testing was declined” and retain R3                         | Surface contradictory evidence for review                        |
| 8    | Add an identical-looking letter under F71                                 | Exclude F71 before retrieval and model calls                     |
| 9    | Replace A1 with a formatting correction that preserves the classification | No downgrade event                                               |
| 10   | Add a second potentially causal variant to R1                             | Defer complex case to a specialist. Skip the single-variant rule |

Report raw counts for correct routing, missed qualifying discharges, unnecessary review flags, unsupported evidence, duplicates and cross-family disclosures. Also time upload to first usable review. Publish failures and dataset size. These checks measure software behavior on synthetic records only.

## Seven-day plan

| Day    | Deliverable                                                                                                                                            |
| ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Mon 14 | Connect the coding agent to Nexus. Have it build the record types, fixtures and failing tests. Keep a short log of the prompts, decisions and commits. |
| Tue 15 | Parse text, extract evidence and reject unsupported quotes. Validate a single record end to end.                                                       |
| Wed 16 | Finish family isolation, chronology, exact matching and duplicate prevention. Run the baseline.                                                        |
| Thu 17 | Build the interactive family view, timeline and source highlighting.                                                                                   |
| Fri 18 | Add review assignment and replay. Try the demo with someone unfamiliar with genetics. Ask them to explain why Maya appeared.                           |
| Sat 19 | Test unseen examples. Fix confusing wording. Record a complete run and show the actual before-and-after test results.                                  |
| Sun 20 | Test public links in a clean browser, check the rules again and submit early.                                                                          |

**Suggested first task for Nexus**

> Build the smallest testable Python core for this synthetic HCM clinic demonstration. Start with the F17 fixtures and ten cases above. Keep document extraction separate from deterministic decisions. Define typed events with source references. Implement the tests first, then the simplest engine that passes them. Show a failure where matching by gene alone is wrong and retain the regression test. No real patient records, external messaging, clinical decisions or network calls in unit tests.

**Submission checklist** — The [event page](https://ultra-fast-buildathon.fireworks.ai/), [rules](https://ultra-fast-buildathon.fireworks.ai/rules) and [video guide](https://ultra-fast-buildathon.fireworks.ai/what-to-submit) distinguish building through Nexus from running a model in the app. Include the overview, public repository, working recorded run on a synthetic file, coding agent and model choice, and a concrete favorite Nexus feature. Disclose material AI help and prior work. Submit private redacted dashboard proof for every builder with usage, estimated savings and a description of the work. Keep credentials out of the demo. Deadline as published on December 14 is **Sunday, December 20 at 11:59 p.m. Pacific**, which is **Monday, December 21 at 2:59 a.m. Eastern**.

## What recent winners teach

These are design observations from selected projects. Placements are evidence of hackathon recognition, not clinical effectiveness.

| Project and award                                                                                                                                                   | What is worth adapting                                                                                                                                        |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [MyHeartRisk](https://devpost.com/software/myheartrisk) · MeldRx Predictive AI with FHIR, Best Application, 2025                                                    | It anchored a cardiac risk model in a clinical workflow and registry data. For this week, use an existing guideline and test the workflow.                    |
| [Gemma Vision](https://blog.google/innovation-and-ai/technology/developers-tools/developers-changing-lives-with-gemma-3n/) · Gemma 3n Impact Challenge, first, 2025 | Testing with a blind family member informed hands-free controls. Get early feedback on the actual moment a counselor needs to verify a match.                 |
| [PostVisit.ai](https://claude.com/resources/articles/meet-the-winners-of-our-built-with-opus-4-6-claude-code-hackathon) · Built with Opus 4.6, third, 2026          | A cardiologist focused on what happens after a visit. Show the moment a past decision becomes relevant again.                                                 |
| [Medkit](https://claude.com/resources/articles/meet-the-winners-of-built-with-opus-4-7-claude-code-hackathon) · Built with Opus 4.7, first, 2026                    | Its simulated encounters have a guideline-based evaluation. Give judges a case they can change and replay.                                                    |
| [LookCloser and LoopGuard Passport](https://promptopinion.ai/use-cases) · Agents Assemble, first and second, 2026                                                   | Both follow unresolved care over time. Track the reason for closing a case and what later evidence changes it.                                                |
| [EpiCast and Tracer](https://blog.google/innovation-and-ai/technology/health/med-gemma-impact-challenge/) · MedGemma Impact Challenge, first and fourth, 2026       | EpiCast turns observations into structured signals. Tracer compares earlier clinical hypotheses with incoming results. Pair extraction with a specific check. |
| [KinTrace](https://devpost.com/software/kintrace) · DSH Hacks V2, third, 2026                                                                                       | Family history plus guideline matching already has a strong example. The novel part to demonstrate here is tracing a changed finding to a prior decision.     |

**Closest adjacent project** — [Unravel](https://devpost.com/software/unravel-7ak8lf) monitors genetic evidence in hereditary cancer and emphasizes upgrades and family recontact. KinRecall starts with a lab-issued amendment in HCM. Its central question is which prior negative-result letters relied on the amended finding. This is a proposed distinction, not a claim of market uniqueness.
