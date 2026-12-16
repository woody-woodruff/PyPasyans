# 04 — Web Bridge Server

**Document ID:** TD-04
**Scope:** Embedded HTTP server exposing the board to browsers
**Status:** Current
**Depends on:** TD-01 (Model), TD-05 (View Provider)

---

## 1. Purpose

A small REST + SSE server, embedded in the Tkinter process, that lets
phones and laptops join the table over the LAN without installing
anything. It is a *bridge*, not a second client: it never mutates the
model itself. Browser input travels into the app's own event loop and is
handled exactly like a click on the Tk canvas.

## 2. Architecture

```
Browser (board.html)                Tk app (pasyans4.py)
────────────────────                ──────────────────────
POST /pair ──► pending queue ──►   operator approves (wizard / /operator/*)
POST /op   ──► click queue    ──►  _event_pump (root.after loop, scheduled only while bridged):
                                     └─ AppController.step():
                                          ├─ publish_queued_remote_clicks()
                                          │     └─ RemoteClick ─► events bus
                                          ├─ pump.dispatch(bus) ─► click_card(x, y)
                                          │     # same path as a local Tk click: face build,
                                          │     # repaint, store.notify_changed()
                                          └─ reconcile_remote()  # version-guarded repaint
GET /events ◄── SSE watcher ◄────  change signal (threading.Event)
```

The server thread and the Tk thread communicate only through the
`PairingStore` (locks + a change event). The web thread reads the model
to build payloads but **never writes it**; every mutation runs on the Tk
thread, so there is no cross-thread model locking.

## 3. Components (`pasyans/webserver.py`)

| Component          | Responsibility                                                     |
|--------------------|--------------------------------------------------------------------|
| `PairingStore`     | Sessions, rights, pending approvals, click queue, change signal    |
| `start_server()`   | Binds the HTTP server; returns once the port is live               |
| Request handler    | Routes below; token auth; rights gating; enqueues clicks           |
| SSE watcher        | Per-connection loop; pushes the full board payload on each change  |
| `_board_payload()` | The one board snapshot shape, shared by `/board` and SSE frames    |

### `PairingStore` essentials

| Method                              | Meaning                                                        |
|-------------------------------------|----------------------------------------------------------------|
| `add_request(sid, name)`            | Park a new pairing request (status `PENDING`)                  |
| `grant(sid, status, can_edit, can_play)` | Approve/deny; sets the per-session rights                 |
| `take_pending()`                    | Snapshot of requests awaiting the operator                     |
| `enqueue_click(x, y)` / `take_clicks()` | The browser→Tk click queue (drained on the Tk thread)      |
| `notify_changed()` / `wait_for_change(timeout)` | The change signal the SSE watcher sleeps on            |

## 4. Endpoints

| Method | Path                  | Auth        | Purpose                                        |
|--------|-----------------------|-------------|------------------------------------------------|
| GET    | `/health`             | none        | Liveness                                       |
| GET    | `/metrics`            | localhost   | Prometheus text exposition (E8)                |
| GET    | `/`                   | none        | The single-page client (`web/board.html`)      |
| POST   | `/pair`               | none        | `{name}` → `{id, status:"pending"}`; 423 while the session is closed |
| GET    | `/board`              | token       | Full board payload (see §5)                    |
| GET    | `/events`             | token       | SSE stream (see §6)                            |
| POST   | `/op`                 | token       | Queue a click; `{ok, queued}` — never mutates  |
| GET    | `/card/<id>.png`      | token       | Card face PNG (404 until the app composites it) |
| GET    | `/card/<id>/slot/<x>-<y>.png` | token | Card face in slot background (404 → browser falls back to bare face) |
| GET    | `/operator/pending`   | localhost | Requests awaiting approval                     |
| POST   | `/operator/approve`   | localhost | `{id, allow_edits, allow_play}`                |
| POST   | `/operator/reply`     | localhost | `{id, message}` → delivered to that browser as an SSE `msg` |
| POST   | `/operator/deny`      | localhost | `{id}` — one-shot rejection                    |
| POST   | `/operator/block`     | localhost | `{id}` — revoked, re-pairing refused           |
| POST   | `/operator/open` / `/operator/close` | operator | Open/close the pairing window       |
| GET    | `/operator/clicks`    | localhost | Recent click log (diagnostics)                 |

