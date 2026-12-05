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
- [ ] **Remaining 6×6 blockers** (plan §11): `gui_data.load_or_generate_card_list` fixes `deck_size=DECK_SIZE`; must derive from `rows*cols`. Deferred as its own gated phase. Also: `utils/make_set.py` still hard-codes 25; image pool needs ~72 sources.
  - [x] Resolved 2026-12-05 — the id ceiling: `ID_LIMIT` was `50` in both `utils/make_set.py` and `pasyans/compose.py`, capping distinct source numbers. Both are now `sys.maxsize`, so the pool is bounded only by the art supplied (`set.json` keeps an informational `id_limit`).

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

## Phase 3 — AppController + single pump 🔶 IN PROGRESS
- [x] **Step a — single pump.** Unified `_event_pump` (Tk thread, click cadence) replaces the two loops. Each loop body was extracted *verbatim* into a non-scheduling `*_step` helper; thin self-rescheduling legacy wrappers remain; `main()` selects via env `PASYANS_LEGACY_LOOPS=1` (default = new pump). Gate green: lint exit0 · mypy clean(47) · pytest 239 passed / 1 skipped · `pasyans4 --self-test` 7/7. **GUI liveness pending owner smoke test.**
- [x] **Step b — wire the bus.** The unified pump moves queued browser clicks onto `pasyans.events` as `RemoteCommand`s (`_publish_queued_remote_clicks`) and applies them through one `_apply_command` dispatcher (click/reset) via `_dispatch_commands`. Single mutation funnel on the Tk thread. Desktop button clicks stay synchronous by design (already Tk-thread, must feel instant); only async web input is queued. Legacy loop path untouched. Gate green; GUI liveness pending owner smoke test.
- [x] **Step b2 — extract the command seam (`pasyans/pump.py`).** Moved `_apply_command` / `_dispatch_commands` and the browser-click drain into a typed, dependency-injected module `pasyans/pump.py` (`apply_command`, `dispatch`, `drain_pairing_clicks`) with injectable click/reset sinks; headless unit tests in `utils/tests/test_pump.py`. `pasyans4._apply_command` / `_dispatch_commands` / `_drain_web_clicks_step` are now thin adapters over it. Coverage 78→85%; full gate green. Removes the mutation funnel from the God-object so Bucket B no longer reaches into its globals.
- [ ] **Step c — `AppController`.** ▶ **READY TO START.** Encapsulate `pasyans4` module globals (model/compositor/images/session/store/pump) into an `AppController` object (new `pasyans/app.py`); `pasyans4` becomes a thin Tk shell delegating events. Execute via PLAN §10 teardown map, one function group per commit; run `bash lint.sh · python -m pytest · python -m pasyans --self-test · GUI smoke` between every step (there are no automated GUI tests). Full kickoff + gotchas: `docs/OUTSTANDING.md` → *Modular refactor → Phase 3c*.
- [ ] End-to-end feature-flagged; behaviour byte-identical vs Phase 0 baseline.

**Verification note (steps a–b):** owner's GUI smoke test caught a launch `NameError` — the new helpers had been appended *after* the `if __name__ == "__main__"` guard, so `main()` ran before they were defined. Import-based tests can't see this (import binds every name regardless of position). Fixed by moving the guard to true EOF; added an AST-only regression test (`test_no_definitions_after_the_main_guard`) that fails on defs-after-guard. **Re-run GUI smoke to confirm web-click repaint + instant desktop clicks.**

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
- [x] Input-driven *default* sizing — RESOLVED: `sample_set`/compositor derive (T-B2a `dd5fd47`); the canonical artifact keeps `plan`=25 while the grid derives (T-B2b `c2cb2de`). See "Decisions locked" below.
- [ ] Route `make_set` through the shared compositor; delete its private duplicate; adopt four-wedge model (authoring == runtime)
- [ ] Co-generate consistent artifacts: PNGs + `set.json` + `RGTCards.csv` from one `Plan`; consistency check
- [ ] Retire legacy refs (`pasyans-3.py`, `RGTList.csv`); reconcile `ID_LIMIT` with pool size
- ✅ All five §13.6 questions answered by owner (PLAN §13.8 / "Decisions locked").

## Phase 6 — Render/matches extraction + shim
- [ ] `pasyans/render.py` (canvas drawing, match highlight); shrink `pasyans4.py` toward `app.main()` shim

