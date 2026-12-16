# 02 — Deck Engine

**Document ID:** PYP-TD-002  
**Version:** 1.1 · **Last updated:** 2026-12-15  
**Status:** Current  
**Modules:** `pasyans/deck.py` (`CardDataGenerator`, `WedgeCompositor`), `pasyans/compose.py` (shared card-set composition library; formerly `utils/compose_set.py`)

---

## 1. Purpose

The Deck Engine is responsible for:

1. **Generating** a card-edge matrix — a numpy array where each cell holds the
   edge values that determine match relationships between adjacent cards.
2. **Compositing** card face images — rendering the four-edge wedge layout onto
   a square image using Pillow, so the GUI and web bridge can display them.

The engine is pure computation: it reads source images from disk but performs
no I/O beyond that. It has no knowledge of the board model, the GUI, or the
web server.

---

## 2. Public Interface

### `pasyans/deck.py`

| Symbol | Type | Description |
|--------|------|-------------|
| `CardDataGenerator` | `class` | Generates the card-edge matrix from a source directory |
| `CardDataGenerator.__init__(source_dir, card_size, seed, ...)` | constructor | Configures the generator |
| `CardDataGenerator.generate()` | `() -> numpy.ndarray` | Produces the full edge matrix |
| `WedgeCompositor` | `class` | Composites a single card face image from edge values |
| `WedgeCompositor.__init__(source_images, card_size)` | constructor | Loads source images, sets geometry |
| `WedgeCompositor.generate_face(card_id, rot)` | `(int, int) -> PIL.Image` | Renders one card face |

### `utils/compose_set.py`

| Symbol | Type | Description |
|--------|------|-------------|
| `card_id_to_stem(c)` | `(int) -> str` | Maps integer card ID to filename stem (e.g. `-7 → "RGCard-m07"`) |
| `stem_to_card_id(s)` | `(str) -> int` | Inverse of `card_id_to_stem` |
| `WedgeGeometry` | `dataclass` | Geometric parameters for the wedge compositor |
| `compute_geometry(card_size)` | `(int) -> WedgeGeometry` | Derives all wedge dimensions from card size |

---
#### `utils/compose_set.py` → `pasyans/compose.py` (shared card-set library)

The composition library now lives in the package as `pasyans/compose.py`;
`utils/compose_set.py` remains only as a thin backward-compat shim re-exporting
it (see [TechDesign/10 §2](./10-Card-Set-Authoring.md)). Canonical symbols:
`Source`, `load_pool`, `source_img`, `stamp_source_number`, `half_triangle`,
`solve_rotation`, `place_mask`, plus the stem-mapping helpers used by
`card_id_to_stem()` / `stem_to_card_id()` — the single source of truth for the
naming convention.

---

## 4. Edge Matrix Structure

The card-edge matrix is a 2D numpy array of shape `(rows, cols)` where each
cell contains a tuple of four edge values:

```
┌─────────────────────────────────┐
│           top edge              │
│     ┌───────────────────┐       │
│left │                   │ right │
│edge │    card face      │ edge  │
│     │                   │       │
│     └───────────────────┘       │
│         bottom edge             │
└─────────────────────────────────┘
```

Two adjacent cards **match** when their shared edge values are equal. The
`edge_range` parameter controls the maximum edge value, which determines the
probability of accidental matches.

### Generation Algorithm

```
generate():
    1. Load source image stems from source_dir
    2. Validate: count >= required cells
    3. Seed RNG (numpy.random.default_rng(seed))
    4. If match_once:
         _generate_match_once() → each card used exactly once
       Else:
         _generate_standard() → cards may repeat
    5. Assign edge values to each cell
    6. Return matrix
```

---

## 5. Wedge Compositor

The `WedgeCompositor` renders a card face by compositing four source images
(one per edge) into a square canvas using a wedge/diamond geometry:

