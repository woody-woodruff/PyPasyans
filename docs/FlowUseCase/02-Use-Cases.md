# 02 — Use-Case Catalog

**Document ID:** PYP-FC-002  
**Version:** 1.1  
**Status:** Current

---

## Use-Case Summary

| ID | Name | Primary Actor | Modules |
|----|------|---------------|---------|
| UC-001 | Launch Application | Operator | `[CLI]` `[CFG]` `[GUI]` |
| UC-002 | Generate Deck | System | `[DECK]` `[MODEL]` |
| UC-003 | Play Divination Session | Operator | `[GUI]` `[MODEL]` |
| UC-004 | Reset Board | Operator | `[GUI]` `[MODEL]` |
| UC-005 | Start Web Bridge | Operator | `[WEB]` `[GUI]` |
| UC-006 | Request Pairing | Remote Viewer | `[WEB]` |
| UC-007 | Approve Pairing Request | Operator | `[DLG]` `[WEB]` |
| UC-008 | Deny Pairing Request | Operator | `[DLG]` `[WEB]` |
| UC-009 | Block Device | Operator | `[DLG]` `[WEB]` |
| UC-010 | View Live Board (Remote) | Remote Viewer | `[WEB]` `[VIEW]` |
| UC-011 | Click Card (Remote) | Remote Viewer | `[WEB]` `[MODEL]` |
| UC-012 | Open / Close Board to Viewers | Operator | `[DLG]` `[WEB]` |
| UC-013 | Configure Application | Operator | `[CFG]` `[CLI]` |
| UC-014 | Run Self-Test | Operator | `[GUI]` `[MODEL]` |
| UC-015 | Dump Card Data | Operator | `[GUI]` `[DECK]` |
| UC-016 | Author Card Set | Card-Set Author | `[SET]` `[WIZ]` |
| UC-017 | Write Structured Log | System | `[LOG]` |
| UC-018 | Serve Card Art (PNG) | Remote Viewer | `[WEB]` `[VIEW]` |
| UC-019 | Quit Application | Operator | `[GUI]` |
| UC-019 | Manage Card Backs | Operator | `[CLI]` `[BACKS]` |
| UC-020 | Save / Load Session | Operator | `[GUI]` `[MODEL]` |
---

## UC-001 — Launch Application

| Field | Value |
|-------|-------|
| **ID** | UC-001 |
| **Primary Actor** | Operator |
| **Modules** | `[CLI]` `[CFG]` `[GUI]` |
| **Precondition** | Source image directory exists and contains numbered card images. Python 3.12+ with Pillow and numpy installed. |
| **Postcondition** | Tkinter window is open with a freshly dealt board. Web bridge is running if `--port` was supplied. |

### Main Flow

1. Operator invokes `python3 pasyans4.py --sources <dir> [--seed N] [--port P]`.
2. `[CLI]` parses command-line arguments into an `argparse.Namespace`.
3. `[CFG]` resolves configuration:
   - If `--config` is given, load that TOML file.
   - Otherwise, discover `pasyans.toml` in the current working directory.
   - Merge config values under explicit CLI flags (CLI wins).
4. `[GUI]` initialises Tkinter root window and colour constants.
5. `[DECK]` `CardDataGenerator` generates the card-edge matrix from the source directory.
6. `[MODEL]` `BoardModel` is instantiated with the generated deck and grid dimensions.
7. `[GUI]` renders the board: composites each card face via `WedgeCompositor`, places them on the canvas.
8. If `--port` is set, `[WEB]` starts `ThreadingHTTPServer` on `127.0.0.1:<port>`.
9. System displays the loading indicator, then reveals the board.

### Alternate Flows

