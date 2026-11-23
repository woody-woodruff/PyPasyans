# 01 — System Overview

**Document ID:** PYP-FC-001  
**Version:** 1.0  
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
| **Card-Set Author** | Human | CLI (`make_set`, `compose_set`, wizard) | Creates and validates card source images offline. Produces the `--sources` directory consumed by the deck engine. |
| **System Clock** | System | `time.time()` | Drives SSE keepalive intervals and log timestamps. |
| **RNG** | System | `numpy.random` | Seeded pseudo-random number generator; seeded from `--seed` or OS entropy. |

---

## 4. System Boundaries

### In Scope
- In-memory card face composition from numbered source images
- Board state management (deal, click, match, reset)
- Tkinter GUI rendering and interaction
- Embedded HTTP server (REST + SSE) for LAN web bridge
- Pairing, approval, blocking, and board-access control
- Structured JSONL logging
- TOML configuration file support
- Card-set authoring toolchain (`make_set`, `compose_set`, wizard)

### Out of Scope
- Internet-facing deployment (LAN-only by design; see `SECURITY.md`)
- Persistent game state across sessions (board is in-memory only)
- Multi-board / multi-session concurrency (single authoritative `BoardModel`)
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
| D7 | Structured JSONL logging | Machine-readable audit trail; opt-in via `--log`. |

---

## 6. Module Dependency Graph

```
pasyans4.py  (Tk view controller — imports everything below)
    │
    ├── pasyans/cli.py          [CLI]
    ├── pasyans/config.py       [CFG]  ←── pasyans/cli.py
    ├── pasyans/deck.py         [DECK] ←── utils/compose_set.py
    ├── pasyans/model.py        [MODEL]
    ├── pasyans/webserver.py    [WEB]  ←── pasyans/webview.py
    ├── pasyans/webview.py      [VIEW]
    ├── pasyans/gui_dialogs.py  [DLG]
    ├── pasyans/gui_data.py     [DATA]
    └── pasyans/log.py          [LOG]

utils/make_set.py               [SET]  ←── utils/compose_set.py
pasyans-wizard.py               [WIZ]
```

Dependency direction is strictly downward. `pasyans4.py` is the only module
that imports Tkinter and PIL at the top level; all package modules are
Tk-free and importable headlessly.
