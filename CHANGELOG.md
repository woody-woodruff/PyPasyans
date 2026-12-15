# Changelog

All notable changes to PyPasyans are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.11.0] - 2026-12-15

### Added

- **`GET /metrics` on the bridge.** The server's counters -- requests by route class, SSE
  connections opened, pairing approvals and denials, rate-limit rejections -- are now readable
  at one localhost-only endpoint in Prometheus text format, so operators can watch a running
  bridge without reading logs. A remote scraper needs an explicit tunnel -- a decision rather
  than a default. Pairing counts come from `PairingStore.stats()`, which also learned to count
  *approved* clients by their approval timestamp instead of a boolean attribute that never
  existed; calling it used to raise.
- **The browser board is keyboard-operable.** Cells carry ARIA roles and labels naming the
  card or its emptiness, focus rings match the hover highlight, Enter and Space play the
  focused cell, and Tab walks the grid in row order. Screen-reader users get the same board
  the mouse users do.
- **Release automation.** A tag-triggered workflow builds sdist/wheel artifacts with an SBOM
  and GitHub provenance, publishes to PyPI on signed-artifact approval, and files a draft
  GitHub Release; Dependabot covers pip and Actions, pre-commit mirrors the CI lint gate,
  issue templates ask for repro data up front, and README carries live status badges.
  Branch protection remains a repository-settings task for the owner.
- **Decisions and operations documented.** Architecture Decision Records start at
  `docs/adr/` with the three decisions already taken (Tkinter+bridge coexistence, deferred
  engine extraction, lazy face compositing); `docs/RUNBOOK.md` documents starting, pairing,
  recovering and stopping a deployment against the real CLI surface.

### Fixed

- **Sessions with hidden cells could not be reopened.** Saving writes empty cells as
  `"card": null`; restoring fed those straight into `int()` and died with a `TypeError`
  inside the Open dialog callback, leaving the board untouched and the error unreported.
  Empty entries are skipped again, exactly as the session format documents.

- **Quitting now stops the web layer.** `quit_clicked()` destroyed the Tk root and exited, so
  the `_shutdown_bridge()` call at the end of `main()` was unreachable on every quit path --
  close box, Quit button, SIGTERM alike -- and a paired browser was left holding a socket that
  died mid-request instead of being closed. The stop sequence now runs inside `quit_clicked()`,
  before the window is destroyed; the call in `main()` remains as an idempotent fallback for
  exits that do not route through Quit, and the signal handlers were moved onto the same path
  rather than unwinding past `mainloop()` on their own. Teardown order is asserted by a test and
  printed by `make gui-smoke` (`shutdown -> close -> destroy`).

## [0.10.0] - 2026-12-09

### Added

- **Animated card backs move on the Tk board.** A multi-frame GIF used to arrive as its
  first frame and sit there: the frames were decoded, sized and registered for the browser,
  but Tk only ever wore one picture. Backs now animate in place -- each cell holds its own
  loop position, advanced by a single shared timer that ticks only while animated backs are
  actually on the table, so a deal of static backs costs nothing. The per-deal artwork
  assignment is kept out of the compositor, which is deliberately stateless, and lives beside
  the board instead. Card *faces* do not animate yet; they need frames through the composition
  path, tracked separately.
- **The setup wizard lets you choose card-back artwork** instead of always taking the
  procedural pattern: it scans the sources tree for folders whose pictures look like backs,
  offers them alongside the generated pattern, and carries the choice into the command it
  builds.
- **Card faces are composed on a background thread.** A newly revealed card used to
  stop the window for as long as PIL needed to draw its face. Reveals now hand the card
  index to `pasyans.faces.FaceWorker` -- one daemon worker over a request queue -- and
  painting continues immediately: the slot wears the loading overlay and busy bar until
  `_face_pump`, running inside the existing event pump, draws the finished face, drops
  the busy bar when nothing waits any more, and bumps the board version so browsers get
  the real picture instead of a 404. Cached cards still draw synchronously; a card whose
  face fails to compose logs its reason and keeps the overlay as an honest marker. The
  worker thread dies with the process by design -- a half-composed face is worthless
  across a shutdown.
- **A smoke gate that really runs `main()`.** `make gui-smoke` launches the app on an
  OS-assigned port, waits for `/health`, confirms the operator queue is empty, closes the
  window with SIGTERM and requires the exit code the quit path is supposed to produce; where
  there is no window server it says so and skips, which is why it stays out of CI. Two
  measuring tools came with it: `python3 utils/main_anatomy.py` reports what still has to stay
  global in `main()` and what each extraction seam would carry across, and
  `./utils/main_coverage_probe.sh` measures how far the unit tests and one real launch each
  reach into it -- the figures now quoted in the refactor plan.