- **A1 — No source directory:** `[CLI]` exits with an error message before any GUI is created.
- **A2 — Invalid seed:** `[CLI]` rejects non-integer `--seed` with an argparse error.
- **A3 — Config file not found:** `[CFG]` logs a warning and proceeds with built-in defaults.
- **A4 — Port already in use:** `[WEB]` raises `OSError`; `[GUI]` shows an error dialog and exits.
- **A5 — `--dry-run`:** Steps 5–9 are skipped; `[CLI]` prints the resolved configuration and exits 0.

---

## UC-002 — Generate Deck

| Field | Value |
|-------|-------|
| **ID** | UC-002 |
| **Primary Actor** | System (triggered by UC-001 or UC-004) |
| **Modules** | `[DECK]` `[MODEL]` |
| **Precondition** | Source image directory is valid and readable. |
| **Postcondition** | `BoardModel` holds a fully populated card-edge matrix and a shuffled board layout. |

### Main Flow

1. `CardDataGenerator.__init__` receives `source_dir`, `card_size`, `seed`.
2. `CardDataGenerator.generate()` is called.
3. If `match_once` mode is active, `_generate_match_once()` produces a deck where each card appears exactly once (no duplicates).
4. Otherwise, the standard generator produces a deck with potential duplicate faces.
5. The RNG is seeded from `seed` (or OS entropy if `seed` is `None`).
6. Edge values are assigned to each card position in the matrix.
7. `BoardModel` receives the matrix and initialises its numpy state arrays.
8. `BoardModel.find_matches()` pre-computes the match map for the initial layout.

### Alternate Flows

- **A1 — Empty source directory:** `CardDataGenerator` raises `FileNotFoundError`.
- **A2 — Insufficient source images:** Generator raises `ValueError` with a count of available vs. required images.

---

## UC-003 — Play Divination Session

| Field | Value |
|-------|-------|
| **ID** | UC-003 |
| **Primary Actor** | Operator |
| **Modules** | `[GUI]` `[MODEL]` |
| **Precondition** | Board is dealt and visible (UC-001 complete). |
| **Postcondition** | Cards are matched and removed; board state reflects all operator interactions. |

### Main Flow

1. Operator clicks a card on the Tkinter canvas.
2. `[GUI]` translates the canvas coordinates to a board cell `(x, y)`.
3. `[MODEL]` `BoardModel.click(x, y)` is called.
4. `[MODEL]` returns a `ClickResult` NamedTuple:
   - `matched: bool` — whether this click completed a pair.
   - `card_id: int` — the card identity at that cell.
   - `rot: int` — the card's current rotation state.
5. `[GUI]` updates the visual state: highlights the selection, animates the match, or rotates the card.
6. If `matched` is `True`, `[MODEL]` `match_cards()` removes both cards from the active board.
7. `[GUI]` updates the status bar (cards remaining, match count).
8. Steps 1–7 repeat until the board is exhausted or the operator resets.

### Alternate Flows

- **A1 — Click on empty cell:** `[MODEL]` returns `ClickResult(matched=False, card_id=-1)`; `[GUI]` ignores the click.
- **A2 — Click on already-matched cell:** `[MODEL]` returns `matched=False`; `[GUI]` shows no visual change.
- **A3 — Rotation click (right-click):** `[GUI]` calls `show_card_rot(x, y, r)` to rotate the card 90° without triggering a match check.

---

## UC-004 — Reset Board

| Field | Value |
|-------|-------|
| **ID** | UC-004 |
| **Primary Actor** | Operator |
| **Modules** | `[GUI]` `[MODEL]` `[DECK]` |
| **Precondition** | A board is currently displayed. |
| **Postcondition** | A new deck is generated and dealt; all previous match state is cleared. |

### Main Flow

1. Operator clicks the **Reset** button in the Tkinter toolbar.
2. `[GUI]` calls `reset_cards()`.
3. `[MODEL]` `BoardModel.reset()` clears all numpy state arrays.
4. `[DECK]` `CardDataGenerator.generate()` produces a fresh deck (new RNG draw unless `--seed` is fixed).
5. `[MODEL]` `BoardModel.find_matches()` recomputes the match map.
6. `[GUI]` re-renders all card faces on the canvas.
7. `[GUI]` resets the status bar counters.

