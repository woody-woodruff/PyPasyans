# 0001 — Stdlib-only web bridge server

Date: 2026-11-28 · Status: Accepted

## Context
The phone bridge needs an HTTP+SSE server shipped inside a desktop Tk app.
Dependencies are user-hostile for a hobby tool people copy onto personal
machines; every extra requirement is an install failure someone has to debug.

## Options considered
- aiohttp / FastAPI+uvicorn: nicer API surface, real async, but 5–15 transitive
  dependencies and version-drift pain alongside numpy/Pillow/Tk.
- stdlib `http.server.ThreadingHTTPServer`: zero new deps, blocking handlers on
  threads, SSE via chunked writes -- all of which our traffic shape (one board,
  a handful of phones, push-on-change) does not care about.

## Decision
Stdlib only (`pasyans/webserver.py`, design note D2). The async rewrite lives in
the backlog, explicitly marked *Future*, to be revisited only if connection
counts or latency ever demand it.

## Consequences
Install stays `pip install numpy pillow` plus nothing. We own request parsing,
rate limiting, and SSE framing -- mitigated by the integration tests under
`utils/tests/test_web*.py`. Blocking handlers mean a stalled client holds one
thread; ThreadingHTTPServer makes that cheap and the rate limiter bounds abuse.