## Phase 7 — Cleanup & release
- [ ] Remove safety-net poll; reconcile notification; extend mypy scope; version bump v0.9.0; docs/CHANGELOG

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
- ✅ **T-B2** complete: `sample_set` derives (T-B2a `dd5fd47`) and `export_set` rows/cols derive from plan length (T-B2b `c2cb2de`).
- ⏳ **T-C** co-generate JSON+CSV from one Plan; route make_set through shared compositor; four-wedge model end-to-end.
- ✅ **Backs track**: COMPLETE — random per-slot backs live in Tk + web (see "Backs — COMPLETE" below).
- ℹ️ Observation: `LoremIpsoCards` has duplicate source numbers (e.g. several files numbered 15); `load_pool` keeps the first by filename sort and warns. Relevant to "JSON/CSV must match the image collection" (T-C).

## Status update — T-B2a done; T-B2b raised an engine question (later resolved)
- ✅ **T-B2a** (`dd5fd47`): `sample_set(n=None)` derives ⌊images/2⌋; capacity guard kept via explicit n. All library/runtime callers now inherit input-driven sizing. Gate green (213 passed).
- ✅ **T-B2b** (derive export_set grid) — RESOLVED & shipped (`c2cb2de`); the original concern is retained below as historical rationale. Evidence: `utils/export_set.py` hard-codes its own `DECK=25`, `GRID=5`; `plan=sample_set(...,DECK)` forces 25 (:218); `build_edges`→constant (25,4); `adjacencies()`→5×5 matrix; `verify()` requires (25,4)+25 CSV rows+faces RGCard-0..24. Comments state "board index is the engine key". These are the SPYDER-ENGINE artifacts (consumed by pasyans-2/-3.py). Making them variable risks emitting sets the engine cannot load.
  - NOTE: today export is internally consistent (everything is 25). The latent edge-vs-defs mismatch only appears if plan≠25, which can't occur while :218 pins DECK. So no live bug — purely a future-proofing decision gated on the engine.
- ❓ QUESTION (engine): does the target engine accept variable deck size / rectangular grids (e.g. 6×6=36), or is 25-in-a-5×5 a hard constraint? Answer decides whether export_set should DERIVE (and I rebuild edges/adjacency/verify + co-generate JSON+CSV) or STAY FIXED at 25 (with maybe a guard rejecting other sizes).
- ℹ️ Backs seam (then-pending) later built — see "Backs — COMPLETE".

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

## Backs — ✅ COMPLETE (live in both views)
Random per-slot card-backs, GUI-only, fully decoupled from cards/images. One shared provider drives Tk and web so they agree slot-for-slot.

- **Seam** `pasyans/backs.py` (`60eb8a6`): procedural drawer extracted from `generate_back` (pixel-identical golden `30acec0c0f4238b5`); `BackAsset` static/animated w/ GIF raw-bytes; disk-agnostic `FileBackSource`; auto-discovery `<root>/backs/`; procedural fallback; slot+seed-keyed `BackAssigner`.
- **Web** (`e65b1a2`): `/back/<x>/<y>` route (gated like `/slot`) streams the assigned back — static/procedural→PNG, animated GIF→original bytes (native browser animation). `board.html` paints backs on empty/unassigned cells (= face-down). Integration tests boot the real server (PNG / 401 / 400 / 503 / GIF-passthrough).
- **CLI** (`1a5e694`): `--back-dir` (repeatable) + `--back-seed`; roots auto-discovered from {web dir, `--source-images`} + any `--back-dir`; seed = `--back-seed | --seed | fresh`, sized to `card_size`.
- **Tk** (`f798ecc`): one shared assigner built at startup (independent of `--port`), reused by `start_server`; every non-custom slot (**void OR unrevealed**) paints its assigned back's first frame. Unused `_void_pil` removed.
- Gate throughout: lint 0 · pytest 239 · cov 83.1%. GUI smoke-tested by stakeholder.

### Remaining polish (backs)
- ⏳ **Tk GIF animation**: canvas shows the first frame only; web animates natively. Optional ticker reusing `BackAsset.frames/durations`.

---

## Status & next steps
Open refactor phases: **T-C** (route `make_set` through the shared compose sampler; four-wedge model consistency) and **T-D** (deferred: SSE→event hop, headless test seam). For broader hardening toward "top tier" (mypy/type-check gate, packaging/PyPI, config layer, structured logging, CI matrix, coverage push), see the canonical lists — `docs/TODO-Backlog.md` and the gap table in `docs/archive/ENTERPRISE_PROJECT.md`. This board tracks refactor/feature progress only; defer to those docs to avoid diverging sources of truth.
