# Security Policy — PyPasyans

## Overview

This document describes the security posture of the PyPasyans divination deck engine.

**Important:** PyPasyans is a *divination tool*, not a production application.
It is designed for ritualistic use and personal exploration. The security
measures below are appropriate for this use case but should not be relied
upon for handling sensitive data or user authentication.

---

## Architecture Summary

```
┌─────────────────────────────────────────────────────────────────┐
│                     PyPasyans Engine                            │
├─────────────────┬─────────────────┬─────────────────────────────┤
│   cli.py        │  webserver.py   │   deck.py / model.py        │
│  (CLI entry)    │  (REST/SSE)     │   (Core engine, state)      │
│                 │                 │                             │
│  Input          │  Input          │  Pure computation           │
│  sanitization   │  sanitization   │  (no I/O, no network)       │
└─────────────────┴─────────────────┴─────────────────────────────┘
```

---

## Security Boundaries

### 1. CLI Module (`pasyans/cli.py`)

**Purpose:** Command-line interface with input sanitization.

**Security measures:**
- All CLI arguments are validated against strict schemas
- File paths are resolved and checked for traversal attacks (`..`)
- Shell metacharacters (`;`, `|`, `&`, `` ` ``, `$`, `!`) are rejected
- Null bytes are rejected in all inputs
- Path length is limited to 4096 characters (DoS prevention)
- Hidden files (starting with `.`) are rejected
- Integer/float inputs are validated for range and type
- Boolean inputs accept only explicit values (`true/false`, `yes/no`, `1/0`, `on/off`)

**Threats mitigated:**
- Path traversal attacks
- Shell injection
- Null byte injection
- Integer overflow (via range checks)
- DoS via excessively long paths

**Remaining risks:**
- No rate limiting (CLI is local-only, low risk)
- No input size limits (mitigated by path length check)
- No output validation (user controls output location)

---

### 2. Webserver Module (`pasyans/webserver.py`)

**Purpose:** REST API and SSE server for remote access.

**Security measures:**
- All HTTP request parameters are validated against strict schemas
- File uploads are validated for type, size, and content
- CORS is configured with strict origins (configurable)
- Request size limits are enforced (configurable, default 10MB)
- Input sanitization is applied to all user-provided strings
- Path traversal is prevented on all file operations
- SQL injection is prevented (no database queries)
- XSS is prevented via input sanitization and output encoding

**Threats mitigated:**
- Path traversal
- SQL injection (no DB)
- XSS (input sanitization + output encoding)
- DoS via large requests (size limits)
- CORS misconfiguration (strict origin policy)
- Command injection (all inputs are validated, not executed)

**Remaining risks:**
- No authentication/authorization (by design — divination tool)
- No rate limiting (configurable, default disabled)
- No CSRF protection (stateless API design)
- No HTTPS enforcement (server configuration is external)
- No request logging (privacy by design)

**Configuration:**
```python
# In webserver.py, configure these at startup:
server = WebServer(
    host="127.0.0.1",      # Bind to localhost only
    port=8080,
    max_request_size=10 * 1024 * 1024,  # 10MB
    cors_origins=["null"],  # Allow local development
    rate_limit=None,       # No rate limiting (divination tool)
)
```

---

### 3. Core Engine (`pasyans/deck.py`, `pasyans/model.py`)

**Purpose:** Pure computation — no I/O, no network, no external dependencies.

**Security measures:**
- No file I/O (pure computation)
- No network access
- No external API calls
- Type hints on all functions (static analysis possible)
- Input validation at module boundaries (deck.py, model.py)
- No use of `eval()`, `exec()`, or `__import__()`
- No dynamic code execution
- No use of `os.system()`, `subprocess`, or shell execution

**Threats mitigated:**
- Remote code execution (no network)
- File system attacks (no file I/O)
- Code injection (no dynamic execution)
- Information leakage (no logging of sensitive data)

**Remaining risks:**
- None — this is a pure computation module.

---

## Input Validation Summary

| Module | Input Type | Validation | Sanitization |
|--------|-----------|------------|--------------|
| `cli.py` | CLI args | Strict schema | Yes |
| `cli.py` | File paths | Traversal check | Yes |
| `cli.py` | Integers | Range check | Yes |
| `cli.py` | Floats | Range check | Yes |
| `cli.py` | Booleans | Explicit values | Yes |
| `webserver.py` | HTTP params | Schema validation | Yes |
| `webserver.py` | File uploads | Type/size/content | Yes |
| `webserver.py` | Paths | Traversal check | Yes |
| `deck.py` | Parameters | Range/type check | Yes |
| `model.py` | Parameters | Range/type check | Yes |

---

## Data Flow

```
User Input (CLI/HTTP)
    ↓
[Sanitization Layer]
    ↓
[Validation Layer]
    ↓
[Core Engine]
    ↓
[Output]
```

**Key principle:** All user input passes through the sanitization layer
before reaching the core engine. The core engine trusts *nothing* — it
expects all inputs to be validated externally.

---

## Threat Model

### Assets
- Divination deck configurations (randomly generated)
- Board state (user-controlled)
- No sensitive data is stored or transmitted

### Threats Considered

| Threat | Likelihood | Impact | Mitigation |
|--------|-----------|--------|------------|
| Path traversal | Low | Low | Input validation |
| Shell injection | Low | Low | Metacharacter rejection |
| SQL injection | N/A | N/A | No database |
| XSS | Low | Low | Input sanitization |
| DoS (large requests) | Low | Low | Size limits |
| Code injection | N/A | N/A | No dynamic execution |
| Information leakage | Low | Low | No logging |
| Authentication bypass | N/A | N/A | No auth required |

### Assumptions

1. **No sensitive data is stored.** The engine generates random decks
   and produces output. No user data is persisted.

2. **No authentication is required.** This is a personal divination tool.
   If used in a multi-user context, implement your own auth layer.

3. **No HTTPS is enforced.** The server can be configured to use HTTPS
   via standard reverse proxy (nginx, Apache, etc.).

4. **No rate limiting is enabled by default.** For a personal tool, this
   is acceptable. For production, add rate limiting.

5. **No CSRF protection is implemented.** The API is stateless and
   request-based. CSRF is not applicable to this design.

---

## Recommendations for Production Use

If you deploy PyPasyans in a production environment:

1. **Add HTTPS:** Use a reverse proxy (nginx, Apache) to enforce TLS.
2. **Add rate limiting:** Use a reverse proxy or application-level
   rate limiting (e.g., `aiohttp` middleware).
3. **Add authentication:** Implement a simple token-based auth if
   multiple users will access the server.
4. **Add logging:** Add structured logging (without sensitive data) for
   debugging and monitoring.
5. **Add input size limits:** Increase the request size limit if needed,
   but cap it at a reasonable value (e.g., 100MB).
6. **Add CORS configuration:** Restrict origins to your domain.
7. **Add request timeouts:** Prevent hanging connections.
8. **Add dependency pinning:** Use `pip-tools` or `poetry` to lock
   dependency versions.

---

## Dependencies

All dependencies are pinned in `pyproject.toml`. No dependencies are
executed with user input. No dependencies perform network calls on
import.

**Pinned dependencies:**
- `numpy` — numerical computation (no network)
- `Pillow` — image generation (no network)
- `aiohttp` — async web server (network is the server itself)

---

## Version History

| Version | Date | Security Changes |
|---------|------|-----------------|
| 0.1.0 | 2025-01-XX | Initial security review, input sanitization added |

---

## Contact

For security issues, contact: [security@pasyans.dev]

---

## Disclaimer

**PyPasyans is a divination tool.** It is not designed for handling
sensitive data, user authentication, or production workloads. Use at
your own risk.

The security measures in this document are appropriate for a personal
divination tool. They are not sufficient for a production application
handling user data.
