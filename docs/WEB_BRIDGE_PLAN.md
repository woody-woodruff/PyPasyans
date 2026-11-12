# Web Server Plan — REST + minimal HTML GUI (server-first)

Status: **DRAFT rev 2 — architecture inverted per partner direction (2026-10-28).**
The Python side **is the web server**; browsers are first-class clients. Rev 1
assumed the Tk app was the authority with a server bolted on — that assumption is
dead. Nothing here is decided; every ⚠ solicits direction.

## Goals (revised)

1. Run the engine as a **local web server** (`pasyans/webserver.py`).
2. A **minimal RESTful interface**: a handful of JSON endpoints, session-token-gated.
3. **Just-enough HTML GUI**: one served page — card faces + explanatory text,
   clickable. No framework, no build step, no CDN.
4. Refactor-first still holds: the `BoardModel` is the server-side authority.
5. Tk's role is now **an open question**, not a given (D1).

## Current state (verified, 2026-10-28)

- **Board state is module globals in `pasyans-4.py`**, mutated through a ~70-name
  `global` declaration in `main()`: `card_list`, `spread`, `rots`, `org_rots`,
  `void_cells`, `card_defs`, `card_images`, `mystic_seed`, plus all Tk widgets.
- **A serialization boundary already exists**: `save_session()` / `load_session()`
  (~lines 1078/1123) read/write JSON:
  ```json
  {"saved_at": "...", "stamp": "...", "grid_size": 5, "deck_size": 25,
   "card_list": [[-1, -34, -45, 44], ...],
   "board": [{"x": 0, "y": 0, "card": 12, "rot": 0}, ...]}
  ```
  This is the natural `/board` payload — sessions on disk and the wire format stay
  the same shape.
- **Explanatory text** lives in `card_defs` (from the card-list CSVs): `name`,
  `meaning`, `mean_rev` per card.
- **Rendering**: Pillow compositors in `pasyans/deck.py` (`WedgeCompositor`,
  `ImageCompositor`) already produce card faces without Tk — the server can reuse
  them directly.
- **Deps today**: numpy + Pillow only. ⚠ **D2: keep it that way?** Recommendation:
  stdlib `http.server.ThreadingHTTPServer` — no new deps for a handful of endpoints.

## Phase 0 — the refactor (the "almost first step")

Extract **`BoardModel`** (`pasyans/model.py`): board-domain state + ops, zero Tk:

```
state: grid_size, deck_size, seed, card_defs, layout{x,y -> card, rot}, void set
ops:   rotate(x,y,dir), move(card,from,to), void(x,y)/unvoid, new_deal(seed),
       load_session(path), save_session(path)
hooks: on_change(callback)   # every op fires exactly one change event
       version: int          # bumped per change — powers ETag/SSE
```

- The model is now **the** authority (rev 1 had it shared between Tk and web; now
  the server owns it and everything else is a view).
- `save_session`/`load_session` move onto the model; disk schema frozen.
  ⚠ **D3: OK to freeze the session schema as the wire format?**
- Acceptance: a headless script drives the model with no Tk imported;
  `test_model.py` covers every op. ⚠ **D4: agree tests land in Phase 0?**
- Slices: `rotate` → `move` → `void` → deal/load, each green before the next.
  ⚠ **D5: many small commits over big-bang?**

## Phase 1 — identity & pairing

No reads, no ops until a client is known and approved.

