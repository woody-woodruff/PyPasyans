# 01 — System Overview

**Document ID:** PYP-FC-001  
**Version:** 1.1 · **Last updated:** 2026-12-16  
**Status:** Current

---

## 1. Purpose

PyPasyans is a divination-deck engine that generates a unique, high-randomness
card deck in memory from a directory of numbered source images, presents it on a
Tkinter board for a local operator, and optionally exposes a LAN-only web bridge
so paired remote viewers can observe and interact with the board in real time.

---

## 2. Context Diagram (DFD Level 0)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                          EXTERNAL ENTITIES                                       │
│                                                                                 │
│  ┌──────────────┐   ┌──────────────────┐   ┌────────────────────────────────┐  │
│  │   Operator   │   │  Remote Viewer   │   │       Card-Set Author          │  │
│  │  (local Tk)  │   │  (browser, LAN)  │   │  (offline, make_set toolchain) │  │
│  └──────┬───────┘   └────────┬─────────┘   └───────────────┬────────────────┘  │
│         │                    │                              │                   │
│         │ Tkinter            │ HTTP / SSE                   │ CLI               │
│         │ events             │ (REST + PNG)                 │                   │
└─────────┼────────────────────┼──────────────────────────────┼───────────────────┘
          │                    │                              │
          ▼                    ▼                              ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        PY PASYANS SYSTEM                                         │
│                                                                                 │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────────────┐  │
│  │  CLI / CFG  │  │ Deck Engine  │  │ Board Model  │  │   Web Bridge        │  │
│  │  [CLI][CFG] │  │  [DECK]      │  │  [MODEL]     │  │   [WEB][VIEW]       │  │
│  └─────────────┘  └──────────────┘  └──────────────┘  └─────────────────────┘  │
│                                                                                 │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────────────┐  │
│  │  Tk GUI     │  │ GUI Dialogs  │  │  GUI Data    │  │   Structured Log    │  │
│  │  [GUI]      │  │  [DLG]       │  │  [DATA]      │  │   [LOG]             │  │
│  └─────────────┘  └──────────────┘  └──────────────┘  └─────────────────────┘  │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
          │                    │                              │
          ▼                    ▼                              ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                          EXTERNAL DATA STORES                                    │
│                                                                                 │
│  ┌──────────────────┐   ┌──────────────────┐   ┌────────────────────────────┐  │
│  │ Source Image Dir │   │  pasyans.toml    │   │  pasyans.jsonl (log)       │  │
│  │ (--sources)      │   │  (optional)      │   │  (optional)                │  │
│  └──────────────────┘   └──────────────────┘   └────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Actors

| Actor | Type | Interface | Description |
|-------|------|-----------|-------------|
| **Operator** | Human | Tkinter GUI (local) | Runs the application, manages the board, controls web-bridge access, approves/denies pairing requests. |
| **Remote Viewer** | Human | Browser (LAN) | Pairs with the operator's app, views the live board via SSE, clicks cards via REST. Cannot manage pairings or control the board. |
| **Card-Set Author** | Human | CLI (`utils/make_sources.py`, `utils/make_cards.py`, `utils/export_set.py`, shared lib `pasyans/compose.py`, wizard) | Creates and validates card source images offline. Produces the `--sources` directory consumed by the deck engine. |
| **System Clock** | System | `time.time()` | Drives SSE keepalive intervals and log timestamps. |
| **RNG** | System | `numpy.random` | Seeded pseudo-random number generator; seeded from `--seed` or OS entropy. |

---

## 4. System Boundaries

### In Scope
### In Scope (v0.11)
- Deck generation from numbered source images (or procedural placeholders)
- Card compositing via affine transforms and wedge placement (`pasyans/compose.py`)
- Board model with edge-matching, rotation, void cells, deck draw
- Tkinter GUI rendering and interaction (single Tk-thread pump: `pasyans/pump.py` + `AppController.step()` in `pasyans/app.py`)
- Web bridge: pairing, operator approval, live SSE board updates, remote moves
- Card backs: procedural pattern, user art directories, animated assets, deterministic per-slot assignment (`pasyans/backs.py`)
- TOML configuration file support (`--config`, auto-discovered `pasyans.toml`)
- Manual game-session save/load (file dialogs; default `<script dir>/sessions/pasyans_<UTC timestamp>.json`)
- Structured JSONL logging (opt-in via `--log-file`; console level via `--log-level`)
- CLI entry point (`python pasyans4.py`, `python -m pasyans`, or installed `pypasyans` script)
- Card-set authoring toolchain (`utils/make_set.py`, `utils/make_sources.py`, `utils/export_set.py`, shared library `pasyans/compose.py`) — optional, offline only

### Out of Scope (v0.11)
- Multi-operator / multi-board sessions
- Internet-facing deployment (TLS, reverse proxy, authentication beyond tokens)
- Automatic persistence / autosave of game state (save/load is manual via file dialogs; there is no home-directory autosave)
- Mobile-native clients
- Database-backed storage
- Authentication beyond the pairing code (no OAuth, no TLS)
- Mobile-native clients (responsive web only)

---

## 5. Key Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | Single authoritative `BoardModel` | All views (Tk, web) read/write the same model; no state duplication. |
| D2 | Stdlib-only HTTP server | `ThreadingHTTPServer` — no framework dependency; appropriate for LAN scale. |
| D3 | In-memory card composition | No pre-built asset pipeline; source images are composited at startup. |
| D4 | Non-repeatable deck by default | Each run produces a unique deal unless `--seed` is given. |
| D5 | Operator-gated web access | Viewers cannot join without an operator-approved pairing request. |
| D6 | `match_once` mode | Each card can participate in at most one match; prevents re-matching. |
| D7 | Structured JSONL logging | Machine-readable audit trail; opt-in via `--log-file` (size-rotated), console level via `--log-level`. |

---

## 6. Module Dependency Graph

```
pasyans4.py  (composition root + run_gui_loop — schedules the Tk pump)
    │
    ├── pasyans/app.py          [APP] AppController.step() ←── pasyans/pump.py [APP]
    ├── pasyans/cli.py          [CLI]
    ├── pasyans/config.py       [CFG]  ←── pasyans/cli.py
    ├── pasyans/deck.py         [DECK] ←── pasyans/compose.py [COMP]
    ├── pasyans/model.py        [MODEL]
    ├── pasyans/backs.py        [BACKS]
    ├── pasyans/faces.py        [FACE]
    ├── pasyans/webserver.py    [WEB]  ←── pasyans/webview.py, pasyans/session_store.py
    ├── pasyans/webview.py      [VIEW]
    ├── pasyans/gui_dialogs.py  [DLG]
    ├── pasyans/gui_data.py     [DATA]
    └── pasyans/log.py          [LOG]

utils/make_sources.py           [SRC]
utils/export_set.py             [EXP]  ←── utils/compose_set.py (shim → pasyans/compose.py)
utils/make_cards.py             [CRD]  ←── utils/compose_set.py
pasyans-wizard.py               [WIZ]
```

Dependency direction is strictly downward. `pasyans4.py`, `pasyans/app.py` and
`pasyans/gui_dialogs.py` are the only modules that import Tkinter; all other
package modules are Tk-free and importable headlessly.
Tk-free and importable headlessly.