### Changed

- **Rollback escape hatch retired.** `PASYANS_LEGACY_LOOPS=1` and the pre-refactor two-loop
  scheduler are removed; the pump registered from `run()` (`_face_pump`, plus `_event_pump`
  while a browser bridge is up) is now the only event loop.

- **Composing a card face no longer blocks reading the others.** `FaceStore.ensure()` held its lock across the whole composite, so a browser revealing a card could hold up the Tk main thread for as long as PIL took to draw that face -- and every painted frame makes such a read. Composition now runs under a lock of its own, leaving lookups free; two callers still compose any one face exactly once. Composition itself has since moved off the main thread entirely -- see *Card faces are composed on a background thread* above.

### Fixed

- **Corrupt image files no longer abort startup with a traceback.** PIL decides what a file
  *is* from its magic bytes and only touches the pixel data afterwards, so a truncated or
  mislabelled picture named by `--slot-img-file` passed argument handling and died partway
  through building the board. Picture reading now goes through one seam, `pasyans/imageio.py`:
  `open_rgb()` decodes fully and folds every failure mode — missing file, unidentifiable bytes,
  a header that overstates how much data follows it — into a single `ImageReadError` naming the
  path, raised while arguments are still being resolved, so the launch exits 2 with one line
  before any window exists; `readable()` answers the same question with a bool, never raises,
  and checks the last declared frame so a GIF missing its tail is refused up front. Image card
  backs use the same check and fall back to procedural art when a file will not load. The
  bundled `pasyans/web/favicon.ico`, which PIL opens but cannot load, is covered as a live
  regression rather than a synthetic fixture.


## [0.9.0] - 2026-12-03

### Added

- Modular refactor (Phase 3): a thread-safe event bus (`pasyans/events.py`) is now
  the single funnel for every input — local clicks, browser clicks, operator
  commands — drained by one unified Tk-thread pump (`_event_pump`) that replaces
  the former separate browser-click-drain and remote-change-poll loops. Browser
  clicks route through the bus and a single command dispatcher; desktop button
  clicks remain synchronous. Opt out of the new scheduler with
  `PASYANS_LEGACY_LOOPS=1`. Guarded by an AST test that no top-level definition
  follows the `__main__` entry-point guard.

### Changed
- **Canonical grid defaults**: added `DEFAULT_GRID_ROWS` / `DEFAULT_GRID_COLS` in
  `pasyans/deck.py` (next to `GRID_SIZE`/`DECK_SIZE`) so a rectangular default is expressible at
  the package level; `pasyans4` now imports them instead of splitting `GRID_SIZE` locally.
- **Library logging**: `pasyans/compose.py` no longer prints directly — diagnostics route through
  the shared `pasyans.log` (`get_logger("compose")`, warnings/errors at proper levels) and its CLI
  entry point calls `configure_logging()`. Importers (web server, export tools) stay silent unless
  they opt into logging.

### Removed
- Deleted the stray top-level `tests/` directory (only stale `__pycache__`/`.DS_Store`; the real
  suite lives in `utils/tests/`).

### Notes
- Version single-sourcing (`_version.py` as the sole source via setuptools `{attr=...}`) and removal
  of the duplicate `DECK_SIZE` literal were confirmed already complete. Animated-GIF backs are fully
  working on the web (raw-bytes passthrough, tested); Tk-side animated playback remains a tracked TODO.

## [0.8.0] - 2026-12-01

### Added
- **Card-backs (GUI-only)**: random per-slot back images, fully decoupled from
  cards/images. New seam `pasyans/backs.py` (`BackAsset` static/animated,
  disk-agnostic `FileBackSource`, `<root>/backs/` auto-discovery, procedural
  gold-lattice fallback, slot+seed-keyed `BackAssigner`). Served on the web via
  `/back/<x>/<y>` (gated like `/slot`; animated GIFs pass through their original
  bytes for native browser animation) and painted in the Tk canvas for every
  non-custom slot (void or unrevealed). A single shared provider keeps the
  desktop view and web viewers agreeing slot-for-slot. New CLI flags
  `--back-dir` (repeatable) and `--back-seed`.
- **Favicon**: the web server returns the bundled `favicon.ico` for any favicon
  request.