1. `GET /` → the page itself (unauthenticated; it's where the name gets entered).
2. `POST /pair {"name": "..."}` → mints `secrets.token_urlsafe(32)`, records
   **pending** (name, IP, first-seen), returns `{id, status:"pending"}`.
3. The operator **approves / denies / blocks** the request. ⚠ **D6: where does the
   prompt surface now that Tk may not be running?** Options: (a) a localhost-only
   operator page listing pending peers with buttons, (b) a console `y/N` on the
   server's stdout, (c) the Tk console if kept. Recommendation: (a) — it costs one
   extra HTML route and works headless.
4. All data endpoints require the ID (`Authorization: Bearer <id>`, mirrored in a
   `SameSite=Strict` cookie): missing → `401`, pending/blocked → `403`.
5. **Deny** = reject this request only; **Block** = remember name (and IP where
   meaningful), silently `403` future pairs. ⚠ **D7: right semantics?**
6. Peers persist in `<wdir>/web_peers.json`. ⚠ **D8: persist across runs or
   re-pair every launch?** ⚠ **D9: one session per tab, or per name?**

## Phase 2 — the server + minimal HTML (read-only)

| Route | Auth | Purpose |
|---|---|---|
| `GET /` | none | the HTML page (name entry → waiting → board) |
| `POST /pair` | none | name → session id (pending) |
| `GET /board` | id | board JSON + `card_defs` text (the session-schema payload) |
| `GET /card/<n>.png` | id | composed face (Pillow render, cached by card+rot) |
| `GET /events` | id | SSE push of `{version}` on change — optional |

- **Push vs poll**: ⚠ **D10: SSE, or plain `ETag`/`If-None-Match` polling of
  `/board`?** For "just enough", polling every ~2 s with an ETag is fewer moving
  parts; SSE is nicer live feel. Recommendation: start with ETag polling, add SSE
  only if it feels sluggish.
- **HTML GUI**: one file (`pasyans/web/index.html` + tiny `app.js`), grid of
  `<img>` faces, side panel with name/meaning/mean_rev of the selected card.
  ⚠ **D11: full-res faces or thumbnails?** Recommendation: ~400 px thumbnails for
  the grid, full-res on demand.
- Server binds `127.0.0.1` on a fixed default port with `--port`.
  ⚠ **D12: default port? (proposing 8765.)**

## Phase 3 — clicks (REST ops)

- `POST /op {"op": "rotate"|"move"|"void"|"undo", ...}` → applied through the same
  model ops, returns the updated board; push/poll delivers it to other clients.
- Click mapping: click = rotate CW, shift-click = CCW, drag = move, right-click =
  void — mirroring the old Tk bindings. ⚠ **D13: confirm; mobile tap/long-press
  variants?**
- Undo journal on the model. ⚠ **D14: shared across clients? (recommendation: yes,
  it is one shared board.)**

## Tk's fate (was the authority; now optional)

⚠ **D1: pick one** — (a) drop Tk for web use; the server is the app. (b) keep Tk as
an **operator console** (pairing approvals, debug panel, session browser) sharing
the model in-process. (c) full dual-view Tk + web. Recommendation: (b) — the wizard
already supervises subprocesses, and an operator console keeps the human prompts
native, but nothing in the web path may depend on Tk existing.

## Security (walled garden — stated, not solved)

- Localhost bind, no TLS, no real auth: the bearer token is unguessable but travels
  over plain HTTP; any local process can read `web_peers.json` and mint approved
  IDs. On `127.0.0.1` every peer shares one IP, so IP-blocking is cosmetic until a
  LAN bind. `SameSite=Strict` cookies + no CORS are deliberate minimal shields
  against drive-by `POST /op` from other local pages. All of this is knowingly
  ignored inside the walled garden; any non-localhost bind reopens every item.
- ⚠ **D15: localhost-only acceptable for v1?**

## Open questions

- **Q16**: session browser (list/save/load `sessions/*.json`) over web in v1?
- **Q17**: void-cells / `--debug` panel exposed to web clients or operator-only?
- **Q18**: wizard auto-approves an engine it launched itself, or human always?
- **Q19**: i18n of the explanatory text later, or English-only for now?

## Suggested order

Phase 0 slices → `test_model.py` → Phase 1 (pairing + operator approval surface) →
Phase 2 (read-only page + ETag polling) → Phase 3 (`POST /op`) → polish (SSE, undo,
session browser). Phase 0 pays for itself even if the web layer never ships: it
untangles the `global` monster line.
