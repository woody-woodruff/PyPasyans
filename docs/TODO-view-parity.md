# TODO — Web / Tk view parity & friend interaction

Working notes. Nothing here is a spec; it is what was found, what was changed,
what was actually verified, and what still needs a decision from the owner.

---

## 1. What "identical views" means now (owner's narrowing)

Parity is required for **only** these four things:

1. The card slots (the grid, and which slot is which).
2. Which card sits in each slot.
3. How that card is rotated.
4. Visible explanatory text.

Explicitly **out of scope**:

- Colours — including the gold/match highlight borders Tk composites into the
  card image (`MATCH_COLORS[match_count]`, `NATURAL_COLOR`).
- Tk-only interface furniture (menus, the wizard, operator windows, etc.).

Framing: the main user gets perks; friends are along for the ride. A friend's
screen should be *legible and correct*, not a pixel copy of the operator's.

**This narrowing is good news.** The one gap that was expensive to close — the
composited match-colour border, which Tk bakes into the card image while the web
is served the bare face — is now out of scope by definition. See §5.3 before
closing that door permanently.

---

## 2. Done and verified

### 2.1 The web board was transposed (criteria 1 & 2)

`model.board_dict()` emits cells **column-major** (`for x: for y:`), verified by
printing the first six cells: `(0,0) (0,1) (0,2) (0,3) (0,4) (1,0)`. The page
appended them into a CSS grid, which auto-flows **row-major**. Tk places buttons
at `column=x, row=y`. So the browser showed the board mirrored along its
diagonal — a wrong card in the wrong slot. The board is square, so nothing
looked structurally broken; it was just silently wrong.

- **Fix:** `pasyans/web/board.html` — each cell is now placed with explicit
  `gridColumn = x + 1` / `gridRow = y + 1` instead of relying on array order.
- Placed in the *view*, not in `board_dict()`, because that dict mirrors the
  session-file format and its ordering is a persistence contract.

### 2.2 Locked cards rendered at the wrong quarter-turn (criterion 3)

Tk paints a locked card at `abs(rot)`. The page requested
`/card/<n>.png?rot=<rot % 4>`, but JS `%` **keeps the sign**, so a card locked
at `rot = -3` asked for `rot=-3`; the server folded it Python-side to `1` and
served 90°, while Tk showed 270°.

- **Fix:** `pasyans/web/board.html` — request `Math.abs(cell.rot) % 4`, matching
  Tk's `show_card_rot(abs(rot))`.
- Verified empirically against a real match (not by reading): before the fix the
  web asked 90° where Tk showed 270°.

Note: a locked card is a *revealed* card, so this was a wrong-angle bug, not an
information leak. My earlier "hidden cards are exposed to the browser" worry was
wrong and is retracted — an occupied cell always carries a usable rotation.

### 2.3 Friend clicks are visible to the operator, and answerable

Previously `POST /op` mutated the board in total silence.

- `pasyans/webserver.py` — `ClickEvent` dataclass; bounded click log on
  `PairingStore` (`record_click`, `clicks_since`, `queue_reply`, `take_replies`).
  Recorded **after** a successful mutation, so a rejected attempt never appears
  as a turn.
- Operator routes, localhost-only like the rest of `/operator/*`:
  `GET /operator/clicks?since=N` and `POST /operator/reply`.
- Replies ride the existing SSE stream as a **named** `event: msg`, so a reply
  needs no board change and never reaches a different friend.
- `pasyans/web/board.html` — `#opmsg` plus `addEventListener('msg', …)`. This
  mattered: `es.onmessage` only fires for *unnamed* events, so a reply would
  otherwise have been pushed and silently dropped.
- `pasyans4.py` — `open_pairing_dialog()` gained a "Recent clicks" pane and a
  reply entry/button, polled from the window's existing `after(2000, _tick)`.

### 2.4 Stale / dead tokens now bounce to the request-a-token page

