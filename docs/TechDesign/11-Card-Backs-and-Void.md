# 11 — Card Backs & Void

**Document ID:** PYP-TD-011  
**Version:** 1.1 · **Last updated:** 2026-12-16  
**Status:** Current  
**Modules:** `pasyans/backs.py` (+ CLI surface in `pasyans/cli.py`, board state in `pasyans/model.py`)

---

## 1. Purpose

Every face-down card needs a back image, and out-of-play cells need their own
look so players read them as "not part of the game" rather than another back.
`pasyans/backs.py` owns both: procedural back generation, user-art discovery,
per-slot assignment, animation timing helpers, and the packaged void-slot
image. The GUI converts these to `ImageTk.PhotoImage` exactly as it does for
faces (`pasyans/faces.py`); the web bridge consumes only the assigner.

There is no separate void module: void *cells* are model state
(`BoardModel.void_cells`, fed by `--void` / `--void-file` parsing in
`cli.py`), while the void *appearance* comes from `default_void_image_path()`
here, overridden per-run by `--slot-img-file`.

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `BACK_MODES` | tuple `("pattern", "gifs", "sources")` | Accepted values for `--card-backs`; CLI also accepts `random` as an alias for `sources` |
| `default_back_dir()` | function | `<script_dir>/assets/backs` — the conventional drop-in location for user back art |
| `default_back_paths()` | function | Default search roots used when no `--back-dir` is given |
| `default_void_image_path()` | function | Packaged image shown by void slots that have no explicit `--slot-img`, or `None` when not shipped |
| `draw_procedural_back(sz, bg)` | function | Deterministic vector-style pattern back at size `sz` — the zero-asset fallback |
| `BackAsset` | dataclass | One decoded back asset: source path, mime type, frame payloads + durations (single-frame assets carry one frame) |
| `frame_durations_ms(asset)` | function | Per-frame durations; missing entries fall back to the asset's average delay |
| `total_duration_ms(asset)` | function | Loop length of the animation |
| `frame_index_at(asset, elapsed_ms)` | function | Frame index at wall-clock offset — same math on Tk and browser sides |
| `next_frame_delay_ms(asset, elapsed_ms)` | function | Delay until the next frame, for scheduling repaints |
| `discover_back_paths(roots)` | function | Image files under each root (recursive), sorted; skips non-decodable files |
| `build_assets(mode, dirs, ...)` | function | Resolve mode + directories into the ordered asset list; empty list means "use procedural" |
| `BackAssigner` | class | Maps `(x, y)` → asset index deterministically |
| `build_back_assigner(...)` | function | Convenience constructor wiring `build_assets` + `BackAssigner` |

### Assignment rule

`BackAssigner.index_for(x, y)` hashes `f"{seed}:{x}:{y}"` with SHA-256 and takes
the first four bytes modulo the asset count. Same seed + grid ⇒ identical
mapping across runs, views, and restarts. Seed selection: `--back-seed`, else
`--seed`, else a fresh value each run (logged).

---

## 3. Modes

| Mode | Assets used | Fallback |
|------|------------|----------|
| `pattern` | none — every slot gets `draw_procedural_back()` | n/a |
| `gifs` | animated images discovered under the back roots | procedural if none found |
| `sources` | all decodable images under the back roots (static + animated) | procedural if none found |

Directories: explicit `--back-dir` entries (repeatable) win; otherwise the
defaults plus auto-discovered `./backs/` under the web and source-image
directories. An explicit directory that yields nothing falls back to
procedural rather than silently mixing sources (decision B2).

Animation: GIF/APNG/WebP multi-frame assets decode once at startup; both views
animate via `frame_index_at()` against a shared start timestamp, so Tk and
browser show the same frame at the same time.

Void cells: `--void '[[col,row],...]'` (positive indices count from top/left,
negative from bottom/right) and/or `--void-file` (JSON file, read first, then
merged with `--void`). Cells never hold cards and render the packaged void
image (or `--slot-img-file` override) instead of a back.

Web delivery: `/back/<x>/<y>` serves the assigned asset bytes with its mime
type (localhost-only like other media routes); the client animates with the
same frame-index math.

---

## 4. Dependencies

| From | Imports | Reason |
|------|---------|--------|
| `pasyans/backs.py` | `pathlib`, `random`, `hashlib`, `typing` | stdlib only |
| `pasyans/backs.py` | `PIL.Image`, `PIL.ImageDraw` | rendering + asset decode |
| `pasyans/backs.py` | `pasyans.imageio` | shared save/decode defaults |

Consumers: `pasyans/app.py` imports the full bundle (assets, drawing, timing);
`pasyans/webserver.py` imports only `BackAssigner` for `/back/` routing;
`pasyans4.py` reaches them through those. Nothing else imports this module.

---

## 5. Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| B1 | Procedural fallback always available | the app must run with zero binary assets (tests, fresh clones) |
| B2 | Explicit CLI dir wins-or-falls-back, never merges | avoids half-user/half-procedural decks that change between launches |
| B3 | Assignment fixed at construction | repaint stability; matches deck-shuffle determinism philosophy |
| B4 | Void gets its own design | players read the out-of-play slot as a different object, not "another back" |
