# Refactor Execution Progress

Live board for `PLAN-modular-event-loop-refactor.md`. Updated in real time as each
increment lands green. Legend: `[ ]` todo · `[~]` in progress · `[x]` done & verified.

Every `[x]` means: `bash lint.sh` clean · `pytest` green · `--self-test` passes ·
both Tk apps pass launch-liveness smoke. Local commits only until you say push.

## Phase 0 — Guardrails
- [x] Characterization baseline captured (lint clean, 192 passed / 1 skipped, self-test 7/7, both GUIs alive)

## Phase 1 — Session store extraction ✅ DONE
- [x] `pasyans/session_store.py` — pure `build_payload` / `parse_session` (+ `ParsedSession`, `build_board`)
- [x] Unit tests `utils/tests/test_session_store.py` — **8 passed**, incl. a **6×6 / 36-card** case proving the format is ready for the planned layout without code changes
- [x] Rewired `pasyans4.save_session` / `load_session` to call it (behaviour identical; arrows/write/status glue untouched)
- [x] Full gate green: lint.sh exit 0 · mypy clean (17 files) · **pytest 200 passed / 1 skipped** (session_store 100%) · pasyans4 --self-test 7/7

## Phase 1b — 6×6 readiness fix ✅ DONE
- [x] Unified `DECK_SIZE`: removed hard-coded `25` in `compose.py`; now imported from `deck` (single knob). No behaviour change today (both = 25).
- [x] Gate green: lint.sh exit0 · mypy clean(17) · pytest 200 passed / 1 skipped
- [ ] **Discovered real 6×6 blocker** (logged in plan §11): `gui_data.load_or_generate_card_list` fixes `deck_size=DECK_SIZE`; must derive from `rows*cols`. Deferred as its own gated phase. Also: `utils/make_set.py` still hard-codes 25; image pool needs ~72 sources.

## Phase 1c — 6×6 enablement (`--cards`) ✅ DONE
- [x] `--cards N` CLI flag → `load_or_generate_card_list(deck_size=N)`; default unchanged (25). `--rows 6 --cols 6 --cards 36` now generates 36 faces.
- [x] Image-pool warning uses real `deck_size` (warns at 72 images for 36 cards, not 50)
- [x] Sessions stamp/validate actual `model.deck_size` instead of the constant → any-size round-trip
- [x] Tests: default-unchanged, scales-to-36, deterministic-under-seed (+3 → **211 passed**)
- [x] Gate green: lint exit0 · mypy clean(18) · pytest 211 / 1 skipped · cov 80%
- Key findings: a card = four half-image wedges ⇒ **36 cards need 72 source images** (matches plan); generation is pure stdlib `random`, which the app reseeds every interaction (intentional non-repro). Deferred boring bits logged in plan §11.

## Phase 2 — Event bus core ✅ DONE (pure, not yet wired)
- [x] `pasyans/events.py` — typed commands (`LocalClick`/`RemoteClick`/`OperatorReply`/`Reset`) + notification (`StateChanged`); thread-safe FIFO `publish`/`drain` + synchronous `subscribe`/`notify` with handler-failure isolation
- [x] Unit tests `utils/tests/test_events.py` — **8 passed**, incl. concurrent-publish (no loss) and failing-subscriber isolation
- [x] Gate green: lint exit0 · mypy clean(18) · pytest 208 passed / 1 skipped
- [ ] Wiring into `pasyans4` happens in Phase 3 (single pump replaces `_drain_web_clicks` + `_poll_remote_changes`)

## Phase 3 — AppController + single pump
- [ ] Encapsulate `pasyans4` globals into `AppController`
- [ ] Route local + web clicks through the bus; one pump replaces `_drain_web_clicks` + `_poll_remote_changes`
- [ ] Feature-flagged; behaviour byte-identical vs Phase 0

## Phase 4 — Imaging (`pasyans/imaging.FaceRenderer`)
- [ ] Move compositor + `images`/`_images_lock`/`_img_src` behind façade; policy enum EAGER/LAZY/BACKGROUND
- [ ] View + web PNG provider consume it; render/cache tests

## Phase 5 — Cards generation (`pasyans/cards.py`)
- [ ] Pure deal builder; eager/lazy switch; determinism tests

