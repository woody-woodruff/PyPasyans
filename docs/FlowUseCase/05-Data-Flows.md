# 05 — Data-Flow Diagrams

**Document ID:** PYP-FC-005  
**Version:** 1.0  
**Status:** Current

**Notation:** Yourdon/DeMarco  
- Processes: `(numbered circle)`  
- Data stores: `[open rectangle]`  
- External entities: `[boxed rectangle]`  
- Data flows: `──label──▶`

---

## DFD Level 0 — Context Diagram

```
┌──────────────┐  CLI args, config   ┌─────────────────────────────────┐
│  [Operator]  │─────────────────────▶│                                 │
│              │◀─────────────────────│                                 │
└──────────────┘  Tk window, status  │                                 │
                                     │       (0) PyPasyans Engine      │
┌──────────────┐  HTTP/SSE          │                                 │
│[Remote Viewer]│─────────────────────▶│                                 │
│              │◀─────────────────────│                                 │
└──────────────┘  HTML, JSON, PNG    │                                 │
                                     │                                 │
┌──────────────┐  raw images         │                                 │
│[Card-Set     │─────────────────────▶│                                 │
│ Author]      │◀─────────────────────│                                 │
└──────────────┘  numbered sources   └─────────────────────────────────┘
                                              │         ▲
                                    card data │         │ source images
                                              ▼         │
                                     ┌─────────────────────────────┐
                                     │  [D1: Source Image Directory]│
                                     └─────────────────────────────┘
                                     ┌─────────────────────────────┐
                                     │  [D2: pasyans.toml]          │
                                     └─────────────────────────────┘
                                     ┌─────────────────────────────┐
                                     │  [D3: pasyans.jsonl (log)]   │
                                     └─────────────────────────────┘
```

---

## DFD Level 1 — Major Processes

```
┌──────────────┐
│  [Operator]  │
└──────┬───────┘
       │ CLI args
       ▼
  (1) Parse & Resolve Config  ──────────────────────────────────────┐
       │                          [CFG][CLI]                        │
       │ resolved args                                              │
       ▼                                                            │
  (2) Generate Deck  ◀──────────────────────────────────────────────┤
       │         [DECK]                                             │
       │ card-edge matrix                                           │
       ▼                                                            │
  (3) Manage Board State  ◀─────────────────────────────────────────┤
       │          [MODEL]                                           │
       │ board state, click results                                 │
       ▼                                                            │
  (4) Render Tk Board  ◀────────────────────────────────────────────┤
       │           [GUI]                                            │
       │ canvas updates                                             │
       ▼                                                            │
  (5) Serve Web Bridge  ◀───────────────────────────────────────────┤
       │            [WEB][VIEW]                                     │
       │ SSE events, REST responses                                 │
       ▼                                                            │
  (6) Write Structured Log  ◀───────────────────────────────────────┘
                 [LOG]

┌──────────────┐
│[Remote Viewer]│
└──────┬───────┘
       │ HTTP requests
       ▼
  (5) Serve Web Bridge
       │
       │ SSE events, PNG images
       ▼
┌──────────────┐
│[Remote Viewer]│
└──────────────┘

┌──────────────┐
│[Card-Set     │
│ Author]      │
└──────┬───────┘
       │ raw images
       ▼
  (7) Author Card Set
       │         [SET][WIZ]
       │ numbered source images
       ▼
  [D1: Source Image Directory]
```

---

## DFD Level 2 — Process 1: Parse & Resolve Config

```
CLI args ──────────▶ (1.1) Parse Arguments ──────▶ argparse Namespace
                            [CLI]                        │
                                                        ▼
[D2: pasyans.toml] ──▶ (1.2) Discover Config File ──▶ config dict
                            [CFG]                        │
                                                        ▼
                   (1.3) Merge Config into Args ◀────────┘
                            [CFG]
                            │
                            │ resolved Namespace
                            ▼
                   Precedence: defaults < config < explicit CLI flags
                   Unknown keys → warning log
```

---

## DFD Level 2 — Process 2: Generate Deck

