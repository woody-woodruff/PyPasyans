# 08 — GUI Data

**Document ID:** PYP-TD-008  
**Version:** 1.0  
**Status:** Current  
**Module:** `pasyans/gui_data.py`

---

## 1. Purpose

The GUI Data module provides data-loading helpers that bridge the gap between
the deck engine's internal representations and the formats the Tkinter GUI
needs for rendering. It handles:

- Card ID ↔ filename stem mapping for image loading
- Source directory scanning and validation
- Colour constant definitions for the Tkinter theme
- Board layout coordinate calculations

This module exists to keep `pasyans4.py` focused on event routing and widget
management, pushing data-preparation logic into a testable, Tk-free module.

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `scan_source_dir(path)` | `(Path) -> list[int]` | Returns sorted list of valid card IDs found in directory |
| `validate_sources(ids, required)` | `(list[int], int) -> None` | Raises `ValueError` if insufficient cards |
| `cell_to_canvas(x, y, card_size, gap, margin)` | `(...) -> tuple[int,int]` | Board cell → canvas pixel coordinates |
| `canvas_to_cell(px, py, card_size, gap, margin)` | `(...) -> tuple[int,int]` | Canvas pixel → board cell coordinates |
| `COLOURS` | `dict[str, str]` | Named colour constants for the Tk theme |

---

## 3. Colour Constants

```python
COLOURS = {
    "background":    "#2d2d2d",
    "card_face":     "#f5f0e8",
    "card_border":   "#8b7355",
    "selected":      "#4a90d9",
    "matched":       "#3d6b3d",
    "mismatch":      "#c0392b",
    "status_text":   "#e0e0e0",
    "toolbar":       "#3c3c3c",
}
```

These are referenced by `pasyans4.py` when creating canvas items and widgets.
Centralising them here allows theme changes without touching the GUI controller.

---

## 4. Coordinate Mapping

### Board Cell → Canvas Pixels

```python
def cell_to_canvas(x, y, card_size, gap, margin):
    px = margin + x * (card_size + gap)
    py = margin + y * (card_size + gap)
    return px, py
```

### Canvas Pixels → Board Cell

```python
def canvas_to_cell(px, py, card_size, gap, margin):
    x = (px - margin) // (card_size + gap)
    y = (py - margin) // (card_size + gap)
    # Validate bounds
    if x < 0 or y < 0:
        return -1, -1
    return x, y
```

The inverse mapping is used in click handlers to translate mouse coordinates
to board cells. Out-of-bounds clicks return `(-1, -1)`, which `BoardModel`
treats as an invalid cell.

---

## 5. Source Directory Scanning

```python
def scan_source_dir(path: Path) -> list[int]:
    ids = []
    for f in path.iterdir():
        if f.suffix.lower() == ".png":
            stem = f.stem
            try:
                card_id = stem_to_card_id(stem)
                ids.append(card_id)
            except ValueError:
                continue  # skip non-card images
    return sorted(ids)
```

This uses `stem_to_card_id()` from `utils/compose_set.py` as the single
source of truth for the naming convention.

---

## 6. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `gui_data.py` | `pathlib`, `typing` | File scanning, type hints |
| `gui_data.py` | `utils.compose_set` (via sys.path) | `stem_to_card_id` |

The module does **not** import `tkinter` or `PIL`. It is fully headless and
testable without a display.

---

## 7. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| Source directory doesn't exist | `scan_source_dir()` | Raises `FileNotFoundError` |
| No valid card images found | `scan_source_dir()` | Returns empty list; caller checks |
| Insufficient cards | `validate_sources()` | Raises `ValueError` with count details |
| Click outside board bounds | `canvas_to_cell()` | Returns `(-1, -1)` sentinel |

---

## 8. Testing

- `utils/tests/test_gui_data.py` covers:
  - `scan_source_dir()` with valid directory → correct card IDs
  - `scan_source_dir()` with non-card files → skipped
  - `validate_sources()` raises on insufficient count
  - `cell_to_canvas` / `canvas_to_cell` round-trip
  - Out-of-bounds canvas coordinates → `(-1, -1)`
  - Colour dict completeness (all expected keys present)

---

## 9. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | Tk-free module | Testable without display; keeps Tk imports isolated to `pasyans4.py` |
| D2 | Integer pixel coordinates | Tkinter canvas uses integer positions; avoids float rounding issues |
| D3 | Colour dict over class | Simple, JSON-serialisable, easy to extend for theming |
| D4 | Reuse `stem_to_card_id` | Single source of truth for naming convention; no duplication |