## Phase 5U — Unified card/image pipeline 🗓️ PLANNED (heavy lift — see plan §13)
- [ ] Promote `compose_set` → single public owner (`pasyans.cardspec`) + value types (SourceImage/WedgeId/CardId/DisplaySlot); shims
- [x] Inverse ops in `pasyans/compose.py`: `card_source_images`, `source_image_numbers`, `images_by_card`, `cards_using_image` (+ mirrored through shim) ✅
- [x] Round-trip/invariant test `TestInverseOps` (signed-wedge uniqueness, ≤2/image, no per-face sibling, validate_plan clean) ✅
- [x] Runtime dynamic-deck fixes (`pasyans4.py`): face cache & status total use `model.deck_size`; `--dump-cards` over `len(compositor.plan)` — default-preserving, unblocks >25 rendering ✅
- [ ] Input-driven *default* sizing at `deck.py:210` / `sample_set` — BLOCKED: `test_deck.py:70` & `test_compose_set.py:103` assert `DECK_SIZE`; needs owner sign-off (§13.6) to change observable deck length
- [ ] Route `make_set` through the shared compositor; delete its private duplicate; adopt four-wedge model (authoring == runtime)
- [ ] Co-generate consistent artifacts: PNGs + `set.json` + `RGTCards.csv` from one `Plan`; consistency check
- [ ] Retire legacy refs (`pasyans-3.py`, `RGTList.csv`); reconcile `ID_LIMIT` with pool size
- ⏸ BLOCKED on owner sign-off: canonical artifact format/filenames, ID_LIMIT policy, module name, back-card handling, GUI source of faces (plan §13.6)

## Phase 6 — Render/matches extraction + shim
- [ ] `pasyans/render.py` (canvas drawing, match highlight); shrink `pasyans4.py` toward `app.main()` shim

## Phase 7 — Cleanup & release
- [ ] Remove safety-net poll; reconcile notification; extend mypy scope; version bump v0.8.0; docs/CHANGELOG

---
_Notes / decisions log:_
- Indentation: TABS everywhere (ruff `indent-style = tab`).
- `save_session` currently does NOT persist `seed` though `load_session` reads it — preserved as-is during extraction; flagged for a deliberate decision (see plan §9.8).

## Status update — favicon shipped; sizing/limits planned
- ✅ **Favicon**: server returns `pasyans/web/favicon.ico` for any `/…favicon.ico` request, unauthenticated (`d3a4bc6`; headless test; gate green).
- ✅ Owner decisions on all five open items recorded in PLAN §13.8.
- 📋 Cross-cutting sizing/limit work broken into gated increments T-A→T-D with verified call sites in PLAN §13.9. Awaiting three confirmations before executing (ID_LIMIT delete-vs-neuter; derived-count rule incl. odd/non-numbered fixtures; back-of-card handling).

## Status update — sizing/limits in progress (derived sizes)
- ✅ **T-A** drop `ID_LIMIT` ceiling (`adf995d`): load_pool/make_set accept any id ≥ 1; validate_plan floor is now |id|≥1. ID_LIMIT kept as legacy value.
- ✅ **T-B1** derived runtime sizing (`f5dd70b`): `WedgeCompositor(n_cards=None)` → plan length = ⌊pool/2⌋; `--cards` now actually drives the composed deck (was silently ignored when art existed). Capacity enforced via sample_set (n cards ⇒ ≥2n images), surfaced as SystemExit(1). Verified live on LoremIpsoCards: pool 50 → 25 default, --cards 20 → 20, --cards 36 → clean refusal. No test churn needed (fixture yields exactly 25).
- ⏳ **T-B2** make `sample_set` default derive too (library callers), and make `export_set` rows/cols derive from actual plan length so >25 decks author correctly.
- ⏳ **T-C** co-generate JSON+CSV from one Plan; route make_set through shared compositor; four-wedge model end-to-end.
- 🆕 **Backs track**: owner wants pattern/image backs, possibly random multi-image per deck — a customization surface to design next (not yet started).
- ℹ️ Observation: `LoremIpsoCards` has duplicate source numbers (e.g. several files numbered 15); `load_pool` keeps the first by filename sort and warns. Relevant to "JSON/CSV must match the image collection" (T-C).

