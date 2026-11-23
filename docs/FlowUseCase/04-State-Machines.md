# 04 — State Machines

**Document ID:** PYP-FC-004  
**Version:** 1.0  
**Status:** Current

---

## SM-001 — Board Cell State Machine

Each cell on the board is in exactly one of the following states.

```
                    ┌─────────────────────────────────────────────────────┐
                    │                                                     │
                    ▼                                                     │
              ┌──────────┐    deal()     ┌──────────┐   click(first)  ┌──────────┐
              │  EMPTY   │──────────────▶│  FACE_UP │────────────────▶│SELECTED  │
              └──────────┘               └──────────┘                 └──────────┘
                    ▲                         │                              │
                    │                         │ click(second)                │
                    │                         ▼                              │
                    │                   ┌──────────┐    edges match?    ┌──────────┐
                    │                   │  PAIR_   │───────────────────▶│ MATCHED  │
                    │                   │ CHECKING │    NO              └──────────┘
                    │                   └──────────┘         │                │
                    │                         │               ▼                │
                    │                         │         ┌──────────┐          │
                    │                         │         │  FACE_UP │◀─────────┘
                    │                         │         │ (both)   │  clear selection
                    │                         │         └──────────┘  + mismatch anim
                    │                         │
                    │    reset()              │ right-click
                    │                         ▼
                    │                   ┌──────────┐
                    └───────────────────│ ROTATING │
                          reset()       └──────────┘
                                            │
                                            │ rotation complete
                                            ▼
                                        ┌──────────┐
                                        │ FACE_UP  │
                                        │(new rot) │
                                        └──────────┘
```

### State Definitions

| State | Description |
|-------|-------------|
| `EMPTY` | No card present (initial state before deal, or after match removal). |
| `FACE_UP` | Card is visible and interactive. |
| `SELECTED` | Card is highlighted as the first card of a potential pair. |
| `PAIR_CHECKING` | Two cards are selected; edge comparison is in progress. |
| `MATCHED` | Both cards have been removed from the active board. Terminal state until reset. |
| `ROTATING` | Card is animating a 90° rotation (right-click). Returns to `FACE_UP` with new rotation. |

### Transitions

| From | Event | To | Guard |
|------|-------|----|-------|
| `EMPTY` | `deal()` | `FACE_UP` | Card assigned to cell |
| `FACE_UP` | `click()` | `SELECTED` | No pending selection |
| `FACE_UP` | `click()` | `PAIR_CHECKING` | One card already selected |
| `SELECTED` | `click(same)` | `FACE_UP` | Click on same cell deselects |
| `PAIR_CHECKING` | edges match | `MATCHED` | Both cells transition |
| `PAIR_CHECKING` | edges differ | `FACE_UP` | Both cells revert; mismatch animation |
| `FACE_UP` | `right-click` | `ROTATING` | `show_card_rot()` called |
| `ROTATING` | animation done | `FACE_UP` | Rotation state updated |
| `MATCHED` | `reset()` | `EMPTY` | All cells cleared |
| any | `reset()` | `EMPTY` | Full board reset |

---

## SM-002 — Board (Global) State Machine

```
              ┌──────────┐
              │  IDLE    │  (no board dealt)
              └────┬─────┘
                   │ deal() / startup
                   ▼
              ┌──────────┐
     ┌───────▶│  ACTIVE  │  (board in play, cards clickable)
     │        └────┬─────┘
     │             │
     │             │ all cards matched
     │             ▼
     │        ┌──────────┐
     │        │COMPLETE  │  (board exhausted)
     │        └────┬─────┘
     │             │
     │             │ reset()
     │             ▼
     │        ┌──────────┐
     └────────│DEALING   │  (new deck generated, faces compositing)
              └──────────┘
```

### State Definitions

| State | Description |
|-------|-------------|
| `IDLE` | Application started but no board dealt yet. |
| `DEALING` | Deck generated; card faces being composited and placed. Transient state. |
| `ACTIVE` | Board is live. Operator and approved viewers can interact. |
| `COMPLETE` | All possible matches found. Board is read-only until reset. |

---

## SM-003 — Pairing Request State Machine

