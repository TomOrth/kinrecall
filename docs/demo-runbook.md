# Run the demo end to end

This guide takes a clean checkout to a working demo and through every view: the amendment pane, the family tree, the worklist, the timeline, the evidence pane, the decision history, the Evaluation view, and the F71 isolation check. It also covers the Playwright run.

You load the demo data with the seed command, upload a family bundle through the app or the API, and replace text through the replay controls or the `PUT` text routes. The seed writes the same fixtures every time, so a demo starts from a known database.

## Install once per machine

Run these from the repository root.

```sh
cd backend && uv sync && cd ..
cd frontend && pnpm install && cd ..
cd frontend && pnpm exec playwright install chromium && cd ..
```

You need Python 3.12 or newer, `uv`, Node.js 22.12 or newer, and `pnpm` 10.

## Load the demo data

Run the seed from `backend/`. It creates `backend/data/kinrecall.db` when the file is missing.

```sh
cd backend
uv run python -m app.storage.seed
```

The command prints the row counts. A fresh database gives:

```
Seeded /Users/thomasorth/kinrecall/backend/data/kinrecall.db: families=2, people=5, roster_links=3, reports=7, amendments=1
```

The seed writes these rows.

| Table | Rows |
| --- | --- |
| `families` | `F17` and `F71` |
| `people` | `F17-P1` Parent, `F17-P2` Maya, `F17-P3` Eli, `F17-P4` Jo, `F71-P1` Isolation relative |
| `roster_links` | Maya, Eli, and Jo each as `child_of` Parent |
| `reports` | F17 reports `R1` to `R6`, and F71 report `R71-1` |
| `amendments` | F17 amendment `A1`, staged, naming report `R1` |

Seeding upserts by primary key, so running it twice writes the same rows. Recorded decisions and replaced record text survive a plain reseed. To restore the original records and clear every recorded decision, use `--reset`.

```sh
uv run python -m app.storage.seed --reset
```

To seed another database file, pass `--database` and start the API with `KINRECALL_DATABASE_PATH` set to the same path.

```sh
uv run python -m app.storage.seed --database /tmp/kinrecall-demo.db
KINRECALL_DATABASE_PATH=/tmp/kinrecall-demo.db uv run uvicorn app.main:app --reload --port 8000
```

### Upload a family bundle

One bundle is one family: people, roster links, documents and amendments, with `family_id` at the top. The export route returns this shape, so you can download a family, edit it, and upload the copy under a new family ID.

Download the seeded family first to see the shape.

```sh
curl -s http://127.0.0.1:8000/api/families/F17/export > /tmp/f17-bundle.json
```

To upload, open <http://localhost:5173> and click **Load family data** in the top bar. Pick a JSON bundle file. The family appears in the switch and opens on its own roster. Or upload through the API:

```sh
curl -s -X POST http://127.0.0.1:8000/api/families/F99/import \
  -H 'content-type: application/json' \
  --data @/tmp/f99-bundle.json
```

The path family ID and the bundle's `family_id` must match. Every ID in the bundle must be new or belong to that family, so a copy needs new person, document and amendment IDs before it can be uploaded under a new family ID. A malformed bundle returns `400 invalid_bundle` and an ID from another family returns `409 conflicting_ids`. Neither writes a row.

Offline, the fixture adapter has no draft for a new family's texts. The records are stored and shown word for word, and the change band reads `Amendment not read` with an `unsupported_fixture` issue. Set `KINRECALL_FIREWORKS_API_KEY` before starting the API and the Fireworks adapter reads uploaded texts live, so the routes are computed. Do not put a real API key in a demo shell history.

### Load text through the API

The offline extractor only reads recorded wordings. The `versions` routes list the wordings it holds, and the `PUT` routes store a wording you send. Start the API first.

Load a recorded amendment wording:

```sh
curl -s http://127.0.0.1:8000/api/families/F17/amendments/A1/versions
curl -s -X PUT http://127.0.0.1:8000/api/families/F17/amendments/A1/text \
  -H 'content-type: application/json' \
  -d '{"text":"Amendment to R1. For family F17, MYBPC3 finding V17 is revised from likely pathogenic to a variant of uncertain significance. This replaces the classification issued 2019-03-05."}'
```

The response has `"status":"uploaded"`. Any other text is stored too, but extraction has no draft for it, so the amendment pane shows `Input not read as a typed event` with the `unsupported_fixture` issue. That is a demo state, not an error.

Load a recorded record wording the same way:

```sh
curl -s http://127.0.0.1:8000/api/families/F17/documents/R2/versions
curl -s -X PUT http://127.0.0.1:8000/api/families/F17/documents/R2/text \
  -H 'content-type: application/json' \
  -d '{"text":"Targeted familial analysis for V17 was negative."}'
```

The UI offers the same wordings under **Demo input** in the amendment pane and the evidence pane, so you do not need `curl` during a demo.

## Start both services

Start the API in one terminal from `backend/`.

```sh
uv run uvicorn app.main:app --reload --port 8000
```

Start the web app in a second terminal from `frontend/`.

```sh
pnpm dev
```

Open <http://localhost:5173>. The Vite dev server proxies `/api` to `http://127.0.0.1:8000`. The header shows `API ok` and `database ok` when both services are up.

If port 8000 is busy, start the API on another port and point the proxy at it. Copy `frontend/.env.example` to `frontend/.env.local` and set the target.

```sh
KINRECALL_API_URL=http://127.0.0.1:8010
```

Check the API directly:

```sh
curl http://127.0.0.1:8000/api/health
```

A working API returns HTTP 200 with `"status":"ok"` and `"database":"ok"`.

## Generate the views

