# 04 — Web Bridge Server

**Document ID:** PYP-TD-004  
**Version:** 1.0  
**Status:** Current  
**Module:** `pasyans/webserver.py`

---

## 1. Purpose

The Web Bridge Server embeds a `ThreadingHTTPServer` inside the application
process, exposing a REST + SSE API over LAN. It allows remote viewers to
observe and interact with the board in real time, subject to operator-approved
pairing.

The server is **LAN-only by design**. It binds to `127.0.0.1` by default;
exposing it to the LAN requires the operator to explicitly pass `--host
0.0.0.0`. See `SECURITY.md` for the full threat model.

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `WebServer` | `class` | Embedded HTTP server with REST + SSE |
| `WebServer.__init__(model, provider, port, host)` | constructor | Binds and starts the server |
| `WebServer.shutdown()` | `() -> None` | Stops the server thread cleanly |
| `WebServer.broadcast(event_type, data)` | `(str, dict) -> None` | Push an SSE event to all subscribers |
| `WebServer.is_approved(device_id)` | `(str) -> bool` | Check if a device is in the approved-pair list |
| `WebServer.is_blocked(device_id)` | `(str) -> bool` | Check if a device is blocked |
| `WebServer.board_open` | `bool` | Whether the board is currently open to viewers |

---

## 3. REST API

### Viewer Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/` | None | Serve the HTML join page |
| `POST` | `/pair` | Pairing code | Submit a pairing request |
| `GET` | `/events` | Session token | SSE stream (live board updates) |
| `POST` | `/click` | Session token | Click a cell on the board |
| `GET` | `/card/<stem>.png` | Session token | Serve a card face image |

### Operator Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/operator/pending` | Localhost | List pending pairing requests |
| `POST` | `/operator/approve` | Localhost | Approve a pending request |
| `POST` | `/operator/deny` | Localhost | Deny a pending request |
| `POST` | `/operator/block` | Localhost | Block a device |
| `POST` | `/operator/board` | Localhost | Open or close the board |

Operator endpoints are restricted to `127.0.0.1` requests only.

---

## 4. Pairing Flow (Server-Side)

```
POST /pair {code: "..."}
    │
    ├── [DECISION: board_open?]
    │     NO  → 503 "Board is closed"
    │
    ├── [DECISION: device_id in _blocked?]
    │     YES → 403 "Device blocked"
    │
    ├── [DECISION: code == session_code?]
    │     NO  → 403 "Invalid code"
    │
    └── YES → create PendingRequest(device_id, timestamp)
              add to _pending queue
              return 202 {request_id: "..."}
```

The **session code** is a short random string generated at server startup and
displayed in the operator's Tk status bar. It rotates on each application
launch.

---

## 5. SSE Protocol

### Connection

```
GET /events HTTP/1.1
Accept: text/event-stream
X-Session-Token: <token>
```

Server responds with `Content-Type: text/event-stream` and holds the
connection open.

### Event Types

| Event | Data | Trigger |
|-------|------|---------|
| `board_update` | `{cells: [...], matched: [...]}` | Any board mutation |
| `approved` | `{}` | Operator approves this viewer's request |
| `denied` | `{}` | Operator denies this viewer's request |
| `blocked` | `{}` | Operator blocks this device |
| `board_open` | `{}` | Operator opens the board |
| `board_closed` | `{}` | Operator closes the board |
| `keepalive` | *(comment line `:keepalive`)* | Every 15 seconds |

### SSE Wire Format

```
event: board_update
data: {"cells": [{"x":0,"y":0,"card_id":5,"matched":false,"rot":0}, ...]}

:keepalive

event: board_closed
data: {}
```

---

## 6. Internal Design

### Threading Model

```
WebServer (daemon thread)
    │
    └── ThreadingHTTPServer
            │
            ├── Thread per HTTP request (short-lived)
            │       - POST /pair → validate, queue, return 202
            │       - POST /click → lock model, click, broadcast, return 200
            │       - GET /card/* → read cache, return PNG
            │
            └── Thread per SSE connection (long-lived)
                    - Holds response stream open
                    - Server pushes events via subscriber list
                    - Keepalive every 15s prevents proxy timeout
```

