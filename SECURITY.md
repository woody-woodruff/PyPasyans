# Security Policy — PyPasyans

## Overview

This document describes the **actual** security posture of the PyPasyans
divination-deck engine. It is written to match the code as it exists, not an
aspirational hardening plan.

PyPasyans is a *divination tool*, not a production service. The deployment
model is a personal, **occasionally-reachable, LAN-only** process whose HTTP
API serves exactly one purpose: driving this one app's board from a browser.
The deliberate posture is **security by low value and low exposure** — the
system is rarely up, hard to discover, does nothing an attacker would bother
targeting, and holds no data worth stealing. That is a considered choice, not
an oversight.

If you intend to expose PyPasyans beyond a trusted LAN, or to point it at real
data or real users, **this policy no longer applies** — you would need to add
TLS, real authentication, rate limiting, and input validation that are
intentionally absent here.

---

## Reporting a vulnerability

Even given the above, if you find an issue that would matter in a *normal*
deployment (e.g. the bearer-token / pairing gate can be bypassed, or a route
serves files outside the intended set), please report it privately rather than
in a public issue. Open a private advisory via GitHub's
["Report a vulnerability"](https://github.com/woody-woodruff/PyPasyans/security/advisories/new)
flow. We will triage it on its merits; we are not promising to fix things that
only matter for a deployment model we have explicitly ruled out.

---

## Architecture Summary

```
┌─────────────────────────────────────────────────────────────────┐
│                        PyPasyans Engine                         │
├──────────────────┬──────────────────┬───────────────────────────┤
│  cli.py          │  webserver.py    │  deck.py / model.py       │
│  (argparse only) │  (stdlib HTTP +  │  (core engine + board     │
│                  │   SSE bridge)    │   state; deck does file   │
│                  │                  │   I/O, model is pure)     │
└──────────────────┴──────────────────┴───────────────────────────┘
```

The web server is Python's **standard-library `ThreadingHTTPServer`** (no
framework). It runs **in the same process** as the Tkinter GUI and is a thin
view over the single authoritative `BoardModel`.

---

## What the web server actually does

**Authentication / access control (this *does* exist):**

- Each browser pairs with the running app and is issued a **bearer token**
  (`secrets.token_urlsafe(32)` — 256-bit, cryptographically random).
- Pairing requires **operator approval** before a token becomes usable; a
  pending client waits, a denied/blocked one does not.
- The token is accepted from the `Authorization: Bearer …` header, the
  `x-auth-token` header, or a `?token=` query parameter.
- **Operator routes** (approve/deny/block, pending list) are gated to
  **localhost only** (`client_address[0] in ("127.0.0.1", "::1")`).
- **`GET /health` and `GET /metrics`** are deliberately token-free but
  **localhost-only**: any non-loopback client gets `403` before either handler
  runs. `/metrics` exposes only counters (pairing requests, approvals, denials,
  blocked clients, SSE connections) plus the `auth_required` flag — no board
  data, tokens or IPs.

**What is intentionally NOT present (and why):**

| Control | Status | Rationale |
|---------|--------|-----------|
| TLS / HTTPS | absent | LAN-only, low-value; no secrets on the wire worth sniffing |
| CSRF protection | absent | API is token-header driven, not cookie/session based |
| Rate limiting | present | token-bucket limiter keyed by session token (client-IP fallback) on every paired route and on `/pair` (`/health`/`/metrics` exempt); `429` once exhausted — blunts pairing-code and token brute force |
| Request logging | absent | privacy-by-design; nothing sensitive to log |
| Constant-time token compare | absent | tokens are 256-bit random; dict lookup, timing not exploitable here |
| Input sanitization layer | absent | see below — there is no shell/SQL/exec surface to sanitize |

**Default bind is `0.0.0.0`** (all interfaces) so LAN friends can reach it.
That is the intended behaviour for this deployment, and it is the single
biggest thing to understand about the posture: *if you are on an untrusted
network, do not run the server.*

---

## Input handling — the honest version

There is **no sanitization layer**. Earlier revisions of this document
described one (path-traversal checks, shell-metacharacter rejection, null-byte
rejection, "strict schemas"); **none of that exists in the code** and it was
removed to stop overstating the posture.

What is actually true:

- **`cli.py`** is a plain `argparse` parser. It does not reject shell
  metacharacters or hidden files. It does not invoke a shell, so there is no
  command-injection surface from its arguments.
- **`webserver.py`** parses a small, fixed set of routes and integer path
  segments (`/board/<x>/<y>`, `?since=<int>`). It serves only images the
  server itself generated and tracked in memory (`slot_images` keyed by
  `(x, y)`); it does not take an arbitrary filesystem path from the client.
- **`deck.py`** *does* perform file I/O (reads source images, writes composed
  PNGs) — contrary to an earlier claim that the engine does "no I/O". Paths
  come from CLI/operator configuration, not from remote HTTP clients.
- **`model.py`** is pure in-memory numpy state. It reseeds the global
  `random` module on every interaction — an **intentional** design feature
  (timing-coupled divination), not a CSPRNG concern for this use case.

There is **no database, no shell execution, and no dynamic code execution**, so
SQL injection, command injection, and code injection are not applicable — not
"mitigated", simply absent.

---

## Threat model

### Assets
| `assets/cards/` | 52 rendered card faces + backs | board state lives in memory; you can explicitly save it as a game-session JSON file (default under `<script_dir>/sessions/`) and reopen it via the Open dialog — nothing is written without your action |
- The operator's ability to approve/deny pairings.
- Nothing sensitive is stored or transmitted.

### Realistic threats for a LAN-only, low-value deployment

| Threat | Relevance | Posture |
|--------|-----------|---------|
| Random internet scanning | Low | process is rarely up; no service advertised |
| On-LAN unauthorized pairing | Medium | mitigated by operator-approval gate + localhost-only operator routes |
| On-LAN token theft | Low | tokens are 256-bit random; LAN assumed trusted |
| Path traversal via HTTP | Low | routes serve only server-generated, in-memory-tracked images |
| Command / SQL / code injection | N/A | no shell, DB, or dynamic exec surface |
| DoS | Low | self-inflicted only; not a concern for this deployment |

### Assumptions
1. **No sensitive data is stored.** The engine generates random decks and renders
   images; nothing user-identifying is persisted. Game sessions are written only
   when you press Save (JSON under `<script_dir>/sessions/` by default), and the
   structured log (`--log-file`) is opt-in — both are yours to manage or delete.
2. **The LAN is trusted.** Pairing approval protects against casual on-LAN
   use, not against a determined local-network attacker.
3. **No TLS is expected.** If you cross a trust boundary, add TLS in front
   (a reverse proxy) — do not rely on this app for transport security.

---

## Dependencies

Runtime deps are pinned in `pyproject.toml`:

- `numpy` — numerical board state (no network)
- `Pillow` — image generation (no network)

The web server uses the **Python standard library only** (`http.server`,
`secrets`, `json`, `mimetypes`). There is **no `aiohttp`** dependency — earlier
text claiming so was incorrect and has been removed.

---

## Hardening beyond this policy

If your deployment stops matching the assumptions above (public reachability,
untrusted network, real data), the minimum additions are: bind to `127.0.0.1`
or a specific interface, put TLS in front, add rate limiting, and replace the
bearer-token gate with real authentication. None of that is implemented here by
design.

---

## Version History

| Version | Notes |
|---------|-------|
| 0.5.0 | Security policy rewritten to describe the **actual** posture (stdlib server, bearer-token pairing, no sanitization/TLS/rate-limit by design). Prior versions of this document described controls that were never implemented. |
