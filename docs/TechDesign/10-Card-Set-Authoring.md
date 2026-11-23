# 10 — Card-Set Authoring Toolchain

**Document ID:** PYP-TD-010  
**Version:** 1.0  
**Status:** Current  
**Modules:** `utils/make_set.py`, `utils/compose_set.py`, `pasyans-wizard.py`

---

## 1. Purpose

The Card-Set Authoring toolchain is an **offline pipeline** that transforms
raw artwork images into a validated `--sources` directory ready for use by
the deck engine. It consists of three components:

| Component | Role |
|-----------|------|
| `utils/compose_set.py` | Shared library: wedge geometry, compositor, ID↔stem mapping |
| `utils/make_set.py` | CLI tool: batch-processes raw images into numbered output files |
| `pasyans-wizard.py` | Guided Tkinter wizard for authors who prefer a GUI |

The toolchain runs **outside** the main application. Its output is a directory
of numbered PNG files that `CardDataGenerator` consumes at runtime.

---

## 2. Public Interface

### `utils/compose_set.py`

| Symbol | Type | Description |
|--------|------|-------------|
| `card_id_to_stem(c)` | `(int) -> str` | Integer card ID → filename stem |
| `stem_to_card_id(s)` | `(str) -> int` | Filename stem → integer card ID |
| `WedgeGeometry` | `dataclass` | All pixel coordinates for wedge layout |
| `compute_geometry(card_size)` | `(int) -> WedgeGeometry` | Derive geometry from card size |
| `composite_wedge(images, geometry, rot)` | `(...) -> PIL.Image` | Render one face from four edge images |

### `utils/make_set.py`

| Symbol | Type | Description |
|--------|------|-------------|
| `main()` | `() -> None` | CLI entry point |
| `ingest_sources(input_dir)` | `(Path) -> list[PIL.Image]` | Load and validate raw images |
| `write_output(images, output_dir)` | `(list, Path) -> None` | Write numbered PNG files |
| `validate_output(output_dir)` | `(Path) -> bool` | Verify naming, count, dimensions |

### `pasyans-wizard.py`

| Symbol | Type | Description |
|--------|------|-------------|
| `main()` | `() -> None` | Tkinter wizard entry point |
| `AuthoringWizard` | `class` | Multi-step guided form |

---

## 3. Card ID ↔ Stem Convention

The naming convention is the **single source of truth** shared across the
entire codebase:

```
Positive cards:  RGCard-p01.png, RGCard-p02.png, ..., RGCard-pNN.png
Negative cards:  RGCard-m01.png, RGCard-m02.png, ..., RGCard-mNN.png
```

Mapping:
```python
card_id_to_stem(7)   → "RGCard-p07"
card_id_to_stem(-7)  → "RGCard-m07"
stem_to_card_id("RGCard-p07")  → 7
stem_to_card_id("RGCard-m07")  → -7
```

Zero is not a valid card ID. The function raises `ValueError` for stems that
don't match the pattern.

---

## 4. Wedge Geometry

### Layout

A card face is divided into four triangular wedge regions, one per edge:

```
        ┌──────────────────┐
        │╲       T        ╱│
        │  ╲            ╱  │
        │ L  ╲        ╱  R │
        │      ╲    ╱      │
        │        ╲╱        │
        │        ╱╲        │
        │ B    ╱  ╲        │
        │    ╱      ╲      │
        │  ╱          ╲    │
        └──────────────────┘
```

### `WedgeGeometry` Dataclass

```python
@dataclass
class WedgeGeometry:
    card_size: int          # total card width/height in pixels
    center_x: int           # center point x
    center_y: int           # center point y
    top_triangle: list      # [(x,y), ...] polygon vertices
    right_triangle: list
    bottom_triangle: list
    left_triangle: list
```

`compute_geometry(card_size)` derives all coordinates from the single
`card_size` parameter using simple proportional math.

---

## 5. Make-Set Pipeline

```
python3 utils/make_set.py --input <raw_dir> --output <sources_dir> [--size 120]
    │
    ▼
[1] Ingest raw images from input_dir
    │   - Validate format (PNG/JPEG)
    │   - Validate dimensions (square, ≥ minimum size)
    │   - Sort by filename for deterministic ordering
    │
    ▼
[2] Assign card IDs
    │   - First half → positive IDs (1..N)
    │   - Second half → negative IDs (-1..-N)
    │   - Or: author provides a manifest file
    │
    ▼
[3] Composite wedge faces
    │   - For each card: composite four edge images into one face
    │   - Apply rotation variants (rot 0-3) if requested
    │
    ▼
[4] Write numbered output
    │   - RGCard-p01.png, RGCard-p02.png, ...
    │   - RGCard-m01.png, RGCard-m02.png, ...
    │
    ▼
[5] Validate output
    │   - Check file count matches expected
    │   - Check naming convention
    │   - Check all images are valid PNGs with correct dimensions
    │
    ▼
[6] Report success / failure
```

---

## 6. Wizard Flow

```
pasyans-wizard.py
    │
    ▼
[Step 1] Select input directory (raw artwork)
    │
    ▼
[Step 2] Configure: card size, split axis, match-once mode
    │
    ▼
[Step 3] Preview: show first few composited faces
    │
    ▼
[Step 4] Select output directory
    │
    ▼
[Step 5] Run make_set pipeline (calls make_set functions)
    │
    ▼
[Step 6] Report results; offer to open output in Finder
```

The wizard is a thin Tkinter wrapper around `make_set.py` functions. It adds
no logic of its own beyond file dialogs and progress display.

---

## 7. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `compose_set.py` | `math`, `dataclasses`, `PIL` | Geometry, imaging |
| `make_set.py` | `argparse`, `pathlib`, `PIL` | CLI, file I/O, imaging |
| `make_set.py` | `utils.compose_set` | Geometry, compositor, ID mapping |
| `pasyans-wizard.py` | `tkinter`, `filedialog` | GUI wizard |
| `pasyans-wizard.py` | `utils.make_set` | Pipeline functions |

---

## 8. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| Input directory empty | `ingest_sources()` | Prints error, exits code 1 |
| Non-square images | `ingest_sources()` | Warns and skips; continues with valid images |
| Insufficient images for grid | `main()` | Reports required vs. available, exits code 1 |
| Output directory not writable | `write_output()` | Raises `PermissionError`; wizard shows error dialog |
| Validation failure | `validate_output()` | Reports specific failures; exits code 1 |

---

## 9. Testing

- `utils/tests/test_compose_set.py` covers:
  - `card_id_to_stem` / `stem_to_card_id` round-trip for positive, negative, edge cases
  - `compute_geometry()` output dimensions match `card_size`
  - `composite_wedge()` produces image of correct size
  - Invalid stems raise `ValueError`
- `utils/tests/test_make_set.py` covers:
  - Full pipeline with synthetic test images
  - Output validation catches naming errors
  - Output validation catches dimension mismatches

---

## 10. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | `compose_set.py` as shared library | Geometry and ID mapping used by both runtime (deck.py) and authoring (make_set.py); single source of truth |
| D2 | `sys.path` hack for imports | `utils/` is not a package; historical decision, flagged for future cleanup |
| D3 | Wizard wraps make_set, no logic | Avoids duplicating pipeline logic; wizard is pure UI |
| D4 | Deterministic ID assignment | Sorted filename order ensures reproducible output for a given input set |
| D5 | Validation as separate step | Catches issues early; author gets actionable feedback before using the set |