### Subscriber Management

```python
class WebServer:
    _subscribers: list[SSEConnection]   # active SSE connections
    _sub_lock: threading.Lock           # protects _subscribers

    def broadcast(self, event_type: str, data: dict):
        with self._sub_lock:
            for conn in self._subscribers:
                conn.send(event_type, data)
```

Dead connections are pruned on the next broadcast attempt.

### Access Control State

```python
_pending: dict[str, PendingRequest]     # request_id → request
_approved: set[str]                     # device_ids with live access
_blocked: set[str]                      # device_ids permanently rejected
_board_open: bool                       # global board access flag
```

All four are protected by `_pair_lock`.

---

## 7. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `webserver.py` | `http.server`, `threading`, `json`, `secrets`, `logging` | HTTP, concurrency, serialisation, token generation |
| `webserver.py` | `pasyans.model` | `BoardModel`, `UNSET_CARD` |
| `webserver.py` | `pasyans.webview` | `WebviewProvider` protocol |

---

## 8. Thread Safety

| Resource | Lock | Held By |
|----------|------|---------|
| `_subscribers` | `_sub_lock` | `broadcast()`, SSE connect/disconnect |
| `_pending`, `_approved`, `_blocked`, `_board_open` | `_pair_lock` | All pairing and board-access operations |
| `BoardModel` (via web) | `_model_lock` | `POST /click` handler |

The Tk main thread does **not** acquire these locks. It reads `BoardModel`
state directly after the web thread releases `_model_lock`. This is safe
because numpy array reads are atomic at the C level for scalar indexing.

---

## 9. Error Handling

| Error | Source | HTTP Response |
|-------|--------|---------------|
| Invalid pairing code | `POST /pair` | `403 Forbidden` |
| Board closed | `POST /pair`, `POST /click` | `503 Service Unavailable` |
| Device blocked | `POST /pair` | `403 Forbidden` |
| Missing/invalid session token | `GET /events`, `POST /click` | `401 Unauthorized` |
| Unknown card stem | `GET /card/*` | `404 Not Found` |
| Malformed JSON body | `POST /click` | `400 Bad Request` |
| Port already in use | `WebServer.__init__` | Raises `OSError`; caller handles |

---

## 10. Security Considerations

| Concern | Mitigation |
|---------|------------|
| Internet exposure | Binds to `127.0.0.1` by default; LAN requires explicit `--host 0.0.0.0` |
| Brute-force pairing code | Code is 6 alphanumeric chars (~2.2B combinations); no rate limiting (LAN-only, accepted risk) |
| Session hijacking | Tokens are `secrets.token_hex(16)` (128-bit); no TLS (LAN-only, accepted risk) |
| Operator endpoint abuse | Restricted to `127.0.0.1` source IP check |
| DoS via SSE connections | No connection limit (LAN-only, accepted risk) |

See `SECURITY.md` for the full threat model and accepted-risk register.

---

## 11. Testing

- `utils/tests/test_webserver.py` covers:
  - Pairing: valid code → 202, invalid code → 403, blocked → 403
  - Board closed → 503
  - Approve/deny/block state transitions
  - SSE event format correctness
  - Click with valid token → model updated
  - Click with invalid token → 401
  - Operator endpoints reject non-localhost

---

## 12. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | `ThreadingHTTPServer` over asyncio | Stdlib-only; appropriate for LAN scale (< 10 concurrent viewers) |
| D2 | SSE over WebSocket | Simpler client (native `EventSource`); one-directional push is sufficient |
| D3 | Session token in header | Avoids URL logging; `X-Session-Token` custom header |
| D4 | Operator endpoints localhost-only | Simple IP check; no auth needed for local operator |
| D5 | 15s keepalive | Below common proxy idle timeouts (30s, 60s) |
| D6 | No TLS | LAN-only by design; TLS would require certificate management with no security benefit on a trusted network |