### Alternate Flows

- **A1 — Fixed seed:** If `--seed` was given at launch, the reset produces the identical deal (reproducible mode).

---

## UC-005 — Start Web Bridge

| Field | Value |
|-------|-------|
| **ID** | UC-005 |
| **Primary Actor** | Operator |
| **Modules** | `[WEB]` `[GUI]` |
| **Precondition** | Application is running (UC-001 complete). `--port` was supplied at launch. |
| **Postcondition** | `ThreadingHTTPServer` is listening on `127.0.0.1:<port>`. The operator panel is accessible. |

### Main Flow

1. During UC-001 startup, `[GUI]` detects `args.port is not None`.
2. `[WEB]` `WebServer.__init__` is called with the `BoardModel` reference and a `WebviewProvider`.
3. `[WEB]` binds `ThreadingHTTPServer` to `127.0.0.1:<port>`.
4. `[WEB]` starts the server in a daemon thread.
5. `[GUI]` updates the status bar to show the web bridge URL.
6. The operator panel is available at `http://127.0.0.1:<port>/operator/pending`.

### Alternate Flows

- **A1 — Port in use:** `OSError` is raised; `[GUI]` shows an error dialog; the application continues without the web bridge.

---

## UC-006 — Request Pairing

| Field | Value |
|-------|-------|
| **ID** | UC-006 |
| **Actor** | Friend (remote) |
| **Preconditions** | Board session is open |
| **Postconditions** | Friend has a token; request waits for operator approval |

**Main Flow:**
1. Friend opens the board URL on their device.
2. The page POSTs `/pair` with their chosen display name.
3. The server parks the request as `pending` and returns `{id, status:
   "pending"}`; the browser stores the id as its token.
4. The page polls `GET /board`; while pending it gets 401 and shows a
   "waiting for approval" screen.
5. The operator sees the request in the pairing wizard (Tk dialog, or
   `GET /operator/pending` from localhost) and approves it with
   rights (§ UC-007).
6. The next poll returns the board payload; the page renders it and
   opens the SSE stream.

**Alternative Flows:**
- **3a. Session closed:** Server returns 423; the page shows "the board
  is closed right now."
- **5a. Denied:** Polls return 401 with `reason: "denied"`; the page
  drops the token and returns to the request screen — asking again
  files a fresh pending request under a new token.
- **5b. Operator reply:** `POST /operator/reply` queues `{text}` for that
  session; it arrives as an SSE `msg` event once the browser is approved
  and connected.

**Business Rules:**
- BR-009: Pairing requires explicit operator approval

## UC-007 — Approve Pairing Request

| Field | Value |
|-------|-------|
| **ID** | UC-007 |
| **Actor** | Operator (local) |
| **Preconditions** | A pending request exists |
| **Postconditions** | Friend is approved with per-session rights |

**Main Flow:**
1. Operator opens the pairing wizard on the host machine.
2. The wizard lists pending requests (`GET /operator/pending`).
3. Operator sets per-request rights: `allow_play`, `allow_edits`.
4. Operator taps Approve; the wizard POSTs `/operator/approve`.
5. The session becomes `approved` with those rights; the friend's next
   `/board` poll succeeds and the live view starts.

**Business Rules:**
- BR-010: Per-request rights (canPlay, canEdit)
- Operator routes are localhost-only; no token involved.

## UC-008 — Deny Pairing Request

| Field | Value |
|-------|-------|
| **ID** | UC-008 |
| **Primary Actor** | Operator |
| **Modules** | `[DLG]` `[WEB]` |
| **Precondition** | At least one pending pairing request exists. |
| **Postcondition** | The request is removed from the queue. The device may request again. |

### Main Flow