### Changed
- **Derived sizing everywhere**: `sample_set`/compositor derive counts from the
  supplied images/cards (T-B2a); `export_set` derives rows/cols from the actual
  plan length so any N×M grid authors correctly, while the canonical artifact
  keeps its fixed 25-card layout (T-B2b). Legacy 5×5 output is byte-for-byte
  unchanged (golden hash locked).
- **Version is now a single source of truth**: `pyproject.toml` reads it
  dynamically from `pasyans/_version.py`; the prior duplicated copies (the
  `pyproject` hard-code and an unused `__version__` in `pasyans4.py`) were
  removed.

## [0.7.0] - 2026-11-30

### Added
- **Bundled-art resolver** (`pasyans/resources.py`): `bundle_root()` /
  `_bundle_enabled()` / `bundled_sources_dir()` locate the `LoremIpsoCards/` art
  inside a PyInstaller onefile (`sys._MEIPASS`) or onedir (beside `sys.executable`)
  layout; auto-loading is gated behind a frozen build or `PASYANS_BUNDLE_ASSETS=1`,
  so plain source runs are untouched. The entry scripts default `--sources` to it
  when no path is given, so packaged builds open with real art. Covered by
  `utils/tests/test_resources.py` (9 tests across all four layouts and the opt-in gate).
- **Tier-1 refactor**: extracted the game model into a pure, Tkinter-free package
  `pasyans/` (`model.py`, `deck.py`, `rules.py`, `constants.py`, `config.py`,
  `compose.py`) with a thin CLI entry point (`__main__.py`). The model layer is now
  importable and unit-testable headlessly, with no GUI dependency.
- **Type-checking gate**: `mypy` now runs over the whole `pasyans/` package and the
  wizard (16 files, strict enough to catch real defects), wired into `make lint` and
  CI. The legacy `pasyans4.py` view controller and `utils/` remain excluded for now.
- **Logging**: added `pasyans/log.py` (`setup_logging(level)`); the entry points call
  it so `--log-level DEBUG` surfaces per-click detail while normal runs stay quiet.
- **Error handling**: `load_deck` raises a clear `DeckLoadError` on unreadable input
  instead of crashing mid-parse; the entry point reports it cleanly and exits nonzero.
- Property-based tests (`hypothesis`) for deck shuffle/deal invariants and rule
  legality. Behaviour-preserving (full suite green).
- Integration test suite (`test_integration.py`) covering deal → legal moves → win,
  deadlock detection, undo/redo, and config round-trips against the real engine.

### Changed
- **Web click flow is now event-driven end to end.** `POST /op` no longer
  mutates the model from the web thread; it gates on rights and enqueues
  the click, and the Tk thread drains the queue (`_drain_web_clicks`,
  100 ms) through the same `click_card` path as a local click — fixing
  the defect where a web user's click assigned a card but never produced
  its graphic.
- **JS syntax gate**: `utils/check_js.py` compiles the inline browser script with
  `node --check` (skipped silently if Node is absent), wired into `lint.sh` and CI,
  so a syntax slip in the served page fails the build instead of breaking the page.
- **Extracted the web-view provider** out of `pasyans4.py` into `pasyans/webview.py`:
  `build_view_provider(state)` returns the snapshot callable handed to the web server,
  reading state through an explicit accessor seam instead of reaching into globals.
  Fully headless (imports no Tkinter) and covered by `utils/tests/test_webview.py`.
- **Moved the data loaders** out of `pasyans4.py` into `pasyans/gui_data.py`:
  `load_source_names`, `load_card_defs`, `load_match_defs` and `get_image_path` now
  live in the package, take their directories as parameters, and return copies.
  Import-time side effects (reading `sys.argv`, mutating global dicts) are gone.
- **Extracted the pairing dialog** out of `pasyans4.py` into `pasyans/gui_dialogs.py`:
  `show_pairing_details` takes the root, pairing store, and live web server as
  parameters instead of reading the `root` / `_pairing_store` / `_web_server` globals;
  the "Friends" button now calls them via a lambda. Imports Tkinter + the package
  colour constants, never `pasyans4`. Verified with a real-Tk smoke test (dialog builds
  a `Toplevel`, copy-link resolves, `store=None` returns cleanly). `show_match_details`
  was left in `pasyans4.py`: it is a view-controller entangled with `frm` /
  `find_matches` / `show_card_rot` / `_update_status`, not a dialog — extracting it
  would be a separate, riskier effort.
