# Plan — GUI Card Backs (Tk + Web), decoupled & animation-ready

Status: Implemented — procedural + random image backs and web serving are shipped;
animated-GIF playback landed on the web side. Remaining: Tk-side animated-GIF playback
(see `docs/PROGRESS-refactor.md`). Original design pass 2026-12-01. Owner decisions baked in:
- Backs are **GUI-only**, never encoded in deck/engine artifacts (CSV/JSON untouched).
- Applied **randomly per slot**, fully disconnected from card identity / image ids.
- Must support the **Python procedural** backing on the **Web** GUI too.
- Image files must reach the Web too.
- **Animated GIFs** may be backs → design must carry frames/durations end-to-end.

## Guiding principle
A back is chosen by **(slot position, seeded RNG)** only — never by which card sits there.
So supplying backs alongside a set changes nothing about the deck. Same source feeds Tk and Web.

## Current state (grounded in code)
- `WedgeCompositor.generate_back()` (`pasyans/deck.py:247`) draws ONE gold-on-indigo diamond-lattice
  + vignette, cached once (`_back`); Tk uses a single `_card_back_pil` for every face-down slot.
  → No per-card variety today; **not reachable from Web**.
- Web already has the two exact mechanisms we need (`pasyans/webserver.py`):
  - `_send_card_png` (:536): renders a composed **PIL → PNG bytes**, `content-type: image/png`, hard cache.
    = template for **procedural** backs over HTTP.
  - `_send_slot_png` (:571): streams **raw file bytes** with a `mimetypes`-derived type.
    = template for **image/GIF** backs (a `.gif` served here animates natively, zero server cost).

## Proposed architecture — `pasyans/backs.py` (new, shared)
```
BackAsset        # one selectable back
  kind: 'static' | 'animated'
  mime: 'image/png' | 'image/gif' | ...
  raw:  bytes | None          # original file bytes (GIF passthrough; avoids re-encode)
  frames: list[PIL.Image]     # decoded frames (1 for static)
  durations: list[int]        # ms per frame (animation timing)

BackSource (protocol) -> list[BackAsset]
  ProceduralBackSource(variants=N, seed, palette?, step?)   # generalises generate_back()
  FileBackSource(paths|dir|glob)                            # stills + animated GIFs

build_back_set(sources, rng) -> BackSet                     # ordered assets
BackAssigner(backset, rng)                                  # assign(slot)->asset index, random, stable per session
```
- `generate_back()` keeps its current look but delegates to a reusable
  `draw_procedural_back(sz, bg, palette, step, rng)` moved into `backs.py`; `deck.py` imports it.
  Default call reproduces today's image exactly (golden-testable). Variants vary seed/palette/step.
- `ProceduralBackSource(N=…)` yields N distinct lattice variants → real per-slot randomness.
- `FileBackSource` loads each file via PIL: if `n_frames>1` → animated (keep `raw` bytes + durations);
  else static. GIF/PNG/WebP all flow through the same asset shape.

## Assignment (decoupling guarantee)
- Mapping keyed by **slot coordinate** `(x,y)` under a **session-seeded RNG**, built once at startup.
  Both Tk and the Web server build the SAME map from the same seed → views agree, yet mapping is
  independent of cards/images. Re-roll = new seed. No card/image id ever consulted.

## Serving
### Web (`webserver.py`)
- New route **`/back/<x>/<y>.<ext>`** (mirrors `/slot/...` parsing):
  - resolve asset via the shared `BackAssigner` for that slot;
  - if `raw` (e.g. GIF) → stream bytes unchanged, `content-type` from mimetype (**animates natively**);
  - else render `frames[0]` (or requested frame) to PNG like `_send_card_png`.
- Optional **`/back.png`** → default/variant-0 back (matches current single-back behaviour).
- Cache headers: static backs `max-age=86400`; animated GIFs likewise (immutable per session seed).

### Tk (`pasyans4.py`)
- Replace single `_card_back_pil` with per-slot lookup from the same `BackSet`/`BackAssigner`.
- Animated asset → drive a `root.after(...)` timer cycling `frames[i]`→`PhotoImage` at `durations[i]`.