`/board` returned one identical `401` for a *legitimately pending* friend and
for a *stale, denied or blocked* token, and `refresh()` sent every non-200 to
`show('waiting')`. A friend holding a token from before a server restart sat on
"Waiting for approval…" forever, for an approval that could never arrive.

- `pasyans/webserver.py` — `_auth_reason()` classifies a refusal as
  `pending` / `stale` / `denied` / `blocked`, and the 401 body carries it.
- `pasyans/web/board.html` — `dropToken()` clears the stored token, closes the
  EventSource, stops polling, and returns to the request page with a reason in
  `#pairNote`. Only `pending` still waits. `423` (board closed) still waits —
  that is not a token fault.
- Re-routing also stops the streams, so a dead token is not replayed forever.

### 2.5 Test status

`python3 -m pytest utils/tests -q` → **93 passed, 1 skipped**, including 7 new
tests: 4 for the click→operator→reply path (including one that reads the SSE
stream and asserts the named `event: msg` actually arrives) and 3 asserting the
401 `reason` distinguishes `pending` from `stale` and `denied`.

`node --check` on the page's script passes. `pasyans4.py` parses.

---

## 3. Open — not done

### 3.1 Explanatory text parity (criterion 4) — the one real gap

The two views show explanatory text built from **different data**:

- **Web** — `showDetail(card)` renders a clicked card's own definitions, taken
  from `card_defs` in the `/board` payload.
- **Tk** — `show_match_details` renders a *match* table, built from
  `model.matches` plus `match_defs`.

Verified: the `/board` payload carries **no match data whatsoever**. Payload
keys are `board, can_edit, card_defs, card_list, deck_size, grid_cols,
grid_rows, version`; cell keys are `card, natural, rot, x, y`. Meanwhile
`model.matches` is populated (e.g. `[[5, 4, 1]]`). So the browser *cannot*
render Tk's match table today — the data is never sent.

This is not a bug I can fix blind: it needs Q1 answered first, because the
answer decides whether any work is required at all.

- [x] **Resolved (owner).** The match *table* stays Tk-only; the browser only
      ever sees the **plain text** the Tk user reveals via "Show Details".
      Implemented: `show_match_details()` (`pasyans4.py`) broadcasts the same
      two-line-per-match text it paints in Tk through a new broadcast channel on
      `PairingStore` (`set_details`/`details_state`, mirroring the `model.version`
      poll). `_send_sse` emits it as a *named* `event: details` only when the
      sequence advances, so a re-click after placing more cards pushes the
      freshly-recomputed table. The page renders it into `<pre id="details">`
      (`board.html`), which stays up.
    - **Verified:** new test `test_match_details_broadcast_reaches_client_over_sse`
      asserts the named event + text over `/events`; full suite 94 passed, 1 skipped.
    - **Not verified:** the live Tk→browser round-trip (needs a real paired
      browser; see §3.2). The string shown is the *same* object Tk paints, so
      there is no second source of truth to drift.

### 3.2 Never launched

- [ ] Run the Tk app and *look* at the "Recent clicks" pane and reply button in
      the pairing window. The store methods and the HTTP path are tested, and
      the file parses, but the Tk widgets themselves have never been rendered.
- [ ] Re-pair in a browser after a server restart and confirm the bounce shows
      the stale-token note rather than "Waiting for approval…".

### 3.3 Untested paths

- [ ] `blocked` reason has no test. The other three reasons do. Hard to test
      without a non-loopback peer, which the test harness has no way to fake
      today — see Q3.
- [ ] The reply path is proven only for one client on one connection. Two
      friends clicking in the same window is untested.

---

## 4. Questions

**Q1 — RESOLVED (owner).** The in-memory match table and the reveal task are
Tk-user privileges; the browser gets only the **plain text** shown when the Tk
user clicks "Details", broadcast to paired sessions, staying up, and refreshed
on re-click to reflect the cards on the board *right now* (incremental). This
is closest to reading (a) but with an explicit operator-driven reveal channel
rather than the friend clicking a card. Built and verified — see §3.1.

