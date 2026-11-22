# Web Server Plan — REST + minimal HTML GUI

> **Historical / design record.** The web bridge described here is built (Phases
> 0–3 + operator gate, all DONE). This file documents the *design and decisions*;
> it is not a live backlog. Forward-looking web/view work is tracked in
> [`TODO-view-parity.md`](TODO-view-parity.md); the broader refactor/backlog lives
> in [`PLAN-no-aliasing-refactor.md`](PLAN-no-aliasing-refactor.md).

Status: **rev 5 — Web bridge complete (2026-10-28).** Phases 0–3 plus the
operator-session gate, per-friend edit permission, Tk approval dialog, card images
over HTTP, the browser board page, and Polish are all built and green (98 tests
pass, ruff clean). Persistence (D8) was dropped by partner decision; the block list
(D7) is now built (see "Per-friend edit permission" below). See "Build status" below
for what exists and where. Original rev-3 decisions below are unchanged and still
binding.

## Build status (resume point)

All code is in the `pasyans/` package + `pasyans4.py` (Tk app) + `utils/tests/`.
Run tests with `python3 -m pytest utils/tests -q`; lint with `python3 -m ruff check`.

**Phase 0 — model extraction: DONE.** `pasyans/model.py` holds the pure
`BoardModel` (numpy state + mystical RNG, no Tk). `find_matches`/`match_cards`/
`click`/`reset`/`zero` delegate to it from `pasyans4.py`. Tests:
`utils/tests/test_model.py`. (Fixed the stale `test_deck.py` rotation-table scrape
to read `_MP00/_MP10/_MP01/_MP11` from `model.py`.)

**Phase 1 — identity & pairing: DONE.** `pasyans/webserver.py`: `PairingStore`
(thread-safe; `secrets.token_urlsafe(32)` bearer tokens; pending/approved/denied;
plus a session-scoped blocked-IP set). Routes: `GET /` (pairing page), `POST /pair`,
localhost-only `POST /operator/approve|deny|block`, `GET /operator/pending`. A blocked
IP is silently dropped (connection closed, no HTTP response) for the rest of the
process. Server starts only with `--port` (added to `pasyans/cli.py`).

**Phase 2 — board + SSE: DONE.** `GET /board` (board JSON + `version` + `card_defs`
text for i18n) and `GET /events` (SSE pushing `{version}` on change). A monotonic
`version` counter on `BoardModel` is bumped by every mutator.

**Phase 3 — the one op: DONE.** `POST /op {"op":"rotate_ccw","x","y"}` → the only
web mutation; validates op name + cell bounds before calling `model.click` (which
does no bounds-checking).

**Operator-session gate (partner add-on): DONE.** `PairingStore` has a master
`session_open` flag (default **closed**). Data routes return `423 Locked` while
closed, checked *before* approval so nothing leaks. Localhost-only `POST
/operator/open|close`. The interactive (local) user drives this first.

**Per-friend edit permission + Tk dialog (partner add-on): DONE.** Two independent
privileges are granted at approval and kept separate: `Client.allow_edits` (turn an
**occupied** card) and `Client.allow_play` (assign a card to an **empty** slot, drawing
from the deck). `can_edit()` / `can_play()` gate `POST /op` -- the right one is chosen by
the target cell's state in `_handle_op` (empty -> play, occupied -> edit); a friend with
neither is stopped at the route gate (`403`), and `/board` + `/events` still only need
`is_approved`. Tk `open_pairing_dialog()`
(pasyans4.py) lists pending friends with **Allow edits** and **Play Cards** checkboxes + Approve/Deny/Block,
auto-refreshing every 2s. A "☺ Friends" button (column 6) opens it; greyed out
unless `--port` was supplied. **Block** (D7) records the friend's IP in a session-scoped
set; every later request from that IP is silently dropped (connection closed, no HTTP
response) for the rest of the process.

**Card images over HTTP (D11): DONE.** `GET /card/<n>.png?rot=<0-3>` serves a
native-resolution face as PNG. The faces live in the Tk app's lazily-built `images`
cache (written on the Tk main thread); a new `card_png(card, rot)` provider reads it
under `_images_lock`, applies the same CCW `(rot*90)` turn the Tk display uses, and
memoises PNG bytes per `(card, rot)` in `_card_png_cache`. Both lazy-build write
sites assign under the lock. The route is gated like the board (session-open +
approved; read-only friends may watch faces); 404 when a face isn't built yet so the
browser retries on the next SSE tick.

