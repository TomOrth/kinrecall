# KinRecall

KinRecall builds a review worklist for a genetic counselor. When a lab amends a variant classification, the app finds earlier family decisions that relied on the old finding and shows the source evidence for each match.

This repository contains synthetic demo data only. Do not use it with real patient records. The prototype has no live EHR access, no patient contact, no diagnosis, no risk scores, no screening schedules, and no model training. A clinician must review every match. The concept requires clinical review before real-world use.

## Prerequisites

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/)
- Node.js 22.12 or newer and [pnpm](https://pnpm.io/) 10

## Install

Install the backend dependencies from `backend/`.

```sh
cd backend
uv sync
```

Install the frontend dependencies from `frontend/`.

```sh
cd frontend
pnpm install
```

## Run both services

Start the API in one terminal.

```sh
cd backend
uv run uvicorn app.main:app --reload --port 8000
```

Start the web app in a second terminal.

```sh
cd frontend
pnpm dev
```

Open <http://localhost:5173>. The Vite dev server proxies `/api` to `http://127.0.0.1:8000`.

If port 8000 is already in use, start the API on another port and point the proxy at it. Copy `frontend/.env.example` to `frontend/.env.local` and set the target URL.

```sh
KINRECALL_API_URL=http://127.0.0.1:8010
```

## Health check

```sh
curl http://127.0.0.1:8000/api/health
```

A working API returns HTTP 200.

```json
{"status":"ok","service":"kinrecall-api","version":"0.1.0","database":"ok"}
```

If the SQLite probe fails, the API returns HTTP 503 with the same keys, `"status":"degraded"`, and `"database":"error"`. The web app shows the degraded values when it receives that body, and an unavailable message when the API cannot be reached or the body is malformed.

The API creates its SQLite file at `backend/data/kinrecall.db` on first start. Set `KINRECALL_DATABASE_PATH` to use another path. The file is gitignored.

## Test and build

| Command | Checks |
| --- | --- |
| `cd backend && uv run pytest` | Health contract, SQLite setup, degraded database path |
| `cd frontend && pnpm test` | Health render, unavailable API, malformed response |
| `cd frontend && pnpm build` | TypeScript check and production build |

After installation, tests and startup work offline without API keys.

## Project layout

```
backend/app/config.py       Settings read from KINRECALL_ environment variables
backend/app/db.py           SQLite connection, schema setup, health probe
backend/app/main.py         App factory, CORS, GET /api/health
backend/tests/              pytest suite
frontend/src/api.ts         Typed fetch and response parsing
frontend/src/App.tsx        Health status view
frontend/src/App.test.tsx   Vitest suite
```

## Scope

Out of scope for this build: live EHR access, cross-hospital identity matching, patient messaging, clinical decisions, risk scores, screening schedules, and model training. KinRecall stops at a review assignment for a clinician.
