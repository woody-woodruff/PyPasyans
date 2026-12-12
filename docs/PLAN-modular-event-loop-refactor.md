# PyPasyans — Modular Core & Single Event Loop (Refactor Plan)

**Version:** 0.9.0
**Last updated:** 2026-12-11
**Status:** In progress — Phases 0–2 done, Phase 3c well advanced; remaining work sequenced in §14 below (`docs/PROGRESS-refactor.md` archived); supersedes the incremental extractions begun in v0.7.0. **Update 2026-12-04:** the command mutation/dispatch seam is now extracted into `pasyans/pump.py` (`apply_command` / `dispatch` / `drain_pairing_clicks`, unit-tested; coverage 78→85%). **Update 2026-12-04 (later):** Phase 3c increment 2 landed — `pasyans/app.py::AppController` now owns one ordered pump step (publish queued browser clicks, drain FIFO through the injected sinks, then reconcile under the version guard), `pasyans4._event_pump` only runs it and re-arms, and both legacy pollers plus their `PASYANS_LEGACY_LOOPS=1` escape hatch are deleted. **Update 2026-12-11:** both done — `AppController` extracted, `run(args)` is the entry point, `main()` is an argv shim, CLI modes hoisted to `run_cli_mode`. **Next = the Tk tail, sequenced in §14 step 5.**
**Scope:** Decompose the `pasyans4.py` view-controller God-object; unify all input
through one Tk-owned event loop; cleanly segregate card *generation* from card
*image rendering* so either can run eagerly or lazily.

---

## 1. Why

`pasyans4.py` (~1679 lines) is the last monolith. Since v0.7.0 we have already
carved out `pasyans/webview.py`, `gui_data.py`, and `gui_dialogs.py`, and the
game *rules* already live in the pure `pasyans/` package with `model.click()` as
the single mutation point. What remains entangled in `pasyans4.py`:

- **Module-level mutable globals** — `card_list`, `mystic_seed`, `GRID_ROWS/COLS`,
  the image cache (`images`, `_images_lock`, `_img_src`, `compositor`),
  `pairing_store`, `_web_server`, `_last_version`. Every handler reaches for them
  via `global`, which is why the file resists testing and reuse.
- **Two independent polling pumps** driven by `root.after`:
  - `_drain_web_clicks` — polls the `PairingStore` deque every `WEB_CLICK_DRAIN_MS`
    (100 ms) to pull inbound web clicks onto the Tk thread.
  - `_poll_remote_changes` — polls the model `version` every `REMOTE_POLL_MS`
    (2000 ms) as a safety-net repaint for missed SSE pushes / lazily generated faces.
- **Image-face generation is welded into the click path** — `click_card()` calls
  `compositor.generate_face(card)` inline (guarded by `_images_lock`) and decides
  overlay-vs-sync heuristics there. Game logic, pixel synthesis, and view refresh
  share one function body.

### Design goals (from stakeholders)
1. **Tk owns every event.** The web server neither mutates state nor runs its own
   retry/poll loop; it *publishes* commands into, and *subscribes* to notifications
   from, the single Tk event loop.
2. **Neatly segregate generating cards from rendering their images**, so card
   selection can happen up-front (deterministic deal) while pixels are produced
   eagerly, lazily, or on a background thread — independently.
3. Whatever else falls naturally out of those two moves.

---

## 2. Target architecture

```
                    ┌──────────────────────────────────────────────┐
   local mouse ───▶ │                                              │
                    │              EventBus (thread-safe)          │
   web POST /op ──▶ │  publish(CommandEvent)  ->  command queue     │
                    │                                    │          │
   timer/tick ────▶ │                          [Tk main-thread pump]│
                    │                          drain -> dispatch    │
                    │                                    │          │
                    │                          mutate model (only)  │
                    │                                    │          │
                    │                       publish(NotificationEv) │
                    │                          subscribe ◀──┬────────┘
                    └───────────────────────────────────────┼────────┘
                                                            │
        SSE /events broadcaster ◀───────────────────────────┤  (push, no poll)
        status-bar / canvas redraw  ◀───────────────────────┘
```

Three cooperating pieces replace today's globals + dual pollers:

| Piece | Module | Responsibility |
|-------|--------|----------------|
| **EventBus** | `pasyans/events.py` *(new)* | Thread-safe `publish`; typed events; subscriber registry; the *one* Tk-thread pump. |
| **AppController** | `pasyans/app.py` *(new)* | Owns all state (model, view refs, renderer, bus, web handle). Kills every `global`. |
| **FaceRenderer** | `pasyans/imaging.py` *(new)* | Logical card → PIL/PNG. Owns compositor + cache + lock. Pluggable eager/lazy/background policy. |

Plus a pure generation layer:

| Piece | Module | Responsibility |
|-------|--------|----------------|
| **Deck builder** | `pasyans/cards.py` *(new, from `gui_data`)* | Seed + config → ordered logical cards. Pure, deterministic, no PIL/Tk. Eager or lazy. |

`pasyans4.py` shrinks to a thin shim: parse args, build `AppController`, run
`app.main()`. All behaviour-preserving; CLI flags unchanged.

---

## 3. Goal 1 — One event loop, Tk owns everything

### Today
- Local click → `click_card()` → `model.click()` directly (Tk thread). ✅ correct.
- Web click → `POST /op` enqueues into `PairingStore._clicks` (a `deque`) →
  `_drain_web_clicks` **polls** it every 100 ms → calls `click_card()`. Works, but
  adds up-to-100 ms latency and a dedicated pump.
- Outbound: `click_card()` notifies SSE; SSE watcher woken by `threading.Event`
  (push ✅), but a second `_poll_remote_changes` (2 s) repaints defensively.

### Target
A single typed bus owned by the Tk thread. Both input sources become publishers;
everything downstream becomes a subscriber.

