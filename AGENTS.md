# AGENTS.md — Working Guide for PyPasyans

**Version:** 0.11.0
**Last updated:** 2026-12-15
**Status:** Living document — update whenever architecture, conventions, or the gate change.

> This file encapsulates everything an AI agent (or new contributor) needs to work on
> PyPasyans safely and idiomatically. It is meant to stay **current**: when you change a
> rule, command, module boundary, or invariant, edit this file in the same commit. Start by
> reading [`docs/OUTSTANDING.md`](docs/OUTSTANDING.md) for what’s left to do right now.

---

## 1. What this project is

PyPasyans is a card‑deck engine + Tkinter GUI + optional web bridge that grew out of an
early “Russian Gypsy Fortune‑telling” (Pasyans) engine. A pure, Tk‑free domain core builds
and composes cards; a Tk view (`pasyans4.py`) renders them; an HTTP/SSE bridge lets a browser
watch and request moves. Cards may be procedural, image‑backed, or composed from wedges;
grid size is **derived** from the number of cards/images supplied (e.g. 6×6 = 36 cards /
72 images). Lineage details live in `README.md`.

## 2. Canonical gate (run before every commit)

```bash
make install     # pip install -e ".[dev]"   (first time)
make check       # lint + test  <-- the required gate
python3 pasyans4.py --self-test   # extra local confidence (quick smoke)
```

`make check` = `bash lint.sh && python3 -m pytest -q`. `lint.sh` runs **pyflakes**,
**ruff check**, **ruff format --check**, **mypy**, and a Node JS syntax check on
`web/board.html`. Current (v0.11.0): `make lint` clean · mypy Success on 69 files · pytest 614
passed +1 skipped. Coverage gates are enforced by `make test`: package ≥84 % (now 88), entry‑point
scripts ≥20 % each (now 86 / 83). Other targets: `make lint`, `make format` (auto‑fix), `make test`, `make run`.
Scope caveats to know:
- **mypy** covers the `pasyans/` package, both entry‑point scripts (`pasyans4.py`,
	`pasyans-wizard.py`) and `web/*.js` syntax. Every def in all three Python entry surfaces is
	annotated; `pasyans4.py` keeps one suppression (`name-defined`, for its module‑level globals
	that tests inject at import time). `utils/` gets pyflakes/ruff only — its defs are still
	unannotated (plan complete; archived at `docs/archive/PLAN-mypy-full-typing.md`).
- **Coverage** measures the `pasyans/` package **and** the two entry‑point scripts
	(`[tool.coverage.run] include` in `pyproject.toml`). One gate: the reported TOTAL must be
	≥ `fail_under` (60) in `[tool.coverage.report]`; the package alone currently sits near 88%.
	⚠ Do **not** put top‑level scripts in `[tool.coverage.run] source` — it double‑loads numpy's
	C extension under pytest‑cov and every test collection dies with `ImportError: duplicate
	'TYPE' in 'numpy._core.multiarray'`. Use `include`.

## 3. Conventions (match these; don’t fight the linter)

- **Indentation: TABS.** `ruff` is set to `indent-style = "tab"` (tab‑size 8). Never convert
	to spaces. Run `make format` rather than hand‑formatting.
- **Line length 176.** Package fully typed: every def in `pasyans/`, both entry-point scripts,
	and `web/*.js` syntax-checked; plan complete, archived at `docs/archive/PLAN-mypy-full-typing.md`.
- **Commits:** Conventional Commits (`feat:`/`fix:`/`refactor:`/`chore(release):`/`docs:`),
	imperative subject, body explains *why*. Releases bump `pasyans/_version.py` (single source
	via `dynamic`/`attr`) + a dated `CHANGELOG.md` section, then an annotated git tag.
- **Docs live in `docs/`** (see §7). Keep them current; this guide included.

## 4. Architecture — layering rules (hard constraints)