## Animation strategy (planned, not yet built)
- Uniform model everywhere: `frames[] + durations[]`. Static = 1 frame.
- **GIF**: passthrough original bytes on Web (browser animates); Tk loops frames client-side.
- **Procedural animation** (future): emit K lattice phases → encode GIF/APNG server-side or send a
  frame sequence; the asset interface already supports it, so no redesign later.
- Format preference TBD (see Q below).

## Config surface (TBD, see Q)
- CLI: `--back-dir <path>` (file backs), `--back-procedural [N]` (N variants), `--back-seed S`.
- Defaults when unset: **exactly today's behaviour** — one procedural back, applied to all slots.

## Phasing
1. **Extract** `draw_procedural_back()` into `backs.py`; `generate_back()` delegates; golden test locks pixel output. *(no behaviour change)*
2. Add `BackAsset/BackSource/ProceduralBackSource/FileBackSource/BackAssigner` + unit tests (incl. GIF frame parse).
3. **Web**: `/back/<x>/<y>` route (PNG render + GIF passthrough); board.html requests per-slot back.
4. **Tk**: per-slot backs + animation timer.
5. Wire CLI flags; document.

## Open questions
- **Q-A Animation format:** native **GIF** passthrough (simplest, universal) vs APNG/animated-WebP (smaller, needs browser checks)? Recommend GIF-first, extensible.
- **Q-B View consistency:** must Tk and Web show the *same* back per slot (shared session seed), or independently random? Recommend shared seed so operator + viewer match.
- **Q-C Procedural variety count:** how many procedural variants by default (e.g. 4–8)? Or "one per distinct slot up to N"?
- **Q-D Configuration:** prefer explicit `--back-*` flags (above), or auto-discover a conventional folder (e.g. `./backs/`) when present?
- **Q-E Fallback:** with NO backs configured, keep the single current procedural back (recommended) or hide backs entirely?


## Progress (as of 2026-12-02)

| Phase | Status | Notes |
|---|---|---|
| 1 — `pasyans/backs.py` core | ✅ Done | discovery, `BackAsset`, `BackAssigner`, procedural fallback |
| 2 — web `/back/r/c.png` + `gui_data` | ✅ Done | serves `asset.raw` with `asset.mime`; face-down = unassigned slot |
| 3 — Tk face-down back via `BackAssigner` | ✅ Done | `pasyans4` uses `assign(x,y)` → `frames[0]`; CLI `--back-dir/--back-seed` wired |
| 4 — per-slot variety + **animation timer** | 🔶 Partial | per-slot variety done; **animated-GIF playback in Tk NOT built** (desktop shows frame 0 only) |
| 5 — CLI flags + docs/tests | 🔶 Partial | flags + tests present; see note below |

**Animated GIF status:**
- **Web:** fully working & tested — `_read_asset` keeps original bytes for `n_frames>1`
  (`kind="animated"`), and both `/back` and slot-image routes stream raw bytes with
  `image/gif`, so browsers animate natively. Covered by `test_animated_gif_keeps_frames_and_raw`
  (unit) and `test_gif_passthrough_animates` (HTTP integration).
- **Tk (TODO):** rendering an animated back requires a client-side frame-cycling timer
  (`after(durations[i])`) over `BackAsset.frames`. Not implemented — this is the tracked
  "animating background gifs" item. Out of scope for Tier A; pairs naturally with the GUI work
  in the modular refactor.

## Void-slot default image (added 2026-12-05)

Void cells (`--void` / `--void-file`) no longer fall through to a card back. They show the
bundled `pasyans/web/waiting-rain_61.gif`, chosen by `backs.default_void_image_path()` and
applied by `cli.default_void_slot_images()`, which fills only the gaps: an explicit
`--slot-img` entry for a void cell still wins. Because the art arrives as a slot image, the
flag `--no-card-back-images` does not suppress it.

Same Tk limitation as animated backs: the grid renders frame 0 only; the web client does not
render void art at all yet (it knows a click landed on a void via `ClickResult(kind="void")`).
`utils/void_probe.py` boots the real app with `mainloop` stubbed and classifies each cell's
Tk photo by pixel colour — proof that exactly the void cells carry the rain image.
