# TODO Backlog — completed items

Archived snapshot of backlog items marked **✅ Done**. Original tracker:
`docs/TODO-Backlog.md`. Moved verbatim during the v0.9.0 loose-end cleanup.

### P1 — Property-Based Testing with Hypothesis

**Status:** ✅ Done (2026-11-23) — `hypothesis>=6.0` added to `[dev]`; new
`utils/tests/test_properties.py` (4 properties, all green). Deck engine: any
seed/size/range yields a valid edge matrix (shape/dtype, non-zero, in-range,
distinct-per-row when dupes off). ID mapping: `stem_to_card_id∘card_id_to_stem`
round-trips for every legal id. Board model: arbitrary click sequences keep
`spread`∈{-1}∪card-indices, `rots`∈{-63,0..3,63}, `find_matches` idempotent,
counts sane. Match-locking: drawing into an empty cell never removes an
existing match (asserted on match magnitudes). Suite: 172→176 passed, cov 75.96%.

**What:** Add `hypothesis` as a dev dependency and write property tests for:

**What:** Add `hypothesis` to dev deps. Write property tests for:
- Deck engine: any seed produces valid matrix (correct shape, edge values in range)
- Board model: click sequences never corrupt state (matched cells stay matched)
- ID mapping: `stem_to_card_id(card_id_to_stem(n)) == n` for all valid n

**Why:** Catches edge cases that example-based tests miss. Signals testing
maturity to reviewers.

**Effort:** M

**Prereqs:** None (independent of Tier 1)

**Notes:**
- `hypothesis` composes cleanly with `pytest` — just add `@given(...)` decorators
- Start with the ID mapping round-trip (trivial), then deck matrix invariants
- Set `max_examples=50` in CI to keep runtime reasonable; use `1000` locally
- Add `hypothesis` to `[project.optional-dependencies].dev`

---

### P2 — Integration Test Suite

**Status:** ✅ Done (2026-11-23) — `utils/tests/test_integration.py` (5 tests):
board fixtures produce correctly-shaped, fillable boards (2x2/3x3/full-5x5);
full remote session pair→approve→GET /board→POST /op→GET /board bumps version
exactly once; unauthenticated `/board` rejected; two concurrent sessions share
one authoritative board (op via one token is visible to the other via the
version counter). Grounded in the real HTTP+SSE surface — the backlog's
"WebSocket `handle_message()`" doesn't exist in the code. Match-locking itself
is covered exhaustively by `test_properties.py`. Suite: 176→181 passed, cov 76.04%.

**What:** Add integration tests that exercise the full game flow:
**What:** A test file that starts the web server on a random port, makes real
HTTP requests, and validates the full request/response cycle including SSE.

**Why:** Unit tests mock the HTTP layer. An integration test proves the
server actually works end-to-end. This is what an enterprise reviewer looks
for when assessing "is this production-ready?"

**Effort:** M

**Prereqs:** B2 (`/health` endpoint) from Tier 1 makes the "server is up"
check trivial.

**Notes:**
- Use `pytest.fixture` to start/stop server per test module
- Pick a random port: `socket.socket()` bind to port 0, read assigned port
- For SSE: use `urllib.request` with a timeout, read first event, assert format
- Mark with `@pytest.mark.integration` so it can be excluded in fast runs
- Add `integration` marker to `pyproject.toml` `[tool.pytest.ini_options]`

---

### P3 — `conftest.py` with Shared Fixtures

**Status:** ✅ Done (2026-11-23) — `utils/tests/conftest.py` adds `card_list`,
`matchable_edges`, `deck_2x2`, `deck_3x3`, `deck_full`, `live_board_server`,
`approve`. Consumed by `test_integration.py`. Deviations from the wish-list,
both grounded in the real code: `mock_websocket` is N/A (the server is HTTP+SSE,
no `handle_message`); `tmp_sources_dir`/`tmp_cards_dir` deferred (compose tests
build their own throwaway dirs; nothing in the integration path needs one).
Migrating the older per-file helpers onto these fixtures is a safe follow-up,
deliberately not done now to avoid churn on an otherwise-green suite.

**What:** Create `utils/tests/conftest.py` with reusable fixtures:
- `tmp_sources_dir` — creates a temp dir with synthetic card images
- `board_model` — a pre-configured `BoardModel` for click tests
- `web_server` — starts/stops a `WebServer` on a random port

**Why:** Eliminates setup duplication across test files. Makes adding new
tests frictionless.

**Effort:** S

**Prereqs:** None

**Notes:**
- The `tmp_sources_dir` fixture should generate tiny (4×4 px) PNGs using PIL
  so tests don't depend on external image files
- Scope: `function` for most, `session` for the web server fixture

---

### P4 — Python Version Guard

**Status:** ✅ Done (2026-11-23) — dependency-free guard at the top of
`pasyans4.py` (before any package/stdlib import that could fail on old runtimes)
and `pasyans/__main__.py` (covers `python -m pasyans`). Exits with a clear
message on <3.12, passes through on 3.12+ (verified against a stubbed 3.11).
`requires-python = ">=3.12"` was already set in pyproject.toml. Guard uses an
f-string (3.6+, safe on any interpreter that reaches it); `# noqa: UP036` notes
the check is intentional despite `requires-python`.

**What:** At the top of `pasyans4.py` (and `__main__.py`), check
`sys.version_info >= (3, 12)` and print a friendly error if not.

**Why:** `tomllib` is 3.11+. Without a guard, users on 3.10 get a cryptic
`ModuleNotFoundError: No module named 'tomllib'`.

**Effort:** S

**Prereqs:** None

**Notes:**
```python
if sys.version_info < (3, 12):
    sys.exit(f"PyPasyans requires Python 3.12+, found {sys.version}")
```
Place before any `import tomllib` or package imports.

---

### P5 — Structured Error Types

**Status:** ✅ Done (2026-11-23) — `pasyans/errors.py` defines the hierarchy
(`PasyansError` base; `ConfigError`, `DeckError`, `WebServerError`,
`ComposeError`), all exported from `pasyans/__init__.py`. Each concrete error
*dual-inherits* the stdlib type it replaces (`DeckError`/`ConfigError`→`ValueError`,
`ComposeError`→`RuntimeError`) so existing `except ValueError`/`RuntimeError`
call sites keep working — verified: `test_model.py`'s `assertRaises(ValueError)`
still passes and `DeckError` is catchable as both. Wiring reality (drift from the
spec): `deck.py` now raises `DeckError`; `config.py` logs-and-defaults (raises
nothing) so `ConfigError` is exported for future use; `webserver.py` reports
errors via HTTP status codes (no raises) so `WebServerError` is exported for
callers; `ComposeError` is exported but NOT wired into `compose.py` because that
module is runnable as a standalone script and a relative import would break it.
Suite green (181 passed, cov 76.21%), lint clean.

**What:** Define a small exception hierarchy:
```python
class PasyansError(Exception): ...
class ConfigError(PasyansError): ...
class DeckError(PasyansError): ...
class WebServerError(PasyansError): ...
```

**Why:** Callers can catch domain errors without catching bare `Exception`.
Enterprise code reviewers flag generic exception handling.

**Effort:** S

**Prereqs:** None

**Notes:**
- Put in `pasyans/errors.py` (new module)
- Export from `__init__.py`
- Replace `ValueError` / `FileNotFoundError` raises in `deck.py`, `config.py`
  with domain-specific errors where appropriate
- Keep stdlib exceptions for truly stdlib-level errors (e.g. file not found
  during I/O)

---