```
        ┌──────────────┐
        │╲    top     ╱│
        │  ╲        ╱  │
        │    ╲    ╱    │
        │  ╱    ╲  ╲   │
        │╱ left  ╲right│
        │  ╲    ╱  ╱   │
        │    ╲╱       │
        │   bottom     │
        └──────────────┘
```

Each edge's source image is cropped and rotated to fill its wedge region.
The `rot` parameter (0–3) rotates the entire face by 90° increments, which
changes which edge values are visible on which side.

### Geometry Computation

`compute_geometry(card_size)` derives all pixel coordinates from the card
size parameter. The geometry is cached per `WedgeCompositor` instance.

---

## 6. Internal Design

### `CardDataGenerator`

- **Source loading:** Scans `source_dir` for files matching the `RGCard-pNN`
  / `RGCard-mNN` pattern. Builds a list of valid card IDs.
- **RNG:** Uses `numpy.random.default_rng()` (PCG64). Seeded from `--seed`
  or OS entropy. The generator instance is stored so `reset()` can re-draw.
- **`match_once` mode:** Produces a permutation of available card IDs rather
  than sampling with replacement. Guarantees no duplicate faces.
- **Edge assignment:** Each cell gets four edge values drawn uniformly from
  `[0, edge_range)`. The `find_matches()` pass in `BoardModel` then identifies
  which adjacent pairs share an edge value.

### `WedgeCompositor`

- **Image cache:** Source images are loaded once at construction and held as
  PIL `Image` objects. Faces are composited on demand and cached by
  `(card_id, rot)` key.
- **Thread safety:** The compositor is called from both the Tk main thread
  (GUI rendering) and web server threads (PNG serving). The PIL image cache
  is protected by a `threading.Lock`.
- **Output format:** `generate_face()` returns a PIL `Image` in RGBA mode.
  The web view provider converts to PNG bytes; the GUI converts to a Tk
  `PhotoImage`.

---

## 7. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `deck.py` | `numpy`, `PIL`, `pathlib`, `logging` | RNG, imaging, file access |
| `compose_set.py` | `math`, `dataclasses` | Geometry computation |

`deck.py` imports `compose_set` via a runtime `sys.path` hack (the `utils/`
directory is not a package). This is acknowledged as technical debt; mypy is
configured with `ignore_missing_imports` for `compose_set.*`.

---

## 8. Thread Safety

| Resource | Protection |
|----------|------------|
| `WedgeCompositor._face_cache` | `threading.Lock` |
| `CardDataGenerator` RNG | Single-threaded (called only during deal/reset on main thread) |
| Source image list | Read-only after construction |

---

## 9. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| Source directory empty | `CardDataGenerator.__init__` | Raises `FileNotFoundError` |
| Insufficient source images | `generate()` | Raises `ValueError` with count of available vs. required |
| Invalid card ID in compositor | `generate_face()` | Raises `KeyError` |
| Corrupt source image | PIL load | Raises `UnidentifiedImageError`; propagates to caller |

---

## 10. Testing

- `utils/tests/test_deck.py` covers:
  - Matrix shape and dtype
  - Deterministic output with fixed seed
  - `match_once` produces no duplicates
  - Edge values within `[0, edge_range)`
- `utils/tests/test_compose_set.py` covers:
  - `card_id_to_stem` / `stem_to_card_id` round-trip
  - Geometry computation for various card sizes
  - Wedge compositor output dimensions

---

## 11. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | numpy for edge matrix | Vectorised match detection in `BoardModel` is O(1) per lookup |
| D2 | PCG64 RNG | Fast, well-distributed, reproducible with seed |
| D3 | In-memory face cache | Avoids re-compositing the same face on every render; bounded by deck size |
| D4 | `sys.path` hack for `compose_set` | Historical; `utils/` predates the package refactor. Flagged for future cleanup |
| D5 | Signed integer card IDs | Natural mapping to positive/negative card families; simple arithmetic |
