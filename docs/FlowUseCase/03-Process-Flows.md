# 03 — Process Flows

**Document ID:** PYP-FC-003  
**Version:** 1.0  
**Status:** Current

---

## PF-001 — Application Startup Flow

```
START
  │
  ▼
[1] Parse CLI arguments  ──────────────────────────────────────  [CLI]
  │
  ├──[DECISION: --dry-run?]──YES──▶ Print resolved config → EXIT(0)
  │
  ├──[DECISION: --self-test?]──YES──▶ Run _diag_self_test() → EXIT(0|1)
  │
  ├──[DECISION: --dump-cards?]──YES──▶ Generate deck → Print matrix → EXIT(0)
  │
  ▼
[2] Resolve configuration  ────────────────────────────────────  [CFG]
  │
  ├──[DECISION: --config given?]
  │     YES → load_config(args.config)
  │     NO  → discover_config() → pasyans.toml in CWD (if exists)
  │
  ▼
[3] Merge config into args  ───────────────────────────────────  [CFG]
  │     Precedence: built-in defaults < config file < explicit CLI flags
  │
  ▼
[4] Validate source directory  ────────────────────────────────  [DECK]
  │
  ├──[DECISION: source dir valid?]──NO──▶ Error message → EXIT(1)
  │
  ▼
[5] Initialise Tkinter root  ──────────────────────────────────  [GUI]
  │     Set colour constants, window geometry, idle-safe mode
  │
  ▼
[6] Generate card-edge matrix  ────────────────────────────────  [DECK]
  │     CardDataGenerator(source_dir, size, seed).generate()
  │
  ▼
[7] Initialise BoardModel  ────────────────────────────────────  [MODEL]
  │     BoardModel(matrix, rows, cols, match_once)
  │     find_matches() → pre-compute match map
  │
  ▼
[8] Composite and place card faces  ───────────────────────────  [GUI][DECK]
  │     WedgeCompositor.generate_face() for each cell
  │     Place on Tkinter canvas
  │
  ▼
[9] [DECISION: --port given?]
  │     YES → [10] Start WebBridge
  │     NO  → skip to [11]
  │
  ▼
[10] Start Web Bridge  ────────────────────────────────────────  [WEB]
  │      WebServer(model, provider, port)
  │      ThreadingHTTPServer.bind(127.0.0.1, port)
  │      start daemon thread
  │      Update status bar with URL
  │
  ▼
[11] Enter Tk mainloop  ───────────────────────────────────────  [GUI]
  │
  ▼
END (on quit_clicked or window close)
```

---

## PF-002 — Divination Session Flow

```
START (board displayed)
  │
  ▼
[1] Operator clicks cell (x, y)  ──────────────────────────────  [GUI]
  │
  ▼
[2] BoardModel.click(x, y)  ───────────────────────────────────  [MODEL]
  │
  ▼
[3] [DECISION: cell empty or already matched?]
  │     YES → return ClickResult(matched=False, card_id=-1) → no visual change → goto [1]
  │
  ▼
[4] [DECISION: first card of pair selected?]
  │     YES → highlight cell, store as pending selection → goto [1]
  │
  ▼
[5] [DECISION: edge values match?]
  │     NO  → clear selection, show mismatch feedback → goto [1]
  │
  ▼
[6] match_cards()  ────────────────────────────────────────────  [MODEL]
  │     Remove both cards from active board
  │     If match_once: mark both as consumed
  │
  ▼
[7] Update Tkinter canvas  ────────────────────────────────────  [GUI]
  │     Animate match, grey out cells
  │
  ▼
[8] Update status bar  ────────────────────────────────────────  [GUI]
  │     Cards remaining, match count
  │
  ▼
[9] [DECISION: board exhausted?]
  │     YES → show completion message → goto [11]
  │     NO  → goto [1]
  │
  ▼
[10] [DECISION: operator clicks Reset?]
  │     YES → goto PF-003 (Reset Flow)
  │
  ▼
[11] Session complete
  │
  ▼
END
```

---

## PF-003 — Board Reset Flow

```
START (operator clicks Reset)
  │
  ▼
[1] BoardModel.reset()  ───────────────────────────────────────  [MODEL]
  │     Clear numpy state arrays, reset match map
  │
  ▼
[2] CardDataGenerator.generate()  ─────────────────────────────  [DECK]
  │     New RNG draw (unless fixed seed → identical deal)
  │
  ▼
[3] BoardModel.find_matches()  ────────────────────────────────  [MODEL]
  │     Recompute match map for new layout
  │
  ▼
[4] Re-composite all card faces  ──────────────────────────────  [GUI][DECK]
  │     WedgeCompositor.generate_face() for each cell
  │
  ▼
[5] Re-render canvas  ─────────────────────────────────────────  [GUI]
  │
  ▼
[6] Reset status bar counters  ────────────────────────────────  [GUI]
  │
  ▼
[7] [DECISION: web bridge active?]
  │     YES → broadcast SSE board_update to all viewers
  │
  ▼
END (board ready for new session)
```

---

## PF-004 — Web Bridge Pairing Flow

