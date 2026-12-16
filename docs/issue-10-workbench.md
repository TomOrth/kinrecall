# The amendment, family and evidence view

Recorded 2026-12-15. `#10` puts the worklist on screen. A counselor selects a
family, drops in an amendment, and answers one question per relative: why did
this person appear? The app shows the answer the server computed, next to the
stored records that produced it.

Depends on `#9`. The preview, the gate, the routes and the task history are
unchanged. This issue adds the reads the screen needs and the view over them.

## What the screen shows

Three columns, because a counselor works one question at a time.

| Pane | Shows |
| --- | --- |
| Amendment | The gate's verdict, the old and new wording, the amendment text, and the wordings it can be replayed with |
| Family | The roster as an SVG tree, one card per routed relative, the assignment form, and every recorded decision |
| Evidence | The selected relative's timeline and one record's verbatim text with each verified quote highlighted |

A family switch changes every read. `F71` has one person and no amendment, so
its panes say so instead of borrowing anything from `F17`.

The timeline lists the selected relative's own records and any record the
route cited from someone else, which is how the source case's report appears
in the chronology it anchors. A record the route did not read stays out.

## The data shape

One piece of state has one owner.

| State | Owner |
| --- | --- |
| Route, classification, gate verdict, task history | The server, read through `frontend/src/api.ts` |
| The selected family, person and record | `App` |
| Tree positions, timeline order, current version | `frontend/src/workbench.ts`, pure functions over a loaded family |
| The amendment text a counselor is about to paste | The form, until it is submitted |

`workbench.ts` holds no decision. It joins the preview to the roster and the
documents, so a route the server did not compute cannot appear on screen. The
tree, the timeline and the version marker are derived on every render from the
loaded family, so a reload cannot leave a stale position or a stale route
badge behind.

## New reads and writes

Each one is authorized by the same `FamilyScope` as the rest of the API.

| Route | Returns |
| --- | --- |
| `GET /api/families/{family_id}/roster` | People, plus the edges whose both ends are in that family |
| `GET /api/families/{family_id}/amendments/{amendment_id}` | One amendment with its verbatim text |
| `GET /api/families/{family_id}/amendments/{amendment_id}/versions` | The recorded wordings that amendment can be replayed with |
| `PUT /api/families/{family_id}/amendments/{amendment_id}/text` | Stores the pasted text and returns the amendment |
| `GET /api/families/{family_id}/records/{record_id}/evidence` | One record's text, each verified quote's span, and extraction's issues |
| `GET /api/families/{family_id}/documents/{document_id}/versions` | The recorded wordings a stored record can be replaced with |
| `PUT /api/families/{family_id}/documents/{document_id}/text` | Stores the text a counselor loaded and returns the record |

`roster` is a read of `roster_links`, not an inference from names. The edge
query selects a link only when both people are in the selected family, so a
link that named another roster's person draws nothing.

`records/{record_id}/evidence` serves reports and amendments through one
route, because a citation list mixes both. The span it returns is the one
extraction derived from an exact match in the stored text, so the highlight
covers words the document contains and nothing else. Overlapping spans are
dropped rather than nested.

The versions exist because the offline extractor identifies a document by its
record ID and the SHA-256 of its exact text. A counselor replaying the demo
with another variant must send the words a draft was recorded against, or
extraction reports `unsupported_fixture` and the gate stops. The app reads
those texts from `app/amendments.py` instead of repeating them in the browser.

## Four states a counselor must tell apart

A relative who is not on the worklist and a relative who is there for a
different reason are both real answers. The screen names each one.

| State | What the screen shows |
| --- | --- |
| A qualifying discharge | `review_discharge` with the four citations, the reason sentence and an assignment form |
| Care already resumed | `reconcile_active` with the discharge and the later plan, and no resumption request |
| Missing evidence | `missing_evidence` with the record that asks for the original report |
| Contradictory evidence | `manual_review` with the records that disagree |
| An input extraction could not read | `Input not read as a typed event`, with each issue code and detail |
| An amendment that triggers nothing | `No review triggered`, the reason, and the finding and classification that disagreed |
| A relative with no claim | A dashed tree node labelled `No claim in record`, and no card |

The contradiction and the missing plan are reachable from the screen, not only
from a test. `app/core/records.py` lists the recorded wordings for R2 and R3, and
the source pane offers them under `Change this input`. Loading `Testing
declined` turns Maya's card into `Manual review`, because the discharge says
the finding was absent while the stored result says the test was declined.
Loading `Orthopedics discharge` turns it into `Request evidence`, because the
discharge names no HCM plan. Loading `No reason documented` turns it into
`Request evidence` with the missing reason on the card. Restoring the stored
wording restores the route.

Those two are the demo's only editable records, and each replacement is a
recorded draft the offline extractor already holds. A record with no recorded
wording offers no control, so the app cannot suggest text extraction would
refuse. Replacing a record never touches a task: a decision froze its own copy
of the sources, and the test asserts the frozen R2 excerpt is still the
negative after R2 becomes a declined test.

The old and new wording are the gate's own two classifications, each next to
the record and date it came from, and each opens that record. Nothing on
screen summarizes a document.

## The write a counselor makes

