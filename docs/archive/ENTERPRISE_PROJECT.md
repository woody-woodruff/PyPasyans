# Enterprise Project Documentation

> **Architecture snapshot (v0.5.0).** This is the enterprise/architecture record as
> of v0.5.0; its counts and "Future phases" are pinned to that version. The live
> forward-looking backlog now lives in
> [`PLAN-no-aliasing-refactor.md`](PLAN-no-aliasing-refactor.md) (Phase 6) and
> [`TODO-view-parity.md`](TODO-view-parity.md) — the three former "Future phases"
> (type-check gate, structured logging, config-file layer) were folded into Phase 6.

> **Status: Active.** Phases 1–3 of the web bridge are complete and in use; the
> project has since grown card-face and slot-image serving, JSON/CLI void
> configuration, a packaged console entry point, and a CI/quality toolchain.
> **Version 0.5.0.** 98 tests (97 passing, 1 skipped) on Python 3.12.

This document is the project's living enterprise record: what "enterprise"
means here, how the project got here (milestones and lineage), where it stands,
the design decisions behind it, and an inventory of its artifacts — both the
ones archived in-tree and the ones that have been retired but remain recoverable
from git. It complements the per-phase design plans in `docs/` and the
human-facing narrative in the [README](../../README.md).

## What "enterprise" means here

This is a personal project, not a company. "Enterprise" is a deliberate
aspiration — the practices a production system would have, applied to a
hobby codebase because they make it better:

| Practice | Status |
| --- | --- |
| Version control with meaningful history | ✅ git, clean history, per-phase commits |
| Dependency declaration | ✅ `pyproject.toml` (PEP 621) with version pins |
| Reproducible environments | ✅ `pip install -e ".[dev]"` |
| Linting / static analysis | ✅ pyflakes + ruff (check + format) via `lint.sh` |
| Automated tests | ✅ 98 tests (97 passing, 1 skipped), `pytest` |
| Continuous integration | ✅ GitHub Actions (lint + test on 3.12/3.13) |
| Pre-commit quality gates | ✅ `.pre-commit-config.yaml` |
| Documentation | ✅ this doc, phase plans, README, CHANGELOG |
| Security model | ✅ pairing + operator approval + role separation; see [SECURITY.md](../../SECURITY.md) |
| Release management | ✅ semver + [CHANGELOG.md](../../CHANGELOG.md) |
| Licensing | ✅ PolyForm Noncommercial (code) + PolyForm NC (card art) |
| Contributing guide | ✅ [CONTRIBUTING.md](../../CONTRIBUTING.md) |
| CI-enforced code review | ✅ PRs run the same lint/test gates as `main` |
| Type checking | ⏳ type hints present, no mypy gate yet |
| Packaging / distribution | ⏳ editable install + console entry point; no PyPI publish |
| Configuration management | ⏳ CLI flags + JSON files; no config-file layer yet |
| Observability | ⏳ logging via print; no structured logging |

The ⏳ rows are the honest gaps. The rest is real.

## Project history & milestones

### Lineage

The engine has evolved through a small family of single-file programs before
today's package layout. The naming is part of the history, so it is recorded
here explicitly:

- **`pasyans-3.py`** — the monolithic predecessor: the full Tkinter engine, the
  card compositor, and the `compose_set` toolchain in one file. **Archived** in
  `docs/archive/pasyans-3.py`.
