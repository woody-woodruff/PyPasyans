# TODO — Backlog (Tier 2 & Tier 3)

**Created:** 2026-11-23  
**Status:** Deferred — review quarterly or when project scope expands  
**Reference:** See `PLAN-Tier1.md` for the items already scheduled.

---

## How to Use This Document

Each item includes:
- **What** — the gap or improvement
- **Why** — the value it adds
- **Effort** — S (< 1h), M (1–4h), L (> 4h)
- **Prereqs** — what must exist first
- **Notes** — implementation hints, gotchas, links

Items are grouped by category. Within a category, they're roughly ordered
by value-to-effort ratio. Nothing here is urgent; this is a "when we're
ready to level up" list.

---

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

### P6 — Async Web Server (Future)

**What:** Replace `ThreadingHTTPServer` with an `asyncio`-based server
(`aiohttp` or stdlib `asyncio.start_server`).

**Why:** Eliminates thread-per-connection overhead. Enables graceful
connection draining. Required if viewer count grows beyond ~20.

**Effort:** L

**Prereqs:** P2 (integration tests) must exist first to validate the rewrite.

**Notes:**
- **Not recommended now.** The threading model is correct for LAN scale.
- Revisit if the project ever needs to serve > 50 concurrent viewers.
- Would break the "stdlib-only HTTP" principle (P3 in architecture docs).
- If done, `aiohttp` is the pragmatic choice; stdlib has no HTTP server.

---

## Bugs & Defects

### B1 — Duplicate `DeckError` classes (`errors` vs `compose`)

**Status:** 🔴 Open (found 2026-11-23, during P5)

**What:** Two unrelated `DeckError` classes coexist in the package:
- `pasyans.errors.DeckError(PasyansError, ValueError)` — the canonical one,
  exported from `pasyans/__init__.py` and raised by
  `CardDataGenerator.generate()` (`deck.py:94`).
- `pasyans.compose.DeckError(ValueError)` — a separate class, raised by the
  compose pipeline (`compose.py:85, 264, 292`) and caught at `compose.py:430/438`.

`pasyans.errors.DeckError is pasyans.compose.DeckError` → **False**.

**Impact:** `except pasyans.DeckError` / `except pasyans.PasyansError` does **not**
catch compose-originated deck errors (e.g. `pasyans.compose.load_pool("/nonexistent")`),
so the unified P5 hierarchy is silently incomplete. `deck.py` already imports both
(`from .errors import DeckError` for its raise, and catches `_cs.DeckError` —
compose's — at `deck.py:201/211`).

**Fix:** Have `pasyans/compose.py` use the canonical `pasyans.errors.DeckError`
(import it, drop the local class), or alias `compose.DeckError = errors.DeckError`
for back-compat. Then update `test_compose_set.py` (uses `cs.DeckError`) and the
`utils/compose_set.py` shim re-export accordingly.

**Priority:** low — a correctness/contract gap, not a happy-path runtime crash.

---

## Enterprise IT Level

### E1 — SBOM Generation

**What:** Add a CI step that generates a Software Bill of Materials using
`pip-licenses` or `cyclonedx-bom`.

**Why:** Enterprise procurement and security teams require SBOMs. Having one
auto-generated per release signals supply-chain awareness.

**Effort:** S

**Prereqs:** None

**Notes:**
- Add `cyclonedx-bom` to dev deps
- CI step: `cyclonedx-py format --format json -o sbom.json`
- Upload as a build artifact, or attach to GitHub Release
- Add `make sbom` target to Makefile

---

### E2 — Release Automation

**What:** A GitHub Actions workflow triggered on tag push (`v*`) that:
1. Runs the full check suite
2. Builds sdist + wheel
3. Creates a GitHub Release with changelog extract
4. (Optional) Publishes to TestPyPI

**Why:** Manual releases are error-prone. Tag-triggered automation is the
enterprise standard.

**Effort:** M

**Prereqs:** C1 (coverage) should be in place so the release gate is meaningful.

**Notes:**
- Use `pypa/build` + `pypa/gh-action-pypi-publish`
- Changelog extract: `sed -n '/^## \[<tag>/,/^## \[/p' CHANGELOG.md | head -n -1`
- Don't publish to real PyPI until the project is ready for public consumption
- Add `make release-check` that runs everything the workflow does locally

---

### E3 — Log Rotation

**What:** Use `logging.handlers.RotatingFileHandler` for the JSONL output,
or implement size-based rotation manually.

**Why:** An unbounded log file is an operational hazard. Enterprise ops
teams will flag this immediately.

**Effort:** S

**Prereqs:** None

**Notes:**
- `RotatingFileHandler` doesn't play perfectly with JSONL (it rotates mid-line
  if the process is killed). Safer: check file size in `log_event()` and
  rename + reopen when > 10 MB.
