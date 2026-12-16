# Family upload

Recorded 2026-12-15 for issue #16. Goal: let a demo or a clinic load a
family's data while the app is running, without editing the seed fixtures or
writing SQL. The seed stays as it is, because a demo still starts from a
known database.

## The shape

One bundle is one family. `backend/app/core/bundles.py` owns it.

| Field | Holds |
| --- | --- |
| `family_id` | The family, stated once at the top of the bundle |
| `people` | Person IDs and display names |
| `links` | Explicit roster edges, both ends in the family |
| `documents` | Stored reports with verbatim text |
| `amendments` | Lab amendments, `names_report_id` optional |

No row carries a family ID, so a row cannot claim another family and a
copy-paste between bundles cannot move a record across the family line. The
models forbid extra fields, so a typo'd key is refused instead of silently
dropped.

The export route returns the same `FamilyBundle`, links included, where the
earlier `FamilyExport` shape omitted them. `FamilyExport` is deleted, so one
shape serves both directions and a downloaded family uploads again unchanged.

## The routes

| Route | Behavior |
| --- | --- |
| `GET /api/families` | Every family ID, nothing else |
| `POST /api/families/{family_id}/import` | Validate the whole bundle, then upsert its rows and read them back |
| `GET /api/families/{family_id}/export` | One family's bundle, through the same scope as every read |

## The decisions

| Decision | Why |
| --- | --- |
| Validate before writing | A rejected bundle leaves the database as it was, so a retry is not a repair |
| Refuse a cross-family ID with `409 conflicting_ids` | An upload can never re-home another family's record, and the answer matches what a cross-family read gets |
| Refuse a malformed bundle with `400 invalid_bundle` | The message names the row that failed, so the sender can fix the bundle |
| Upsert by primary key | Importing the same bundle twice writes the same rows, so a retried upload converges |
| `names_report_id` is not validated | The gate already answers a named report this family does not hold with `report_mismatch`, and that state must stay reachable |
| One family per upload | The app works one family at a time; a multi-family upload would cross the boundary every read enforces |

## The extraction boundary

The offline adapter identifies a document by record ID and the SHA-256 of its
exact text, so an uploaded family's texts have no recorded draft. The records
are stored and shown verbatim, the preview reports `unsupported_fixture`, and
the change band reads `Amendment not read`. No relative is routed.

With `KINRECALL_FIREWORKS_API_KEY` set, the Fireworks adapter reads uploaded
texts live and the routes are computed. This is the same boundary the app
already documents for pasted amendment text, not a new one.

## The screen

The family switch lists every family from `GET /api/families` instead of the
two hardcoded ones, keeping the `F17 · case family` and `F71 · isolation`
labels for the seeded rosters and the plain ID for any other. **Load family
data** in the top bar reads a JSON file and posts it as a bundle; on success
the family appears and opens, and on failure a banner names the reason and
the current family stays on screen.

`frontend/src/test/fakeBackend.ts` stores an uploaded bundle and serves its
roster, documents and amendments from it. It does not return a preview,
because a UI test must not re-derive a clinical decision in JavaScript.

## Verification

| Check | Result |
| --- | --- |
| `cd backend && uv run pytest` | 369 passed, including 10 new tests in `tests/test_import.py` |
| `cd frontend && pnpm test` | 46 passed, including the upload and the invalid-file tests |
| `cd frontend && pnpm build` | TypeScript and production build pass |
| `cd frontend && pnpm e2e` | 3 passed, including the uploaded-family run against the seeded API |

Every backend test builds its bundle from a real export, so the shape the
import accepts stays the shape the export emits.