```python
# pasyans/events.py  (headless, no Tk import)
@dataclass(frozen=True)
class LocalClick:      x: int; y: int
@dataclass(frozen=True)
class RemoteClick:     token: str; x: int; y: int
@dataclass(frozen=True)
class OperatorReply:   token: str; text: str
@dataclass(frozen=True)
class Reset:           pass
@dataclass(frozen=True)
class StateChanged:    version: int          # emitted AFTER any committed mutation

class EventBus:
    def publish(self, ev) -> None: ...       # safe from ANY thread (web/SSE included)
    def subscribe_commands(self, handler) -> None: ...   # Tk-thread only consumer
    def subscribe_notifications(self, cb) -> Callable[[], None]: ...  # returns unsubscribe
```

- **Publishers:** Tk widget bindings publish `LocalClick`; the web handler publishes
  `RemoteClick`/`OperatorReply` instead of touching a deque; timers publish ticks.
- **Single pump:** one `root.after` callback drains the command queue and dispatches
  to handlers that call `model.*` and then `bus.publish(StateChanged(v))`. This
  replaces **both** `_drain_web_clicks` and `_poll_remote_changes`.
- **Subscribers:** the SSE `/events` broadcaster registers for `StateChanged`
  (push, no polling); the canvas/status redraw registers likewise. The 2 s safety
  net disappears because ordering is guaranteed by the single dispatcher.

### Honest constraint (do not oversell)
Tkinter callbacks must run on the main thread and Tk offers no fd-readiness hook, so
cross-thread delivery still bottoms out in a main-thread pump. We collapse *two fixed
pollers* into *one adaptive pump* (short interval while the queue is non-empty, long/idle
when empty). A near-zero-latency upgrade (`os.pipe`/`socket.socketpair` registered via a
watcher) is noted as a **later optional optimization**, not part of the core, because it
depends on the Tk build and complicates Windows. Documented, not promised.

Preserve semantics exactly: the "mystical reseed on every click" stays a documented
behaviour of the click handler (it lives in `model.click`, untouched here).

---

## 4. Goal 2 — Segregate card generation from image rendering

Today both happen inside `click_card()` and via `pasyans4` globals. Split into two
independent layers with a clean contract: a **logical card** (id/source/orientation)
that knows nothing about pixels, and a **renderer** that turns a logical card into
art without knowing the rules.

### 4a. Generation — `pasyans/cards.py` (pure)
Extract from `gui_data.load_or_generate_card_list` + `compose.wedge_universe` /
`sample_set` the *which-cards-and-how-they-are-oriented* decision:

```python
def build_deal(seed: int, cfg: DealConfig) -> tuple[LogicalCard, ...]: ...
# LogicalCard: id, source_id, orientation, solved_rotation  — data only, no PIL/Tk
```
Deterministic given `(seed, cfg)`. Callers choose timing:
- **Eager:** build the whole spread at startup (fast first paint, predictable RNG).
- **Lazy:** materialise slots on demand (faster launch, lower memory).

### 4b. Rendering — `pasyans/imaging.py` (owns compositor + cache)
Move `compositor`, `images`, `_images_lock`, `_img_src`, and
`webview.make_card_png_provider` behind one façade:

```python
class RenderPolicy(Enum): EAGER; LAZY; BACKGROUND

class FaceRenderer:
    def __init__(self, pool: dict[int, Source], policy: RenderPolicy): ...
    def face(self, card: LogicalCard, rot: int) -> Image.Image: ...   # cached, locked
    def png(self, card: LogicalCard, rot: int) -> bytes | None: ...   # for web/SSE
    def prefetch(self, cards: Sequence[LogicalCard]) -> None: ...     # EAGER/BACKGROUND
```
- **LAZY** reproduces today's on-first-fill behaviour (overlay shown, face built
  synchronously, cached).
- **EAGER** pre-renders the dealt spread right after the deal.
- **BACKGROUND** queues faces on a worker thread feeding the same lock-guarded cache,
  so the Tk thread never blocks on PIL — the click path just asks for a face and gets
  whatever is ready (placeholder until present).

The view (and the web PNG provider) depend only on `FaceRenderer`; neither triggers
generation logic nor knows game rules. The `_images_lock`/`_img_src` bookkeeping leaves
`pasyans4.py` entirely.

---

## 5. Natural follow-ons (fall out of the above)

- **`AppController` removes every `global`** in `pasyans4.py` → the controller is
  constructible and testable headlessly (inject a fake bus/renderer/model).
- **`pasyans/render.py`** — canvas drawing (`show_card_rot`, overlays, match borders)
  moved out, taking explicit accessors like `webview.build_view_provider` already does.
- **Single change-notification path** — one `StateChanged(version)` replaces the
  parallel `notify(...)` + version-poll pair; drop `REMOTE_POLL_MS`.
- **Type coverage climbs** — new modules are fully typed; retire the `mypy` exclusion
  on `pasyans4.py` incrementally as it shrinks toward a shim.
- **Headless test surface grows** — `events`, `cards`, `imaging` are all importable
  without Tk/PIL side effects, so the suite gains fast unit tests (not just smoke).

---

## 6. Phasing (each phase lands green; risky swaps feature-flagged)

| Phase | Deliverable | Risk | Gate |
|------|-------------|------|------|
| **0** | Characterization tests pinning today's click→SSE round-trip and face-cache behaviour; freeze CLI. | low | 192 tests stay green + new ones |
| **1** | `pasyans/events.py` (pure) + unit tests. Nothing wired yet. | low | new unit tests |
| **2** | `AppController` wraps globals; route local+web clicks through the bus; single pump replaces `_drain_web_clicks` & `_poll_remote_changes`. ~~Flag-gated~~ — the flag shipped briefly and was removed once the unified pump proved out, so no opt-out path is left to drift. | med | Phase-0 tests byte-identical ✅ (270 existing tests passed unchanged) |
| **3** | `pasyans/imaging.py` `FaceRenderer` (policy enum); view + web provider consume it. | med | render/cache tests |
| **4** | `pasyans/cards.py` pure deal builder; eager/lazy switch; determinism tests. | med | property/determinism tests |
| **5** | `pasyans/render.py` + matches extraction; `pasyans4.py` → thin `app.main()` shim. | med | full suite + GUI smoke |
| **6** | Remove safety-net poll; reconcile notification; extend `mypy` scope; docs + CHANGELOG + version bump (**v0.8.0**). | low | `make check` + smoke |