## Status update — T-B2a done; T-B2b BLOCKED on an engine question
- ✅ **T-B2a** (`dd5fd47`): `sample_set(n=None)` derives ⌊images/2⌋; capacity guard kept via explicit n. All library/runtime callers now inherit input-driven sizing. Gate green (213 passed).
- ⛔ **T-B2b** (derive export_set grid) — HALTED for owner input. Evidence: `utils/export_set.py` hard-codes its own `DECK=25`, `GRID=5`; `plan=sample_set(...,DECK)` forces 25 (:218); `build_edges`→constant (25,4); `adjacencies()`→5×5 matrix; `verify()` requires (25,4)+25 CSV rows+faces RGCard-0..24. Comments state "board index is the engine key". These are the SPYDER-ENGINE artifacts (consumed by pasyans-2/-3.py). Making them variable risks emitting sets the engine cannot load.
  - NOTE: today export is internally consistent (everything is 25). The latent edge-vs-defs mismatch only appears if plan≠25, which can't occur while :218 pins DECK. So no live bug — purely a future-proofing decision gated on the engine.
- ❓ QUESTION (engine): does the target engine accept variable deck size / rectangular grids (e.g. 6×6=36), or is 25-in-a-5×5 a hard constraint? Answer decides whether export_set should DERIVE (and I rebuild edges/adjacency/verify + co-generate JSON+CSV) or STAY FIXED at 25 (with maybe a guard rejecting other sizes).
- 🆕 Backs seam intentionally left abstract pending design (owner has "plans").

## Decisions locked (owner) — and T-B2b DONE
- **Q1 (engine size):** the consumer is our own front-end with an N×M matrix → variable/rectangular decks are first-class. Unblocks export generalisation.
- **Q2 (backs):** backs are **purely GUI-defined**, NOT tied to a deck or encoded in engine artifacts. So the backs seam lives only in the GUI/compose face-render path; canonical CSV/JSON never carry backs. No manifest churn for backs.
- ✅ **T-B2b** (`c2cb2de`): `export_set` derives any rows×cols grid (adjacencies/build_edges/verify parameterised, defaults = legacy 5×5 so output byte-identical); main gains --rows/--cols, records geometry in set.json. Golden-sha test locks the 5×5 contract; rectangular E2E (4×6=24) verified OK. Gate green: pytest 220 passed, cov 80%.

### Derived-sizing sweep — summary of where we are
| Layer | Status |
|---|---|
| runtime/GUI deck size | derived ⌊images/2⌋, --cards override (f5dd70b) |
| sample_set default | derived (dd5fd47) |
| ID ceiling | dropped everywhere (adf995d) |
| engine artifacts | derive N×M, golden-guarded (c2cb2de) |

### Remaining on the plan
- ⏳ **T-C**: route `make_set` through the shared compose sampler (it still has its own duplicate sampler) + four-wedge model end-to-end consistency. Engine-neutral refactor, safe anytime.
- 🆕 **Backs (GUI-only)**: needs a small design pass before building — see open questions.

## Backs — Phase 1 DONE, Phase 2 BLOCKED on a semantics decision
- ✅ **Phase 1** (`60eb8a6`): `pasyans/backs.py` seam (procedural drawer extracted from `generate_back`, pixel-identical golden `30acec0c0f4238b5`; `BackAsset` static/animated w/ GIF raw-bytes; disk-agnostic `FileBackSource`; `discover_back_paths(<root>/backs/)`; `build_assets` procedural fallback; slot+seed-keyed `BackAssigner`). Tests green; gate: lint 0, pytest 234, cov 82.9%.
- ⛔ **Phase 2 (Web)** HALTED. Discovery: the web has NO face-down concept. `_board_payload` (:893) sets `cell.img=True` whenever a card exists → browser always shows `/card/<n>.png`. Tk, by contrast, shows `_card_back_pil` for unrevealed slots (`pasyans4.py:1505`) — backs there are bound to the hidden/revealed state. To serve backs on web we must define WHEN a back appears, which needs a decision (see below). Adding a route alone is insufficient.
- 🔎 **Phase 3 (Tk)** is unambiguous & safe later: replace the single `_card_back_pil` at :1505 with `BackAssigner.assign(x,y)` for per-slot variety (+ animation timer). No protocol change needed.

