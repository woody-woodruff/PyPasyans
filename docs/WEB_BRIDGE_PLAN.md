# Web Bridge Plan — push the board, accept clicks

Status: **DRAFT FOR REVIEW — nothing here is decided.** Every ⚠ is a decision I need
from you. Refactor-first is assumed per your direction; the web layer rides on top of
it rather than around the current globals.

## Goals

1. **Push**: stream the board state + explanatory text (card names, meanings,
   reversed meanings) to web clients, live.
2. **Pull/push-back**: web clients can click cards — rotate, move, void — and the
   Tk GUI updates in lockstep.
3. Refactor comes **first**: the board becomes a Tk-independent model; Tk and web
   are both just views onto it.

## Current state (verified, 2026-10-28)

- **Board state is module globals in `pasyans-4.py`**, mutated through a ~70-name
  `global` declaration in `main()`: `card_list`, `spread`, `rots`, `org_rots`,
  `void_cells`, `card_defs`, `card_images`, `mystic_seed`, plus all Tk widgets.
- **A serialization boundary already exists**: `save_session()` / `load_session()`
  (lines ~1078/1123) write/read JSON shaped like:
  ```json
  {"saved_at": "...", "stamp": "...", "grid_size": 5, "deck_size": 25,
   "card_list": [[-1, -34, -45, 44], ...],
   "board": [{"x": 0, "y": 0, "card": 12, "rot": 0}, ...]}
  ```
  This is the natural wire format — the web push payload is essentially
  `board + card_defs`, and the session schema is already its subset.
- **Explanatory text** lives in `card_defs` (from the card-list CSVs):
  `name`, `meaning`, `mean_rev` per card.
- **Rendering**: Tkinter canvas; drawing is inline in `main()`/callbacks — there are
  no `draw_board()`/`render()` functions to call (grep-verified). This is the single
  biggest refactor target.
- **Precedent for process separation**: `pasyans-wizard.py` already launches the
  engine as a subprocess with `--wdir`/`--seed` and watches files. A web server can
  use the same pattern.
- **Deps today**: numpy + Pillow only. The web layer should stay stdlib-first
  (`http.server` + SSE) unless you say otherwise. ⚠ **D1: dependency policy** —
  stdlib-only, or may we add FastAPI/uvicorn (or `websockets`) for comfort?

## Phase 0 — the refactor (this is the "almost first step")

Extract a **`BoardModel`** (proposed home: `pasyans/model.py`) holding only
board-domain state and operations, zero Tk imports:

```
state: grid_size, deck_size, seed, card_defs, layout{x,y -> card, rot}, void set
ops:   rotate(x,y,dir), move(card,from,to), void(x,y)/unvoid, new_deal(seed),
       load_session(path), save_session(path)
hooks: on_change(callback)  # every op fires exactly one change event
```

- Every existing GUI mouse binding becomes a thin call into a model op; the canvas
  becomes a subscriber that redraws on `on_change`.
- `save_session`/`load_session` move onto the model (same JSON schema — sessions on
  disk stay compatible; ⚠ **D2: OK to keep the schema frozen as the wire format?**).
- Acceptance test: GUI behaves identically, and a headless script can drive the
  model with no Tk imported.
- Risk note: the `global`-state surgery touches the whole 1,800-line GUI file. We do
  it in slices (first `rotate`, then `move`, then `void`, then deal/load), each slice
  green before the next. ⚠ **D3: OK with many small commits over a big-bang rewrite?**

## Phase 1 — identity & pairing (the initial step)

No push, no ops, no reads until a client is known and approved.