Do phases **serially**; re-read each region immediately before editing (other agents
may touch these files).

---

## 7. Invariants (must hold throughout)
- **Indentation is TABS everywhere**, no exceptions — including every new module this
  refactor creates. Ruff enforces `indent-style = tab`; space-indented code fails
  `bash lint.sh`. Never mix tabs and spaces in a block.

- Package modules under `pasyans/` **never import `pasyans4`**; take dependencies as
  parameters; return copies (existing `gui_data`/`webview` convention).
- Only the Tk-thread dispatcher mutates the model. Web/SSE threads only publish or read.
- CLI preserved verbatim: `--sources --list-sources --dry-run --idle-safe --no-web
  --log-level --self-test --version`.
- Mystical reseed-per-click semantics unchanged.
- End of every phase: `bash lint.sh` clean · `pytest` green · both Tk apps pass
  `--self-test` and the launch-liveness smoke.

## 8. Explicitly out of scope
- Rewriting the rules engine (`model.py`) — already pure and centralised.
- Changing the wire protocol / browser client contract (SSE schema stays compatible).
- History rewriting (large archived PNGs) — unrelated repo-bloat cleanup.

## 9. Additional simplifications (compound interest)

Verified against the current tree; each is independent and individually shippable.

1. **Single-source version.** ✅ *Done* — `_version.py` is the sole source via `{attr="pasyans._version.__version__"}`. `pasyans/_version.py` is the truth, but
   `pyproject.toml` hard-codes `version = "0.7.0"` — the exact drift we just cleaned
   (was `0.6.0`/`0.2.0`). Make it dynamic: `dynamic = ["version"]` +
   `[tool.setuptools.dynamic] version = { attr = "pasyans.__version__" }` so it can
   never disagree again. *low risk.*
2. **Duplicate `DECK_SIZE`.** ✅ *Resolved* — `compose` imports it from `deck`; no literal remains. Defined in **both** `compose.py:39` (`= 25`) and
   `deck.py:325` (`= GRID_SIZE * GRID_SIZE`). Collapse to one canonical constant
   (own it in `deck.py`) and import it everywhere — otherwise changing the grid size
   silently desyncs generation from rendering. *low risk.*
3. **Grid constants trapped in the GUI.** ✅ *Done* — `DEFAULT_GRID_ROWS/COLS` added in `deck`, imported by `pasyans4`. `GRID_ROWS`/`GRID_COLS` exist only in
   `pasyans4.py`; the sentinels (`UNSET_CARD=-1`, `UNSET_ROT=-63`) live in `deck.py`.
   Move the grid dimensions into the package next to the sentinels so pure modules and
   headless tests can reason about layout without importing Tk. *low risk.*
4. **Close the type-gate gaps.** 🔶 *Tracked separately* — Full Typing Epic Phases 0–4 done; Phase 5 refactor-blocked. `mypy` currently sets `ignore_errors` on `compose.py`
   and excludes `pasyans4.py` and `utils/`. Every concern that leaves `pasyans4` into a
   typed module retires one exclusion; target whole-package strict typing. *tracks phases.*
5. **Library logging.** ✅ *Done* — `compose` routed through `pasyans.log`. ~10 `print()` calls remain inside `pasyans/`; route them through
   the existing `log.py` logger (prints belong only in `__main__`/CLI user output).
   Level-filterable diagnostics, quieter library imports. *low risk.*
6. **One test home.** ✅ *Done* — stray top-level `tests/` removed. A stray top-level `tests/` holds only stale `__pycache__`
   (pytest `testpaths = ["utils/tests"]`). Delete it. *trivial.*
7. **Coverage strategy.** ⬜ *Open* — floor 75%, actual 83%. `gui_dialogs.py` and `__main__.py` are coverage-omitted;
   `fail_under = 75` with a standing TODO to reach 85. After extraction, *cover* the new
   `session_store`/`imaging`/`render`/`events` modules instead of omitting GUI files.
8. **Session format hygiene.** Saved sessions carry no `format_version`, and
   `save_session` never writes `seed` even though `load_session` reads it (latent gap).
   Introduce a `format_version` field with the `session_store` extraction and decide
   deliberately whether to persist `seed`. *(flagged, not silently changed.)*
9. **Wizard/main loader overlap.** `pasyans-wizard.py` (553 lines) re-implements
   card/image loading concepts. Once `cards`/`imaging` exist, both apps consume the same
   helpers — delete the duplication. *tracks phases.*
10. **Shift-left checks.** CI runs lint+test only on push to `main`. Add pull-request
    checks and a `pre-commit` hook mirroring `lint.sh` (ruff + mypy + `check_js`) so
    breakage is caught before push, not after. *low risk.*

## 10. Monolith teardown map (`pasyans4.py` → destinations)

Concrete function-group routing so the breakup becomes mechanical follow-through.
Line numbers are current anchors, not gospel.

| Group | Functions (≈lines) | Destination | Risk |
|-------|--------------------|-------------|------|
| Session persistence | `save_session` (822), `load_session` (867) | `pasyans/session_store.py` (pure payload/validate) + thin Tk glue | **low — recommended first cut** |
| Event pumps | `_drain_web_clicks`, `_poll_remote_changes` | **DONE — deleted.** Browser clicks publish onto the bus inside `AppController.step()`; remote detection is `reconcile_remote()` under the version guard (§3). The old poller's card-face regeneration survives as `pasyans4.repaint_after_remote_change()`, injected as `repaint_fn`. | done |
| Click orchestration | `click_card` (661) | `AppController` command handler → `model.click` + `FaceRenderer` + `StateChanged` | med |
| Image-face cache | `images`/`_images_lock`/`_img_src`/`compositor` | `pasyans/imaging.FaceRenderer` (§4b) | med |
| Match highlight | `set_bttn_clrs` (549), `find_matches` (650), `match_cards` (656) | `pasyans/render.py` (rules stay in `model`) | low-med |
| Canvas drawing | `show_card_rot` (610), `_show_loading`/`_hide_loading` (381/398) | `pasyans/render.py` | low |
| Status / debug | `_update_status` (373), `_debug_dump` (404), `zap_labels` (633) | status/render helpers | low |
| Entangled dialog | `show_match_details` (741) | stays until `matches` extracted (view-controller coupled) | later |
| Bootstrap / UI build | `main` (991→end, ~680 lines) | `pasyans/app.AppController.build_ui` + `run()`; bindings publish events | med |

