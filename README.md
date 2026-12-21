# KinRecall

KinRecall builds a review worklist for a genetic counselor. When a lab amends a variant classification, the app finds earlier family decisions that relied on the old finding and shows the source evidence for each match.

This repository contains synthetic demo data only. Do not use it with real patient records. The prototype has no live EHR access, no patient contact, no diagnosis, no risk scores, no screening schedules, and no model training. A clinician must review every match. The concept requires clinical review before real-world use.

[Quick start](#quick-start-with-synthetic-records) · [Live Fireworks](#run-with-live-fireworks-inference) · [Upload data](#upload-a-family) · [Troubleshooting](#health-check-and-troubleshooting) · [Tests](#test-and-build)

![KinRecall workbench showing three synthetic relatives and the highlighted reason for Maya’s discharge in R3](docs/screenshots/workbench.png)

## Quick start with synthetic records

Choose [offline playback](#run-both-services) for a repeatable demo or [live Fireworks extraction](#run-with-live-fireworks-inference) for new wording. Both use the same local web app and SQLite database.

### Prerequisites

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/)
- Node.js 22.12 or newer and [pnpm](https://pnpm.io/) 10
- Internet access for the initial dependency install. Live extraction also requires a Fireworks inference API key and access to the configured model.

The commands use Bash or Zsh. Start each block at the repository root in a fresh terminal unless indicated otherwise. SQLite runs inside the backend. The offline demo needs no API key or separate database service.

### Install

Run once after cloning the repository.

```sh
(cd backend && uv sync --locked)
(cd frontend && pnpm install --frozen-lockfile)
```

### Run both services

**Terminal 1 — seed the database and start FastAPI**

```sh
cd backend
export KINRECALL_EXTRACTION_ADAPTER=fixture
uv run python -m app.storage.seed
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — start the React app**

```sh
cd frontend
pnpm dev --port 5173 --strictPort
```

Open <http://localhost:5173>. With a fresh seed, F17 shows three relatives. Maya needs a prior discharge review, Eli has existing care to reconcile and Jo needs supporting evidence. Open Maya’s **R3** citation to see the highlighted discharge letter. Select **Same gene · V18** to clear the matches, then **As issued · V17** to restore them.

Keep both terminals running. Press Ctrl+C in each to stop. For later starts, skip the install and seed steps to keep working with the same data. See [Use the workbench](#use-the-workbench), [Upload a family](#upload-a-family) and the [demo runbook](docs/demo-runbook.md) for the full walkthrough.

## Run with live Fireworks inference

Stop the offline API first. Keep the frontend running, or start it with the Terminal 2 command above. The backend sends synthetic document text to Fireworks for structured extraction. Each preview can make several requests and incur usage charges. Allow extra time for the worklist to load. The local code checks quotations and computes the routes.

1. From the repository root, run `cp -n backend/.env.example backend/.env` to create a local file without overwriting existing settings.
2. In `backend/.env`, set `KINRECALL_EXTRACTION_ADAPTER=fireworks` and paste your **inference API key** after `KINRECALL_FIREWORKS_API_KEY=`. Keep the default model `accounts/fireworks/models/inkling-2-mini` or set a model ID your account can use for structured outputs. Keep optional pricing fields commented out unless supplying numbers.
3. Start the API in a fresh terminal. Previously exported shell variables take precedence over the file. The backend reads this file through the explicit `--env-file` option.

```sh
cd backend
uv run --env-file .env python -m app.storage.seed
uv run --env-file .env uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Refresh the browser. To check a single live extraction, request Maya’s test result from another terminal.

```sh
curl -fsS http://127.0.0.1:8000/api/families/F17/records/R2/evidence
```

Inspect `quotes` and `issues` in the response and confirm the request in your Fireworks usage dashboard. The health endpoint checks SQLite only. An `invalid_response` issue can indicate a rejected request, timeout or unusable model output. Verify the key and model access before recording. Live output can differ from the recorded demo.

Keep the key in the ignored backend file and out of browser code, logs and recordings. Nexus coding-agent configuration is independent of runtime inference. Restart the API after configuration changes. To return to offline playback, stop the live API and use the Terminal 1 commands above. The **Evaluation** tab reads a saved report even when the workbench runs live.

## Health check and troubleshooting

```sh
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS http://localhost:5173/api/health
```

Both should return HTTP 200 with `"status":"ok"` and `"database":"ok"`. The second request tests the Vite proxy. Interactive API documentation is at <http://127.0.0.1:8000/docs>.

| Symptom                              | What to check                                                                                                                                                                                                         |
| ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API unavailable or proxy error       | Start FastAPI first. If port 8000 is occupied, change the API command to `--port 8010`, set `KINRECALL_API_URL=http://127.0.0.1:8010` in `frontend/.env.local`, and restart Vite. Adjust direct API URLs accordingly. |
| SQLite reports degraded status (503) | Check that the backend can write to the database directory.                                                                                                                                                           |
| F17 missing or empty roster          | Starting the API creates tables. Run the seed command against the same database as the API, then refresh.                                                                                                             |
| `unsupported_fixture`                | Select a recorded wording or switch to live inference. Check for a lingering `KINRECALL_EXTRACTION_ADAPTER=fixture` in the backend shell.                                                                             |
| Unexpected existing assignments      | Use a separate temporary database for a clean demo.                                                                                                                                                                   |

## Seed the demo data

The default SQLite file is `backend/data/kinrecall.db`. Relative `KINRECALL_DATABASE_PATH` values resolve under `backend/`. F17 includes documents R1–R6 and amendment A1. F71 is a separate isolation example. Seeding again preserves saved decisions and text versions.

For a fresh rehearsal, stop the API and run this block instead of Terminal 1. Each run creates a separate database and leaves your usual data intact.

```sh
cd backend
export KINRECALL_DATABASE_PATH="$(mktemp -d)/judges.db"
export KINRECALL_EXTRACTION_ADAPTER=fixture
uv run python -m app.storage.seed
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Destructive reset** — Running `uv run python -m app.storage.seed --reset` from `backend/` deletes **all families, imported records, text versions and decisions** in the selected database before reseeding. Use only on a disposable database.

## Use the workbench

Open <http://localhost:5173> after seeding. The app opens on family F17 with amendment A1 in the preview and Maya selected, so the first thing on screen is why she appeared.

| Pane      | What it shows                                                                                                                                                     |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Amendment | The gate verdict, the old classification beside the new one with the record and date each came from, the amendment text, and the wordings A1 can be replayed with |
| Family    | The roster as an SVG tree, one card per routed relative with its reason and citations, the assignment form, and every recorded decision                           |
| Evidence  | The selected relative's timeline and one record's verbatim text, with each quote extraction verified highlighted                                                  |

A relative appears on the worklist only because the server routed them. The tree marks the parent as the source case, since that person holds R1, the report A1 revises. Selecting a relative redraws the timeline from that relative's own records and the amendment, and opening a citation loads the stored text with the exact span highlighted.

The demo replays the same amendment three ways. `As issued · V17` qualifies. `Same gene · V18` changes one identifier and no relative matches, which the verdict reports as `Different finding` with V18 next to V17. `Formatting correction` reports `Not a downgrade`. Pasting text the offline extractor has no draft for shows `Input not read as a typed event` and the issue behind it.

![Changing the amendment from V17 to V18 produces a Different finding verdict and zero matching relatives](docs/screenshots/different-finding.png)

Two stored records can be replayed too, from `Demo input` in the source pane. Loading `Testing declined` for R2 makes Maya's card a `Manual review`, because the discharge says the finding was absent while the stored result says the test was declined. Loading `Orthopedics discharge` for R3 makes it `Request evidence`, because the discharge names no HCM plan. Loading `No reason documented` for R3 makes it `Request evidence` with the missing reason still on the card. Restoring the stored wording restores the route. A task assigned before either change keeps the copy of the sources it was assigned with.

Assigning a review records the reviewer, the owner and the decision. The decision list reads from the API, so reloading the page, or switching the amendment and back, keeps it. `F71 · isolation` shows one person and no amendment; nothing from F17 appears in it. The family switch lists every family the roster holds, and **Load family data** uploads a bundle as a new one.

## Upload a family

Click **Load family data** and select a single synthetic family JSON file. The evaluation ZIP and JSONL files use a different format. To get a working offline example, export F17 from a freshly seeded API in another terminal.

```sh
curl -fsS http://127.0.0.1:8000/api/families/F17/export -o F17.json
```

Choose the downloaded `F17.json` to reload the same family. For a new family, change the family ID and give every person, document and amendment a unique ID. Update all links and report references to match. Use live extraction for newly authored examples.

This example shows the JSON structure. Replace both `...` placeholders with synthetic text before testing live extraction.

```json
{
  "family_id": "F99",
  "people": [
    { "person_id": "F99-P1", "display_name": "Parent" },
    { "person_id": "F99-P2", "display_name": "Child" }
  ],
  "links": [
    {
      "person_id": "F99-P2",
      "relative_person_id": "F99-P1",
      "relationship": "child_of"
    }
  ],
  "documents": [
    {
      "document_id": "R91",
      "person_id": "F99-P1",
      "document_type": "lab_report",
      "document_date": "2019-03-05",
      "original_text": "...",
      "source_location": "upload/f99#R91",
      "laboratory_id": "LAB-HCM-01"
    }
  ],
  "amendments": [
    {
      "amendment_id": "A91",
      "names_report_id": "R91",
      "document_date": "2026-12-14",
      "original_text": "...",
      "source_location": "upload/f99#A91",
      "laboratory_id": "LAB-HCM-01"
    }
  ]
}
```

The whole bundle is validated before a row is written, so a rejected upload leaves the database as it was. An ID that already belongs to another family is refused with `409 conflicting_ids` instead of being re-homed, and a malformed bundle is `400 invalid_bundle`. Importing the same bundle twice writes the same rows.

Offline playback requires a recorded ID and exact document text. New content is stored but may show `unsupported_fixture` and **Amendment not read**. `backend/app/core/bundles.py` owns the shape, the import and the export. `docs/issue-16-upload.md` records the decisions.

The app never summarizes a document. Every highlight is a verbatim quote whose span extraction derived from the stored text, and a quote still needs a counselor's reading of what it means. `docs/issue-10-workbench.md` records the shape and the verification.

`docs/demo-runbook.md` gives the full demo sequence: loading the data, starting both services, each view, the end-to-end run, and the reset before a live demo.

`docs/issue-11-comparison.md` records the keyword baseline comparison, the fresh unseen paraphrases and their limits. `docs/issue-11-iteration-2.md` records the recall fixes and the second fresh set. `docs/issue-12-walkthrough.md` records the usability walkthrough, the label revisions and the unanswered access and comprehension assumptions. `docs/issue-14-evaluation.md` records the single-model-call comparison and the compact Evaluation view. `docs/issue-15-clinvar-pilot.md` records the ClinVar-inspired synthetic pilot, its provenance and its separate results. `docs/issue-15-expansion.md` records the 203-family expanded set, its provenance windows, authored scenarios and separate results.

The interface runs on Material 3 tokens. `frontend/scripts/m3-tokens.mjs` generates `frontend/src/m3-tokens.css` from five seeds using Material Color Utilities, the same HCT engine Material Theme Builder uses, so the colour, type, shape, state and motion values are the spec's own and not hand-picked hexes. `pnpm tokens` regenerates them. Fonts are the spec's allowed brand substitution, and `docs/issue-10-workbench.md` names the two deliberate exceptions.

## Data model

| Table          | Holds                                                                                                                                                                                                                                                |
| -------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `families`     | One row per synthetic family, such as F17 and F71                                                                                                                                                                                                    |
| `people`       | Person ID, family ID and a display name                                                                                                                                                                                                              |
| `roster_links` | Explicit edges, person to relative with a relationship. Kinship never comes from a name                                                                                                                                                              |
| `reports`      | Original documents R1 to R6 with type, date, verbatim text, source location and the issuing laboratory                                                                                                                                               |
| `amendments`   | Amendment A1 with `staged` or `uploaded` status, the report ID its text names and the issuing laboratory. The named report may not exist in this family, which the preview shows as a report mismatch                                                |
| `review_tasks` | One row per recorded decision: the reviewer, the owner, the decision, the review type, the cited document IDs, a frozen copy of each cited source, the time and whether a later decision replaced it. A row is current while `superseded_at` is null |

`backend/app/core/review.py` fixes the amendment preview contract: one amendment goes in, one preview comes out with a gate verdict and one route per relative. The gate decides whether an amendment triggers the single-variant workflow at all, before any relative is read. `tests/test_review_contract.py` holds the ten cases from the brief and all ten pass. `docs/issue-06-gate.md` records the gate's decisions.

The gate reads typed facts, never the prose a second time. A check per question runs in a fixed order, and the first check that answers stops the workflow, so the reason a counselor sees is the first thing that did not agree.

| Check                                                                                                                | Reason when it answers                                    |
| -------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| The amendment states a variant, a prior classification and a revised one                                             | `incomplete_extraction`                                   |
| Extraction and the stored row agree on the report, the letter states that reference, and a surviving quote states it | `conflicting_identity`, `unsupported_evidence`            |
| The amendment is dated after the report                                                                              | `chronology_mismatch`                                     |
| One laboratory issued both records, and both say which                                                               | `laboratory_mismatch`, `laboratory_missing`               |
| The amendment revises the finding the report states                                                                  | `finding_mismatch`                                        |
| The prior classification is the one the report states                                                                | `classification_mismatch`                                 |
| A pathogenic or likely pathogenic classification is revised to uncertain, likely benign or benign                    | `no_downgrade`                                            |
| The report settles its other findings                                                                                | `multiple_causal_findings`, `additional_findings_unknown` |

A letter that only muses about a revision, or only reports what a public database lists, states no completed revision of the laboratory's own report. Extraction is what reads that, and the event then lacks the prior or revised classification, so the gate answers `incomplete_extraction`. The gate also reads extraction's issues: a letter that names a different report than the stored row, states no report reference, or gives a report reference no quote states, cannot qualify, so an unproven match never opens a worklist. A report from another family is a `report_mismatch` and never reaches an adapter. Every answer carries the two findings, the two classifications and the two laboratory keys, so a mismatch is shown rather than inferred.

`backend/app/core/domain.py` defines the typed event layer in Pydantic. `ClinicalEvent` carries the facts extracted from one report and `AmendmentEvent` carries the finding an amendment revises with both classifications. `EvidenceRef` points at a verbatim quote in a stored document, with the character span the app highlights. An event that asserts a clinical claim without an evidence reference fails validation.

`laboratory_id` is the laboratory that issued the record, taken from ingestion metadata and stored on `reports` and `amendments`. `NULL` means the record carries no laboratory identity. `domain.match_laboratory` compares an amendment with the report it names and answers `same`, `different` or `unknown`, so a missing key never counts as a match.

A report may state findings beyond the primary one. Each one is a `Finding` with its own classification and its own evidence, and `additional_findings_status` says what the report claims about the rest: `reported`, `none_documented`, `not_stated` or `ambiguous`. Silence is not absence. `domain.single_variant_verdict` turns those facts into `single_variant`, `multiple_causal_findings` or `specialist_review`, so a case the facts cannot settle leaves the single-variant rule for a specialist. `docs/laboratory-and-findings.md` records the decisions.

## Route each relative

`backend/app/core/route_engine.py` answers what each relative's record shows. A qualified amendment becomes one `RelativeChain` per relative: that relative's documents as typed facts in date order, plus any document extraction could not read. `ROUTE_CHECKS` is an ordered tuple, so the first check that answers decides the route.

| Route              | What the record shows                                                                                                                               |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `review_discharge` | A targeted negative for the amended finding and a discharge from HCM surveillance that rested on it, before the amendment, with no later plan       |
| `reconcile_active` | That discharge and a later note showing care already resumed, or documented ongoing HCM surveillance on its own, so no resumption request is raised |
| `missing_evidence` | A claim about the finding the clinic cannot back with a stored document                                                                             |
| `manual_review`    | Conflicting, withdrawn or misidentified evidence a human must judge, including two results that disagree                                            |

The checks run in that order, so a contradiction outranks a resumption, which outranks a discharge review. Both resumption checks read the latest HCM plan before the amendment, so a discharge dated after an earlier resumption is what the record now says and the route is a discharge review. A relative no check answers is not on the worklist, and the source case never is: the parent holds the report the amendment revises, so routing skips its person ID and `assign_review` refuses it.

Every route carries a `reason` sentence and `citations`, which are document IDs in date order. Each citation resolves to a stored document a counselor can open. A route describes the record and stops there: no clinical advice, no screening schedule and no message to a relative.

A plan's wording is read in one place, `domain.plan_kind`, which maps a fixed vocabulary to `discharge`, `resume`, `evidence_request`, `hypothetical` or `other`. A term matches a whole word, so `ended` never matches inside `extended`. The model supplies the plan text and code decides the kind, so no model reply chooses a route. A conditional plan is `hypothetical` and never a discharge the clinic carried out.

A stated reason may point at the family finding without repeating its key, as in "the family variant was excluded" or "owing to that exclusion". A reason that names a different key is about that key, so it backs no reliance on the amended finding.

`assign_review` in `backend/app/core/review.py` records one explicit human decision through `backend/app/core/tasks.py`, which owns the durable task layer. The reviewer, the decision, the owner, the time and a frozen copy of every cited source are the record. The task ID is derived from the amendment, person and review type, so repeating the same decision returns the stored ID and writes nothing. A different decision supersedes the current row and keeps both in the history. A partial unique index on the family, amendment, person and review type allows exactly one current row per key, so a retry, a second connection or a restart converges on the same task. `docs/issue-09-review-tasks.md` records the decisions, the mutation checks and the API surface.

## Run the eval benchmark

Open **Evaluation** in the top bar to inspect the saved comparison, including which datasets were reused after tuning. You can explore these results without running the benchmark.

![Evaluation view showing synthetic dataset provenance, duplicate review counts, latency and cross-family checks](docs/screenshots/evaluation.png)

The supplied `KinRecall-Eval` archive ships at `eval/`: 12 fictional families, 17 runs and 51 relative decisions, split into `dev` and `challenge`. The runner loads one case at a time into a fresh in-memory database, so no case, prediction or answer reaches the next run. It never reads `answers/`; the archive's own scorer does, in a separate process.

Run from `backend/`.

```sh
uv run python -m app.eval.benchmark --split dev --score
uv run python -m app.eval.benchmark --split challenge --score
```

The command writes `predictions-<split>.jsonl` with one line per listed child: `case_id`, `person_id`, `route` and the evidence document IDs. The parent is never predicted, and a citation outside the index person and that child is refused. Set `--output` to write elsewhere and `KINRECALL_EVAL_DIR` to read another copy of the archive.

| Split                                   | Routes correct           | Prior discharge precision | Prior discharge recall | Out-of-scope evidence |
| --------------------------------------- | ------------------------ | ------------------------- | ---------------------- | --------------------- |
| Floor, every relative `outside_trigger` | 9/33 dev, 6/18 challenge | undefined                 | 0.0                    | 0                     |
| Dev, after iteration                    | 33/33                    | 1.0                       | 1.0                    | 0                     |
| Challenge, rules frozen                 | 17/18                    | 1.0                       | 0.75                   | 0                     |

The dev wording was iterated against dev, so that number is not an unbiased estimate and the suite pins it as a regression. Challenge was run once after the rules were frozen and keeps one known miss, a discharge written as "stopping"; its number is the documented baseline in `docs/eval-baseline.md`, not a test assertion, so a legitimate improvement there does not fail the suite. `docs/issue-08-eval.md` records both runs, the engine gaps the archive exposed and the mutation checks.

`#11` adds a keyword baseline and a fresh unseen paraphrase set. Run both systems on every split from `backend/`:

```sh
uv run python -m app.eval.compare
```

The baseline searches the same family-scoped records for the index variant key plus the literal word "negative". The fresh unseen split lives in `eval-unseen/` and is scored separately. The comparison report is `docs/issue-11-comparison.md`. It covers five-route accuracy, binary prior discharge counts, the five paired changes, manual evidence inspection, invalid IDs, duplicate tasks, cross-family disclosures and upload-to-first-review latency. All of it is local synthetic testing with clinically unreviewed labels, and the runs use deterministic offline extraction, not live model calls.

`docs/issue-11-iteration-2.md` records the follow-up fixes: discharge and negative-result verb forms, deictic discharge reasons that point at a result in an earlier document of the same relative's chain, and fallback `missing_evidence` citations that include the relative's own records. After those changes the same command scores 18/18 on challenge and 12/12 on the first unseen set. A second fresh set in `eval-unseen-2/`, authored after the rules were frozen, now scores 12/12 after the plan vocabulary learned "continues under" and the deictic "given that"; binary prior discharge TP 3, FP 0 and FN 0.

`#14` adds a third comparator: one Fireworks chat completion per isolated synthetic family case with the same family-scoped documents and five-route schema, and no answer key, case ID or family ID in the prompt. A dev-only 2x2 bakeoff in `backend/app/eval/model_bakeoff.py` selected the grouped prompt layout with `reasoning_effort=low`; the control layout stays available for comparison. The comparison writes `docs/eval-report.json` and the app serves it at `GET /api/eval/report`. Open `Evaluation` in the top bar to read split provenance flags, per-method routes correct, prior-discharge counts, errors, evidence-supplied and unsupported/out-of-scope ID counts, cross-family counts, duplicate-task counts, the labeled latency measure, tokens and cost, the paired changes and an expandable list of failures with each case's amendment and documents. A measure that was not taken renders as `unavailable` with its reason, never as zero. Offline methods have no model tokens or inference cost; the model's cost stays unavailable until both `KINRECALL_FIREWORKS_INPUT_USD_PER_MTOK` and `KINRECALL_FIREWORKS_OUTPUT_USD_PER_MTOK` are set. `eval-unseen-3/` is the third unseen split, authored after the grouped prompt was frozen and scored once, then read while fixing route gaps, so it is flagged `reused_after_reading` and is no longer a fresh holdout; `--rerun` adds the repeat-run flag. `docs/issue-14-evaluation.md` records the bakeoff, the run, the model that actually ran, the paired results and the limits.

`#15` adds a separate 5-family ClinVar-inspired pilot in `eval-clinvar-pilot/` and a 203-family expanded set in `eval-clinvar-expanded/`. Real historical reclassification events are recorded in `provenance.json` as inspiration, authored scenario templates and expected routes live in `scenarios.json`, structured family facts live in `facts.json`, and `backend/app/eval/clinvar.py` renders the varied notes. The pilot results are reported separately in `docs/issue-15-clinvar-pilot.md`; the expanded results are reported separately in `docs/issue-15-expansion.md`. Neither set is mixed into the supplied or unseen splits.

```sh
cd backend
uv run python -m app.eval.clinvar --write --run
uv run python -m app.eval.clinvar_expand --write --run
```

## Extract typed facts

`backend/app/extraction/__init__.py` turns one authorized document into one typed event. Identity comes from the stored row, so a reply cannot describe another record, another family or another laboratory. A claim survives only when its quote occurs verbatim in the stored text and a surviving quote states the claim's own value. A second finding is verified against its own quotes. Extraction reads the database and never writes to it, so it cannot create a task.

| Adapter                                                       | When it runs                                                                                                                 |
| ------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `FixtureExtractor` in `backend/app/extraction/fixtures.py`    | Default. Returns a recorded draft for a record ID and the SHA-256 hash of its exact text, so tests and the demo work offline |
| `FireworksExtractor` in `backend/app/extraction/fireworks.py` | In live mode. Sends one document to a chat completion pinned to the draft JSON schema                                        |

`backend/app/extraction/model.py` decides between them in `build_extractor`, so a demo and a live run differ by configuration and not by code path. Offline fixtures cover only recorded document versions. They do not run model inference or handle new content. The Fireworks adapter performs live model inference for new content.

| Variable                                  | Default                                    | Meaning                                                                                |
| ----------------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------- |
| `KINRECALL_EXTRACTION_ADAPTER`            | `auto`                                     | `auto` uses Fireworks only with a key set. `fixture` and `fireworks` force one adapter |
| `KINRECALL_FIREWORKS_API_KEY`             | unset                                      | Enables the Fireworks adapter                                                          |
| `KINRECALL_FIREWORKS_MODEL`               | `accounts/fireworks/models/inkling-2-mini` | Model the adapter calls                                                                |
| `KINRECALL_FIREWORKS_REASONING_EFFORT`    | `low`                                      | Reasoning effort sent by the single model call comparator. Unset omits the field       |
| `KINRECALL_FIREWORKS_PROMPT_VARIANT`      | `grouped`                                  | Prompt layout for the single model call comparator: `control` or `grouped`             |
| `KINRECALL_FIREWORKS_INPUT_USD_PER_MTOK`  | unset                                      | Optional input price for the eval report's cost column                                 |
| `KINRECALL_FIREWORKS_OUTPUT_USD_PER_MTOK` | unset                                      | Optional output price for the eval report's cost column                                |
| `KINRECALL_EVAL_REPORT_PATH`              | `docs/eval-report.json`                    | Report file the API and Evaluation view read                                           |

Every extraction returns an event or a list of issues, and the caller shows both.

| Issue code            | Meaning                                                                                                   |
| --------------------- | --------------------------------------------------------------------------------------------------------- |
| `unverified_quote`    | The stored text does not contain the quote, so the claim it supported was dropped                         |
| `unsupported_claim`   | No surviving quote states the claim's value, so the claim was dropped from the event                      |
| `missing_field`       | The document does not state a field its type must state                                                   |
| `invalid_response`    | The adapter could not return a usable draft. No event is built                                            |
| `unsupported_fixture` | The offline adapter has no recorded draft for the record ID and exact document content. No event is built |
| `ambiguous`           | A reading the document leaves open, such as a report reference that differs from the stored row           |

A report's statement that no further causal finding was reported is a claim too. It becomes `none_documented` only when a surviving quote says so; otherwise the event records `not_stated` and the gate defers.

A surviving quote must also state the claim it supports. `ClinicalEvent` and `AmendmentEvent` carry `claim_evidence`, which maps each claim to the references whose quote states its value, and the domain validator rejects a stated claim with no entry of its own. `docs/claim-evidence.md` records the matching rules and the limits of the check. The check reads strings, not clinical meaning, so a flagged claim needs a counselor's reading of the source document.

`docs/issue-05-extraction.md` records the decisions and the test result.

## Family isolation

A counselor works one family at a time. `backend/app/core/access.py` holds the only object that can read stored text, a `FamilyScope`. `resolve_scope` builds it from trusted metadata: the selected family plus any person, document or amendment ID the request names. An ID from another family is rejected before any text is read, and the rejection names the record, never the family it belongs to.

Metadata and text are separate reads. A listing returns `DocumentMeta` and never selects `original_text`. `read_document` authorizes the document row first, then loads its text in a second query that still carries the family ID.

| Route                                                              | Returns                                                                      |
| ------------------------------------------------------------------ | ---------------------------------------------------------------------------- |
| `GET /api/families/{family_id}/people`                             | People in the family                                                         |
| `GET /api/families/{family_id}/roster`                             | People plus the explicit edges between them, for the family tree             |
| `GET /api/families/{family_id}/people/{person_id}/documents`       | One relative's documents with text, in date order                            |
| `GET /api/families/{family_id}/documents`                          | Document metadata, no text                                                   |
| `GET /api/families/{family_id}/documents/{document_id}`            | One document with its verbatim text                                          |
| `GET /api/families/{family_id}/records/{record_id}/evidence`       | One cited record's text, each verified quote's span, and extraction's issues |
| `GET /api/families/{family_id}/documents/{document_id}/versions`   | The recorded wordings a stored record can be replaced with                   |
| `PUT /api/families/{family_id}/documents/{document_id}/text`       | Store the text a counselor loaded and return the record                      |
| `GET /api/families/{family_id}/amendments`                         | Amendment metadata, no text                                                  |
| `GET /api/families/{family_id}/amendments/{amendment_id}`          | One amendment with its verbatim text                                         |
| `GET /api/families/{family_id}/amendments/{amendment_id}/versions` | The recorded wordings that amendment can be replayed with                    |
| `PUT /api/families/{family_id}/amendments/{amendment_id}/text`     | Store the text a counselor pasted and return the amendment                   |
| `POST /api/families/{family_id}/previews`                          | Amendment preview for that family                                            |
| `GET /api/families`                                                | Every family ID in the roster, and nothing else                              |
| `POST /api/families/{family_id}/import`                            | Upload one family's bundle, after validating every row, and read it back     |
| `GET /api/families/{family_id}/export`                             | One family's bundle, in the shape the import route accepts                   |
| `POST /api/families/{family_id}/reviews`                           | Record one explicit decision and return the task                             |
| `GET /api/families/{family_id}/reviews`                            | Every task in the family, current decision first                             |
| `GET /api/families/{family_id}/reviews/{task_id}`                  | One task with its full decision history                                      |

A rejected request returns `403` with `"code":"not_authorized"` for an unselected or unknown family, `409` with `"code":"conflicting_ids"` for an ID from another family, and `404` with `"code":"not_found"` for an ID that is not in the roster at all. Requesting `R71-1` under F17 returns `409` and no F71 text.

`backend/app/extraction/model.py` is the model boundary. A request is built from a `FamilyScope`, never from a bare connection, so text reaches a model only after the family check. `RecordingModel` is the offline stub that records every request, which is how the tests prove an F17 scope sends no F71 text. The preview route authorizes the amendment, then runs the gate with the extractor its settings choose.

## Test and build

Only the browser tests need Chromium. Install it once with `cd frontend && pnpm exec playwright install chromium`. For a repeatable run, use `cd frontend && KINRECALL_EXTRACTION_ADAPTER=fixture pnpm e2e` from the repository root. Playwright starts both services on ports 8077 and 5317 and recreates `/tmp/kinrecall-e2e.db`.

| Command                       | Checks                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cd backend && uv run pytest` | Health contract, SQLite setup and the in-place schema upgrade, degraded database path, seed contents and seeded laboratory keys, re-seed, reset, F71 isolation, family-scoped access and the recording model stub in `tests/test_access.py`, document extraction in `tests/test_extraction.py`, laboratory identity and multiple findings in `tests/test_laboratory_findings.py`, the Fireworks adapter against a fake transport in `tests/test_fireworks_extractor.py`, the amendment gate in `tests/test_amendment_gate.py`, the ten amendment review cases in `tests/test_review_contract.py`, the per-relative routes in `tests/test_review_routes.py`, the preview and decision layer in `tests/test_review_tasks.py`, the eval archive import in `tests/test_eval_archive.py`, the eval adapter in `tests/test_eval_extraction.py`, the eval runs, scope and scorer contract in `tests/test_eval_benchmark.py`, the keyword baseline and comparison measurements in `tests/test_eval_keyword.py` and `tests/test_eval_compare.py`, the single model call comparator and prompt variants in `tests/test_eval_model.py`, the dev-only bakeoff in `tests/test_eval_model_bakeoff.py`, the evaluation report endpoint in `tests/test_eval_report_api.py`, the ClinVar snapshot comparison in `tests/test_clinvar_archive.py`, the ClinVar-inspired pilot provenance, facts, pairing and scope checks in `tests/test_eval_clinvar.py`, the expanded 203-family provenance, scenario, pairing and scope checks in `tests/test_eval_clinvar_expand.py`, plus the chain reliance cases in `tests/test_chain_reliance.py` |
| `cd frontend && pnpm test`    | The parsers in `src/api.test.ts`, the derived tree, timeline and quote segments in `src/workbench.test.ts`, and the rendered flow in `src/App.test.tsx`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `cd frontend && pnpm build`   | TypeScript check and production build                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `cd frontend && pnpm tokens`  | Regenerates the Material 3 token file from its seeds                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `cd frontend && pnpm e2e`     | Playwright against a seeded API and a real browser: open the app, verify Maya's four links and the highlighted paragraph, check Eli and Jo, switch the amendment to V18 and back, assign Maya, reload, read the decision back, upload a new family and read it verbatim, and open the Evaluation view with its provenance flags and an inspectable failure                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |

After installation, tests and startup work offline without API keys.

## Project layout

```
backend/app/                The FastAPI service
  main.py                   Composition root: settings, lifespan, CORS, error handler
  config.py                 Settings read from KINRECALL_ environment variables
  deps.py                   Request providers: connection, settings, extractor, authorized scope
  errors.py                 The shared error envelope base
  schemas.py                Request and response models for the HTTP boundary
  routers/                  One APIRouter per resource: health, families, records, reviews
  core/                     Domain model, authorization and workflow over one family
    access.py               FamilyScope: the only reader of stored text, and the roster
    domain.py               Pydantic typed events, findings, evidence references and spans
    bundles.py              One family's bundle: the upload shape, the import and the export
    records.py              Recorded text versions and replacements
    route_engine.py         Per-relative routes over one dated evidence chain
    review.py               Amendment preview contract: the gate, the preview and assignment
    tasks.py                Durable decisions: frozen evidence, idempotent records, history
  extraction/               Typed document extraction
    __init__.py             One document in, one typed event or its issues out, and one record's quote spans
    fixtures.py             Offline adapter with the recorded drafts
    fireworks.py            Fireworks structured-output adapter
    model.py                Scoped model requests, the recording stub, adapter choice
  storage/                  SQLite storage
    db.py                   SQLite connection, schema setup, health probe
    seed.py                 Seed command for the resettable demo history
    seed_data.py            F17 and F71 synthetic fixtures
  eval/                     The evaluation pipeline and its CLI entry points
    archive.py              Eval archive boundary: typed cases and roster validation
    benchmark.py            One case per fresh database, predictions and the run command
    compare.py              KinRecall vs keyword baseline, scoring and extra measurements
    extraction.py           Deterministic adapter for the eval documents
    keyword.py              Keyword baseline: variant key plus the literal word "negative"
    metrics.py              Route metrics, duplicate-task probe and timing
    model.py                Single model call comparator: prompts, route schema and reply parsing
    model_bakeoff.py        Dev-only 2x2 prompt/setting bakeoff
    report.py               The compact evaluation report shape, writer and reader
    clinvar_archive.py      Stream two ClinVar snapshots and find matching reclassifications
    clinvar.py              Validate, render and run the ClinVar-inspired synthetic pilot
    clinvar_expand.py       Build the expanded 203-family set from provenance and authored scenarios
backend/tests/              pytest suite, including tests/conftest.py offline fixtures
backend/.env.example        Fireworks adapter settings
eval/                       The supplied KinRecall-Eval archive: inputs, answers, score.py
eval-unseen/                Fresh unseen paraphrase split, its labels and a copy of score.py
eval-unseen-2/              Second fresh split, authored after the iteration 2 rule freeze
eval-unseen-3/              Third unseen split, now reused after reading
eval-clinvar-pilot/         ClinVar-inspired synthetic pilot: provenance, facts, inputs, answers and report
eval-clinvar-expanded/      Expanded 203-family set: provenance, scenarios, facts, inputs, answers and report
frontend/src/m3-tokens.css  Generated Material 3 tokens: colour, type, shape, state, motion
frontend/scripts/m3-tokens.mjs  The generator, and the five seeds
frontend/src/api.ts         Typed fetch, response parsing and the API error
frontend/src/workbench.ts   Derived view: tree layout, timeline, source case, quote segments
frontend/src/useWorkbench.ts  One family's server state and one record's evidence
frontend/src/App.tsx        The workbench shell, the family switch and the selection
frontend/src/components/    Family tree, amendment pane, worklist, timeline, source, decision history, evaluation view
frontend/src/test/          The recorded API double the UI tests run against
docs/eval-report.json       The generated compact evaluation report the app serves
docs/issue-14-bakeoff.json  The dev-only 2x2 bakeoff evidence
frontend/e2e/              Playwright run against the real API
```

## Scope

Out of scope for this build: live EHR access, cross-hospital identity matching, patient messaging, clinical decisions, risk scores, screening schedules, and model training. KinRecall stops at a review assignment for a clinician.