- **`pasyans-4-sources.py`** — the first cut of the fourth-generation engine,
  carrying the card *source* material. **Lost** (deleted in commit `a761448`);
  recoverable from git — see [Artifacts](#artifacts-archive--lineage).
- **`pasyans-4.py`** — the fourth-generation engine, and the file from which the
  `pasyans/` package modules were extracted during the Phase 2 split. Renamed to
  **`pasyans4.py`** (a valid module name) so it can back the `pypasyans` console
  entry point.
- **`pasyans/` package + `pasyans4.py`** — the current layout: a Tk-free
  `model.py`, the web `webserver.py`, `deck.py`, `cli.py`, and the GUI entry
  point.

### Milestone timeline

| Date | Milestone | Key commits |
| --- | --- | --- |
| 2026-11-10 | **Initial clean-history release** — engine, in-memory compositor, `compose_set` toolchain, README | `c3e1aa2`, `66d0b41`, `4186997` |
| 2026-11-10 | **Image toolchain** — enhance/upscale/slice/contact-sheet, then extract → match → `make_card_defs` | `6719545`, `315647c`, `483647e`, `0c07b6a` |
| 2026-11-10 | **Export + card-def generators** — `export_set` (PNG/PDF), LoremIpso/RGTC def tools | `3633999`, `6223732` |
| 2026-11-10 | **Licensing** — PolyForm Noncommercial (code) + PolyForm NC (card art) | `2042958`, `4d3280d` |
| 2026-11-11 | **Project rename/restart** — legacy assets cleaned up (retires `pasyans-4-sources.py`, BabaPetca set) | `a761448` |
| 2026-11-11 | **Phase 0 — quality floor** — `pyproject.toml`, `lint.sh` (pyflakes + ruff), ruff config (tabs, 176 cols), pytest suite (deck + compose_set) | `5398474`, `658677c`, `2306138`, `8644523` |
| 2026-11-11 | **Enterprise + web-bridge design docs** | `690409c`, `6a7313c` |
| 2026-11-11 | **Web bridge Phase 1** — localhost REST/SSE, pairing, operator gate; hardened over review (thread-safe store, token timing, SSE backpressure, CORS) | `786910d`, `524319b`, `7700065` |
| 2026-11-11 | **Web bridge Phase 2** — `BoardModel` extracted from the GUI (Tk-free, numpy) as the single source of truth; web bridge reads it | `5574574`, `6431724`, `2810435`, `6696883` |
| 2026-11-12 | **Utils outputs default to the card-set directory** | `4bf5d15` |
| 2026-11-12 | **Web bridge Phase 3** — operator can rotate cards from the web page; bridge exposed on the LAN (`0.0.0.0`) by default | `0775776`, `515827c` |
| (current) | **Serving + config + packaging + CI** — card faces (`/card/`) and slot images (`/slot/`) served to the web; `--void-file`/`--slot-img-file`; `pypasyans` console entry point + `pasyans4.py` rename; GitHub Actions CI; CHANGELOG/CONTRIBUTING/SECURITY/Makefile/pre-commit | working tree |

*(The 2026-11-10 "initial release" appears as several commits because the public
history was rebuilt clean at the start; treat them as one release event.)*

## Current state

The project is a working Tkinter application with a packaged console entry
point (`pypasyans`), a toolchain, a test suite, a linter, CI, and a live web
bridge. The web bridge has completed all three planned phases and now also
serves native-resolution card faces and per-slot background images.

## Architecture

```
pasyans4.py          Tkinter GUI entry point (the `pypasyans` console command)
pasyans-wizard.py    graphical launcher (builds the engine command line)
pasyans/
  model.py           BoardModel — Tk-free, numpy-backed board state + RNG
  webserver.py       embedded REST + SSE web bridge (stdlib http.server only)
  deck.py            card-set composition + the compose_set toolchain
  cli.py             shared argument parsing
  web/board.html     the web view (vanilla JS, no framework)
utils/               build tools (compose_set, export_set, card-def generators)
utils/tests/         the pytest suite
docs/                this doc + per-phase design plans + archive/
```

The single most important structural fact: **all board state lives in one
`BoardModel`** (`pasyans/model.py`). The Tkinter GUI and the web bridge are both
thin views over it, so the desktop and the browser can never disagree about the
board. This is the property that made the web bridge cheap to build and cheap to
keep correct.

## Artifacts: archive & lineage

The project keeps its history legible in two places: files archived **in-tree**
under `docs/archive/`, and files **retired from the tree** but still recoverable
from git history.

### Current archive (`docs/archive/`)

These are superseded but retained for reference — design notes, the pre-package
monolith, and scratch harnesses:

| Artifact | What it is |
| --- | --- |
| `pasyans-3.py` | The pre-package monolithic engine (superseded by the `pasyans/` split) |
| `requirements.txt` | Pre-`pyproject.toml` dependency list (superseded by PEP 621 metadata) |
| `RUNNING.md` | Early run/build instructions (folded into the README) |
| `DEBUG_PLAN_card_rotation.md` | Card-rotation debugging plan |
| `DESIGN_csv_header_ingest.md` | Card-CSV header-ingest design notes |
| `Notes-Table 1.csv` | Reference data table |
| `ScratchPad.py`, `_scratch_match_harness.py`, `_extract_html.py`, `wedge_demo.py` | Scratch / investigation harnesses |
| `_dec.txt`, `_dec2.txt`, `_dec3.txt`, `_fh.txt` | Decision / working notes |
| `launnchCards.sh` | Early launch script (note the historical filename typo, kept as-is) |

### Lost artifacts (recoverable from git)

These were removed from the tree — mostly during the 2026-11-11 project
rename/restart — but are **not gone**; git retains them.

| Artifact | Retired in | Recovery |
| --- | --- | --- |
| `pasyans-4-sources.py` | `a761448` (rename/restart) | `git show a761448^:pasyans-4-sources.py` |
| `BabaPetcaCardImages/` (card set + CSV) | `a761448` (rename/restart) | `git show a761448^:BabaPetcaCardImages/` |
| `sessions/Deal-01-Code.json`, `sessions/Deal-01-Hand.json` | `4bf5d15` (outputs moved to the card-set dir) | `git show 4bf5d15^:sessions/` |

To restore any of them to the working tree, use
`git checkout <commit>^ -- <path>` (the `^` selects the parent of the deletion
commit). They are listed here so the lineage is documented rather than silently
lost.

## Design decisions

### Single source of truth (Phase 2)

`BoardModel` is a Tk-free, numpy-backed class holding all board state and the
mystical RNG. The GUI and the web bridge both read it. This was the pivotal
decision: once state lived in one place, the web bridge became a thin read/
mutate view rather than a parallel implementation that could drift.

### Web bridge: stdlib only

The bridge is built on Python's `http.server` (`BaseHTTPRequestHandler` +
`ThreadingHTTPServer`) with no web framework. It exposes a small REST surface
plus a Server-Sent-Events stream, with a polling fallback. Keeping it dependency
-free was a deliberate constraint.

