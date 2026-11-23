# 03 — Board Model

**Document ID:** PYP-TD-003  
**Version:** 1.0  
**Status:** Current  
**Module:** `pasyans/model.py`

---

## 1. Purpose

`BoardModel` is the **single authoritative source of board state**. It is a
pure-Python class with no I/O, no Tkinter, and no network dependencies. Every
view — the Tkinter GUI and the web bridge — reads from and writes to the same
`BoardModel` instance.

The model owns:
- The card-edge matrix (from `CardDataGenerator`)
- The current board layout (which card is in which cell)
- Match state (which cells have been matched and removed)
- Selection state (which cell is currently selected as the first card of a pair)
- Rotation state (per-cell rotation offset)

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `BoardModel` | `class` | Pure board state machine |
| `BoardModel.__init__(matrix, rows, cols, match_once)` | constructor | Initialises from edge matrix |
| `BoardModel.click(x, y)` | `(int, int) -> ClickResult` | Process a click at cell `(x, y)` |
| `BoardModel.match_cards()` | `() -> None` | Remove the current matched pair from the board |
| `BoardModel.find_matches()` | `() -> dict` | Pre-compute the full match map for the current layout |
| `BoardModel.reset()` | `() -> None` | Clear all state; ready for a new deal |
| `BoardModel.show_card_rot(x, y, r)` | `(int, int, int) -> None` | Set rotation for cell `(x, y)` |
| `BoardModel.snapshot()` | `() -> dict` | Serialisable snapshot of current board state (for SSE) |
| `ClickResult` | `NamedTuple` | `(matched: bool, card_id: int, rot: int)` |
| `UNSET_CARD` | `int` | Sentinel value for empty cells (`-999`) |

---

## 3. Data Structures

### Internal State

```python
class BoardModel:
    _matrix: numpy.ndarray      # shape (rows, cols, 4) — edge values per cell
    _layout: numpy.ndarray      # shape (rows, cols) — card ID per cell
    _matched: numpy.ndarray     # shape (rows, cols) — bool: is cell matched?
    _rotations: numpy.ndarray   # shape (rows, cols) — int: rotation 0-3
    _selected: tuple | None     # (x, y) of first-selected cell, or None
    _match_map: dict            # {(x,y): [(x2,y2), ...]} pre-computed matches
    _match_once: bool           # each card can match at most once
```

### `ClickResult`

```python
class ClickResult(NamedTuple):
    matched: bool    # True if this click completed a pair
    card_id: int     # card identity at the clicked cell (-1 if empty)
    rot: int         # current rotation state of the clicked cell
```

---

## 4. Click Processing Algorithm

```
click(x, y):
    │
    ├── [DECISION: cell is empty or already matched?]
    │     YES → return ClickResult(matched=False, card_id=-1, rot=0)
    │
    ├── [DECISION: no pending selection?]
    │     YES → set _selected = (x, y)
    │           return ClickResult(matched=False, card_id=layout[x,y], rot=rotations[x,y])
    │
    ├── [DECISION: clicked same cell as selection?]
    │     YES → clear _selected
    │           return ClickResult(matched=False, card_id=layout[x,y], rot=rotations[x,y])
    │
    ├── [DECISION: edges match between _selected and (x,y)?]
    │     NO  → clear _selected
    │           return ClickResult(matched=False, card_id=layout[x,y], rot=rotations[x,y])
    │
    └── YES → match_cards()
              return ClickResult(matched=True, card_id=layout[x,y], rot=rotations[x,y])
```

### Edge Matching Rule

Two cells `(x1, y1)` and `(x2, y2)` match when they are **adjacent** (share an
edge) AND the shared edge values are equal:

```
(x1, y1) right edge == (x2, y2) left edge   if x2 == x1+1, y2 == y1
(x1, y1) bottom edge == (x2, y2) top edge    if x2 == x1,   y2 == y1+1
```

Rotation affects which edge value is on which side. A card rotated by `r`
positions has its edges shifted by `r` in the cyclic order `[top, right, bottom, left]`.

---

## 5. Match Map Pre-computation

`find_matches()` scans the entire board and builds a dictionary mapping each
cell to its list of matching neighbours. This is called once after deal and
once after reset. It enables O(1) lookup during click processing.

```python
def find_matches(self) -> dict:
    match_map = {}
    for x in range(self._rows):
        for y in range(self._cols):
            if self._matched[x, y]:
                continue
            neighbours = self._adjacent_unmatched(x, y)
            matches = [n for n in neighbours if self._edges_match((x, y), n)]
            if matches:
                match_map[(x, y)] = matches
    self._match_map = match_map
    return match_map
```

---

## 6. Snapshot for Web Bridge

`snapshot()` returns a JSON-serialisable dict that the web server pushes to
viewers via SSE:

```python
def snapshot(self) -> dict:
    return {
        "rows": self._rows,
        "cols": self._cols,
        "cells": [
            {
                "x": x, "y": y,
                "card_id": int(self._layout[x, y]),
                "matched": bool(self._matched[x, y]),
                "rot": int(self._rotations[x, y]),
            }
            for x in range(self._rows)
            for y in range(self._cols)
        ],
    }
```

---

## 7. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `model.py` | `numpy`, `typing` | Array state, type hints |

`model.py` has **zero** dependencies on other `pasyans/` modules. It is the
innermost layer of the architecture.

---

## 8. Thread Safety

`BoardModel` itself is **not thread-safe**. It relies on the caller to
serialise access:

- The Tk main thread calls `click()` and `reset()` directly (single-threaded).
- The web server thread calls `click()` under `WebServer._model_lock`.
- `snapshot()` is called by the web server under the same lock.

This design keeps the model simple and avoids lock contention in the common
case (local-only play with no web bridge).

---

## 9. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| Click on out-of-bounds cell | `click()` | Returns `ClickResult(matched=False, card_id=-1)` |
| Click on already-matched cell | `click()` | Returns `ClickResult(matched=False, card_id=-1)` |
| `match_cards()` with no selection | `match_cards()` | No-op (defensive) |
| Matrix shape mismatch | `__init__` | Raises `ValueError` |

---

## 10. Testing

- `utils/tests/test_model.py` covers:
  - Click on empty cell → `matched=False, card_id=-1`
  - First click → selection set, `matched=False`
  - Second click (no match) → selection cleared, `matched=False`
  - Second click (match) → `matched=True`, both cells marked
  - `match_once` mode: matched cells cannot be re-selected
  - `reset()` clears all state
  - `find_matches()` correctness on known layouts
  - Rotation affects edge comparison
  - `snapshot()` structure and serialisability

---

## 11. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | Pure model, no callbacks | Views poll or are notified externally; model has no knowledge of views |
| D2 | numpy arrays for state | Vectorised operations; consistent with deck engine |
| D3 | `NamedTuple` for `ClickResult` | Immutable, destructurable, JSON-friendly |
| D4 | `UNSET_CARD = -999` sentinel | Distinct from valid card IDs (which are small signed ints) |
| D5 | Pre-computed match map | Avoids O(n²) scan on every click; rebuilt only on deal/reset |
| D6 | No internal locking | Simplicity; caller owns the concurrency strategy |