**Suggested execution order:** `session_store` (safe, adds coverage) → `events.py` (pure)
→ `AppController` + single pump → `imaging` → `cards` → `render` → shrink `pasyans4.py`
to a shim. Each step gated by `bash lint.sh` · `pytest` · `--self-test` · GUI liveness smoke.

## 11. 6×6 / 36-card readiness (upcoming goal)

Status against a planned 6×6 grid (**36 cards = 144 wedges = 72 source images**, since each
face is four half-image wedges and every wedge is used once). Defaults stay 5×5/25; nothing
here changes current behaviour.

| Layer | Status | Notes |
|-------|--------|-------|
| Board dimensions | ✅ Ready | `pasyans4` sets `GRID_ROWS=args.rows`, `GRID_COLS=args.cols`; model + view follow. Independent of deck size by design. |
| Session format | ✅ Ready | `session_store` validates `grid_rows/grid_cols/deck_size`; refuses cross-size loads. Now stamps/validates **actual** `model.deck_size` (round-trips any size), not the constant. |
| `compose.DECK_SIZE` default | ✅ Fixed | Was a second hard-coded `25`; now imported from `deck` — single knob. |
| Card-list generation size | ✅ Resolved | New `--cards N` CLI flag → `load_or_generate_card_list(deck_size=N)` → `CardDataGenerator`. Default stays 25 (`DECK_SIZE`), so today is unchanged. `--rows 6 --cols 6 --cards 36` generates 36 faces. |
| Image-pool sanity check | ✅ Fixed | The "sibling-free deck needs 2×N distinct images" warning now uses the real `deck_size` (warns at **72** for 36 cards, not 50). |
| Art pool / wedges | ⚠️ Data-side | For **real-art** decks (`WedgeCompositor`) you need ≥ `2*deck_size` source images to keep every wedge unique & sibling-free: **72 sources → 36 cards**. The procedural generator scales freely but yields placeholder faces. Supplying the art is a data task, not code. |
| Rules / matching engine | 🟡 Likely fine | Operates on an arbitrary spread; verify uniqueness/`match_once` at 36 when art is ready. |

**Remaining boring bits (not yet done):**
- `utils/make_set.py` still hard-codes `DECK_SIZE = 25` (standalone draft tool; fix in cleanup phase).
- Self-test case `T4` assumes a square `GRID_SIZE` board and `(DECK_SIZE,4)` — already wrong for *any* non-square run today; make param-aware or scope it out during Phase 7.
- RNG note: card generation draws entirely from stdlib `random`, which the app **reseeds on every interaction** (intentional non-reproducibility). Reproducible deals require controlling that seed.


## 12. Acceptance criteria
- `pasyans4.py` reduced to argument parsing + `app.main()` delegation (< ~150 lines).
- Exactly one event pump; no `global` statements left in `pasyans4.py`.
- Card generation callable independently of rendering; eager and lazy paths both tested.
- Web server contains no model mutation and no polling loop — only publish/subscribe.
- Full suite green, both GUIs smoke-tested, CI passing, released as **v0.8.0**.


---

## 13. Unified card/image pipeline (compositor consolidation) — 🗓️ PLANNED heavy lift

### 13.0 North-star (owner directive)
1. **One place** owns the whole card ↔ image model — used identically for *live* rendering and for
   writing **pre-generated faces to disk**. No second/duplicate compositor.
2. A **matching inverse**: cards → the source-image wedges that compose them (and back). Symmetric, same module.
3. **Set size is derived from what you supply** (number of images *or* cards) — never a hard-coded constant.
4. **Artifacts must agree**: the JSON manifest, the CSV defs, and the PNG collection are generated together
   from one plan, so they can never drift.
5. Keep three concepts **distinct**: *Display Slot* → *Card #* → *Image #(s)*.

### 13.1 The three-concept model (canonical definitions)
| Concept | Meaning | Lives today in | Notes |
|---------|---------|----------------|-------|
| **Source Image #** `n` | One numbered diamond file (`RGCard-<n>.png`) | `compose_set.load_pool` | Yields two half-wedges: `-n` = LEFT half, `+n` = RIGHT half. |
| **Wedge Id** `±n` | A single half-image placed at one edge of a face | `plan[i]` entries | Every wedge used **exactly once** across the deck; no face carries both halves of one image. |
| **Card #** `i` | A deck position / face index; its identity is its ordered `[T,L,B,R]` wedge tuple | `card_list` row; arg to `generate_face(i)` | 4 wedges ⇒ **N cards need ≥ 2N source images** (sibling-free). |
| **Display Slot** `(x,y)` | A board cell holding a Card # (or empty) | `model.spread` (`UNSET_CARD` = empty) | Independent of deck size by design. |

Chain: **Display Slot → Card # → [4 Wedge Ids] → [4 Source Image #s]**.

### 13.2 Current state — scattered owners (evidence)
- ✅ `utils/compose_set.py` is *already* the intended single source of truth: `load_pool`, `sample_set(rng,pool,deck_size)`,
  `validate_plan`, `label_card`, `compose_face/back`, `wedge_quad/wedge_rect`, `_stem_to_id/_id_to_stem`. Re-exported via `pasyans.compose`.
