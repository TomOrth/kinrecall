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
from a test. `app/records.py` lists the recorded wordings for R2 and R3, and
the source pane offers them under `Change this input`. Loading `Testing
declined` turns Maya's card into `Manual review`, because the discharge says
the finding was absent while the stored result says the test was declined.
Loading `Orthopedics discharge` turns it into `Request evidence`, because the
discharge names no HCM plan. Restoring the stored wording restores the route.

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

## The design pass

The workbench was reviewed against the Impeccable craft floor and its browser
detector. The first pass reported 26 anti-patterns; the final pass reports
none, and every text node clears 4.5:1 contrast in the default, form, task,
mismatch and unreadable states.

| Decision | Why |
| --- | --- |
| Public Sans for chrome, Source Serif 4 for a record's own words, monospace for identifiers and dates | Three voices, each with one job. A letter in a serif never reads as interface copy |
| Uppercase is the pane title's voice; group labels are sentence case | Two levels of label, so they never read as the same thing |
| A route tints a card's full border and its chip, never a bar down one side | A one-sided bar reads as an ornament, and it broke the card's shape |
| Every functional text is at least 12px | The detector measured 24 pieces of 9.8 to 10.9px text |
| Each column scrolls on its own, and the first record does not scroll the page | Opening a record used to scroll the amendment out of sight |
| The demo controls sit in a dashed `Demo input` group below the record | A replay control next to a clinical record can read as an edit to the record |
| One authored moment: the first verified quote settles as its record opens | It points at the paragraph the counselor came for, and it honors reduced motion |

Two things the screenshot pass found that no unit test would: the page
scrolled to the evidence pane on first paint, and the tree shrank to about 8px
labels on a phone. The tree now keeps a legible minimum and scrolls sideways.

### The bolder pass

The first version was correct and quiet, and it read plain. The premise of the
whole tool is one sentence, so that sentence now gets the top of the page.

| Move | Why |
| --- | --- |
| A full-width classification band above the panes, old wording struck through in a 34px serif, new wording marked with the app's own highlight | The page's peak is the fact that the finding changed meaning. Nothing else got louder, so the move is legible |
| The finding key above each term in monospace | When the amendment names V18, the two keys disagree on screen and the mismatch needs no explanation |
| The verdict moved out of the amendment pane into the band | It answers the band's question, and the pane drops from four blocks to two |
| Tree nodes 33% larger, sub-labels in the route hue, the source case in the accent | The tree is the product's only unique artifact and it was the size of a legend |
| Selecting a relative draws the edge from the source case in the accent, and only when that relative is routed | The claim's path back to the report is the thesis, drawn once |
| The wordmark takes the record face | The brand and the records agree, using a face the page already loads |

The band keeps its verdict when an input cannot be read, so an unreadable
amendment still says `No review triggered` with the issue underneath. Below
1180px it stacks, and below 720px the two terms stack with the arrow turned,
so the hero never becomes a squeeze.

The pass also found a bug in the seed command. `--reset` deleted families
before the tasks that reference them, so a reset after any recorded decision
failed on a foreign key. `review_tasks` now clears first, and a test records a
decision, resets, and asserts the row is gone.

## The bug the browser found

The first end-to-end run returned `500` from every route that used a database
connection. `get_connection` created a `sqlite3.Connection` in one threadpool
thread and closed it in another, which the default thread check refuses. The
test client never hit it because it runs on a single thread.

`db.connect` now passes `check_same_thread=False`. The connection is still one
per request and never shared, so no two threads use it at the same time. The
end-to-end run is what caught it, which is why the browser check is part of
this issue and not a later one.