- Alternatively: document that log rotation is the operator's responsibility
  (via `logrotate` on Linux) and add a note to the runbook.
- Add `--log-max-mb` flag (default 10) if doing manual rotation.

---

### E4 — Session Expiry

**What:** Approved pairing tokens expire after a configurable duration
(default: 4 hours). Expired sessions receive a `session_expired` SSE event
and must re-pair.

**Why:** Long-lived tokens are a security smell. Even on LAN, enterprise
security policies require session lifetimes.

**Effort:** M

**Prereqs:** None

**Notes:**
- Store `approved_at` timestamp alongside each entry in `_approved`
- Check expiry in the auth middleware (before `/events` and `/click`)
- Broadcast `session_expired` event, then close the SSE connection
- Add `--session-ttl` config option (seconds, default 14400)

---

### E5 — Rate Limiting on Pairing Endpoint

**What:** Simple token-bucket rate limiter on `POST /pair`: max 5 attempts
per IP per minute.

**Why:** Prevents brute-force of the 6-character pairing code. Even on LAN,
this is defence-in-depth.

**Effort:** S

**Prereqs:** None

**Notes:**
- In-memory dict: `{ip: [timestamps]}`, prune old entries on each request
- Return `429 Too Many Requests` with `Retry-After` header
- No external dependency needed — a 20-line helper is sufficient
- Add to `SECURITY.md` accepted-risk register as "mitigated"

---

### E6 — Operations Runbook

**What:** A `docs/RUNBOOK.md` covering:
- How to start/stop the application
- How to interpret the JSONL log
- How to handle common errors (port in use, source dir missing)
- How to rotate logs
- How to renew pairing codes
- Monitoring: what `/health` returns, what to alert on

**Why:** Enterprise IT expects a runbook for any deployed service. Even for
a desktop app, it signals operational maturity.

**Effort:** M

**Prereqs:** B2 (`/health` endpoint) should exist first.

**Notes:**
- Keep it practical — numbered steps, not prose
- Include a "Quick Diagnostics" section with copy-pasteable commands
- Reference the TechDesign docs for architecture questions

---

### E7 — Dockerfile (Dev/Reproducibility)

**What:** A `Dockerfile` that builds a container with the app and its deps.
Primarily for reproducible CI and for contributors who don't want to manage
Python versions locally.

**Why:** Enterprise teams expect containerised builds. Even if the app is
desktop-only, a Dockerfile shows the build is reproducible.

**Effort:** S

**Prereqs:** None

**Notes:**
- Base: `python:3.12-slim`
- Install deps, copy source, set `ENTRYPOINT ["python", "pasyans4.py"]`
- GUI won't work in a headless container, but `--self-test` and `--dry-run`
  will — document this
- Add `docker build -t pypasyans .` to CONTRIBUTING.md

---

### E8 — Metrics Endpoint (Prometheus-style)

**What:** `GET /metrics` returning Prometheus text format:
```
pasyans_uptime_seconds 3600
pasyans_sse_connections 3
pasyans_clicks_total 47
pasyans_pair_requests_total 5
pasyans_pair_approved_total 3
```

**Why:** Enterprise monitoring stacks (Prometheus, Grafana) expect a metrics
endpoint. Even a minimal one shows observability awareness.

**Effort:** M

**Prereqs:** B2 (`/health`) establishes the pattern.

**Notes:**
- No external library needed — format the text manually
- Track counters as instance variables on `WebServer`
- Protect with same localhost-only rule as operator endpoints
- Add to runbook: "scrape interval: 30s"

---

### E9 — Architecture Decision Records (ADR)

**What:** Move the "Design Decisions" tables from TechDesign docs into
individual ADR files under `docs/adr/`. Each ADR gets a number, status,
context, decision, and consequences.

