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
[7] [DECISION: web bridge active?]
  │     YES → store.notify_changed() → every SSE viewer is pushed
  │           the full board payload (new deal, new faces)
  │
  ▼
END (board ready for new session)
```

---

## PF-004 — Pairing Flow

```
START (friend opens board URL on their device)
  │
  ▼
[1] GET /  ────────────────────────────────────────────────────  [WEB]
  │     Serve the single-page client (web/board.html)
  │
  ▼
[2] Friend enters a display name, taps Join  ──────────────────  [Viewer]
  │
  ▼
[3] POST /pair {name}  ────────────────────────────────────────  [WEB]
  │
  ▼
[4] [DECISION: session open?]
  │     NO  → return 423 "session closed" → page shows closed notice → END
  │
  ▼
[5] Park request as PENDING; return {id, status:"pending"}  ───  [WEB]
  │     Browser stores id as its token
  │
  ▼
[6] Browser polls GET /board ──────────────────────────────────  [WEB]
  │     401 pending → "waiting for approval" screen
  │
  ▼
[7] Operator opens the pairing wizard  ────────────────────────  [DLG]
  │      GET /operator/pending → list of pending requests (localhost)
  │
  ▼
[8] [DECISION: operator action?]
  │     APPROVE (with rights) → [9a]
  │     REPLY               → POST /operator/reply; {text} queued as an
  │                           SSE msg for this session (delivered once
  │                           approved and connected) → back to [7]
  │     DENY                → request marked DENIED; polls keep 401 → END
  │     BLOCK               → session revoked and blocked; re-pairing
  │                           from that token refused → END
  │
  ▼
[9a] POST /operator/approve {id, allow_edits, allow_play}  ────  [WEB]
  │      Session becomes APPROVED with per-session rights
  │
  ▼
[10] Next GET /board returns the payload; page renders and
  │      opens GET /events (SSE) ──────────────────────────────  [WEB]
  │      → live session, see PF-005
```

---

## PF-005 — Remote Viewer Live Session Flow

```
START (viewer approved; token held)
  │
  ▼
[1] GET /board → render; then GET /events (SSE)  ──────────────  [WEB]
  │     First frame is the full board payload
  │
  ▼
[2] Browser renders board  ────────────────────────────────────  [Viewer]
  │     Cells with img:true fetch /card/<id>.png (slot variant,
  │     falling back to the bare face); faces always exist by the
  │     time a frame promises them
  │
  ▼
[3] Viewer taps cell (x, y)  ──────────────────────────────────  [Viewer]
  │
  ▼
[4] POST /op {op, x, y}  ──────────────────────────────────────  [WEB]
  │
  ▼
[5] [DECISION: session open?]
  │     NO  → return 423 → page shows closed notice → END
  │
  ▼
[6] [DECISION: any rights? (coarse; per-cell check later)]
  │     NO  → return 403 → END
  │
  ▼
[7] store.enqueue_click(x, y); return {ok, queued}  ───────────  [WEB]
  │     The web server never mutates the model; browser is done
  │
  ▼
[8] Tk thread drains the queue (root.after, 100 ms)  ──────────  [APP]
  │     click_card(x, y): per-cell rights, assign/rotate,
  │     composite faces, repaint canvas — same path as a local click
  │
  ▼
[9] store.notify_changed()  ───────────────────────────────────  [APP]
  │     Wakes every SSE watcher; each pushes the FULL board payload
  │
  ▼
[10] All viewers re-render from the pushed frame  ─────────────  [Viewer]
  │      goto [3]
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