**Browser board page: DONE.** `GET /` is now a single self-contained page
(`pasyans/web/board.html`, read fresh at serve time) driving pairing → waiting → board. It consumes `/board` (state +
`can_edit` flag), `/events` (SSE live refresh), `/card/<n>.png?rot=` (faces), and
`POST /op` (click-to-rotate, only when `can_edit`). Explanatory text comes from
`card_defs` served through `/board` — nothing hard-coded, so i18n stays open (Q19).

**Polish: DONE.** Token transport reconciled with the plan: `_token()` now accepts
`Authorization: Bearer <tok>` first, then `X-Auth-Token`, then `?token=` (the query
path stays because `EventSource`/`<img>` can't set headers). D10 polling fallback
added to the page: if SSE keeps failing it polls `/board` every 4s and upgrades back
to SSE when it recovers.

**Dropped (partner decision):** Persistence (D8) — no peer file; approved friends do
NOT survive a restart (re-pair each session). Only the board's own save/load
(existing app feature) is kept. **Block list (D7) — built:** "Deny" only marks that
client denied (it may re-pair), whereas "Block" records the IP and silently drops every
later request from it for the rest of the process.

**Walled-garden caveats (accepted for trusted-LAN use):** server binds `0.0.0.0` by
default; bearer tokens travel in cleartext (no TLS); the operator boundary is the
loopback interface. Not for untrusted networks.

## Architecture (as decided)

The **Python GUI app stays the app** (D1c, Q18): Tk remains the primary interface
and the process owner. An embedded web server runs **in the same process**, serving
a minimal REST + HTML layer so friends can join the board. Both Tk and web clients
are views onto one `BoardModel`; the model is the single authority. The web layer
is **off unless explicitly enabled** — the server only starts when a port is
supplied on the command line (D12: no default port).

```
pasyans4.py (Tk, mainloop) ──┐
                              ├── BoardModel (pasyans/model.py) ── ops + on_change
pasyans/webserver.py (thread) ┘        ▲
   GET / · POST /pair · GET /board · GET /card/<n>.png · GET /events (SSE) · POST /op
```

## Phase 0 — the refactor (the "almost first step")

Extract **`BoardModel`** (`pasyans/model.py`): board-domain state + ops, zero Tk.

```
state: grid_size, deck_size, seed, card_defs, layout{x,y -> card, rot}, void set
ops:   rotate_ccw(x,y), new_deal(seed), load_session(path), save_session(path)
hooks: on_change(callback); version:int (bumped per change — powers SSE + ETag)
```

- Session schema **frozen as the wire format** (D3): `GET /board` returns exactly
  the `save_session` JSON shape plus `card_defs` text.
- `test_model.py` lands here (D4). Slices: `rotate_ccw` → deal → load/save, each
  green before the next, **many small commits** (D5).
- Voids stay model state for board formatting (Q17): they arrive via deal/load and
  are **visible** to web clients; toggling them stays a Tk-side concern.

## Phase 1 — identity & pairing

1. `GET /` — the page itself (unauthenticated; name entry lives here).
2. `POST /pair {"name"}` → mints `secrets.token_urlsafe(32)`, records **pending**
   (name, IP, first-seen), returns `{id, status:"pending"}`.
3. Operator approval surfaces in **both** places (D6): a localhost-only operator
   page route, and the Tk app (dialog/banner) since Tk is always running.
4. All data endpoints require the token (`Authorization: Bearer`, mirrored in a
   `SameSite=Strict` cookie): missing → `401`, pending/blocked → `403`.
5. **Deny** = reject this request only. **Block** = deny + refuse re-pair from that
   IP (D7). Denied/blocked peers are not persisted; approved peers persist in
   `<wdir>/web_peers.json` and survive restarts (D8).
6. **One session per browser tab** (D9) — tabs are separate "people", like separate
   physical viewers.

**Shared-IP identity (your D7 question):** clients behind one IP (NAT, LAN, same
machine) are distinguished by **session token + display name**, never by IP. IP is
used only for block enforcement. That is exactly why D9 (per-tab sessions) and D13
(multiple sessions per IP) work: the token *is* the identity; the IP is only the
block-list key. Consequence, accepted: blocking an IP blocks everyone behind it.

## Phase 2 — server + minimal HTML (read-only)

| Route | Auth | Purpose |
|---|---|---|
| `GET /` | none | the page (name entry → waiting → board) |
| `POST /pair` | none | name → session id (pending) |
| `GET /board` | token | frozen session-schema JSON + `card_defs` text |
| `GET /card/<n>.png` | token | composed face, **native resolution** (D11), cached by card+rot; CSS scales client-side |
| `GET /events` | token | **SSE** push of `{version}` on change (D10 primary) |

- Stdlib only: `http.server.ThreadingHTTPServer` (D2 — no new deps; 1–2 users).
- Server starts only with `--port <n>` on the CLI (D12); flag absent → no web
  layer, app behaves exactly as today.
- Polling fallback (`ETag`/`If-None-Match` on `/board`) exists only if SSE shows
  problems in practice (D10).
- Explanatory text is served through `/board` (`card_defs`: name/meaning/mean_rev),
  never hard-coded in HTML — keeps **i18n** open (Q19): translation later means
  translating the card-list CSVs, not the page.

## Phase 3 — clicks (one op)

- `POST /op {"op":"rotate_ccw","x":2,"y":1}` → the **only** web mutation (D13):
  click a card = rotate it counter-clockwise. No move, no CW, no void from web.
  (CCW×3 reaches any CW target, so nothing is lost.)
- The board is **collaborative**: every approved session sees and turns the same
  cards; changes fan out over SSE to all clients.
- **No undo, ever** (D14): the board models physical cards — a turn is a turn.
- Voids and the `--debug` panel are operator-only (Q17); web clients see voids but
  cannot toggle them.

## Out of scope (decided)

- Session browser over web (Q16: no).
- Undo/redo journal (D14: no).
- Move/void/CW-rotate from web (D13: no).
- TLS, real authentication, LAN bind (D15: "security by simplicity" — we are not a
  general web server; every caveat in rev 2 stands as **accepted posture**, and any
  future non-localhost bind reopens all of it).

## Suggested order

Phase 0 slices → `test_model.py` → Phase 1 (pairing + Tk/operator approvals) →
Phase 2 (`--port`-gated server, page, SSE) → Phase 3 (`POST /op rotate_ccw`) →
polish (polling fallback if needed, i18n of card text). Phase 0 pays for itself
even if the web layer never ships: it untangles the `global` monster line.

## Decisions (locked)

- **D1** — Tk's fate: **(c) full dual-view Tk + web**; "this is an add-on to the
  existing Python GUI app."
- **D2** — Deps: **no new deps**; "the server is not performance critical … one or
  two people at a time."
- **D3** — Wire format: **yes**, freeze the session schema.
- **D4** — Tests in Phase 0: **yes**.
- **D5** — Many small commits: **yes**.
- **D6** — Approval surface: **(a) operator page**, "and we should keep the Tk app
  for approvals as well."
- **D7** — Block semantics: "Block = deny and don't allow re-pair from that IP."
  (Plus the shared-IP question — answered above: token+name identify, IP blocks.)
- **D8** — Persistence: "Approved persists. Denied/blocked must re-pair."
- **D9** — Session granularity: "Each tab is it's own session, it's like having
  several people who can see the same physical cards."
- **D10** — Push: **SSE first**; "if we have issues we can fall back to polling."
- **D11** — Images: "Dish up the card as is … scaling is done client side."
- **D12** — Port: "no default port, the server is only started if the CLI argument
  is provided."
- **D13** — Click mapping: "Click = rotate CCW only … It's a 'collaborative'
  board."
- **D14** — Undo: "No undo. We are modeling a physical set of cards."
- **D15** — Security: "Security by Simplicity … not a full Web Server … not going
  to worry about any of that for the time being."
- **Q16** — Session browser: **no**.
- **Q17** — Voids/debug: "Voids are needed for formatting, but the debug panel is
  operator only."
- **Q18** — Positioning: "We are a Python GUI app. We just want to let friends
  'join'."
- **Q19** — i18n: **"Let's i18n"** — text served via `/board`, translations land in
  the card-list CSVs later.
