# 00 — Architecture Overview

**Document ID:** PYP-TD-000  
**Version:** 1.0  
**Status:** Current

---

## 1. System Architecture

PyPasyans follows a **layered architecture** with a clear separation between the
pure domain model, the presentation layer (Tkinter GUI), and the optional web
bridge. The design prioritises testability, minimal dependencies, and a single
source of truth for board state.

```
┌─────────────────────────────────────────────────────────────────────┐
│                        PRESENTATION LAYER                            │
│                                                                     │
│   ┌─────────────────────┐         ┌─────────────────────────────┐   │
│   │   Tkinter GUI       │         │   Web Bridge                │   │
│   │   pasyans4.py       │         │   webserver.py + webview.py │   │
│   │   gui_dialogs.py    │         │   (REST + SSE)              │   │
│   │   gui_data.py       │         │                             │   │
│   └──────────┬──────────┘         └──────────────┬──────────────┘   │
│              │                                   │                  │
└──────────────┼───────────────────────────────────┼──────────────────┘
               │           reads / writes          │
               ▼                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         DOMAIN LAYER                                 │
│                                                                     │
│              ┌──────────────────────────────┐                       │
│              │      BoardModel              │                       │
│              │      pasyans/model.py        │                       │
│              │  (pure, no I/O, no Tk)       │                       │
│              └──────────────────────────────┘                       │
│                                                                     │
│              ┌──────────────────────────────┐                       │
│              │      CardDataGenerator       │                       │
│              │      pasyans/deck.py         │                       │
│              │  (numpy RNG, edge matrix)    │                       │
│              └──────────────────────────────┘                       │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
               │                                   │
               ▼                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      INFRASTRUCTURE LAYER                            │
│                                                                     │
│   ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐  │
│   │  CLI / CFG   │  │  Structured  │  │  Card-Set Authoring      │  │
│   │  cli.py      │  │  Logging     │  │  utils/make_set.py       │  │
│   │  config.py   │  │  log.py      │  │  utils/compose_set.py    │  │
│   └──────────────┘  └──────────────┘  │  pasyans-wizard.py       │  │
│                                       └──────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. Layering Rules

| Rule | Description |
|------|-------------|
| **L1** | Domain layer (`model.py`, `deck.py`) has zero I/O dependencies. No file reads, no network, no Tk. |
| **L2** | Infrastructure layer (`cli.py`, `config.py`, `log.py`) may read files but never imports Tk or PIL. |
| **L3** | Presentation layer (`pasyans4.py`, `gui_dialogs.py`, `webserver.py`) may import anything below it. |
| **L4** | No upward imports. A domain module must never import a presentation module. |
| **L5** | `pasyans4.py` is the only module that imports `tkinter` and `PIL` at the top level. |

These rules are enforced by convention and code review. The package modules
(`pasyans/*.py`) are all importable headlessly — verified by the test suite
which imports them without a display.

---

## 3. Module Dependency Graph

```
pasyans4.py  (Tk view controller — the composition root)
    │
    ├── pasyans/cli.py          [CLI]       argparse setup
    ├── pasyans/config.py       [CFG]       TOML config resolution
    ├── pasyans/deck.py         [DECK]      card generation + compositor
    ├── pasyans/model.py        [MODEL]     pure board state
    ├── pasyans/compose.py      [COMP]      card-face composition engine
    ├── pasyans/backs.py        [BACKS]     procedural + image card-back provider
    ├── pasyans/events.py       [EVT]       thread-safe command/event bus (single funnel)
    ├── pasyans/session_store.py[SESS]      build_payload / parse_session codec
    ├── pasyans/resources.py    [RES]       bundled sample-source directory
    ├── pasyans/webserver.py    [WEB]       REST + SSE server
    ├── pasyans/webview.py      [VIEW]      card face provider protocol
    ├── pasyans/gui_dialogs.py  [DLG]       Tk dialog windows
    ├── pasyans/gui_data.py     [DATA]      data-loading helpers
    └── pasyans/log.py          [LOG]       structured JSONL logging

utils/compose_set.py            [SET]       wedge geometry + compositor
utils/make_set.py               [SET]       offline set builder CLI
pasyans-wizard.py               [WIZ]       guided authoring wizard
```

Dependency direction is strictly downward. `pasyans4.py` is the composition
root — it wires all modules together and owns the Tk pump loop (`run_gui_loop`).

---

## 4. Concurrency Model

PyPasyans runs **one Tk thread driven by the pump loop**, with background threads
for the web bridge and face composition:

```
┌─────────────────────────────────────────────────────────┐
│  Main Thread (Tk pump loop)                             │
│                                                         │
│  - All Tkinter rendering and event handling             │
│  - BoardModel mutations (click, reset)                  │
│  - Dialog interactions                                  │
│  - after() callbacks for deferred work                  │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│  Web Server Threads (daemon, one per connection)        │
│                                                         │
│  - ThreadingHTTPServer accept loop                      │
│  - Auth, rights gating, click enqueue (never mutates)   │
│  - SSE watchers: read-only board snapshots, push frames │
└─────────────────────────────────────────────────────────┘
```

A third participant is the face-composition worker (`_face_worker`): it composes card
faces off-thread while the game runs, and `_face_pump` drains its finished faces onto the
board from the Tk side every 100 ms — always scheduled, bridged or not.

### Thread Safety

| Resource | Protection |
|----------|------------|
| `BoardModel` state | Mutated on the Tk thread only — web clicks are queued and drained there via `root.after()` |
| Click queue, pairing state, change signal | `threading.Lock` / condition inside `PairingStore` |
| SSE watchers | Read-only snapshots; woken by the store's change signal |
| Tkinter canvas | Main thread only; web events marshalled via `root.after()` |

The web server never calls `click()` on the model. Browser clicks land in
`PairingStore`'s queue; the Tk thread drains it (`_event_pump` -> `AppController.step()`
-> `pump.drain_pairing_clicks`) and
plays each click through the same `click_card` path as a local click, so
the Tk thread remains the single writer of model state.

---

## 5. Data Flow Summary

```
Source Images ──▶ CardDataGenerator ──▶ Edge Matrix ──▶ BoardModel
   (disk)           [DECK]              (numpy)          [MODEL]
                                                        │
                          ┌─────────────────────────────┼────────────────┐
                          │                             │                │
                          ▼                             ▼                ▼
                          ▼                             ▼                ▼
                    Tkinter Canvas              Web Server SSE     Web Server REST
                      [GUI]                   (push board frame)  (op, pair)
---

## 6. Technology Stack

| Layer | Technology | Version | Rationale |
|-------|-----------|---------|-----------|
| Language | Python | 3.12+ | `tomllib` in stdlib, modern type hints |
| GUI | Tkinter | stdlib | Zero external GUI dependency |
| Imaging | Pillow | ≥10.0 | Card face compositing |
| Numerics | numpy | ≥1.24 | Edge matrix, RNG |
| HTTP | `http.server` | stdlib | LAN-only scale; no framework needed |
| Config | `tomllib` | stdlib | TOML parsing (3.11+) |
| Testing | pytest | ≥8.0 | Test runner |
| Linting | ruff | ≥0.5 | Lint + format |
| Types | mypy | ≥1.8 | Static type checking |
| CI | GitHub Actions | — | Lint, type-check, test matrix |

---

## 7. Deployment Model

PyPasyans is a **single-process desktop application**. There is no install
step, no service manager, no container. The user runs:

```bash
python3 pasyans4.py --sources /path/to/card/images
```

The web bridge, when enabled, binds to `127.0.0.1` by default. LAN access
requires the operator to explicitly pass `--host 0.0.0.0` (see `SECURITY.md`).

---

## 8. File Layout

```
PyPasyans/
├── pasyans4.py              # Tk view controller (composition root)
├── pasyans-wizard.py        # Card-set authoring wizard
├── pasyans.toml.example     # Example config file
├── pyproject.toml           # Project metadata, tool config
├── README.md
├── SECURITY.md
├── pasyans/                 # Package (Tk-free, importable headlessly)
│   ├── __init__.py
│   ├── __main__.py
│   ├── _version.py
│   ├── cli.py
│   ├── config.py
│   ├── errors.py
│   ├── model.py
│   ├── deck.py
│   ├── compose.py
│   ├── backs.py
│   ├── events.py
│   ├── session_store.py
│   ├── resources.py
│   ├── log.py
│   ├── webserver.py
│   ├── webview.py
│   ├── gui_dialogs.py
│   └── gui_data.py
├── utils/
### P6 — Async Web Server (Future)

**Status:** Deferred — the threaded `ThreadingHTTPServer` plus event-driven
SSE push is sufficient for LAN use.

**Problem:** The SSE watcher blocks one thread per connected browser, and
the Tk thread polls the click queue on a fixed 100 ms `root.after` tick.

**Approach:** asyncio with aiohttp, or starlette/uvicorn, with the click
queue surfaced to Tk via an event instead of a poll tick.

**Trade-off:** Significant rewrite of `webserver.py` for no user-visible
gain at LAN scale; one blocked thread per friend is cheap.