1. Operator opens the **Pairing Manager** dialog.
2. Operator selects a request and clicks **Deny**.
3. `[DLG]` calls `POST /operator/deny` with the request ID.
4. `[WEB]` removes the request from the pending queue.
5. `[WEB]` pushes an SSE `denied` event to the viewer.
6. Viewer's browser shows "Request denied."

---

## UC-009 — Block Device

| Field | Value |
|-------|-------|
| **ID** | UC-009 |
| **Primary Actor** | Operator |
| **Modules** | `[DLG]` `[WEB]` |
| **Precondition** | A device has previously paired or requested pairing. |
| **Postcondition** | The device is in the blocked set. All future requests from it are rejected with `403`. |

### Main Flow

1. Operator opens the **Pairing Manager** dialog.
2. Operator selects a paired or pending device and clicks **Block**.
3. `[DLG]` calls `POST /operator/block` with the device ID.
4. `[WEB]` adds the device ID to the blocked set.
5. `[WEB]` removes the device from the approved-pair list if present.
6. `[WEB]` pushes an SSE `blocked` event to the device's open connection.
7. All future `POST /pair` requests from this device return `403` immediately.

---

## UC-010 — View Live Board (Friend)

| Field | Value |
|-------|-------|
| **ID** | UC-010 |
| **Actor** | Friend (remote) |
| **Preconditions** | Approved session with a valid token |
| **Postconditions** | Friend sees current board state, kept current |

**Main Flow:**
1. Friend's page fetches `GET /board` (full payload) and renders it.
2. The page opens `GET /events` (SSE).
3. The server sends the full board payload as the first frame.
4. Whenever the app finishes a mutation (local or browser click), the
   change signal wakes the watcher and the **whole payload** is pushed as
   a `data:` frame; the page re-renders directly from it.
5. Card faces arrive as `/card/<id>.png`, promised by `img: true` on
   cells in the same frame.

**Alternative Flows:**
- **2a. SSE fails:** The page falls back to polling `GET /board` every
  4 s.
- **4a. Idle link:** A `: keep-alive` comment is sent every
  `SSE_WAIT_SECONDS` (10 s) to hold the connection open.
- **4b. Board closed:** Subsequent requests return 423; the page shows
  the closed-board message.

**Business Rules:**
- BR-012: Push-based updates (SSE); no version-polling round-trips

## UC-011 — Play Card (Friend)

| Field | Value |
|-------|-------|
| **ID** | UC-011 |
| **Actor** | Friend (remote) |
| **Preconditions** | Approved session with `can_play` |
| **Postconditions** | Card assigned and rotated; all views updated |

**Main Flow:**
1. Friend clicks an empty slot; the page POSTs `/op` with the cell
   coordinates.
2. The server gates on rights, enqueues the click, and acks
   `{ok, queued}` immediately — the browser is done.
3. The Tk thread drains the queue and plays the click through the same
   `click_card` path as a local click (assign, rotate, composite the
   face, repaint).
4. On completion the app signals the change; every connected browser
   receives the full board payload over SSE, graphic included.

**Alternative Flows:**
- **2a. No `can_play` (or slot occupied without `can_edit`):** 403; the
  page leaves the board as-is.
- **2b. Session closed:** 423.
- **Blocked IP:** every request from a blocked address has its
  connection closed before routing (no response at all); `/pair` from a
  blocked address reports `reason: "blocked"`.

**Business Rules:**
- BR-013: One event loop — browser clicks are handled exactly like
  local clicks, never applied by the web server

## UC-012 — Open / Close Board to Viewers

| Field | Value |
|-------|-------|
| **ID** | UC-012 |
| **Primary Actor** | Operator |
| **Modules** | `[DLG]` `[WEB]` |
| **Precondition** | Web bridge is running. |
| **Postcondition** | Pairing window toggled; closed board rejects requests. |

### Main Flow

1. Operator opens the pairing wizard (`[DLG]`).
2. The wizard shows the share link (`http://<host>.local:<port>`) and
   lists requests.