No build step generates the views. Each view is computed when the page loads, from the API responses. The tree, the timeline, the worklist, and the quote highlights are pure functions in `frontend/src/workbench.ts` over the loaded family, so a reload cannot show a stale route or position.

| View | Where it comes from | How to reach it |
| --- | --- | --- |
| Gate verdict and change band | `POST /api/families/F17/previews` | Opens on F17 with A1 |
| Amendment pane | `GET /api/families/F17/amendments/A1` and its `versions` route | Opens on F17 |
| Family tree | `GET /api/families/F17/roster` joined to the preview routes | Family pane, top |
| Worklist cards | The preview routes, one card per routed relative | Family pane, below the tree |
| Timeline | The selected relative's documents, any cited document, and A1, in date order | Evidence pane, top |
| Evidence pane | `GET /api/families/F17/records/{record_id}/evidence` | Click a citation or a timeline entry |
| Decision history | `GET /api/families/F17/reviews` | Family pane, bottom |
| Evaluation view | `docs/eval-report.json` through `GET /api/eval/report` | **Evaluation** in the top bar |
| F71 isolation | The same routes scoped to `F71` | **F71 · isolation** in the top bar |
| Uploaded family | The bundle rows, served by the same family-scoped routes | **Load family data** in the top bar, then the family's button |

The Evaluation view needs `docs/eval-report.json`, which is committed. To regenerate it from the eval runs, run this from `backend/`.

```sh
uv run python -m app.eval.compare
```

The Material 3 token file `frontend/src/m3-tokens.css` is also generated. Run `pnpm tokens` from `frontend/` only when you change the seeds in `frontend/scripts/m3-tokens.mjs`.

To export one family as JSON, for example to show what a handoff contains:

```sh
curl -s http://127.0.0.1:8000/api/families/F17/export
```

The export is built through the same family scope as every read, so it holds no F71 rows. Its shape is the one the import route accepts, roster links included.

## Walk through the demo

Open <http://localhost:5173> after seeding. The app opens on F17 with A1 in the preview and Maya selected.

1. **Gate verdict.** The change band shows `Triggers family review`, with `likely pathogenic` at R1 on 2019-03-05 beside `variant of uncertain significance` at A1 on 2026-12-14. Each classification opens its record.
2. **Family tree.** Parent is the source case, marked as holding R1. Maya, Eli, and Jo each carry their route label.
3. **Maya.** Her card reads `Review prior discharge`, cites R1, R2, R3, and A1, and states the reason. Click R3 to open the discharge letter. The evidence pane highlights the verified quote, "discharged her from routine HCM".
4. **Eli.** His card reads `Reconcile existing care` and cites R4 and R5. His timeline shows R4 on 2021-02-18 and R5 on 2025-04-09.
5. **Jo.** Her card reads `Request evidence` and cites R6 and A1.
6. **Replay the amendment.** Under **Demo input**, choose `Same gene · V18`. The gate reason reads `Different finding`, the worklist shows `0 relatives`, and the tree still draws the family. Choose `As issued · V17` to restore the three routes. `Formatting correction` reports `Not a downgrade`.
7. **Assign a review.** On Maya's card, click **Assign review**, fill **Owner** and **Reviewer**, and click **Record decision**. The decision appears in the history and survives a page reload.
8. **Replay a record.** Open R2 and use **Demo input** to load `Testing declined`. Maya's card becomes `Manual review`. Restore `As stored · negative`. Open R3 and load `No reason documented`. Maya's card becomes `Request evidence` with the missing reason on the card. Restore `As stored · HCM discharge`.
9. **Isolation.** Click **F71 · isolation**. The amendment pane says the family has no amendment, and the worklist shows `0 relatives`. No F17 card appears.
10. **Evaluation.** Click **Evaluation** in the top bar. The view shows per-method results, split provenance flags, and the expandable failure for `challenge K221-P178`.
11. **Upload a family.** Prepare a bundle with new IDs, click **Load family data**, and pick the file. The family appears in the switch and opens with its tree, timeline, and records. Offline, the change band reads `Amendment not read`, because the fixture adapter holds no draft for the new texts.

## Run the end-to-end suite

From `frontend/`.

```sh
pnpm e2e
```

Playwright starts its own services on separate ports. It removes `/tmp/kinrecall-e2e.db`, seeds it fresh, starts the API on 8077, and starts Vite on 5317. It does not touch `backend/data/kinrecall.db` and does not need the demo services running. Keep ports 8077 and 5317 free.

A passing run reports three tests.

```
✓ a counselor can verify every link and assign the review
✓ an uploaded family is listed, read verbatim and not routed offline
✓ the evaluation view shows methods, provenance and an inspectable failure
3 passed
```

The first test covers the flow above: the tree and routes, the highlighted R3 quote, the V18 switch and back, the assignment and reload, the R2 and R3 replay states, and the F71 isolation check. The second uploads a new family bundle through the API, opens the family in the switch, and checks the tree, the verbatim record text, and the `unsupported_fixture` issue. The third opens the Evaluation view and checks the provenance flags, the unavailable cost and token cells, the paired change, and the expandable failure.

To watch the run during a demo, use headed mode.

```sh
pnpm e2e --headed
```

Playwright keeps a trace for a failed test in `frontend/test-results/`. To inspect it, run `pnpm exec playwright show-trace <trace path>` from `frontend/`.

## Before a live demo

Run these checks in order. Each one leaves the next step on a clean state.

```sh
cd backend && uv run python -m app.storage.seed --reset
cd ../frontend && pnpm e2e
```

Then start the API and the web app, open <http://localhost:5173>, and confirm the header shows `API ok` and `database ok`. If the demo will show the Evaluation view, open it once and confirm the challenge results load.