| Rule | Constraint |
|------|-----------|
| **L1** | Domain (`model.py`, `deck.py`) has zero I/O — no file reads, network, or Tk. |
| **L2** | Infrastructure (`cli.py`, `config.py`, `log.py`) may read files but never imports Tk/PIL. |
| **L3** | Presentation (`pasyans4.py`, `gui_dialogs.py`, `webserver.py`) may import anything below it. |
| **L4** | No upward imports — a domain module must never import a presentation module. |
| **L5** | Toolkit imports stay inside the presentation shell: `tkinter`/`PIL` may be imported by `pasyans4.py`, `gui_dialogs.py`, `backs.py`, `compose.py`, `deck.py`, `pasyans/app.py` and `pasyans/imageio.py`; no other module under `pasyans/` imports them itself, at any indentation. Headless code that needs a picture decoded asks `imageio.py` instead of reaching for PIL, so the toolkit never appears in a core module's own import list. Relaxed 2026-12-04 — the previous wording ("the **only** module") had already stopped being true, and increment 3 needs Tk in `app.py` to host `build_ui(controller)`. Extended 2026-12-06 to admit `imageio.py`, the decode-policy seam behind the corrupt-image fixes; the clause used to read "at any nesting depth", which described intent better than the test does — the guard is per-file, so the delegation above is what keeps the spirit. Enforced by `utils/tests/test_layering.py`, which additionally keeps `AppController`'s own methods free of Tk handles: rendering must arrive through the injected sinks, or the pump step stops being unit-testable. |

### Module map (`pasyans/`, Tk‑free unless noted)
- `_version` · `errors` — version; exception hierarchy (canonical `DeckError` lives here).
- `model` — pure board/card state. `deck` — card generation + sentinels (single source of truth).
- `compose` — card‑face composition engine. `backs` — procedural + image card‑back provider.
- `imageio` — the Pillow seam behind both: `open_rgb` raises one error type naming the file,
	`readable` answers the same question with a bool and never raises (**imports PIL**, L5).
- `events` — thread‑safe command/event bus (the single input funnel). `session_store` — payload codec.
- `pump` — headless dispatch seam (`apply_command` / `dispatch` / `drain_pairing_clicks`). `app` —
	`AppController`: one pump step (publish queued browser clicks → drain FIFO through the injected
	sinks → reconcile under the version guard). Its own methods stay Tk‑free — rendering arrives as
		constructor callables (`click_sink`, `reset_sink`, `repaint_fn`) — even once `build_ui()` joins it (L5).
- `resources` — bundled sample sources. `config`/`cli`/`log` — infra. `webserver`/`webview` — HTTP+SSE bridge.
- `gui_dialogs`/`gui_data` — Tk helpers (**import tkinter**). Top‑level: `pasyans4.py` (GUI coordinator),
	`pasyans-wizard.py` (asset wizard). Console script: `pypasyans = pasyans4:main`.

## 5. Runtime invariants (break these and things silently rot)

- **One Tk‑thread pump.** All input — desktop clicks, browser clicks, operator commands —
	funnels through the `events` bus and is drained by a single `_event_pump` (`root.after`),
	which only runs one `pasyans/app.py::AppController.step()` pass and re‑arms. The old dual
	loops are gone for good (the `PASYANS_LEGACY_LOOPS=1` escape hatch was retired with them);
	do not reintroduce a second poller.
- **Step order inside the pump is contractual:** publish queued browser clicks onto the bus,
	then drain FIFO through the injected sinks, then reconcile under the version guard. Applying
	before publishing would let a browser click overtake an operator reply already queued ahead
	of it.
- **The web server never mutates the model.** Browser requests land in a queue, are published
	as `RemoteClick` onto the bus, and are applied on the Tk thread via `AppController.step()` →
	`pasyans/pump.py::dispatch` → the `click_sink`/`reset_sink` (`click_card` / `reset_cards`),
	the same path as a local click. Model mutation stays single‑threaded.
- **Version guard, not repaint‑on‑tick.** `model.version` bumps on *every* mutation including
	this thread's own, so `AppController.reconcile_remote()` compares against
	`last_version` and skips redundant full‑grid repaints. Tk paint sites call
	`pasyans4._stamp_version()` (a no-op when there is no web bridge) — a new mutator that
	forgets to stamp costs one wasted repaint per move.