```
              ┌──────────────┐
              │   REQUESTED  │  (viewer submitted valid code)
              └──────┬───────┘
                     │
          ┌──────────┼──────────┐
          │          │          │
          ▼          ▼          ▼
   ┌───────────┐ ┌────────┐ ┌────────┐
   │ APPROVED  │ │ DENIED │ │ BLOCKED│
   └─────┬─────┘ └────────┘ └────────┘
         │                      ▲
         │ operator blocks      │ operator blocks
         │ (from approved)      │ (from pending)
         └──────────────────────┘
```

### State Definitions

| State | Description |
|-------|-------------|
| `REQUESTED` | Viewer submitted a valid pairing code. Awaiting operator decision. |
| `APPROVED` | Operator approved. Viewer has live board access. |
| `DENIED` | Operator denied. Viewer may request again (unless blocked). |
| `BLOCKED` | Operator blocked the device. All future requests return `403`. Terminal. |

### Transitions

| From | Event | To |
|------|-------|----|
| `REQUESTED` | operator approves | `APPROVED` |
| `REQUESTED` | operator denies | `DENIED` |
| `REQUESTED` | operator blocks | `BLOCKED` |
| `APPROVED` | operator blocks | `BLOCKED` |
| `DENIED` | viewer re-requests | `REQUESTED` |

---

## SM-004 — Web Bridge Session State Machine

```
              ┌──────────────┐
              │   CLOSED     │  (board not open to viewers)
              └──────┬───────┘
                     │ operator opens board
                     ▼
              ┌──────────────┐
              │    OPEN      │  (viewers may pair and interact)
              └──────┬───────┘
                     │
          ┌──────────┴──────────┐
          │                     │
          ▼                     ▼
   ┌─────────────┐      ┌─────────────┐
   │  VIEWING    │      │  INTERACTING│
   │ (SSE only)  │      │ (SSE + POST)│
   └─────────────┘      └─────────────┘
          │                     │
          └──────────┬──────────┘
                     │ operator closes board
                     ▼
              ┌──────────────┐
              │   CLOSED     │  (all viewers see "closed" overlay)
              └──────────────┘
```

### State Definitions

| State | Description |
|-------|-------------|
| `CLOSED` | Board is not accessible to viewers. New pair requests → `503`. |
| `OPEN` | Board is accessible. Viewers can pair, view, and click. |
| `VIEWING` | Viewer has an open SSE connection but has not clicked. |
| `INTERACTING` | Viewer has clicked at least one card this session. |

---

## SM-005 — Application Lifecycle State Machine

```
              ┌──────────┐
              │  STARTUP │  (CLI parsing, config resolution)
              └────┬─────┘
                   │
          ┌────────┴────────┐
          │                 │
          ▼                 ▼
   ┌────────────┐    ┌────────────┐
   │  DRY_RUN   │    │ SELF_TEST  │  (transient; exits immediately)
   └────────────┘    └────────────┘
          │                 │
          ▼                 ▼
       EXIT(0)          EXIT(0|1)

              ┌──────────┐
              │  STARTUP │
              └────┬─────┘
                   │ normal launch
                   ▼
              ┌──────────┐
              │   GUI    │  (Tk mainloop active)
              │  RUNNING │
              └────┬─────┘
                   │
          ┌────────┴────────┐
          │                 │
          ▼                 ▼
   ┌────────────┐    ┌────────────┐
   │ WEB_ACTIVE │    │ WEB_INACTIVE│
   └─────┬──────┘    └─────┬──────┘
         │                 │
         └────────┬────────┘
                  │ quit_clicked() / window close
                  ▼
              ┌──────────┐
              │SHUTDOWN  │  (web server shutdown, Tk destroy)
              └────┬─────┘
                   │
                   ▼
                EXIT(0)
```

---

## SM-006 — SSE Connection State Machine

```
              ┌──────────────┐
              │ DISCONNECTED │
              └──────┬───────┘
                     │ GET /events
                     ▼
              ┌──────────────┐
              │  CONNECTING  │  (server validates token)
              └──────┬───────┘
                     │
          ┌──────────┴──────────┐
          │                     │
          ▼                     ▼
   ┌─────────────┐      ┌─────────────┐
   │  CONNECTED  │      │  REJECTED   │  (401/403)
   └──────┬──────┘      └─────────────┘
          │
          │  keepalive every 15s
          │  board_update events
          │
          ├─── connection drop ───▶ DISCONNECTED (browser auto-retries)
          │
          ├─── operator blocks ───▶ DISCONNECTED (server closes stream)
          │
          └─── board_closed ──────▶ CONNECTED (viewer sees overlay, stream stays open)
```