- **Release hygiene**: version aligned to `0.7.0` across `pasyans/_version.py`,
  `pyproject.toml`, `pasyans4.py` and the `docs/{TechDesign,FlowUseCase}` headers
  (previously drifting at `0.6.0`/`0.2.0`); README test-count badge/prose refreshed to
  192; local reference assets (`*.pages`, the Russian-Gypsy reference image) ignored.

### Fixed
- Wizard crashed on launch when `tkinter.filedialog` was unavailable (a bare
  `import tkinter` left the submodule unbound); now imported explicitly.
- Web server hardened: rejects oversized request bodies (HTTP 413), emits
  security headers (`X-Content-Type-Options`, `Cache-Control`, `Referrer-Policy`),
  and uses a random session id plus constant-time token comparison.
- Entrypoint no longer crashes on a bad `--set` name; it prints a clean error.
- Idle-safe mode now actually applies: the board renders face-down until the
  window regains focus, instead of being parsed and discarded.

### Docs
- Design docs split into `docs/TechDesign/` and `docs/FlowUseCase/` subfolders;
  cross-references fixed; the stale `docs/STATUS.md` removed (its content lives in
  `README.md` and this `CHANGELOG.md`).
- README architecture tree now lists the extracted `pasyans/webview.py`,
  `gui_data.py`, `gui_dialogs.py`, and `resources.py`; test-count badge/feature line
  refreshed to 192 passing. `docs/TechDesign/README.md` and `docs/FlowUseCase/README.md`
  headers bumped to 0.7.0. `docs/archive/REFACTOR_PASYANS4.md` carries a banner marking
  it superseded for forward work by `docs/PLAN-no-aliasing-refactor.md` (retained as
  history).

## [0.6.0] - 2026-02-18

### Added
- **Web bridge** (`pasyans/webserver.py`): an embedded, `--port`-gated REST +
  SSE layer over the authoritative `BoardModel` — pairing with operator
  approve/deny, a read-only friend role, a single collaborative mutation
  (`POST /op rotate_ccw`), native-resolution card faces (`GET /card/<n>.png`),
  and a live `/events` stream with a polling fallback.
- **Void list from JSON**: `--void-file` loads a list of `[col, row]` cells to
  exclude from play, merged with the `--void` CLI string (either or both).
- **Per-slot background images**: `--slot-img-file` maps `[col, row, imgpath]`
  entries to an image scaled to fit that slot; the same images are surfaced to
  the web view via `GET /slot/<x>/<y>.png`.
- **CI**: GitHub Actions workflow running `lint.sh` and `pytest` on Python
  3.12 and 3.13 for every push and pull request.
- **Project docs**: `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, a
  convenience `Makefile`, and a `pre-commit` configuration.

### Changed
- **Security policy rewritten**: `SECURITY.md` now describes the *actual*
  posture (stdlib `ThreadingHTTPServer`, bearer-token pairing, no
  sanitization/TLS/rate-limit by design). Prior text described a `WebServer`
  class, a CLI sanitization layer, an `aiohttp` dependency, and "no file I/O"
  for `deck.py` — none of which exist.
- **Version reconciled**: `pasyans.__version__` brought in sync with
  `pyproject.toml`.

### Fixed
- **Duplicate model init**: removed a repeated `self.matches` / `self.deck`
  assignment in `BoardModel.__init__`.
- **README test badge/prose** corrected to the real count.

### Removed
- **Dead code in `pasyans4.py`**: orphaned module-level docstrings (constants
  already live in `pasyans/deck.py`) and the unused `ScrollableFrame` class
  (zero instantiations) plus its dangling references.

### Docs
- **`docs/archive/REFACTOR_PASYANS4.md`**: phased refactor plan for the GUI entry
  point, with a verified finding that board state is already aliased onto
  `BoardModel` (no parallel state to collapse).

## [0.5.0]

### Added
- In-memory card compositor and the `compose_set` toolchain that builds complete
  card sets (faces + `sheet.png`) from a directory of numbered source images.
- `BoardModel` (`pasyans/model.py`): a Tk-free, numpy-backed extraction of board
  state and the mystical RNG — the single source of truth reused by the GUI and
  the web bridge.
- Tkinter GUI with progressive card reveal, rotation, and natural-pair
  detection.
- Module split (`pasyans/` package: `cli`, `deck`, `model`, `webserver`) from
  the monolithic `pasyans-3.py`.

## [0.4.0] and earlier

- Early engine lineage (`pasyans-3.py`, now archived) for the Russian Gypsy
  Fortune Telling tradition.

[Unreleased]: https://github.com/woody-woodruff/PyPasyans/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/woody-woodruff/PyPasyans/releases/tag/v0.5.0