- ❌ **Hard-coded sizing defeats input-driven sets:**
  - `pasyans/deck.py:210` — `WedgeCompositor.__init__` calls `sample_set(..., DECK_SIZE)` → runtime deck capped at 25 regardless of pool.
  - `pasyans4.py` `--dump-cards` — loops `for i in range(DECK_SIZE)` and `rows = DECK_SIZE // cols` → cannot export >25 even though it uses the real compositor + `plan`.
  - `utils/make_set.py` `build_set` — samples `DECK_SIZE` slots.
- ❌ **Duplicate compositor:** `make_set.py` re-implements Compositor/`compose_face`/sampling instead of importing `compose_set` → divergent "one image per card" model vs the engine's four-wedge model.
- ❌ **No inverse op** (cards → source images) anywhere.
- ❌ **Artifact drift:** `set.json` (make_set) vs `RGTCards.csv` (`gui_data.load_card_defs`) vs rendered PNGs come from different code paths with independent counts.
- ✅ **`ID_LIMIT` cap removed (2026-12-05)** — both copies (`utils/make_set.py`, `pasyans/compose.py`) are now
  `sys.maxsize`: nothing caps distinct source numbers any more, and the practical bound is simply the art on disk.
  `set.json` keeps an informational `id_limit` field carrying that value.
- 🧹 Legacy cruft: `make_set` references deleted `pasyans-3.py`; retired `RGTList.csv` mentions linger.

### 13.3 Target design
Make **`compose_set` the sole owner**, promoted to a clean public module (working name `pasyans.cardspec`, thin re-export shims left behind). Public surface:

```
# forward: images -> plan -> faces (+ artifacts)
plan_set(images, *, seed, n_cards=None, siblings=False, duplicates=False, edge_range) -> Plan
render_faces(plan, out_dir, *, label=True, sheet_cols=None) -> list[Path]      # live OR disk, SAME code
emit_artifacts(plan, out_dir) -> {manifest_json, defs_csv}                     # co-generated, guaranteed consistent

# reverse: cards -> source images
decompose_card(card) -> tuple[WedgeId, ...]        # which halves compose a face
source_images_for(plan) -> dict[int, list[int]]    # card# -> contributing image numbers
```

Strong value types replace bare ints where they clarify intent: `SourceImage`, `WedgeId(±n)`, `CardId`, `DisplaySlot(x,y)`. `Plan` bundles `{seed, options, cards:[{index, wedges[T,L,B,R], stems}]}` and is the **single object** from which faces, JSON and CSV all derive.

**Sizing rule (replaces every `DECK_SIZE` call site):** default `n_cards = len(distinct source numbers supplied)` (uses each image once, sibling-free); overridable by an explicit count flag. Remove the constants at `deck.py:210`, `--dump-cards`, and `make_set`. Raise/derive `ID_LIMIT` from the supplied pool instead of fixing it at 50.

### 13.4 Migration (incremental, each step green)
1. Promote `compose_set` → `pasyans.cardspec` public API + shims; add value types. *(no behaviour change)*
2. Make sizing input-driven: thread `n_cards` through `WedgeCompositor`, `--dump-cards`, `make_set`; delete their `DECK_SIZE` hard-codes. Add tests for N≠25.
3. Route `make_set` through the shared compositor (delete its private copy); adopt the four-wedge model so authoring == runtime.
4. Implement `decompose_*` inverse ops + round-trip property test (`plan → render → decompose == original`).
5. Co-generate artifacts atomically from one `Plan`: PNGs + `set.json` + `RGTCards.csv` written together; add a consistency check (counts & ids agree across all three).
6. Retire legacy refs (`pasyans-3.py`, `RGTList.csv`); reconcile `make_set` CLI with the new flags.
7. Fold into the event-loop refactor: generation (this module) stays decoupled from rendering, feeding the imaging seam (Phases 4–5).

### 13.5 Invariants
- Faces produced live are byte-identical to faces dumped to disk for the same `Plan` (same seed/options).
- For any emitted set: `len(PNG faces) == len(CSV rows) == manifest.card_count == n_cards`.
- Sibling-free decks never reuse a wedge or pair both halves of one image on a face.

### 13.6 Open decisions (need owner sign-off before coding)
1. **Canonical artifact format** — keep both `set.json` *and* `RGTCards.csv`, or make JSON canonical and generate CSV only as a compatibility export? Exact filenames/columns?
2. ~~**`ID_LIMIT` policy**~~ — **decided 2026-12-05:** cap dropped, `ID_LIMIT = sys.maxsize` in both copies; ids are bounded
   by the sources actually supplied. No consumer of the manifest's `id_limit` field exists in this repo (checked:
   no reader, no committed manifest carries it), so nothing assumed ids ≤ 50.
3. **Naming** — `pasyans.cardspec` vs keeping `compose_set`; do we keep import shims long-term?
4. **Back-of-card** handling in the unified exporter (currently `compose_back`).
5. Does the **GUI consume pre-rendered PNGs, the live compositor, or both**? Determines how tightly this couples to the imaging seam (Phase 4).

> Recommend cutting a **v0.8.0 baseline tag** (version/changelog/docs sync) *before* starting §13, so the heavy lift begins from a clean, tagged checkpoint.


### 13.7 Verified ground truth (re-read from source — supersedes any conflicting detail above)
Earlier draft notes cited some helper names that turned out not to exist (a lesson in not trusting
truncated file reads). The **actual** `pasyans/compose.py` surface is:

- Constants: `CARD_PX=440`, `SS=2`, `ID_LIMIT=sys.maxsize` (informational), `SLOTS=("top","left","bottom","right")`.
- `load_pool(src_dir) -> dict[int, Source]` (keyed by numbered source image).
- Geometry: `half_triangle(card_id)` (sign ⇒ left/right half), `solve_rotation`, `place_mask(slot)`, `wedge_universe(available)`.
- Generation: `sample_set(rng, available:list[int], n=DECK_SIZE, allow_siblings=False, tries=...) -> list[list[int]]`; `validate_plan(plan, strict=True) -> list[str]`.
- Rendering: **`compose_card(ids, pool)`** (there is no `compose_face`/`compose_back`).
- The CLI report path (`--dry-run` / `--dump-cards`) already emits a manifest incl. `image_usage`/`wedge_usage` — i.e. an ad-hoc inverse already exists.

