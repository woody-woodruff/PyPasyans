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
root — it wires all modules together and owns the Tk mainloop.

---

## 4. Concurrency Model

PyPasyans uses a **single-threaded Tk mainloop** with one background thread
for the web server:

```
┌─────────────────────────────────────────────────────────┐
│  Main Thread (Tk mainloop)                              │
│                                                         │
│  - All Tkinter rendering and event handling             │
│  - BoardModel mutations (click, reset)                  │
│  - Dialog interactions                                  │
│  - after() callbacks for deferred work                  │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│  Web Server Thread (daemon)                             │
│                                                         │
│  - ThreadingHTTPServer.accept() loop                    │
│  - One thread per HTTP request                          │
│  - SSE long-poll connections                            │
│  - BoardModel reads (snapshot) and writes (click)       │
└─────────────────────────────────────────────────────────┘
```

### Thread Safety

| Resource | Protection |
|----------|------------|
| `BoardModel` state | `threading.Lock` inside `WebServer` for click operations |
| SSE subscriber list | `threading.Lock` in `WebServer._subscribers` |
| Pairing state (pending, approved, blocked) | `threading.Lock` in `WebServer` |
| Tkinter canvas | Main thread only; web events marshalled via `root.after()` |

The `WebServer` holds a reference to the `BoardModel` and calls `click()`
under its own lock. The Tk mainloop never holds a lock — it reads model
state directly after the web thread releases it.

---

## 5. Data Flow Summary

```
Source Images ──▶ CardDataGenerator ──▶ Edge Matrix ──▶ BoardModel
   (disk)           [DECK]              (numpy)          [MODEL]
                                                        │
                          ┌─────────────────────────────┼────────────────┐
                          │                             │                │
                          ▼                             ▼                ▼
                    Tkinter Canvas              WebServer SSE      WebServer REST
                      [GUI]                    (board_update)     (click, pair)
```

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
│   ├── cli.py
│   ├── config.py
│   ├── deck.py
│   ├── model.py
│   ├── webserver.py
│   ├── webview.py
│   ├── gui_dialogs.py
│   ├── gui_data.py
│   └── log.py
├── utils/
│   ├── compose_set.py       # Wedge geometry + compositor
│   ├── make_set.py          # Offline set builder
│   └── tests/               # pytest suite
├── docs/
│   ├── FlowUseCase/         # Flow & use-case documents
│   ├── TechDesign/          # Technical design documents (this set)
│   └── archive/             # Historical design docs
└── .github/workflows/ci.yml # CI pipeline
```