- **Sentinels are canonical in `deck.py`**; consume them, don’t redefine counts. Grid/deck size
	is **derived** from supplied cards/images (open‑ended), not hardcoded limits.
- **Card backs are GUI‑only and randomly applied**, fully decoupled from the deck/composition
	path; discovered under `./backs/` beside `web/`, `image/`, and card dirs; fall back to a
 procedural pattern. Animated GIF backs play on **both** sides now: web via `imageio.iter_frames`
	in the webview, Tk via `BackAnimator` / `start_back_animation` in `app.py`.
- **Pairing requires operator approval** (`PairingStore` in `webserver.py`); `/events` SSE pushes
	repaints; any favicon request returns the Pasyans favicon.

## 6. Testing

Tests live in **`utils/tests/`** (`conftest.py` present). Run with `make test` /
`python3 -m pytest -q`. Notable guards:
- An **AST test** asserts no top‑level definition appears *after* the `__main__` entry‑point
	guard in `pasyans4.py` — adding code there breaks startup (this caused a real launch bug).
- Importing `pasyans4` headlessly is safe (no display needed). The command seam is unit‑tested
  in `utils/tests/test_pump.py` (`apply_command`, `dispatch` FIFO ordering, `drain_pairing_clicks`)
  and the pump step itself in `utils/tests/test_app.py` (`AppController.step` ordering, the version
  guard both ways, the no‑store path) — `pasyans/app.py` sits at 100%. Prefer driving `AppController.step()` directly in tests rather than scheduling Tk callbacks; pump-loop coverage is tracked in `docs/PLAN-modular-event-loop-refactor.md` §14.

## 7. Where the docs live

- `docs/TechDesign/*` — canonical technical design (architecture, flows, API).
- `docs/FlowUseCase/*` — process/use‑case specs. `docs/PLAN-*.md` — active plans (modular
	refactor). Completed/superseded plans moved to `docs/archive/`. `docs/RELEASING.md` — cutting a release.
- **`docs/OUTSTANDING.md` — consolidated “what’s left”; start here.** `docs/TODO-Backlog.md` —
	open backlog ideas. `docs/archive/` — completed/historical (don’t edit).

## 8. Pitfalls checklist

- [ ] Tabs, not spaces; run `make format`, don’t hand‑align.
- [ ] Don’t add top‑level defs after the entry‑point guard in `pasyans4.py`.
- [ ] No new top‑level code in `pasyans4.py`; no upward layer imports; toolkit imports stay within the L5 shell (`test_layering.py` guards both).
- [ ] Route new inputs through the `events` bus, not ad‑hoc loops.
- [ ] Update `AGENTS.md`, `CHANGELOG.md`, and relevant `docs/` in the same change.
- [ ] Bump version + tag only at a release cut.

## 9. Current state (2026-12-15)

Version **0.11.0** per `pasyans/_version.py` (released 2026-12-15; first release cut through the
tag‑triggered `release-artifacts.yml` workflow — GitHub Release with wheel/sdist/SBOM; history in
`CHANGELOG.md`). Tags are now pushed and SSH‑signed per ADR‑0002 (`gpg.format ssh`; see
`docs/RELEASING.md`). Gate baseline green: `make lint` clean (pyflakes, ruff check + format,
mypy Success on 69 files, inline‑JS check), 614 passed + 1 skipped, package coverage 88 %
(gate ≥ 84), entry‑point scripts 86 / 83 % (gate ≥ 20 each).
**Modular refactor:** Bucket A done — the command mutation/dispatch seam lives in `pasyans/pump.py`
(`apply_command` / `dispatch` / `drain_pairing_clicks`, unit-tested); never reintroduce a second
event loop. Bucket B mostly landed: `AppController` extracted into `pasyans/app.py`, entry point is
`run(args)` with `main()` an argv shim, CLI print-and-exit modes hoisted to `run_cli_mode`, and the
Tk tails of both entry points are now test-driven headlessly. Remaining extraction work is sequenced
in `docs/PLAN-modular-event-loop-refactor.md` §14 step 5.
Live status always in `docs/OUTSTANDING.md`.