3. Approving a request opens the session (`store.open_session()`);
   closing is `POST /operator/close` (localhost) →
   `store.close_session()`.
4. While closed, `/pair` returns 423 and approved sessions'
   `/board`/`/events`/`/op` return 423; browsers show "the board is
   closed right now."

### Alternative Flows

- **4a. Re-open:** pending and approved tokens work again on the next
  poll; no re-pairing needed.

### Business Rules

- BR-015: Operator controls board visibility.

## UC-013 — Configure Application

| Field | Value |
|-------|-------|
| **ID** | UC-013 |
| **Primary Actor** | Operator |
| **Modules** | `[CFG]` `[CLI]` |
| **Precondition** | None. |
| **Postcondition** | Resolved configuration is applied to the engine. |

### Main Flow

1. Operator creates or edits `pasyans.toml` in the project root (or passes `--config <path>`).
2. On next launch, `[CFG]` `load_config()` reads the TOML file.
3. `[CFG]` `apply_config()` merges config values into the `argparse.Namespace`:
   - Config values fill in defaults only where the CLI flag was not explicitly set.
   - Explicit CLI flags always win over config values.
4. `[CFG]` reports unknown keys as warnings (never silently ignored).

### Alternate Flows

- **A1 — No config file:** `[CFG]` returns the built-in defaults unchanged.
- **A2 — Malformed TOML:** `[CFG]` raises `tomllib.TOMLDecodeError`; `[GUI]` shows an error and exits.

---

## UC-014 — Run Self-Test

| Field | Value |
|-------|-------|
| **ID** | UC-014 |
| **Primary Actor** | Operator |
| **Modules** | `[GUI]` `[MODEL]` |
| **Precondition** | Application is running. |
| **Postcondition** | Diagnostic results are printed to stdout; exit code reflects pass/fail. |

### Main Flow

1. Operator launches with `--self-test`.
2. `[GUI]` `app.run_self_test()` runs a scripted sequence of board interactions.
3. Each interaction is validated against expected `ClickResult` values.
4. Results are printed to stdout.
5. Process exits with code 0 (all pass) or 1 (any failure).

---

## UC-015 — Dump Card Data

| Field | Value |
|-------|-------|
| **ID** | UC-015 |
| **Primary Actor** | Operator |
| **Modules** | `[GUI]` `[DECK]` |
| **Precondition** | Application is running with a valid source directory. |
| **Postcondition** | Card data is printed to stdout; no GUI window is opened. |

### Main Flow

1. Operator launches with `--dump-cards`.
2. `[DECK]` `CardDataGenerator.generate()` produces the full edge matrix.
3. `[GUI]` prints the matrix to stdout in a human-readable format.
4. Process exits without opening a Tkinter window.

---

## UC-016 — Author Card Set

| Field | Value |
|-------|-------|
| **ID** | UC-016 |
| **Primary Actor** | Card-Set Author |
| **Modules** | `[SET]` `[WIZ]` |
| **Precondition** | Raw source artwork images exist on disk. |
| **Postcondition** | A valid `--sources` directory is produced, ready for use by UC-001. |

### Main Flow

1. Author runs `python3 utils/make_set.py` (or the wizard `pasyans-wizard.py`).
2. `[SET]` `make_set` ingests raw artwork, applies the wedge compositor geometry, and writes numbered output images.
3. `[SET]` `compose_set` validates the output: checks image count, naming convention, and dimensions.
4. Author inspects the output directory and confirms it is ready for `--sources`.

### Alternate Flows

- **A1 — Insufficient source images:** `[SET]` reports the shortfall and exits non-zero.
- **A2 — Wizard mode:** `[WIZ]` `pasyans-wizard.py` provides a guided Tkinter form for authors who prefer not to use the CLI.

---

## UC-017 — Write Structured Log