Tokens are handed out at approval and sent as `x-auth-token` (or
`?token=` for `EventSource`, which cannot set headers). The `/operator/*`
routes take no token: they are reachable from localhost only.

`GET /metrics` (E8) serves Prometheus text format (`text/plain;
version=0.0.4`) — uptime, session state, client/click/pair gauges and
counters, all snapshotted under one lock so a scrape is internally
consistent. It is localhost-only like the operator surface and exempt from
the rate limiter, so a remote Prometheus needs an explicit tunnel — a
decision, not a default.

## 5. Board payload
`GET /board` and the SSE default frame share one shape built by
`_board_payload(model, …)` on top of `model.board_dict()`:

```json
{
  "version": 7,
  "can_edit": true,
  "can_play": false,
  "grid_rows": 6,
  "grid_cols": 6,
  "deck_size": 36,
  "card_list": [3, 17, 51],
  "board": [
    { "x": 0, "y": 0, "card": 12, "rot": 90, "natural": 0, "void": false },
    { "x": 1, "y": 0, "card": null, "rot": null, "natural": 0, "void": false }
  ],
  "card_size": { "w": 180, "h": 288 },
  "card_defs": [ { "id": 0, "name": "The Fool", "edges": ["…", "…", "…", "…"] } ]
}
```

Cells carry ``card``/``rot`` as ``null`` for empty slots and a per-cell ``void``
flag; ``card_size`` appears only once the face size is known and ``card_defs``
only when the client asked for definitions. When slot images are enabled each
cell also gets ``img: true``, promising `/slot/<x>-<y>.png` is available —
otherwise faces come from `/card/<id>.png?r=<rot>` (see below).

The watcher pushes the **whole payload** per change — the browser never
needs a follow-up `GET /board` after a push. It sleeps on
`store.wait_for_change(SSE_WAIT_SECONDS)`; `notify_changed()` from the Tk
thread wakes it, so a frame lands the moment faces are composited and
the canvas is repainted. The timeout is only a safety bound (and the
keep-alive interval), not a poll cadence.

## 7. Rights model

Per session, chosen by the operator at approval:

| Right       | Grants                                   |
|-------------|------------------------------------------|
| `can_play`  | Clicks on empty slots (plays a card)     |
| `can_edit`  | Clicks on occupied slots (turns a card)  |

`POST /op` is gated here, before enqueueing; the Tk thread then applies
the click through the same `click_card` path as a local click.

## 8. Threading model

- HTTP server: `ThreadingHTTPServer`, one thread per connection.
- Web threads: auth, rights check, enqueue, payload snapshots (reads).
- Tk thread: `AppController.step()` drains queued clicks onto the bus
  (`pump.dispatch`), playing them through the same `click_card` path as local
  clicks; `reconcile_remote()` is the safety-net repaint for changes from other
  mutators (operator actions, reseed).
- Sync: `PairingStore`'s lock guards sessions/queue; the change signal is
  a `threading.Condition`-backed event. The model itself is only touched
  on the Tk thread.

## 9. Security

LAN-only by default (bind address, no auth beyond the session token).
Tokens are random and handed out only after operator approval; blocked
sessions cannot re-pair. See SECURITY.md for the full threat model.

## 10. Configuration

| Setting      | Default | Notes                                   |
|--------------|---------|-----------------------------------------|
| `host`       | `0.0.0.0` | Reachable from other devices on the LAN |
| `port`       | `8000`  | `0` picks a free port (tests)           |
| `SSE_WAIT_SECONDS` | `10.0` | Watcher safety timeout / keep-alive interval |

## 11. Shutdown

`quit_clicked()` stops the web layer *before* destroying the Tk root:
`_shutdown_bridge()` (set the stop flag, `notify_changed()` to wake every
watcher, `shutdown()` the listening socket, then `server_close()`, joining
each watcher with a bounded grace), then `root.destroy()` and
`sys.exit(69)`. The browser therefore sees a cleanly closed socket rather
than one dropped mid-request.

`run_gui_loop()`'s teardown keeps its own `_shutdown_bridge()` call. It is
idempotent -- `_web_server` is cleared on the first pass -- so it costs
nothing on the Quit path and still cleans up when the loop returns by some
other route. Signal handlers route through `quit_clicked()` for the same
reason; SIGINT keeps its own handler only while the pump loop has not
started yet, where `root.after` would raise.
