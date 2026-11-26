# Changelog

All notable changes to PyPasyans are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]
## [Unreleased]

### Changed
- **Web click flow is now event-driven end to end.** `POST /op` no longer
  mutates the model from the web thread; it gates on rights and enqueues
  the click, and the Tk thread drains the queue (`_drain_web_clicks`,
  100 ms) through the same `click_card` path as a local click — fixing
  the defect where a web user's click assigned a card but never produced
  its graphic. The browser is done after the ack.
- **SSE pushes the full board payload** on every change (woken by
  `PairingStore.notify_changed()`), replacing version-polling that forced
  a follow-up `GET /board`; frames arrive only after faces are
  composited, so `img: true` never promises a missing graphic. Added a
  `retry: 1500` directive; `SSE_WAIT_SECONDS` is now a 10 s safety
  timeout / keep-alive interval rather than a poll cadence.

### Docs
- Rewrote `docs/TechDesign/04-Web-Bridge-Server.md` and
  `05-Web-View-Provider.md` to match the shipped implementation;
  corrected the concurrency model in `00-Architecture-Overview.md`;
  updated pairing/live-view use cases and process flows in
  `docs/FlowUseCase/` (name + operator approval, `/op` queue, SSE push).
### Added
- **JS syntax gate** (`utils/check_js.py`): extracts each inline `<script>` from the
  web views (`pasyans/web/*.html`) and runs `node --check`, wired into `lint.sh` so
  CI fails on broken view JavaScript before it ships (view-parity §8). Skips
  gracefully when `node` isn't installed.
- **Type-check gate** (`mypy`, Phase 6): added `mypy` to the dev extras and a
  `[tool.mypy]` config scoped to the shipped package + wizard (both clean), wired
  into `lint.sh`/CI. `pasyans4.py` (dynamic Tk view controller) and `utils/` dev
  tools are excluded for now (see plan Phase 6).
- **Structured logging** (`pasyans/log.py`, Phase 6): the package now logs through a
  shared `pasyans` logger (`get_logger`) instead of `print`; the application configures
  handlers at startup via `configure_logging()` (stdout for INFO, stderr for WARNING+,
  `[LEVEL] message` format preserved). Converted the library diagnostics in `deck.py`
  and `gui_data.py`. The standalone wizard launcher and `pasyans4.py`'s own CLI output
  keep their `print`s (not library diagnostics).
- **Python version guard** — `pasyans4.py` and `pasyans/__main__.py` now exit
  with a clear message on interpreters older than 3.12 (matching
  `requires-python`), instead of failing later with an obscure import/syntax
  error when run directly.
- **Structured errors** — new `pasyans.errors` module with a `PasyansError`
  hierarchy (`ConfigError`, `DeckError`, `WebServerError`, `ComposeError`),
  exported from the package root. Each concrete error also inherits the stdlib
  type it replaces (`ValueError`/`RuntimeError`), so existing `except` clauses
  keep working; `CardDataGenerator.generate()` now raises `DeckError`.
- **Property-based tests** — `utils/tests/test_properties.py` (Hypothesis)
  covering match-locking, rotation invariants, and deck integrity.
- **Integration tests** — `utils/tests/test_integration.py`: full remote-session
  round-trips (pair → approve → board → op) and concurrent-session consistency
  over the real HTTP/SSE bridge.
- **Shared test fixtures** — `utils/tests/conftest.py` with reusable board-model
  and live-server fixtures (`deck_2x2`/`deck_3x3`/`deck_full`,
  `live_board_server`, `approve`).

### Fixed
- Latent typing bugs surfaced by the new gate: `webserver.PairingStore._details`
  was mis-annotated `str` but holds a list of records (now `list[dict[str, str]]`);
  `deck` used the deprecated `Image.LANCZOS` alias (now `Image.Resampling.LANCZOS`);
  `webview` provider over-narrowed its `images` type; `gui_dialogs` could concatenate
  a `None` name into a status string. All behaviour-preserving (122 tests still pass).

### Changed
- **Web-view PNG provider extracted** (`pasyans/webview.py`): the web bridge's
  native-resolution face provider (`card_png`) moved out of `pasyans4.py` into a
  new `pasyans.webview` module as `make_card_png_provider(images, lock)`. The app
  injects its lazily-built face list and the lock that guards it; the module owns
  the per-(card, rot) PNG cache and imports only the standard library — never
  `pasyans4` — keeping the dependency direction one-way (app → package). No
  behaviour change; covered by new headless tests plus an end-to-end HTTP check.
- **Data loaders extracted** (`pasyans/gui_data.py`): the CSV / card-list loaders
  (`_load_or_generate_card_list`, `_find_defs_csv`, `_load_card_defs`) moved out of
  `pasyans4.py` into a new `pasyans.gui_data` module as `load_or_generate_card_list`,
  `find_defs_csv`, `load_card_defs`. They take runtime config (edge range,
  duplicate / match-once flags, the defs-CSV path) as parameters instead of reading
  the app's `args` / `card_defs_csv` globals; `card_defs_csv` consequently dropped
  from `main()`'s `global` block. Pure data loading (numpy + csv + pathlib, no
  Tkinter), importing only the package — never `pasyans4`. Verified behaviour-
  preserving against the original code on engine / art-sheet / variant / missing
  fixtures, plus new `test_gui_data.py` regression tests.
- **Pairing dialog extracted** (`pasyans/gui_dialogs.py`): the operator web-friends
  approval window (`open_pairing_dialog`) and its `_copy_share_link` helper moved out
  of `pasyans4.py` into a new `pasyans.gui_dialogs` module as `open_pairing_dialog(
  root, store, web_server)` and `copy_share_link(win, web_server)`. They take the root
  window, pairing store, and live web server as parameters instead of reading the
  `root` / `_pairing_store` / `_web_server` globals; the "Friends" button now calls
  them via a lambda. Imports Tkinter + the package colour constants, never `pasyans4`.
  Verified with a real-Tk smoke test (dialog builds a `Toplevel`, copy-link resolves,
  `store=None` returns cleanly). `show_match_details` was left in `pasyans4.py`: it is
  a view-controller entangled with `frm` / `find_matches` / `show_card_rot` /
  `_update_status`, not a dialog — extracting it would be a separate, riskier effort.
  `_update_status`, not a dialog — extracting it would be a separate, riskier effort.

### Docs
- README architecture tree now lists the extracted `pasyans/webview.py`,
  `gui_data.py`, and `gui_dialogs.py`; test-count badge/feature line refreshed to
  122 passing. `docs/archive/REFACTOR_PASYANS4.md` carries a banner marking it superseded
  for forward work by `docs/PLAN-no-aliasing-refactor.md` (retained as history).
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