**Q2 — Should a friend be able to see matches at all?** Some spreads are
genuinely spoiled by revealing which cards match. If so, (a) is not just cheaper
but correct.

**Q3 — Is a non-loopback test peer worth building?** The operator routes are
localhost-only by design, so the `blocked` path and the localhost gate are
currently untestable rather than untested-by-accident.

**Q4 — Is `natural` still wanted in the payload?** The page ignores it. It is
the natural-match ring, which is a *colour* — so under the narrowing it is
probably dead weight, but it is also part of the session-file mirror, so
removing it is a persistence question rather than a cleanup.

---

## 5. Notes

### 5.1 Two bugs that were easy to get wrong

JS `%` **keeps the sign** (`-3 % 4 === -3`); Python's does not (`-3 % 4 == 1`).
The rotation bug was exactly this disagreement between the page and the server.
Any future rotation maths must use `Math.abs()` on the page.

`es.onmessage` fires only for **unnamed** SSE events. Anything sent as
`event: msg` is invisible to it and needs `addEventListener('msg', …)`. An
operator reply would have been silently dropped without this.

### 5.2 Why the transposition fix lives in the view

`board_dict()` mirrors the session-file format, so its ordering is a
persistence contract. The page is now order-independent (it places by explicit
`x`/`y`), which is the more robust place to fix it and survives any future
change to the dict's iteration order.

### 5.3 The match-colour door

Tk composites `MATCH_COLORS[match_count]` borders **into the card image**, while
`/card/<n>.png` serves the bare face from a different cache. Making the colours
truly identical would mean either compositing server-side on every request or
reimplementing the border in CSS and hoping it matches. Out of scope per §1 —
flagging it so it is a decision on record rather than an oversight.

### 5.4 Deliberate behaviour choices

- A rejected `POST /op` is **not** recorded as a click. A denied attempt is not
  a turn, and logging it would show the operator turns that never happened.
- Click log is bounded (`_CLICK_LOG_MAX = 200`) and the Tk pane trims to 200
  lines, so a long session cannot grow either without limit.
- A reply reaches exactly one client, over that client's own stream. Nothing is
  broadcast.
- The stale-token bounce clears the token *and* stops SSE and polling, so a dead
  token is not replayed forever.
- `423` (board closed) still waits rather than bouncing — the board may reopen,
  and that is not the friend's fault.
- The pairing window polls the click log on its existing `after(2000, _tick)`.
  Tk widgets are only ever touched from the Tk thread, never from a web handler.

### 5.5 Walled-garden caveats we are knowingly accepting

- The click log holds friend display names and timestamps in memory. Nothing is
  written to disk by this feature.
- The `_auth_reason` split now tells an unauthenticated caller whether a token
  is *pending*, *denied*, or *unknown*. That is a small disclosure of pairing
  state that a single opaque 401 did not make. Acceptable on a trusted LAN;
  it would not be acceptable if this were ever exposed beyond it.
- Friend tokens are bearer tokens held in `localStorage`.

### 5.6 Pre-existing state in the working tree — NOT from this work
### 5.6 Pre-existing working-tree state — RESOLVED

The deleted `RGTCards/CardList.csv` / `.xlsx` / `~$CardList.xlsx` and
`sessions/last_session.json` flagged here earlier were a **deliberate legacy
retirement**, committed in `2d2f54c` ("P2 split …") — the legacy `RGTList.csv`
edge matrix and `RGTCards/` were retired when the deck moved to in-memory
generation (see `pasyans/gui_data.load_or_generate_card_list`). Not accidental
data loss. The working tree is now clean; nothing outstanding.
### 5.7 How to re-verify

```
make check                              # lint.sh (pyflakes + ruff + ruff format + JS gate) + pytest
python3 -m pytest utils/tests -q        # 122 passed, 1 skipped
python3 utils/check_js.py               # node --check on the web views' inline <script>
```

Both gates run in CI via `lint.sh`. `utils/check_js.py` (view-parity §8) replaces
the old ad-hoc one-liner and self-skips with a warning if `node` isn't installed.
