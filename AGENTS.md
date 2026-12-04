# AGENTS.md — Working Guide for PyPasyans

**Version:** 0.9.0
**Last updated:** 2026-12-03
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
`web/board.html`. Baseline at v0.9.0: lint clean · mypy Success/47 · pytest 240 passed ·
self‑test 7/7. **Current (2026-12-04):** mypy Success/50 files · pytest 270 passed +1 skipped · coverage ~85%. Other targets: `make lint`, `make format` (auto‑fix), `make test`, `make run`.

Scope caveats to know:
- **mypy** is scoped to the `pasyans/` package + `pasyans-wizard.py`; `pasyans4.py` and
	`utils/` get pyflakes/ruff only (not strict mypy yet).
- **Coverage** runs `--cov=pasyans`, so top‑level `pasyans4.py` is *outside* coverage — its
	runtime wiring is guarded only by the AST entry‑point test + `--self-test`. See §6.

## 3. Conventions (match these; don’t fight the linter)

- **Indentation: TABS.** `ruff` is set to `indent-style = "tab"` (tab‑size 8). Never convert
	to spaces. Run `make format` rather than hand‑formatting.
- **Line length 176.** Type hints encouraged; full strict typing is an open epic
	(`docs/PLAN-mypy-full-typing.md`).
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
| **L5** | `pasyans4.py` is the **only** module importing `tkinter` and `PIL` at top level. |

### Module map (`pasyans/`, Tk‑free unless noted)
- `_version` · `errors` — version; exception hierarchy (canonical `DeckError` lives here).
- `model` — pure board/card state. `deck` — card generation + sentinels (single source of truth).
- `compose` — card‑face composition engine. `backs` — procedural + image card‑back provider.
- `events` — thread‑safe command/event bus (the single input funnel). `session_store` — payload codec.
- `resources` — bundled sample sources. `config`/`cli`/`log` — infra. `webserver`/`webview` — HTTP+SSE bridge.
- `gui_dialogs`/`gui_data` — Tk helpers (**import tkinter**). Top‑level: `pasyans4.py` (GUI coordinator),
	`pasyans-wizard.py` (asset wizard). Console script: `pypasyans = pasyans4:main`.

## 5. Runtime invariants (break these and things silently rot)

- **One Tk‑thread pump.** All input — desktop clicks, browser clicks, operator commands —
	funnels through the `events` bus and is drained by a single `_event_pump` (`root.after`).
	The old dual loops were removed; opt out only via env `PASYANS_LEGACY_LOOPS=1`.
- **The web server never mutates the model.** Browser requests land in a queue, are published
	as `RemoteClick` onto the bus, and are applied on the Tk thread via `_dispatch_commands` →
	`_apply_command` → `click_card(...)`, the same path as a local click (`_dispatch_commands` / `_apply_command` are now thin adapters over `pasyans/pump.py`). Model mutation stays
	single‑threaded.
- **Sentinels are canonical in `deck.py`**; consume them, don’t redefine counts. Grid/deck size
	is **derived** from supplied cards/images (open‑ended), not hardcoded limits.
- **Card backs are GUI‑only and randomly applied**, fully decoupled from the deck/composition
	path; discovered under `./backs/` beside `web/`, `image/`, and card dirs; fall back to a
 procedural pattern. Animated GIF playback is done on the **web** side; Tk‑side animation is
	still pending.
- **Pairing requires operator approval** (`PairingStore` in `webserver.py`); `/events` SSE pushes
	repaints; any favicon request returns the Pasyans favicon.

## 6. Testing

Tests live in **`utils/tests/`** (`conftest.py` present). Run with `make test` /
`python3 -m pytest -q`. Notable guards:
- An **AST test** asserts no top‑level definition appears *after* the `__main__` entry‑point
	guard in `pasyans4.py` — adding code there breaks startup (this caused a real launch bug).
- Importing `pasyans4` headlessly is safe (no display needed). The command seam is now
  unit‑tested in `utils/tests/test_pump.py` (`apply_command`, `dispatch` FIFO ordering,
  `drain_pairing_clicks`). Still uncovered: the Tk `_event_pump` scheduler and
  `_poll_remote_changes_step` — they close only under Bucket B / Phase 3c (§2 caveat).

## 7. Where the docs live

- `docs/TechDesign/*` — canonical technical design (architecture, flows, API).
- `docs/FlowUseCase/*` — process/use‑case specs. `docs/PLAN-*.md` — plans (modular refactor,
	mypy epic, backs). `docs/PROGRESS-refactor.md` — live refactor board.
- **`docs/OUTSTANDING.md` — consolidated “what’s left”; start here.** `docs/TODO-Backlog.md` —
	open backlog ideas. `docs/archive/` — completed/historical (don’t edit).

## 8. Pitfalls checklist

- [ ] Tabs, not spaces; run `make format`, don’t hand‑align.
- [ ] Don’t add top‑level defs after the entry‑point guard in `pasyans4.py`.
- [ ] Respect L1–L5; never import Tk/PIL outside `pasyans4.py`/`gui_*`.
- [ ] Route new inputs through the `events` bus, not ad‑hoc loops.
- [ ] Update `AGENTS.md`, `CHANGELOG.md`, and relevant `docs/` in the same change.
- [ ] Bump version + tag only at a release cut.

## 9. Current state

Released **v0.9.0** (annotated tag, currently **local‑only** — push deferred by choice). Gate
baseline green. **Bucket A is done:** the command mutation/dispatch seam lives in `pasyans/pump.py` (`apply_command` / `dispatch` / `drain_pairing_clicks`, unit-tested; coverage 78→85%). **Next = Bucket B / Phase 3c (`AppController`) — READY TO START.** Full kickoff, execution order and gotchas: `docs/OUTSTANDING.md` → *Modular refactor → Phase 3c* (spec detail in `docs/PLAN-modular-event-loop-refactor.md` §10).