```
START (viewer opens browser at http://<host>:<port>/)
  │
  ▼
[1] GET /  ────────────────────────────────────────────────────  [WEB]
  │     Serve minimal HTML join page
  │
  ▼
[2] Viewer enters pairing code, submits  ──────────────────────  [Viewer]
  │
  ▼
[3] POST /pair {code: "..."}  ─────────────────────────────────  [WEB]
  │
  ▼
[4] [DECISION: board open?]
  │     NO  → return 503 "Board is closed" → END
  │
  ▼
[5] [DECISION: device in blocked set?]
  │     YES → return 403 "Device blocked" → END
  │
  ▼
[6] [DECISION: code valid?]
  │     NO  → return 403 "Invalid code" → END
  │
  ▼
[7] Create PendingRequest, add to queue  ──────────────────────  [WEB]
  │
  ▼
[8] Return 202 {request_id: "..."}  ───────────────────────────  [WEB]
  │
  ▼
[9] Viewer opens SSE: GET /events  ────────────────────────────  [WEB]
  │     Connection held open; server sends keepalive every 15s
  │
  ▼
[10] Operator opens Pairing Manager dialog  ───────────────────  [DLG]
  │      GET /operator/pending → list of pending requests
  │
  ▼
[11] [DECISION: operator action?]
  │     APPROVE → [12a]
  │     DENY    → [12b]
  │     BLOCK   → [12c]
  │
  ▼
[12a] POST /operator/approve {request_id}  ────────────────────  [WEB]
  │      Move device to approved-pair list
  │      Push SSE "approved" event to viewer
  │      Viewer transitions to live board view → goto PF-005
  │
  ▼
[12b] POST /operator/deny {request_id}  ───────────────────────  [WEB]
  │      Remove request from queue
  │      Push SSE "denied" event to viewer
  │      Viewer shows "Request denied" → END
  │
  ▼
[12c] POST /operator/block {device_id}  ───────────────────────  [WEB]
  │      Add device to blocked set
  │      Remove from approved-pair list if present
  │      Push SSE "blocked" event to viewer
  │      All future requests from this device → 403 → END
```

---

## PF-005 — Remote Viewer Live Session Flow

```
START (viewer approved, SSE connection open)
  │
  ▼
[1] GET /events (SSE)  ────────────────────────────────────────  [WEB]
  │     Server sends initial board state snapshot
  │
  ▼
[2] Browser renders board  ────────────────────────────────────  [Viewer]
  │     For each cell: GET /card/<stem>.png → [VIEW] face_png()
  │
  ▼
[3] Viewer taps cell (x, y)  ──────────────────────────────────  [Viewer]
  │
  ▼
[4] POST /click {x, y}  ───────────────────────────────────────  [WEB]
  │
  ▼
[5] [DECISION: session token valid?]
  │     NO  → return 401 → END
  │
  ▼
[6] [DECISION: board open?]
  │     NO  → return 403 → END
  │
  ▼
[7] BoardModel.click(x, y)  ───────────────────────────────────  [MODEL]
  │
  ▼
[8] Broadcast SSE "board_update" to all subscribers  ──────────  [WEB]
  │     Includes ClickResult for all connected viewers
  │
  ▼
[9] All viewers re-render affected cells  ─────────────────────  [Viewer]
  │
  ▼
[10] [DECISION: operator closes board?]
  │     YES → broadcast SSE "board_closed" → all viewers show "closed" overlay → END
  │     NO  → goto [3]
```

---

## PF-006 — Configuration Resolution Flow

```
START
  │
  ▼
[1] argparse parses sys.argv  ─────────────────────────────────  [CLI]
  │     Produces Namespace with explicit flags marked
  │
  ▼
[2] [DECISION: --config <path> given?]
  │     YES → config_path = args.config
  │     NO  → config_path = discover_config()
  │              → checks CWD for pasyans.toml
  │              → returns None if not found
  │
  ▼
[3] [DECISION: config_path is not None?]
  │     NO  → use built-in defaults → END
  │
  ▼
[4] tomllib.load(config_path)  ────────────────────────────────  [CFG]
  │     Raises TOMLDecodeError on malformed file
  │
  ▼
[5] Normalise keys: dashes → underscores  ─────────────────────  [CFG]
  │     e.g. "match-once" → "match_once"
  │
  ▼
[6] [DECISION: key is a known dest?]
  │     NO  → log warning "unknown config key: <key>" (never silently ignored)
  │     YES → apply value if CLI flag was not explicitly set
  │
  ▼
[7] Special handling: grid = [rows, cols]  ────────────────────  [CFG]
  │     Expands to separate rows and cols dests
  │
  ▼
[8] Return merged Namespace  ──────────────────────────────────  [CFG]
  │
  ▼
END
```

---

## PF-007 — Card-Set Authoring Flow

```
START (author has raw artwork images)
  │
  ▼
[1] Author runs make_set.py  ──────────────────────────────────  [SET]
  │     python3 utils/make_set.py --input <raw_dir> --output <sources_dir>
  │
  ▼
[2] Ingest raw images  ────────────────────────────────────────  [SET]
  │     Validate image format, dimensions
  │
  ▼
[3] Apply wedge compositor geometry  ──────────────────────────  [SET]
  │     compose_set.py geometry functions
  │
  ▼
[4] Write numbered output images  ─────────────────────────────  [SET]
  │     RGCard-m01.png, RGCard-m02.png, ...
  │
  ▼
[5] Validate output  ──────────────────────────────────────────  [SET]
  │     Check count, naming convention, dimensions
  │
  ├──[DECISION: validation passes?]
  │     NO  → report errors → EXIT(1)
  │
  ▼
[6] Output directory ready for --sources  ─────────────────────
  │
  ▼
END
```

---

## PF-008 — Structured Logging Flow

```
START (application running, --log <path> active)
  │
  ▼
[1] setup_logging(path)  ──────────────────────────────────────  [LOG]
  │     Open file in append mode
  │     Create logger "pasyans"
  │
  ▼
[2] During session: log_event(name, data)  ────────────────────  [LOG]
  │     Build record: {ts: ISO-8601, event: name, data: {...}}
  │     Write as single JSON line + newline
  │
  ▼
[3] On shutdown: close file handle  ───────────────────────────  [LOG]
  │
  ▼
END
```