**Corrected invariant (empirically verified):** every **signed wedge id is unique across the deck**;
consequently a source-image *number* appears **at most twice** (its L and R halves, never on the same face).
The earlier "one half per image across the whole deck" wording was wrong. Sibling-free sampling is only
guaranteed when the pool has slack; tight pools fall back to using both halves on different faces.

**Implemented this pass (additive, default-preserving, all gated):**
- Inverse ops in `pasyans/compose.py`: `card_source_images`, `source_image_numbers`, `images_by_card`, `cards_using_image` (mirrored through the `utils/compose_set.py` shim).
- Round-trip/invariant test `TestInverseOps` locking signed-wedge uniqueness, ≤2-per-image, no per-face sibling pair, `validate_plan` clean.
- Runtime dynamic-deck fixes in `pasyans4.py`: face cache `[None]*model.deck_size`, status total `/ {model.deck_size}`, `--dump-cards` over `len(compositor.plan)` (all equal `DECK_SIZE` today ⇒ no behaviour change, unblocks >25).

**Still blocked on sign-off (§13.6):** changing `sample_set`/`WedgeCompositor` *default* size away from
`DECK_SIZE` (tests `test_deck.py:70`, `test_compose_set.py:103` currently assert `DECK_SIZE`), artifact
co-generation format, `ID_LIMIT` policy, module naming.


## 13.8 Owner decisions received (2026-11-30) — unblocks Phase 5U
1. **Deck size derives from #cards, tied to #images when present — everywhere.** Lifts the old block on changing observable deck length; the fixed-size tests below must be updated to expect derived counts.
2. **Both artifacts are canonical** (`set.json` *and* `RGTCards.csv`) — different roles; co-generate both from one Plan, never let them drift.
3. **Drop limits; derive counts.** Remove the `ID_LIMIT` ceiling enforcement; cards/slots come from parameters.
4. **Naming OK** (`pasyans.cardspec` direction approved).
5. **Faces from BOTH**: compose in memory, but pre-composed components may be supplied.
Plus: server returns `pasyans/web/favicon.ico` for any favicon request — **DONE** (`d3a4bc6`).

## 13.9 Execution checklist for sizing + limits (verified call sites; do as gated increments)
Blast radius confirmed by grep. Two independent `ID_LIMIT` definitions exist.

**T-A — drop the limit ceiling (low risk):**
- `pasyans/compose.py:95` `load_pool`: accept any id ≥ 1 (drop `<= ID_LIMIT` filter).
- `pasyans/compose.py:329-331` `validate_plan`: remove the `1..ID_LIMIT` range rejection (keep sibling/duplicate checks).
- `utils/make_set.py:218` same upper-bound removal; decide fate of manifest `"id_limit"` field (:262).
- Tests to update: `test_compose_set.py:167-168` (out-of-range rejection) removed/changed. Property-test fuzz bounds use `ID_LIMIT` (`test_compose_property.py`, `test_make_set_property.py`) — keep constant as informational OR switch ranges to arbitrary positive ints.
- Open: delete `ID_LIMIT` symbol entirely vs keep as non-enforcing legacy value (see question).

**T-B — input-derived default sizing (medium risk; changes observable counts):**
- Rule: max cards from M source images = `M // 2` (each card needs 4 distinct wedges from the 2·M universe). `--cards`/`--slots` override.
- `pasyans/deck.py:210` `WedgeCompositor`: pass derived count instead of `DECK_SIZE`.
- `sample_set` default `n=DECK_SIZE` → derive when unspecified.
- Tests that assert `== DECK_SIZE` MUST become derived-aware: `test_deck.py:70`, `test_compose_set.py:103`, `test_full_set.py:100,111`. NOTE `LoremIpsoCards` has **52** files named `NN-Name.png` (not L/R halves) ⇒ derived count likely 26≠25; verify how `load_pool` parses those names before finalising expectations.
- Behaviour change: tiny pools now yield fewer cards instead of raising ⇒ `test_compose_set.py:113,124` ("too few wedges raises") no longer valid under derived sizing; rewrite accordingly.

**T-C — unified authoring/runtime pipeline:** route `make_set` through shared compositor; emit JSON+CSV together from one Plan; adopt four-wedge model end-to-end.

**T-D — naming/facade:** introduce `pasyans/cardspec.py` public home (deferred until schema settled).

**Still open:** back-of-card handling (single shared back vs composed); exact CLI param names (`--cards` exists; `--slots`?).

---

## 14. Remaining increments -- the Tk tail of the entry body (re-measured 2026-12-11, after `67747b0`; figures refreshed at `857759c` same day)

Everything above this section is done. This is the sequenced plan for what is left, built from measurements rather than recollection, because the numbers that had been circulating were wrong in both directions: `main()` was said to be ~468 lines with two pump armings still inline, and it is actually **424 lines / 146 statements** with **no nested functions and no inline armings**. **Every figure below comes from `python3 utils/main_anatomy.py`** (`globals`, `seams`, `exec`) -- committed tooling, because the first pass at these measurements lived in `.scratch/` and would have been gone by the time anyone needed to re-check them.

### 14.1 Ground truth