**Why:** ADRs are the enterprise standard for recording *why* decisions were
made. They survive code refactors and onboarding turnover.

**Effort:** M

**Prereqs:** None (content already exists in TechDesign docs)

**Notes:**
- Use MADR (Markdown Any/Decision Record) format
- Number sequentially: `docs/adr/0001-stdlib-http-server.md`
- Status: `Accepted`, `Deprecated`, `Superseded by NNNN`
- The TechDesign docs can then reference ADRs instead of embedding rationale
- Start with the 5 most important decisions: stdlib HTTP, single model,
  in-memory composition, operator-gated access, Tk-free package

---

### E10 — Accessibility Audit

**What:** Ensure the web join page meets WCAG 2.1 AA:
- Colour contrast ratios ≥ 4.5:1
- Keyboard navigable
- Screen-reader labels on interactive elements
- `prefers-reduced-motion` respected for animations

**Why:** Enterprise procurement increasingly requires accessibility
compliance. Also just good practice.

**Effort:** M

**Prereqs:** None

**Notes:**
- The join page is simple HTML — audit with axe-core or Lighthouse
- Tkinter accessibility is limited; document known limitations
- Add `aria-label` attributes to the web page buttons

---

## Suggested Review Cadence

| Timeframe | Items to revisit |
|-----------|-----------------|
| After Tier 1 ships | P1, P2, P3, P4, P5 |
| Next feature milestone | E1, E2, E3, E4, E5 |
| When user base grows | E6, E7, E8, E9, E10, P6 |

---

## Changelog of Deferred Items

| Date | Item | Status | Notes |
|------|------|--------|-------|
| 2026-11-23 | All above | Deferred | Initial backlog creation |
| 2026-11-23 | P1 | Done | Hypothesis property tests (`utils/tests/test_properties.py`); +4 tests, suite green |
| 2026-11-23 | P3 | Done | `utils/tests/conftest.py` shared fixtures (board models + live server) |
| 2026-11-23 | P2 | Done | `utils/tests/test_integration.py` end-to-end + concurrent sessions; +5 tests |
| 2026-11-23 | P4 | Done | Python 3.12 version guard in `pasyans4.py` + `__main__.py` |
| 2026-11-23 | P5 | Done | `pasyans/errors.py` hierarchy + exports; `DeckError` wired into deck.py |
| 2026-11-23 | B1 | Open | Duplicate `DeckError` (`errors` vs `compose`); compose bypasses the `PasyansError` hierarchy |
| 2026-11-24 | P6 (partial) | Done | SSE is now event-driven push (full payload on `notify_changed()`), `retry: 1500` added; async rewrite still deferred as unnecessary at LAN scale |
| 2026-11-24 | W1 | Open | Click drain is a 100 ms `root.after` poll; could be event-signalled via `root.event_generate` + a condition wait for sub-frame latency |
| 2026-11-24 | W2 | Open | Browser `/card.png` 404-retry path is now nearly dead code (frames promise faces only after compositing); keep as safety net, remove if it never fires in the field |
| 2026-11-24 | W3 | Open | No wizard button to close the board — closing is localhost `POST /operator/close` only; add a Close Board toggle to the wizard |


---

### P3 — Animated back-of-card GIFs
**Status:** Not started — deferred by design (backs are GUI-only & fully disconnected today)
**What:** Allow a card back to be an *animated* GIF that actually plays in both the
Tkinter GUI and the web view, with multiple back variants chosen randomly per deal.
**Why:** Backs are the primary deck-customisation surface ("a place for serious
expansion"); motion makes a deck feel alive and is a strong demo/resume flourish.
**Effort:** Medium–large — frame playback on two front ends (web GIFs animate natively;
Tkinter has no built-in GIF animation → decode frames via PIL and drive them with
`widget.after()`), plus per-slot frame caching so we don't re-decode every tick.
**Prereqs:** Static backs pipeline (`PLAN-backs.md`) is shipped. Decide whether animation
is live-viewer-only or must survive into pre-composed disk exports.
**Notes:** Keep back selection random and fully decoupled from the card↔image mapping, as
already decided. Auto-discovery of `./backs/` (web/image/card dirs) already exists for
static images; extend it to accept `.gif`.
