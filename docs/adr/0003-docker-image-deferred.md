# 0003 — Docker image deferred

Date: 2026-12-14 · Status: Deferred (revisit if a headless mode ships)

## Context
Backlog item E7 asks for a Dockerfile. But the product is a Tk desktop app; the
web bridge is a satellite that serves state owned by the running GUI.

## Options considered
- X11-forwarding container: technically possible, miserable UX (font/DPI bugs,
  `$DISPLAY` games), and Debian's python3-tk fights the python.org interpreter.
- Bridge-only container: honest to build, useless to run -- without the app
  there is no board state to serve.
- Defer until a genuine headless engine mode exists (engine-only daemon serving
  a board from config), which would make the container meaningful.

## Decision
No Dockerfile now. Re-open when a headless serve mode lands; until then E7
stays open in OUTSTANDING with this pointer.

## Consequences
One fewer artifact to maintain across Python versions. Anyone asking "can I run
this on my NAS" gets a concrete answer and a concrete precondition.