The assignment form records `reviewer`, `owner` and `decision`. The server
freezes the cited sources, derives the task ID and returns the task, so the
same decision submitted twice writes nothing. A different decision supersedes
the current row and keeps both, and the pane lists the history.

An assigned review stays visible when the input no longer routes it, because
`attach_assignments` returns it with the documents it was assigned with. The
screen shows that card with its reason, so a replacement amendment cannot
hide work a counselor already did.

## Verification

| Check | Result |
| --- | --- |
| `cd backend && uv run pytest` | 274 passed, including 20 new API tests in `tests/test_workbench_api.py` |
| `cd frontend && pnpm test` | 40 passed, over the parsers, the derived layout and the rendered flow |
| `cd frontend && pnpm build` | TypeScript and production build pass |
| `cd frontend && pnpm e2e` | One Playwright run against a seeded API and a real browser |

The Playwright run is the acceptance criterion: it opens the app, reads why
Maya appeared, opens R3 and finds the highlighted paragraph, checks Eli and
Jo, switches the amendment to V18 and back, assigns Maya, reloads the page,
and confirms the decision is still there. It then changes R2 to a declined
test, reads the contradiction, restores the record, and finally switches to
F71 to find no amendment and no relative from F17.

`frontend/src/test/fakeBackend.ts` returns recorded responses for the UI
tests. It does not implement a route, so a UI test cannot pass by re-deriving
a clinical decision in JavaScript. The real engine is exercised by the backend
suite and by the Playwright run.

## The design system

The interface runs on Material 3 tokens. M3 is a specification, so the tokens
are the spec's own names and every value is checkable against its colour,
type, shape and motion tables.

`frontend/scripts/m3-tokens.mjs` generates `frontend/src/m3-tokens.css` from
five seeds. `pnpm tokens` reruns it. Nothing in the stylesheet is a hex value,
a font size or a corner radius written by hand.

| Seed | Role |
| --- | --- |
| `#2c5a4d` | primary, and the neutral tones every surface comes from |
| `#2a4c78` | `reconcile`, the route for care already resumed |
| `#8d5210` | `review`, the route for a prior discharge |
| `#573c86` | `missing`, the route for evidence the clinic does not hold |
| `#f2c200` | `attention`, the mark on a verified quote |

Colour comes from Material Color Utilities, the HCT engine Material Theme
Builder uses, so the tones are generated rather than guessed. The four route
hues and the quote mark are extended colour roles, which the spec allows a
product to define, and each one gets the same container and on-container pair
the core roles use.

| App token | M3 role |
| --- | --- |
| paper, chrome, pane, sunk | `surface-container`, `-low`, `-lowest` |
| ink, ink-soft | `on-surface`, `on-surface-variant` |
| line, line-strong | `outline-variant`, `outline` |
| accent, accent-soft | `primary`, `secondary-container` |
| the four routes | `review`, `reconcile`, `missing`, `error`, each with its container |
| highlight | `attention-container`, and `attention-fixed` for the landing frame |

Type uses the M3 scale by role. The wordmark is `headline-small`, the change
band is `headline-large` (`headline-small` on a phone), pane titles are
`title-small`, card names are `title-medium`, body is `body-medium`, notes and
metadata are `body-small`, chips and buttons are `label-large`, and a record's
own words are `body-large` in the serif.

Shape, state layers and motion come from the same file. Cards are
`corner-medium`, chips and citations are `corner-small`, text fields are
`corner-extra-small`, buttons and pills are `corner-full`. Hover and pressed
states are the spec's 8% and 10% state layers expressed as `color-mix`, and
the one authored moment uses `easing-emphasized-decelerate`.

Two exceptions are deliberate and worth naming.

- **Font families are a brand substitution.** M3 lets a product set its own
  families. Public Sans sets the chrome because it was drawn for dense forms,
  Source Serif 4 sets a record's own words so a letter never reads as
  interface copy, and monospace sets identifiers and dates.
- **`label-small` is not used.** It is 11px, below the 12px floor the detector
  enforces, so `label-medium` is the smallest role on screen.

The two choices that carry the product are unchanged by the system. A route
still tints a card's whole border and its chip rather than a bar down one
side, and the demo's replay controls still sit on their own tonal surface,
below the record they replay.

### Verification

| Check | Result |
| --- | --- |
| Detector, injected into the running page | no anti-patterns |
| Contrast, walked over every text node in five states | zero failures below 4.5:1 |
| Tab order | every control reached, each with the M3 3px primary focus ring |
| `cd backend && uv run pytest` | 275 passed |
| `cd frontend && pnpm test` | 40 passed |
| `cd frontend && pnpm e2e` | the counselor's flow passes |

The earlier pass found things the system did not cause and did fix: the page
scrolled to the evidence pane on first paint, the tree shrank to about 8px
labels on a phone, and the seed command's `--reset` failed on a foreign key
once a decision had been recorded.

## The bug the browser found

The first end-to-end run returned `500` from every route that used a database
connection. `get_connection` created a `sqlite3.Connection` in one threadpool
thread and closed it in another, which the default thread check refuses. The
test client never hit it because it runs on a single thread.

`db.connect` now passes `check_same_thread=False`. The connection is still one
per request and never shared, so no two threads use it at the same time. The
end-to-end run is what caught it, which is why the browser check is part of
this issue and not a later one.