| Field | Value |
|-------|-------|
| **ID** | UC-017 |
| **Primary Actor** | System |
| **Modules** | `[LOG]` |
| **Precondition** | `--log <path>` was supplied at launch. |
| **Postcondition** | A JSONL file at `<path>` contains one JSON object per logged event. |

### Main Flow

1. On startup, `[LOG]` `setup_logging()` opens the log file in append mode.
2. Throughout the session, `[LOG]` `log_event()` writes structured records:
   - `ts` — ISO-8601 timestamp
   - `event` — event name (e.g. `"click"`, `"match"`, `"pair_approve"`)
   - `data` — event-specific payload dict
3. On shutdown, the file handle is closed.

---

## UC-018 — Serve Card Art (PNG)

| Field | Value |
|-------|-------|
| **ID** | UC-018 |
| **Primary Actor** | Remote Viewer |
| **Modules** | `[WEB]` `[VIEW]` |
| **Precondition** | Viewer is approved. Board is open. |
| **Postcondition** | A PNG image of the requested card face is returned. |

### Main Flow

1. Viewer's browser requests `GET /card/<stem>.png`.
2. `[WEB]` parses the stem to a card ID.
3. `[VIEW]` `WebviewProvider.face_png(card_id)` returns the cached PIL image bytes.
4. `[WEB]` responds with `Content-Type: image/png` and the image bytes.

### Alternate Flows

- **A1 — Unknown card ID:** `[WEB]` returns `404 Not Found`.
- **A2 — Image not yet cached:** `[VIEW]` composites the face on demand and caches it.

---

## UC-019 — Quit Application

| Field | Value |
|-------|-------|
| **ID** | UC-019 |
| **Primary Actor** | Operator |
| **Modules** | `[GUI]` `[WEB]` |
| **Precondition** | Application is running. |
| **Postcondition** | All resources are released; process exits cleanly. |

### Main Flow

1. Operator clicks the **Quit** button or closes the Tkinter window.
2. `[GUI]` `quit_clicked()` is called.
3. `[WEB]` `WebServer.shutdown()` stops the HTTP server thread.
4. `[GUI]` destroys the Tkinter root window.
5. Process exits with code 0.

---

## UC-020 — Save / Load Session

| Field | Value |
|-------|-------|
| **ID** | UC-020 |
| **Primary Actor** | Operator |
| **Modules** | `[GUI]` (`pasyans4.py`, `pasyans/session_store.py`) `[MODEL]` |
| **Precondition** | A game window is open. |
| **Postcondition** | Save: a timestamped JSON session file exists under `sessions/`. Load: board, spread, rotations and seed display are restored from the chosen file. |

### Main Flow (Save)

1. Operator clicks **Save** on the main window body.
2. `[GUI]` `save_session()` builds the payload via `session_store.build_payload()` (TD-05 §9.8): `card_list`, per-cell `board` positions with raw signed `rots` (lock sign preserved), `spread`, and `seed` when present.
3. Payload is written to `<script dir>/sessions/pasyans_<timestamp>.json`. On-the-fly decks (`--sources`) round-trip because the in-memory edge matrix is saved verbatim even though no CSV was ever written.

### Main Flow (Load)

1. Operator clicks **Open** on the main window body.
2. `[GUI]` `load_session()` shows a file dialog over `sessions/`; operator picks a session file.
3. `session_store.parse_session()` validates grid/deck size against this build, then restores `card_list`, `spread`, `rots`, `org_rots` (and the seed display when the file carries one); locked negative rotations are re-displayed with `abs()` semantics.
4. Board model version bumps, so connected web viewers receive the restored state via SSE.

### Alternate Flows

- **A1** — Dialog cancelled: status message shown ("Open cancelled"), game state unchanged.
- **A2** — File unreadable, invalid, or wrong grid/deck size: error surfaced in the status line ("Open failed: ..."); current game continues untouched.

---

*See also: [03-Process-Flows.md](./03-Process-Flows.md) for cross-module sequences.*