**Flow**
1. Client opens `GET /` → page asks for a display name (only the page itself is
   unauthenticated — it's where the name gets entered).
2. `POST /pair {"name": "..."}` → server mints a session ID
   (`secrets.token_urlsafe(32)`, stdlib), records the request as **pending**
   (name, IP, first-seen), and returns `425 Too Early`-style "awaiting approval".
3. The Tk app surfaces the request: a queue panel listing **name · IP ·
   first-seen** with **Approve / Deny / Block** buttons; multiple pending requests
   queue up. ⚠ **D13: modal dialog or non-modal status-bar queue?**
4. Every subsequent transaction — `GET /events` (SSE) and `POST /op` — must carry
   the session ID (`Authorization: Bearer <id>`, mirrored in a cookie for the page).
   Missing → `401`; pending or blocked → `403`; approved → served.
5. **Deny vs Block**: deny rejects this request only (the client may re-pair and
   prompt again); block remembers the name (and IP where meaningful) and silently
   `403`s future pair attempts. ⚠ **D11: right semantics?**

**Storage** — `<wdir>/web_peers.json`:
`{"approved": [{id, name, ip, first_seen, last_seen}], "blocked": [{name, ip}]}`.
⚠ **D10: persist approved peers across runs, or re-pair every launch?**

**Honest caveats (walled garden — stated, not solved)**
- On `127.0.0.1` **every peer shares one IP**, so "block the IP" is cosmetic
  locally; it only becomes meaningful if we ever bind LAN (ties to D9). Local
  blocking keys on the session ID / cookie, and a client that clears cookies can
  re-pair under a new name.
- This is a **consent gate, not authentication**: any local process can also just
  read `web_peers.json` and mint itself an approved ID. We are knowingly ignoring
  that inside the walled garden; outside it, this whole layer needs real auth.
- ⚠ **D12: one session per browser tab, or one per display name (tabs share)?**
- ⚠ **D14: should the wizard auto-approve an engine it launched itself
  (subprocess supervision), or does the human always approve?**

## Phase 2 — read-only web push

- A daemon thread runs `http.server` (or chosen stack) on **127.0.0.1 only**
  (walled-garden assumption; see Security).
- `GET /` → tiny page: board grid + per-card text panel.
- `GET /events` → **SSE** stream; each model `on_change` pushes a
  `board` JSON event (schema above + `card_defs` text). SSE over websockets:
  one-way push needs no upgrade, survives proxies, stdlib-only. ⚠ **D4: SSE vs
  websockets?**
- `GET /card/<n>.png` → the composed card image (Pillow render, cached).
  ⚠ **D5: serve full-res composed faces, or thumbnails?**
- The Tk app remains the **authority**; web clients are mirrors. ⚠ **D6: is
  multi-author (two browsers editing) ever a requirement? If yes we need
  last-write-wins or an op-log — say so now, it changes Phase 0's op design.**

## Phase 3 — clicks back (web → board)

- `POST /op` with `{"op":"rotate","x":2,"y":1,"dir":1}` etc. → applied through the
  **same model ops** the GUI uses, so Tk redraw happens via the same `on_change`
  subscriber. No special web code path.
- Web client UX: click card = rotate CW, shift-click = CCW, drag = move, right-click
  = void — mirroring the Tk bindings. ⚠ **D7: confirm the click→op mapping, and
  whether mobile needs tap/long-press variants.**
- Undo: model keeps an op journal; `POST /op {"op":"undo"}`. ⚠ **D8: undo/redo
  wanted for web clients? Should the Tk GUI's undo share the same journal?**

## Security (walled garden — stated, not solved)

- Bind `127.0.0.1`; no auth, no TLS, no origin checks. Fine for local use; **any
  local process or browser page on this machine can drive the board** (CSRF-style
  click injection from any webpage via POST — we'd be ignoring same-origin
  protections deliberately). If we ever bind non-localhost, this plan is
  insufficient and we need tokens + CORS + TLS. ⚠ **D9: localhost-only
  acceptable?**

## Open questions beyond the ⚠s

- **Q10**: Should the web server be always-on, `--web` flag, or a wizard checkbox
  (the wizard already does subprocess supervision)?
- **Q11**: Session browser over web (list/save/load `sessions/*.json`) in scope?
- **Q12**: The void-cells feature and `--debug` panel — exposed to web clients, or
  Tk-only?
- **Q13**: Performance: full canvas re-render per change is simplest; per-cell patch
  events later if needed. OK to start simple?
- **Q14**: Tests — model ops are trivially unit-testable headless; add a
  `test_model.py` in Phase 0? (I'd say yes, strongly.)

## Suggested order

Phase 0 slices → `test_model.py` → Phase 1 (identity & pairing gate) → Phase 2
(SSE read-only push) → Phase 3 (POST /op) → polish (undo, session browser).
Phase 0 is valuable even if the web layer never ships: it untangles the
`global` monster line.
