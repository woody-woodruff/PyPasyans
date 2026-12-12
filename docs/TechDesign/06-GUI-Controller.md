# 06 — GUI Controller

**Document ID:** PYP-TD-006  
**Version:** 1.0  
**Status:** Current  
**Module:** `pasyans4.py`

---

## 1. Purpose

`pasyans4.py` is the **composition root** and Tkinter view controller. It is
the only module that imports `tkinter` and `PIL` at the top level. It owns:

- The Tk pump loop and root window
- All canvas rendering (card faces, status bar, toolbar)
- Event routing (clicks → `BoardModel`, dialogs → `gui_dialogs`)
- Web bridge lifecycle (start/stop)
- Diagnostic modes (`--self-test`, `--dump-cards`, `--dry-run`)

It is intentionally a **single-file script** rather than a class hierarchy.
This is a deliberate choice: the GUI is a thin view layer with no business
logic, and keeping it in one file makes the wiring explicit and easy to
follow.

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `run(args)` | `(Namespace) -> None` | Entry point; `pasyans/__main__.py` delegates here after parsing |
| `--self-test` mode | dispatched to `app.run_self_test(...)` | Run scripted board interactions; return exit code |
| `--dump-cards` mode | dispatched to `app.dump_card_faces(...)` | Print card matrix to stdout |

All other functions are private (prefixed with `_`) or Tk callback handlers.

---

## 3. Startup Sequence

```
run(args)
    │
    ├── parse_args(sys.argv[1:])
    ├── apply_config(args, load_config(...))
    │
    ├── [DECISION: --dry-run?]  → print config, exit
    ├── [DECISION: --self-test?] → app.run_self_test(), exit
    ├── [DECISION: --dump-cards?] → app.dump_card_faces(), exit
    │
    ├── setup_logging(args.log)
    ├── CardDataGenerator(args.sources, args.size, args.seed, ...)
    ├── BoardModel(matrix, args.rows, args.cols, args.match_once)
    ├── WedgeCompositor(source_images, args.size)
    │
    ├── tk.Tk() → root window
    ├── Build toolbar (Reset, Quit, Pairing Manager, Web Control)
    ├── Build canvas
    ├── Composite and place all card faces
    │
    ├── [DECISION: --port given?]
    │     YES → WebServer(model, provider, port, host)
    │           Display pairing code in status bar
    │
    ├── Register pumps: face pump (always) + event pump (only while bridged)
    │
    └── run_gui_loop(root, pumps)      # self-scheduling root.after loop
         └── On quit (quit_clicked): _shutdown_bridge(), root.destroy(), sys.exit(69)
```

---

## 4. Event Routing

### Left-Click (Card Selection / Match)

```
canvas <Button-1>
    │
    ▼
on_canvas_click(event)
    │
    ├── Translate canvas coords → cell (x, y)
    ├── result = model.click(x, y)
    ├── [DECISION: result.matched?]
    │     YES → animate match, grey out cells, update status
    │     NO  → highlight selection or show mismatch
    │
    └── [DECISION: web bridge active?]
          YES → web_server.broadcast("board_update", model.snapshot())
```

### Right-Click (Rotation)

```
canvas <Button-3>
    │
    ▼
on_canvas_right_click(event)
    │
    ├── Translate canvas coords → cell (x, y)
    ├── model.show_card_rot(x, y, new_rot)
    ├── Re-composite face with new rotation
    ├── Update canvas item
    │
    └── [DECISION: web bridge active?]
          YES → web_server.broadcast("board_update", model.snapshot())
```

### Reset Button

```
reset_clicked()
    │
    ├── model.reset()
    ├── CardDataGenerator.generate()  (new deck)
    ├── model.find_matches()
    ├── Re-composite all faces
    ├── Re-render canvas
    ├── Reset status bar
    │
    └── [DECISION: web bridge active?]
          YES → web_server.broadcast("board_update", model.snapshot())
```

---

## 5. Canvas Rendering

### Card Face Placement

Each card face is a `PhotoImage` placed on the canvas at a computed position:

```python
x_px = col * (card_size + gap) + margin
y_px = row * (card_size + gap) + margin
canvas.create_image(x_px, y_px, anchor=NW, image=photo_image, tags=f"cell_{col}_{row}")
```

### Idle-Safe Mode

When `--debug 1` is set, the GUI enters "idle-safe" mode: the canvas is
rendered but no animations run. This prevents Tkinter from hanging in CI
environments without a display.

---

## 6. Web Bridge Integration

The GUI owns the web server lifecycle:

```python
if args.port is not None:
    provider = WedgeWebviewProvider(compositor)
    web_server = WebServer(model, provider, args.port, args.host)
    # Display pairing code in status bar
    status_var.set(f"Pairing code: {web_server.session_code}")
```

On quit:

```python
def quit_clicked():
    if web_server:
        web_server.shutdown()
    root.destroy()
```

The GUI also opens dialogs that communicate with the web server via HTTP
requests to `localhost` (see GUI Dialogs document).

---

## 7. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `pasyans4.py` | `tkinter`, `PIL.ImageTk` | GUI rendering |
| `pasyans4.py` | `pasyans.cli`, `pasyans.config` | Argument parsing, config |
| `pasyans4.py` | `pasyans.deck` | Card generation, compositor |
| `pasyans4.py` | `pasyans.model` | Board state |
| `pasyans4.py` | `pasyans.webserver`, `pasyans.webview` | Web bridge |
| `pasyans4.py` | `pasyans.gui_dialogs` | Pairing/web control dialogs |
| `pasyans4.py` | `pasyans.gui_data` | Data-loading helpers |
| `pasyans4.py` | `pasyans.log` | Structured logging |

This is the only module with a fan-out to all other modules.

---

## 8. Thread Safety

All Tkinter operations run on the **main thread only**. The web server runs
on a daemon thread and never touches Tk directly. When a web event needs to
update the GUI, it uses `root.after(0, callback)` to marshal onto the main
thread.

---

## 9. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| No display (headless) | `tk.Tk()` | Raises `TclError`; user sees traceback (expected for desktop app) |
| Port in use | `WebServer.__init__` | `OSError` caught; error dialog shown; app continues without web |
| Source dir invalid | `CardDataGenerator` | Error message printed; exits before GUI opens |

---

## 10. Testing

`pasyans4.py` is **not unit-tested** directly (it requires a display). Its
logic is covered indirectly by:
- `app.run_self_test()` — scripted board interactions validated in CI
- `app.dump_card_faces()` — deterministic output checked in tests
- All business logic lives in `pasyans/` package modules, which are fully tested

---

## 11. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | Single-file script, not a class | GUI is a thin view; no state beyond Tk widgets; explicit wiring is clearer than DI |
| D2 | Composition root pattern | All wiring happens in `run(args)`; no hidden imports or singletons |
| D3 | `root.after()` for cross-thread updates | Standard Tkinter pattern; avoids thread-unsafe widget access |
| D4 | Dialogs talk to web server via HTTP | Decouples dialog code from server internals; testable independently |
| D5 | Diagnostic modes exit before GUI | `--self-test` and `--dump-cards` run headlessly; no display needed |
