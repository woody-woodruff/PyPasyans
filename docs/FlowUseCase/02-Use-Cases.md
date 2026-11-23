# 02 — Use-Case Catalog

**Document ID:** PYP-FC-002  
**Version:** 1.0  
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
| **Primary Actor** | Remote Viewer |
| **Modules** | `[WEB]` |
| **Precondition** | Web bridge is running (UC-005 complete). Viewer is on the same LAN. |
| **Postcondition** | A pairing request is queued for operator approval. Viewer receives a pending status. |

### Main Flow

1. Remote Viewer opens `http://<host>:<port>/` in a browser.
2. `[WEB]` serves the minimal HTML join page.
3. Viewer enters a pairing code (displayed by the operator in the Tk status bar) and submits.
4. `[WEB]` `POST /pair` validates the code against the current session code.
5. If valid, `[WEB]` creates a `PendingRequest` and queues it for operator review.
6. `[WEB]` returns `202 Accepted` with a request ID.
7. Viewer's browser polls `GET /events` (SSE) for approval status.

### Alternate Flows

- **A1 — Invalid code:** `[WEB]` returns `403 Forbidden`. Viewer sees "Invalid pairing code."
- **A2 — Board closed:** `[WEB]` returns `503 Service Unavailable`. Viewer sees "Board is closed."
- **A3 — Device already blocked:** `[WEB]` returns `403 Forbidden` immediately without queuing.

---

## UC-007 — Approve Pairing Request

| Field | Value |
|-------|-------|
| **ID** | UC-007 |
| **Primary Actor** | Operator |
| **Modules** | `[DLG]` `[WEB]` |
| **Precondition** | At least one pending pairing request exists (UC-006 complete). |
| **Postcondition** | The viewer is added to the approved-pair list and receives live board updates. |

### Main Flow

1. Operator opens the **Pairing Manager** dialog (`[DLG]` `PairingManagerDialog`).
2. `[DLG]` fetches pending requests via `GET /operator/pending`.
3. Operator selects a request and clicks **Approve**.
4. `[DLG]` calls `POST /operator/approve` with the request ID.
5. `[WEB]` moves the device from the pending queue to the approved-pair list.
6. `[WEB]` pushes an SSE `approved` event to the viewer's open connection.
7. Viewer's browser transitions to the live board view.

---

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

## UC-010 — View Live Board (Remote)

| Field | Value |
|-------|-------|
| **ID** | UC-010 |
| **Primary Actor** | Remote Viewer |
| **Modules** | `[WEB]` `[VIEW]` |
| **Precondition** | Viewer is approved (UC-007 complete). Board is open. |
| **Postcondition** | Viewer's browser displays the current board state and receives real-time updates. |

### Main Flow

1. Viewer's browser opens `GET /events` (SSE connection).
2. `[WEB]` registers the connection in the SSE subscriber list.
3. `[VIEW]` `WebviewProvider.face_png()` provides card face images on demand.
4. Viewer's browser renders the board using the initial state snapshot.
5. On each board mutation (click, match, reset), `[WEB]` pushes an SSE `board_update` event.
6. Viewer's browser re-renders the affected cells.
7. `[WEB]` sends a keepalive comment (`:keepalive`) every 15 seconds to prevent proxy timeouts.

### Alternate Flows

- **A1 — Board closed:** `[WEB]` pushes an SSE `board_closed` event. Viewer's browser shows "Board is closed."
- **A2 — Connection dropped:** Viewer's browser reconnects automatically (EventSource auto-retry).

---

## UC-011 — Click Card (Remote)

| Field | Value |
|-------|-------|
| **ID** | UC-011 |
| **Primary Actor** | Remote Viewer |
| **Modules** | `[WEB]` `[MODEL]` |
| **Precondition** | Viewer is approved. Board is open. |
| **Postcondition** | The board model is updated; all connected viewers see the result. |

### Main Flow

1. Viewer taps a card cell in the browser.
2. Browser sends `POST /click` with `{x, y}` JSON body.
3. `[WEB]` validates the viewer's session token.
4. `[MODEL]` `BoardModel.click(x, y)` is called.
5. `[WEB]` broadcasts the resulting `ClickResult` to all SSE subscribers.
6. All viewers (including the operator's Tk view) update their display.

### Alternate Flows

- **A1 — Unauthorised token:** `[WEB]` returns `401 Unauthorized`.
- **A2 — Board closed:** `[WEB]` returns `403 Forbidden`.

---

## UC-012 — Open / Close Board to Viewers

| Field | Value |
|-------|-------|
| **ID** | UC-012 |
| **Primary Actor** | Operator |
| **Modules** | `[DLG]` `[WEB]` |
| **Precondition** | Web bridge is running. |
| **Postcondition** | Board access state is toggled. All connected viewers are notified. |

### Main Flow

1. Operator opens the **Web Control** dialog (`[DLG]` `WebControlDialog`).
2. Operator clicks **Close Board** (or **Open Board**).
3. `[DLG]` calls `POST /operator/board` with `{open: true/false}`.
4. `[WEB]` updates the board-open flag.
5. `[WEB]` broadcasts an SSE `board_open` or `board_closed` event to all subscribers.
6. When closed: new pairing requests return `503`; existing viewers see a "closed" overlay.

---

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
2. `[GUI]` `_diag_self_test()` runs a scripted sequence of board interactions.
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
