# TODO — Backlog (Tier 2 & Tier 3)

**Created:** 2026-11-23  
**Status:** Deferred — review quarterly or when project scope expands  
**Reference:** See `PLAN-Tier1.md` for the items already scheduled.

---

## Now — Documentation audit & release hygiene (v0.11.0) · started 2026-12-16

Top-priority follow-ups from the v0.11.0 doc audit. Work through, tick off, then
this section moves to the changelog.

- [x] N1 — Repair `TechDesign/11-Card-Backs-and-Void.md` (clobbered sections; phantom `--source-images`; no `void_layout.py` module exists — void lives in `cli.py`/`model.py`/`app.py`)
- [x] N2 — Fix TechDesign README index row 11 modules + `RUNBOOK.md` link path (`../RUNBOOK.md`, not root)
- [x] N3 — `FlowUseCase/README.md`: bump version/date
- [x] N4 — `FlowUseCase/01-System-Overview.md`: session save/load In-Scope fix; `compose_set` → `pasyans/compose.py` refs; module tree
- [x] N5 — `FlowUseCase/02-Use-Cases.md`: add Save/Load Session use case; fix `compose_set` ref
- [x] N6 — Archive completed backlog items (E1–E6, E8, B1; dedupe P1–P5 which exist twice); note E9 partially done (ADR-0001/0002 exist)
- [x] N7 — Move `PLAN-mypy-full-typing.md` to `docs/archive/` (complete)
- [x] N8 — Rewrite `OUTSTANDING.md` against v0.11.0 reality
- [x] N9 — Create `docs/RELEASING.md` (tag signing, workflow, gotchas)
- [x] N10 — `RUNBOOK.md`: metrics wording + signed-tag releasing section
- [ ] N11 — Verify (lint + tests), commit, push
- [ ] N12 — Sign `v0.11.0` tag over SSH key, re-push to trigger release (ADR-0002 alignment)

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


> Completed backlog items are archived in [`archive/TODO-Backlog-done.md`](archive/TODO-Backlog-done.md).
> Consolidated “what’s left” across all trackers lives in [`OUTSTANDING.md`](OUTSTANDING.md).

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

**Status:** ✅ Resolved (fixed 2026-12-04, commit `67747b0`; `compose` now raises `pasyans.errors.DeckError`)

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

**Status:** ✅ Resolved (Dec 2026 CI work) — CycloneDX SBOM generated and attached by `.github/workflows/release.yml`.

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

**Status:** ✅ Resolved — tag-triggered release workflow publishes artifacts; PyPI publish gated on signed tags (see `RELEASING.md`).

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

**Status:** ✅ Resolved — `pasyans/log.py` uses `RotatingFileHandler` (`--log-file`, size-rotated).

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

**Status:** ✅ Resolved — `--session-ttl` enforced in `pasyans/webserver.py`.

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

**Status:** ✅ Resolved — pairing requests are rate-limited (documented in `SECURITY.md`).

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

**Status:** ✅ Resolved — `docs/RUNBOOK.md` covers start/stop, pairing, troubleshooting, metrics.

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

**Prereqs:** none — the `/health` endpoint (former B2) shipped in v0.9.0.

**Notes:**
- Keep it practical — numbered steps, not prose
- Include a "Quick Diagnostics" section with copy-pasteable commands
- Reference the TechDesign docs for architecture questions

---

### E7 — Dockerfile (Dev/Reproducibility)

**Status:** 🚫 Deferred by decision — see `adr/0003-docker-image-deferred.md`.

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

**Status:** ✅ Resolved — `/metrics` served localhost-only (see `SECURITY.md`).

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

**Prereqs:** `/health` (former B2, shipped v0.9.0) establishes the pattern.

**Notes:**
- No external library needed — format the text manually
- Track counters as instance variables on `WebServer`
- Protect with same localhost-only rule as operator endpoints
- Add to runbook: "scrape interval: 30s"

---

### E9 — Architecture Decision Records (ADR)

**Status:** ✅ Resolved — three accepted ADRs in `docs/adr/` (stdlib web server, signed-tag releases, Docker deferral) + template.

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
| 2026-12-12 | B1 | Done | Duplicate `DeckError` removed (`67747b0`); `/health` live since v0.9.0, closing former B2 |


---

### P3 — Animated back-of-card GIFs
**Status:** ✅ Done (v0.9.0–v0.10.0) — `gifs` folder support with a random variant per deal; Tk animates via `BackAnimator`, web animates over the bridge. Plan archived at `archive/PLAN-backs.md`.
**What:** Allow a card back to be an *animated* GIF that actually plays in both the
Tkinter GUI and the web view, with multiple back variants chosen randomly per deal.
**Why:** Backs are the primary deck-customisation surface ("a place for serious
expansion"); motion makes a deck feel alive and is a strong demo/resume flourish.
**Effort:** Medium–large — frame playback on two front ends (web GIFs animate natively;
Tkinter has no built-in GIF animation → decode frames via PIL and drive them with
`widget.after()`), plus per-slot frame caching so we don't re-decode every tick.
**Prereqs:** Static backs pipeline (`archive/PLAN-backs.md`) is shipped. Decide whether animation
is live-viewer-only or must survive into pre-composed disk exports.
**Notes:** Keep back selection random and fully decoupled from the card↔image mapping, as
already decided. Auto-discovery of `./backs/` (web/image/card dirs) already exists for
static images; extend it to accept `.gif`.
