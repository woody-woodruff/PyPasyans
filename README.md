# PyPasyans

[![CI](https://github.com/woody-woodruff/PyPasyans/actions/workflows/ci.yml/badge.svg)](https://github.com/woody-woodruff/PyPasyans/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)](https://www.python.org/downloads/)
[![License: PolyForm NC](https://img.shields.io/badge/code-PolyForm%20NC%201.0.0-lightgrey)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-240%20passing-brightgreen)](utils/tests/)
[![Style: ruff](https://img.shields.io/badge/code%20style-ruff-blue)](https://github.com/astral-sh/ruff)

A Python engine for **Pasyans** — a cartomancy (fortune-telling) deck. It pairs a
Tkinter desktop GUI with an in-memory card compositor, a build toolchain that
assembles complete card sets from numbered source images, and an embedded web
bridge that lets a small group of paired friends watch and rotate cards live on a
local network. The whole thing is backed by a headless test suite that exercises
the model, compositor, toolchain, and web bridge without needing a display.

> **Lineage.** PyPasyans grew out of an early engine written for the *Russian
> Gypsy Fortune Telling* tradition (`pasyans-3.py`, now archived). That
> tradition is the inspiration and starting point; this project has since
> evolved into a general Pasyans deck engine with its own card-composition
> pipeline.

## Features

- **Deck engine** (`pasyans/deck.py`) — card definitions, edge matrices, and
  layout logic, extracted into a clean, tested package.
- **GUI** (`pasyans4.py`) — Tkinter app that renders deals from pre-built
  card faces *or* composes the whole deck **in memory** from a directory of
  numbered source images (`--sources`), no pre-built assets required.
- **Wizard** (`pasyans-wizard.py`) — Tkinter launcher for the engine.
- **Composition toolchain** (`utils/`) — scripts that generate card definitions
  (`make_set.py`), compose card faces (`compose_set.py`), and export sets
  (`export_set.py`).
- **Card backs** (`pasyans/backs.py`) — face-down slots show a procedural pattern,
  or a randomly chosen image auto-discovered in the `./backs/` folder beside the
  `web/`, `image/`, and card directories (GUI-side; falls back to procedural).
- **Web bridge** (`webserver.py`) — watch and rotate cards live from any browser
  over HTTP/SSE, including **animated-GIF** faces and backs.
- **Open-ended layout** — grid size derives from the cards/images supplied
  (e.g. 6×6 = 36 cards / 72 images); a card-list maps images onto cards.
- **Event-driven core** (`pasyans/events.py`) — every input funnels through one
  thread-safe bus drained by a single Tk-thread pump.
- **Tested** — `pytest` suite covering deck logic, the `compose_set` toolchain,
  model state, the data loaders, the web-view provider, the web bridge, plus
  property-based invariants (Hypothesis) and end-to-end integration flows over
   the HTTP/SSE bridge — 240 passing, 1 skipped on Python 3.12.

## Runtime flags

Behaviour is driven mainly by CLI options (`--help`). One environment variable
toggles an internal path introduced during the modular refactor:

| Variable | Effect |
| --- | --- |
| `PASYANS_LEGACY_LOOPS=1` | Restore the former two-loop Tk scheduler instead of
the unified `_event_pump` — rollback safety while the single-pump path settles.
Unset (default) uses the new pump. |

### Card backs

`--card-backs` chooses what goes on the back of a card:

| Mode | Effect |
| --- | --- |
| `pattern` | **(default)** The procedural patterned back — deterministic, no image files. |
| `gifs` | The bundled animated backs, spread across slots by seed (`--back-seed`). |
| `sources` | Your own art via `--source-images` / `--back-dir` (and auto-discovery), falling back to the bundled set when you have none. |

Backs are now **the pattern by default**; older builds picked up image backs without being asked,
so pass `--card-backs gifs` or `sources` to get them back.  Note that the desktop app draws only an
asset's **first frame** — cycling animated backs frame-by-frame is implemented for the web client,
not Tk, so `gifs` changes which artwork each slot shows rather than making it move.
`--no-card-back-images` still works and means `pattern`, and the old `random` name still means
`sources`; an explicit `--card-backs` always wins over the flag.

> **For contributors & AI agents:** see [`AGENTS.md`](AGENTS.md) for conventions, the
gate command, layering rules, and runtime invariants; current work is tracked in
[`docs/OUTSTANDING.md`](docs/OUTSTANDING.md).

## Architecture at a glance

The engine is built around a single source of truth. `pasyans/model.py` holds a
Tk-free, numpy-backed `BoardModel` that owns all board state and the mystical
RNG; the Tkinter GUI and the web bridge are both thin views over that one model,
so the desktop and the browser can never disagree about the board.

```
pasyans/
  model.py      BoardModel — Tk-free, numpy-backed board state + RNG (single authority)
  webserver.py  embedded REST + SSE web bridge (pairing, roles, live events)
  webview.py    web-bridge view helper (native-resolution PNG face provider)
  gui_data.py   CSV / card-list data loaders
  gui_dialogs.py Tk dialog windows (web-friends approval)
  deck.py       card-set composition + the compose_set toolchain
  cli.py        shared argument parsing
pasyans4.py     Tkinter GUI entry point (the `pypasyans` console command)
utils/          build tools (compose_set, export_set, card-def generators) + tests
```

The web bridge is deliberately a *collaborative viewing layer for a trusted local
network*, not a public web service: clients pair and wait for an operator to
approve them, most peers are read-only, and the single mutation available to them
is a card rotation. That least-privilege model is documented in
[SECURITY.md](SECURITY.md). See `docs/archive/WEB_BRIDGE_PLAN.md` for the full design.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"   # numpy, Pillow (+ pyflakes, pytest, ruff)

# Run the GUI from a directory of numbered source images:
PYTHONPATH=utils python3 pasyans4.py --sources LoremIpsoCards --seed 7

# Run the GUI with the web bridge on (LAN friends can pair + watch/play):
PYTHONPATH=utils python3 pasyans4.py --sources LoremIpsoCards --seed 7 --port 8000
#   Opens a pairing page at http://<host>:8000/. The interactive user is the
#   operator: approve / deny / block friends from the in-app "Friends" dialog, then
#   open the session. Trusted-LAN only — bearer tokens travel in cleartext (no TLS).

# Run the tests:
python3 -m pytest utils/tests -q
```

## Project layout

```
pasyans/            core package: deck engine, BoardModel, CLI, web bridge + view helpers
pasyans4.py        main GUI engine
pasyans-wizard.py   Tkinter launcher
utils/              card-set generation / composition / export tools
utils/tests/        pytest suite (image fixtures in LoremIpsoCards/)
lint.sh             pyflakes + ruff check + ruff format --check
docs/               design docs, spec, and archived early versions
LoremIpsoCards/     sample card set (placeholder art, CC BY-NC — see below)
```

## Requirements

Python ≥ 3.12 · numpy ≥ 2.0 · Pillow ≥ 10.0 · Tkinter (stdlib).

## Licensing

- **Code** is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE).
- **Card art and card data** (images under `LoremIpsoCards/` and the card-definition
  CSVs) are licensed under [CC BY-NC 4.0](LICENSE-ASSETS), with attribution to
  **Baba Petca**, whose Pasyans deck and card definitions inspired and seed
  this project.

Both licenses permit sharing and adapting for **non-commercial** purposes with
attribution. Commercial use is not granted.

## Status

Active development. The `docs/archive/ENTERPRISE_PROJECT.md` document records a full
repo review with verified/run status for every component.
