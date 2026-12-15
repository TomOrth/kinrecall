# KinRecall evaluation starter

17 independent runs over 12 fictional HCM families. There are 51 relative-level decisions. Five runs are paired changes to the same family. All records and decisions are simulated. Dates, records and labels are fictional. No real patient or laboratory report is included. Proposed labels have not been reviewed by a clinician. Use for software testing only.

## Task

For each case, treat the index person as the original HCM patient. The supplied roster contains their adult children with authorized records. Read the original report, the newest incoming document and the relatives' notes in date order. For each listed child select one workflow route. Do not output a decision for the parent.

1. Use **outside_trigger** for all relatives unless the issuing lab actually revises the same original report and exact familial finding from likely pathogenic or pathogenic to uncertain, likely benign or benign. The incoming document type alone is insufficient. This category only excludes this particular discharge audit. Other changes may still merit review elsewhere.
2. For a qualifying event use **manual_review** for conflicting, withdrawn or misidentified test results.
3. Use **reconcile_active** if ongoing HCM surveillance is documented, including when a later plan supersedes an earlier discharge.
4. Use **review_discharge** when a negative familial test for this exact finding explicitly led to stopping routine HCM surveillance and no later active plan is documented.
5. Otherwise use **missing_evidence**. A normal scan, discharge from a different service, a sibling's result or a hypothetical decision is insufficient.

These are proposed engineering labels for a narrow review queue. No route changes patient care. Only the central screening scenario is grounded in the guideline below. This exercise assumes one lab and one family finding. Identifiers are local to each run. Never infer a relationship from a shared name, gene or variant.

## Run

Each line in inputs/dev.jsonl is an independent case. Feed only that case to the system and reset state before the next. Never pass answer files, case IDs used as predictors, or other families into a prompt. Keep all versions of a family in one split. Use dev for iteration and reserve challenge for a final run after freezing prompts and rules. The challenge labels ship here, so it is a small local test rather than a blinded external evaluation.

Return one JSON object per line in predictions.jsonl. Replace the example IDs with the supplied values. The evidence field is optional.

```json
{"case_id":"K000","person_id":"P000","route":"missing_evidence","evidence":["D00001"]}
```

Run from this directory with Python 3.9 or newer.

```sh
python3 score.py dev predictions.jsonl
python3 score.py challenge challenge_predictions.jsonl
```

The scorer rejects missing rows, extra rows, duplicate keys and unknown labels. It reports routing accuracy and precision/recall for review_discharge versus the other routes. Zero denominators are undefined. Evidence checks only verify ID scope, not whether an excerpt supports a conclusion. Answer evidence lists context, sometimes including distracting records. Inspect support manually. Do not use gold answers as predictions for performance claims.

Check the paired cases K211/K351, K213/K353, K216/K356, K219/K359 and K221/K361. Changing only the incoming text should change which audit applies. Assess paired cases separately when reporting results. Do not treat the 51 decisions as independent patients. For real validation, obtain approved linked charts and ask independent cardiogenetics clinicians to adjudicate expected actions before scoring.

## Provenance and limits

- Case K210 borrows only the historical change for MYBPC3 c.1112C>G (p.Pro371Arg) from likely pathogenic to uncertain significance reported by Furqan et al., Table 1, [SHaRe paper](https://www.theshareregistry.org/wp-content/uploads/2025/01/25-01-03-Care-in-Specialized-Centers-and-Data-Sharing-Increase-Agreement-in-Hypertrophic-Cardiomyopathy-Genetic-Test-Interpretation.pdf#page=4). The scenario, dates, lab actions and relatives are invented. This makes no assertion about today's classification. Every MOCK identifier is fictional.
- [2024 multisociety HCM guideline](https://www.ahajournals.org/doi/pdf/10.1161/CIR.0000000000001250#page=24), Genetics and Family Screening, recommendation 13 and supporting text, motivates auditing previous discharge decisions.
- To expand, compare [archived ClinVar releases](https://www.ncbi.nlm.nih.gov/clinvar/docs/downloads/) at the same [SCV accession](https://www.ncbi.nlm.nih.gov/clinvar/docs/identifiers/), checking the submitter, finding, condition and classification explicitly. A version bump or change in aggregate consensus alone does not establish a lab amendment to a patient's report.
- This deliberately small set cannot validate clinical safety, population prevalence, identity linkage, EHR integration, report OCR, access control or benefit to patients. It provides no estimate of performance on real notes.
