# 07 — GUI Dialogs

**Document ID:** PYP-TD-007  
**Version:** 1.0  
**Status:** Current  
**Module:** `pasyans/gui_dialogs.py`

---

## 1. Purpose

The GUI Dialogs module provides Tkinter dialog windows that allow the operator
to manage the web bridge: approve/deny/block pairing requests, and open/close
the board to viewers. Dialogs communicate with the web server via HTTP
requests to `localhost` — they never import or call `WebServer` directly.

This HTTP-based communication keeps the dialog code decoupled from the server
implementation and makes both independently testable.

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `PairingManagerDialog` | `class` | Modal dialog for managing pairing requests |
| `PairingManagerDialog.__init__(parent, base_url)` | constructor | Opens the dialog |
| `WebControlDialog` | `class` | Modal dialog for board open/close control |
| `WebControlDialog.__init__(parent, base_url)` | constructor | Opens the dialog |

---

## 3. PairingManagerDialog

### Layout

```
┌─────────────────────────────────────────────┐
│  Pairing Manager                        [X] │
├─────────────────────────────────────────────┤
│  Pending Requests:                          │
│  ┌─────────────────────────────────────┐    │
│  │ Device ID          │ Requested At   │    │
│  ├────────────────────┼────────────────┤    │
│  │ a3f2c1d4...        │ 14:23:01       │    │
│  │ 7b9e0f22...        │ 14:25:33       │    │
│  └────────────────────┴────────────────┘    │
│                                             │
│  Approved Pairs:                            │
│  ┌─────────────────────────────────────┐    │
│  │ Device ID          │ Paired At      │    │
│  ├────────────────────┼────────────────┤    │
│  │ c8d1e5a3...        │ 14:20:15       │    │
│  └────────────────────┴────────────────┘    │
│                                             │
│  [Approve]  [Deny]  [Block]  [Refresh]     │
│                                             │
│                              [Close]        │
└─────────────────────────────────────────────┘
```

### Operations

| Button | HTTP Call | Effect |
|--------|-----------|--------|
| Approve | `POST /operator/approve {request_id}` | Moves device to approved list |
| Deny | `POST /operator/deny {request_id}` | Removes request from queue |
| Block | `POST /operator/block {device_id}` | Adds device to blocked set |
| Refresh | `GET /operator/pending` | Re-fetches pending + approved lists |

### Auto-Refresh

The dialog polls `GET /operator/pending` every 3 seconds via `root.after()`
to show new requests without manual refresh.

---

## 4. WebControlDialog

### Layout

```
┌─────────────────────────────────────────────┐
│  Web Control                            [X] │
├─────────────────────────────────────────────┤
│  Board Status: OPEN                         │
│  Connected Viewers: 2                       │
│  Pairing Code: X7K2M9                       │
│                                             │
│  [Close Board]  (or [Open Board])           │
│                                             │
│                              [Close]        │
└─────────────────────────────────────────────┘
```

### Operations

| Button | HTTP Call | Effect |
|--------|-----------|--------|
| Close Board | `POST /operator/board {open: false}` | All viewers see "closed" overlay |
| Open Board | `POST /operator/board {open: true}` | Viewers can pair and interact |

---

## 5. Internal Design

### HTTP Communication

Dialogs use `urllib.request` (stdlib) for HTTP calls:

```python
def _post(self, path: str, data: dict) -> dict:
    req = urllib.request.Request(
        f"{self._base_url}{path}",
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read())
```

All calls target `http://127.0.0.1:<port>` — the operator endpoints are
localhost-only, so no authentication is needed.

### Error Handling in Dialogs

| Error | Behaviour |
|-------|-----------|
| Server unreachable | Show error label in dialog; disable buttons |
| Non-200 response | Show error message from response body |
| Timeout (5s) | Show "Server not responding" message |

---

## 6. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `gui_dialogs.py` | `tkinter`, `urllib.request`, `json` | GUI, HTTP, serialisation |

The module does **not** import `pasyans.webserver`. It communicates exclusively
via HTTP.

---

## 7. Thread Safety

All dialog operations run on the Tk main thread. HTTP calls are synchronous
with a 5-second timeout — acceptable because:
- The server is on localhost (sub-millisecond response)
- Dialogs are modal (user expects brief pauses)
- Auto-refresh uses `root.after()` to avoid blocking the mainloop

---

## 8. Testing

- `utils/tests/test_gui_dialogs.py` covers:
  - Dialog construction with mock server URL
  - Button callbacks issue correct HTTP requests (verified via mock)
  - Error display on server unreachable
  - Auto-refresh timer scheduling

Tests use a mock HTTP server (or `unittest.mock.patch` on `urlopen`) to
avoid requiring a running web bridge.

---

## 9. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | HTTP-based communication | Decouples dialogs from server internals; both testable independently |
| D2 | Synchronous HTTP with timeout | Server is localhost; async adds complexity for no benefit |
| D3 | 3-second auto-refresh | Balances responsiveness against unnecessary polling |
| D4 | Modal dialogs | Operator should make deliberate decisions about pairing; non-modal risks accidental approvals |
| D5 | No import of `webserver.py` | Prevents circular dependencies; dialogs work even if server module changes |