| Measurement | Value |
|---|---|
| Entry body | `run(args)`, lines 932-1101 = **170 lines**, **38 top-level statements** -- it was `main()` at 427 lines / 62 statements until `d360657` moved deck prep into `pasyans/app.py` and the CLI modes into `pasyans/cli.py`; `main()` is now a seven-line wrapper |
| Nested functions inside `run()` | **0** -- nothing captures locals, so any contiguous block can move as-is |
| `global` statement | lines 941-963, **23 lines declaring 22 unique names** (`plan` dropped in `86d522a`) -- down from 49 lines / 50 names before the drop passes (`fc7ffb3`) and the deck-prep extraction (`b88a026`) |
| must stay global | **22**: `_app`, `_bridge`, `_debug_text`, `_face_worker`, `_faces`, `_loading_overlay`, `_pairing_store`, `_seed_var`, `_status_bar`, `_status_matches`, `_status_msg`, `_status_revealed`, `_web_server`, `card_defs`, `card_list`, `card_size`, `compositor`, `frm`, `mat_border`, `model`, `pimages`, `root` |
| droppable | **1**: `plan` -- written by `run()`, read nowhere else at module level |
| pytest alone | **16/43 (37%)** of its statements, deepest line 996 |
| one real GUI launch | **42/43 (98%)**, deepest line 1101 -- reaches the loop and returns via Quit |
| union | **43/43 (100%)** -- the previously unverified statements are gone after the CLI-mode and board-art extractions (`4f052ac`, `dae1fd1`) |

Two of the dead statements used to be the loop tail: `_shutdown_bridge()` sat after `mainloop()`, which every
exit route had already left through `sys.exit`. Since T5 they live in `run_gui_loop()`, where a stand-in root
makes them reachable -- running `pytest utils/tests/test_entrypoint.py` with coverage over `pasyans4.py` lists
no missing line inside that function.

**How this was derived, and why the method matters.** A name has to stay in the declaration iff `main()` *writes* it and some other scope resolves that name to module level -- a name `main()` merely reads never needed declaring at all. Naive name scanning gets this badly wrong in both directions: counting every `ast.Name` outside `main()` inflates the keep-list with unrelated locals in other functions (`plan`, `rows`, `w`, `c`, `r` are all pure `main()` locals), while ignoring dynamic access loses `compositor`, which `_debug_dump` resolves through `globals().get("compositor")`. Use `symtable` plus an explicit sweep for `globals()[...]`/`globals().get(...)`, and separately grep the tests for `setattr(pasyans4, "<name>", ...)` -- none of the 26 appear there today, which is what makes step 1 below safe. Re-run over `run()` on 2026-12-10 the same sweep leaves exactly one droppable name (`plan`); the other 22 are genuinely read across scopes.

### 14.2 Extraction seams, ranked by how much has to cross

Crossing cost = distinct globals read or written on *both* sides of the cut.

Measured at every boundary between the entry body's top-level statements (`utils/main_anatomy.py seams`). Crossing = distinct `global` names used on both sides, i.e. what a signature or context object would have to carry:

| Block starts at line | Crossing | What it does | Verdict |
|---|---|---|---|
| 977-997 | **0** | `configure_logging`, the `prepare_deck` call, and unpacking grid size / deck size / void cells / slot images / card size out of `_deck` | free -- the whole front matter crosses nothing |
| 998-1001 | 1-3 | `mat_border`, `card_list`, `card_defs`, `compositor` out of `_deck` | cheap, one name each |
| 1003 / 1008 / 1021 / 1029 | 4 | the CLI-mode dispatch: `--dry-run`, `--self-test`, `--list-sources`, `--dump-cards` | cheap -- the modes themselves already live in `pasyans/cli.py` |
| 1041 | 4 | `build_shell(on_close=quit_clicked)` | the best cut in the front half |
| 1065 | 3 | unpacking `build_game_state()` into `model`, `_faces`, `_face_worker` | where the Tk tail begins |
| 1065 onward | **0-3** | what is left of the Tk tail: transcript, loading overlay, status-bar wiring, bridge gate, pumps (18 boundaries) | see the note below |
| 1146 / 1147 | 2 | building the pump list, the bridge gate | cheap |
| 1149 | **1** | `run_gui_loop(root, pumps)` | free -- one argument |

**The worst boundary in `run()` is back to 7 names** (re-measured 2026-12-11 with `python utils/main_anatomy.py seams`, just before the board-construction call), the figure this section originally reported; the extractions since then moved work out of the front half without thinning the tail. Every line number in the table above predates those extractions, so treat them as historical and re-run `seams` for current coordinates. Global-crossing is definitively not the obstacle, and it never was the whole story: those blocks hand each other widget handles and status-bar plumbing that are *not* globals (`frm`, `mat_border`, `_status_*`, the button row), which is why a plain move still has no honest signature. The remaining tail is roughly 85 lines from 1065, and its shape argues for an explicit GUI-state object rather than another mechanical relocation.

### 14.2b Landed since that measurement (T1-T5, T1-T4 on 2026-12-10, T5 on 2026-12-11)

Five extractions, each measured first with `seams`, verified with `make lint && make check
&& make gui-smoke`, and each landing with tests that did not exist before:

| Extraction (into `pasyans/app.py` unless noted) | Commit | What had been inline | New coverage |
|---|---|---|---|
| `build_game_state` | `c75ac9a` | board model, face store, face worker, seed handling | unit-testable head of the tail |
| `resolve_backs` | `a90aaa8` | back-plan resolution, including the `--card-back` CLI branch | 12 cases in `test_app.py` |
| `build_board` | `7ee92d8` | grid rows/cols derivation, controls row, transcript widget and their embedding order | 3 Tk tests (`requires_tk`) |
| `enable_web_bridge` | `84c87cb` | the `--port` gate plus the eleven arguments that describe a server | 4 cases, incl. a face PNG vs an unrevealed card |
| `run_gui_loop(root, pumps)` -- stays in `pasyans4.py` | `67747b0` | signal arming, timer scheduling, `mainloop()`, teardown | 2 cases against a stand-in root; both statements had been unreachable from any test |
| `run_cli_mode(args, deck)` | `4f052ac` | the four diagnostic modes that had been an if-chain after deck preparation | 7 cases; CLI stdout/stderr/exit codes byte-compared against the old body |
| `prepare_board_art(args, *, root, ...)` | `dae1fd1` | back resolution, base-image compositing and animation start -- three steps whose order is load-bearing | 6 cases; GUI boot stderr compared against the previous commit |

What the tail looks like now -- scheduling moved inside the helper with T5, so the gate no longer touches `root.after`:

