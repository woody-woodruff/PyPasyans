# PyPasyans — Modular Core & Single Event Loop (Refactor Plan)

**Version:** 0.7.0
**Last updated:** 2026-11-30
**Status:** Proposed — supersedes the incremental extractions begun in v0.7.0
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
| **2** | `AppController` wraps globals; route local+web clicks through the bus; single pump replaces `_drain_web_clicks` & `_poll_remote_changes`. Flag-gated. | med | Phase-0 tests byte-identical |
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

1. **Single-source version.** `pasyans/_version.py` is the truth, but
   `pyproject.toml` hard-codes `version = "0.7.0"` — the exact drift we just cleaned
   (was `0.6.0`/`0.2.0`). Make it dynamic: `dynamic = ["version"]` +
   `[tool.setuptools.dynamic] version = { attr = "pasyans.__version__" }` so it can
   never disagree again. *low risk.*
2. **Duplicate `DECK_SIZE`.** Defined in **both** `compose.py:39` (`= 25`) and
   `deck.py:325` (`= GRID_SIZE * GRID_SIZE`). Collapse to one canonical constant
   (own it in `deck.py`) and import it everywhere — otherwise changing the grid size
   silently desyncs generation from rendering. *low risk.*
3. **Grid constants trapped in the GUI.** `GRID_ROWS`/`GRID_COLS` exist only in
   `pasyans4.py`; the sentinels (`UNSET_CARD=-1`, `UNSET_ROT=-63`) live in `deck.py`.
   Move the grid dimensions into the package next to the sentinels so pure modules and
   headless tests can reason about layout without importing Tk. *low risk.*
4. **Close the type-gate gaps.** `mypy` currently sets `ignore_errors` on `compose.py`
   and excludes `pasyans4.py` and `utils/`. Every concern that leaves `pasyans4` into a
   typed module retires one exclusion; target whole-package strict typing. *tracks phases.*
5. **Library logging.** ~10 `print()` calls remain inside `pasyans/`; route them through
   the existing `log.py` logger (prints belong only in `__main__`/CLI user output).
   Level-filterable diagnostics, quieter library imports. *low risk.*
6. **One test home.** A stray top-level `tests/` holds only stale `__pycache__`
   (pytest `testpaths = ["utils/tests"]`). Delete it. *trivial.*
7. **Coverage strategy.** `gui_dialogs.py` and `__main__.py` are coverage-omitted;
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
| Event pumps | `_drain_web_clicks` (931), `_poll_remote_changes` (960) | replaced by `EventBus` single pump (§3) | med |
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