```
[D1: Source Image Directory] ──▶ (2.1) Load Source Images ──▶ image list
                                       [DECK]                      │
                                                                  ▼
                   RNG seed ─────────▶ (2.2) Assign Edge Values ──▶ card-edge matrix
                                       [DECK]                      │
                                                                  ▼
                   match_once flag ──▶ (2.3) Build Deck Layout ──▶ board layout
                                       [DECK]                      │
                                                                  ▼
                                                          BoardModel input
```

---

## DFD Level 2 — Process 3: Manage Board State

```
Operator click (x,y) ──▶ (3.1) Validate Click ──▶ valid / invalid
                              [MODEL]                    │
                                                        ▼
                   (3.2) Compare Edges ◀── card-edge matrix
                              [MODEL]
                              │
                    ┌─────────┴──────────┐
                    │                    │
                    ▼                    ▼
              (3.3) Match Cards    (3.4) Reject Match
                   [MODEL]              [MODEL]
                   │                    │
                   ▼                    ▼
              ClickResult          ClickResult
              (matched=True)       (matched=False)
                   │                    │
                   └────────┬───────────┘
                            ▼
                   (3.5) Broadcast to Views
                       [MODEL] → [GUI] + [WEB]
```

---

## DFD Level 2 — Process 5: Serve Web Bridge

```
Remote Viewer ──▶ (5.1) Route Request ──▶ endpoint handler
                         [WEB]                  │
                    ┌──────────┬────────────────┼────────────────┐
                    │          │                │                │
                    ▼          ▼                ▼                ▼
              (5.2) Pair  (5.3) SSE        (5.4) Click     (5.5) Serve PNG
              [WEB]       [WEB]            [WEB]           [WEB][VIEW]
                │           │                │                │
                ▼           ▼                ▼                ▼
           PendingReq   board_update    ClickResult      face_png bytes
                │           │                │                │
                ▼           ▼                ▼                ▼
           Operator     All viewers     All viewers     Viewer browser
           dialog       (SSE push)      (SSE push)      (image render)

Operator ──▶ (5.6) Manage Pairings ──▶ approve / deny / block
                    [DLG][WEB]              │
                                            ▼
                                   SSE event to viewer
```

---

## Data Store Definitions

| ID | Store | Format | Written By | Read By |
|----|-------|--------|------------|---------|
| D1 | Source Image Directory | Numbered PNG files (`RGCard-m01.png`, ...) | Process 7 (Author) | Process 2 (Deck Gen) |
| D2 | `pasyans.toml` | TOML flat table | Operator (manual) | Process 1 (Config) |
| D3 | `pasyans.jsonl` | JSON Lines (one object per line) | Process 6 (Log) | External tools (audit) |
| D4 | In-memory card cache | PIL Image objects keyed by card ID | Process 2 (Deck Gen) | Process 4 (Tk), Process 5 (Web) |
| D5 | Approved-pair list | In-memory set of device IDs | Process 5.6 (Pairing) | Process 5.1 (Auth check) |
| D6 | Blocked-device set | In-memory set of device IDs | Process 5.6 (Pairing) | Process 5.2 (Pair check) |

---

## Data Flow Definitions

| Flow | Source | Destination | Data |
|------|--------|-------------|------|
| CLI args | Operator | Process 1 | `argparse.Namespace` |
| Resolved config | Process 1 | Processes 2–6 | Merged `Namespace` |
| Card-edge matrix | Process 2 | Process 3 | `numpy.ndarray` |
| Click result | Process 3 | Process 4, 5 | `ClickResult(matched, card_id, rot)` |
| Board update (SSE) | Process 5 | Remote Viewers | JSON `{type: "board_update", ...}` |
| Card face PNG | Process 5.5 | Remote Viewer | `image/png` bytes |
| Pairing request | Remote Viewer | Process 5.2 | `{code: str}` |
| Approval decision | Operator | Process 5.6 | `{request_id: str}` |
| Log record | Process 6 | D3 | `{ts, event, data}` JSON line |