```python
_bridge = enable_web_bridge(args, model=model, faces=_faces, ...)   # pasyans.app
if _bridge is not None:      # store the handles, offer pairing
	body.enable_pairing(lambda: open_pairing_dialog(root, _pairing_store, _web_server))

pumps = [(FACE_PUMP_MS, _face_pump)]         # the face pump always ticks
if _bridge is not None:
	pumps.append((EVENT_PUMP_MS, _event_pump))
run_gui_loop(root, pumps)                    # arms signals + these, blocks, stops the web layer
```

`body.enable_pairing` still needs a live Tk handle and a pairing store, and `_web_server` /
`_pairing_store` / `_app` are still read by the event pump and by `quit_clicked()`. The loop came
out anyway because it takes `root` and the timer pairs as arguments and leaves the globals alone --
stopping the web layer stayed behind in `_shutdown_bridge()`, which owns the idempotence.

Moving that helper into `pasyans/app.py` is the step that would want the three handles in one object,
which is also what the async-server work wants; while `quit_clicked()` reads them directly it buys
little, so it stays here. What is actually left of the tail is the status-bar and loading-overlay
wiring, and it wants a GUI-state object, not another signature.

*Provenance: an untracked working copy of this section was lost mid-session, so every number
above was regenerated from the tools named at the top of this section rather than copied.*

### 14.3 Order of work

1. **Dissolve the `global` statement first.** Drop every name that no other scope needs at module level, keeping the 22 listed above (**including `compositor`**, whose requirement is dynamic and easy to miss). Zero behaviour change, deletes ~20 lines of the largest single object in the function, and until it is trimmed every later extraction has to re-derive which names matter. Verify with mypy plus `make gui-smoke`. **Done 2026-12-10** (`fc7ffb3`), but 20 names rather than 26: recounting under the rule above left 24 required, and only 20 of the remainder were provably dead -- the rest were declared *and* written by nested callbacks, which name-scanning misreads as shared. Their write-only assignment lines went too.
2. **Fix teardown before touching anything around it.** **Resolved 2026-12-09**, taking the first option: `quit_clicked()` now calls `_shutdown_bridge()` itself before `root.destroy(); sys.exit(69)`, so a browser no longer stares at a dead socket, and the call at the end of `run()` remains as an idempotent fallback for any exit that does not route through Quit. `docs/TechDesign/04-Web-Bridge-Server.md` §11 now documents that order (the restructured design docs had dropped the shutdown paragraph entirely; it is restored there). Guarded twice: `utils/tests/test_entrypoint.py` asserts stop-before-destroy, and `make gui-smoke` observes it live (`[gui-smoke] teardown: shutdown -> close -> destroy`). Line-number references in this section were re-measured the same day. Everything after this step is where the work moved on 2026-12-10.
3. **Extract the four cheap front seams**: argument handling, void/slot JSON loading, source discovery, bundled fallback. Each crosses 4-6 names, so they become plain module-level functions taking `args` and returning values -- no controller state needed. These are also the paths pytest already covers well, so each lands with a real regression net. **Done 2026-12-10**, though not as four seams: the whole front region went in one piece as `app.prepare_deck(parser, args) -> PreparedDeck` (`b88a026`), because splitting it into four would have meant threading `void_cells` between them anyway. It crossed 12 names, not 4-6 -- the estimate was low by the size of the bundle.
4. **Then the medium seams** (pre-flight images, back art, card defs, dump-cards), which mostly want to live next to their existing homes in `pasyans/images.py` / `pasyans/faces.py` rather than in `app.py`. **Partly done 2026-12-10**: `--dump-cards` moved to `app.dump_card_faces` (`7aa186c`) and card-defs loading travelled inside `prepare_deck`, both into `app.py` rather than beside their siblings -- `app.py` had already become where `run()` leftovers go (`run_self_test`, `format_dry_run_lines`), so consistency pointed there instead. On 2026-12-11 the four print-and-exit modes followed the same path out of the entry body: `run()` unpacks its :class:`~pasyans.app.PreparedDeck` and hands `(args, deck)` to :func:`pasyans.app.run_cli_mode`, which *returns* a status instead of raising, so quitting stays the entry body's decision. Two facts that move pinned down: `run_self_test` answers with a **count** of problems, so any non-zero count must become a failed status -- read as a boolean it silently inverts the exit code -- and `--list-sources` forwards `args.source_images` untouched because argparse has already resolved it. Parity was proven by running every mode against the pre-extraction copy side by side for identical stdout, stderr and exit codes, plus seven gate tests in `utils/tests/test_app.py`. Still inline in `run()`: pre-flight images and back art.
5. **GUI tail -- wiring only.** `build_shell`, `build_status_bar`, `build_game_state`, `prepare_deck`, `run_cli_mode`, `prepare_board_art` and `build_board` are each a single call now, so nothing between them builds a widget or resolves an asset. What remains inside `run()` (156 non-blank lines) is the module-global declaration, the reveal/click/reset closures over shared board state, the bridge hand-off, the show-before-first-draw ordering and the pump wiring. Re-measuring still puts the worst boundary at seven names crossing just before the board-construction call, which is why the next step is a GUI-state object rather than another wrapper: extracting any one closure means passing most of the others, and a seventh wrapper would trade one long function for six calls that each need half the program's locals.

### 14.4 Verification recipe per increment

`make gui-smoke` before and after (it is the only thing that executes the tail), then `make check`, then compare `make cov-full` against `make cov` to see whether entry-point coverage moved. To reproduce the per-layer figures in §14.1 -- how far each layer actually reaches into `main()` -- run `./utils/main_coverage_probe.sh`; it measures the unit layer and one instrumented launch separately and unions them via `python3 utils/main_anatomy.py exec --data=<file>`. Before this harness existed, edits inside `main()` were verified by launching the app by hand and looking at it.

### 14.5 Explicitly not worth doing

Chasing `run()`'s line count as a metric. Its remaining bulk is Tk widget construction whose locals feed later statements; moving it wholesale means trading local variables for more globals or a parameter-object whose only job is carrying them. The payoff has to be testability of the startup sequence, not a smaller number in a doc.