### Decision needed before Phase 2 (web back trigger)
- **(A) Mirror-the-game** *(recommended)*: add a per-cell `revealed` bool to `/board`; `board.html` draws `/back/<x>/<y>` for occupied-but-unrevealed cells. Matches Tk exactly; same seed ⇒ same back on both. Cost: viewer sees backs until revealed; adds one field to the payload.
- **(B) Global toggle**: a "show backs" switch (query/SSE) flips ALL faces→backs. Simplest, no per-cell state; good for deal/privacy moments; less like actual gameplay.
- **(C) Decorative empty-slots only**: backs fill unassigned slots (no new state) — but conflicts with "randomly applied over cards", likely NOT what's wanted.
Confirming alongside: auto-discovery roots map to {web=`pasyans/web`, images=source-images dir, cards=`wdir/RGTCards`}; Tk↔Web share ONE session seed so backs match.

## Backs — Phase 2 DONE (`e65b1a2`)
- Web `/back/<x>/<y>` route added (gated like `/slot`); `_send_back` mirrors `_send_slot_png`: static/procedural → PNG, animated GIF → original bytes (native browser animation). `back_assigner` threads through `start_server → _make_handler`. `board.html` paints `/back` on empty/unassigned cells (= face-down). `backs.build_back_assigner()` one-call constructor. Integration tests boot the real server (PNG / 401 / 400 / 503 / GIF-passthrough). Gate: lint 0 · pytest **239** · cov 83.1%.

### Still to do (to make backs LIVE in a normal run, not just tests)
- ⏳ **Production wiring (Tk→server)**: in `pasyans4.py`, add `--back-dir` (repeatable) + `--back-seed`; auto-discover roots = {`pasyans/web`, source-images dir, `wdir/RGTCards`}; build `build_back_assigner(...)` and pass it into the `start_server(...)` call. Without this the route returns 503 in real runs.
- ⏳ **Phase 3 (Tk native)**: replace single `_card_back_pil` at `pasyans4.py:1505` with `assigner.assign(x,y)` for per-slot variety (+ optional animation timer). Unambiguous, safe.

## Backs — Production wiring DONE → Web is LIVE (`--back-*`)
- `pasyans/cli.py`: added `--back-dir` (repeatable) and `--back-seed`.
- `pasyans4.py`: at server start, builds `build_back_assigner(roots=[pasyans/web, --source-images], extra_dirs=--back-dir, seed=back_seed|seed|fresh, sz=card_size)` and passes `back_assigner=` into `start_server(...)`. Logs asset count + seed to stderr. With no `./backs/` present it falls back to the procedural lattice, so empty (face-down) cells render the classic gold-lattice back instead of 503.
- Gate: lint 0 · pytest 239 · cov 83.1%.

### Remaining (optional polish)
- ⏳ **Phase 3 (Tk native)**: swap single `_card_back_pil` (`pasyans4.py:~1505`) for `assigner.assign(x,y)` so the desktop view shows the SAME random per-slot backs as the web (+ optional GIF animation timer). Purely additive; web already fully functional.

## Backs — Phase 3 DONE → LIVE in BOTH views (`pasyans4.py`)
- One **shared** `build_back_assigner(...)` is built once during startup (before the board is painted, independent of `--port`), so the desktop view and any web viewers agree slot-for-slot. The old duplicate build inside the `--port` block was removed; that block now just passes the shared instance into `start_server`.
- Slot painting: every non-custom slot — **void OR unrevealed** — now renders `_back_assigner.assign(x,y).frames[0]` (per-slot random) instead of a single shared back / flat void fill. Removed the now-unused `_void_pil`.
- Verified headless: procedural fallback (zero backs present) yields a valid RGB frame for every slot incl. out-of-range coords on large grids. Gate: lint 0 · pytest 239 · cov 83.1%.
- Known limitation: animated GIF backs animate natively on the **web**; the Tk canvas currently paints the **first frame only** (no per-frame timer yet). Optional follow-up: a small Tk animation ticker reusing `BackAsset.frames/durations`.