### Pairing + operator approval

Clients `POST /pair` to mint a *pending* token; an operator on the loopback
interface must approve it before any data route responds. Unapproved tokens get
`401` on `/board`, `/events`, `/card/*`, and `/slot/*`; data routes return `423`
until the operator opens the session.

### Least-privilege mutation

Most paired peers are read-only — they watch the board and view card/slot images
but cannot change anything. The single mutation available to an edit-capable
token is `POST /op rotate_ccw`. That is the entire write surface.

### Native-resolution assets

Card faces (`GET /card/<n>.png`) and slot background images
(`GET /slot/<x>/<y>.png`) are served at native resolution and scaled by the
browser via CSS `object-fit`, rather than being resized server-side. Slot images
come from operator-supplied paths in `--slot-img-file`; a client can only ever
request a slot by integer `(x, y)` coordinate, never an arbitrary path.

## Security model

The web bridge is a **collaborative viewing layer for a trusted local network**
("walled garden"), not a public web service. That assumption is by design and is
documented in full in [SECURITY.md](../../SECURITY.md). The accepted limitations of
that model — no transport encryption (plain HTTP), operator-supplied asset paths
served as-is to approved peers, and localhost-only operator controls — are
called out there rather than hidden.

## Testing & CI

- **Tests:** 98 tests (97 passing, 1 skipped) via `pytest`, covering deck logic,
  the `compose_set` toolchain, `BoardModel` state, and the web bridge
  (board/SSE/asset routes). The suite is headless — it needs no display.
- **Lint:** `lint.sh` runs pyflakes, `ruff check`, and `ruff format --check`.
- **CI:** GitHub Actions (`.github/workflows/ci.yml`) runs the lint and test
  gates on Python 3.12 and 3.13 for every push and pull request to `main`.
- **Pre-commit:** `.pre-commit-config.yaml` mirrors the same gates locally.

## Future phases

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Web bridge: localhost REST/SSE, pairing, operator gate | ✅ done |
| 2 | `BoardModel` split; web bridge reads the model | ✅ done |
| 3 | Operator rotate from the web page; LAN exposure | ✅ done |
| 4 | Type-checking gate (mypy/pyright) | ⏳ proposed |
| 5 | Structured logging / observability | ⏳ proposed |
| 6 | Config-file layer (beyond CLI + JSON) | ⏳ proposed |

## Known limitations

- **No transport encryption.** The bridge is plain HTTP; do not expose it beyond
  a trusted LAN.
- **No type-checking gate.** Type hints are present but not enforced by CI yet
  (Phase 4).
- **Not packaged for distribution.** Editable install + console entry point only;
  no PyPI publish.
- **Single mutation.** The web write surface is intentionally minimal (rotate);
  richer remote editing is out of scope for the walled-garden model.
