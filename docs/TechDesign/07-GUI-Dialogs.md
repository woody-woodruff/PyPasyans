# 07 — GUI Dialogs

**Document ID:** PYP-TD-007  
**Version:** 1.1  
**Status:** Current  
**Date:** 2026-11-24  
**Module:** `pasyans/gui_dialogs.py`  
**Tests:** `utils/tests/test_gui_dialogs.py`

---

## 1. Purpose

The pairing wizard is the operator's Tk window for managing the web
bridge: approve, deny or block pairing requests, reply to a friend, and
watch what web users are clicking. It talks to the in-process
`PairingStore` directly — there is no HTTP round-trip and no dialog-side
threading; the store's own lock covers the web threads.

## 2. Public Interface

| Function | Purpose |
|---|---|
| `open_pairing_dialog(root, store, web_server=None)` | Open the wizard (non-modal `Toplevel`, `transient(root)`, titled "Web friends — pending approvals", 480×520) |
| `copy_share_link(win, web_server)` | Copy `http://<mDNS hostname>:<port>` to the clipboard and echo it in the window |
| `format_time(ts)` | `HH:MM:SS` in local time (used by the click feed) |
| `format_click_line(event)` | `HH:MM:SS  name  turned (x,y)` |
| `next_reply_target(store, current)` | Retarget the reply box to whoever turned a card most recently |

## 3. Layout

```
┌──────────────────────────────────────┐
│  Share link: http://host.local:8080  [Copy link]
│
│  Pending requests:                (auto-refreshes every 2 s)
│  ┌──────────────────────────────────┐
│  │ Sam  ·  192.168.1.55  ·  14:30:12│
│  │ [x] Play Cards   [ ] Allow edits │
│  │ [Approve]  [Deny]  [Block]       │
│  └──────────────────────────────────┘
│
│  Reply to: Sam     [____________] [Send]
│
│  Recent clicks:
│  14:32:07  Sam  turned (3,5)
│  14:31:55  Alex turned (1,2)
└──────────────────────────────────────┘
```

## 4. Behavior

- **No pairing code.** The share link is the only entry point; browsers
  self-request via `POST /pair` with a display name and poll until an
  approval lands.
- **Rights are inline.** Each pending row carries "Play Cards" and
  "Allow edits" checkboxes set before Approve; the values are passed to
  `store.grant(token, can_play, can_edit)`.
- **Approving opens the session.** The session starts closed; the first
  Approve calls `store.open_session()` so the new friend's polls stop
  getting 423. Closing is `POST /operator/close` (localhost-only);
  there is no close button in the wizard.
- **Deny** marks the client `denied`; its page returns to the request
  screen and asking again files a fresh pending request under a new
  token.
- **Block** denies the session and records its IP; later connections
  from that address are dropped for the life of the process.
- **Reply** goes through `store.queue_reply(token, text)` and is
  delivered to the browser over SSE (`event: msg`). The target label is
  retargeted each poll via `next_reply_target`.
- **Recent clicks** reads `store.clicks_since(cursor)` in-process every
  2 seconds (cursor advances past each shown event); lines are rendered
  with `format_click_line`.
- **Refresh** of the pending list and the click feed is scheduled with
  `root.after(2000, …)` on the Tk main thread.

## 5. Internal Design

- All store access runs on the Tk main thread; `PairingStore` is
  lock-guarded for the web threads, so no dialog-side threading is
  needed.
- No `urllib` anywhere: the wizard never talks to the server over HTTP.
- Rebuilding the pending list clears the per-token checkbox variables
  so a refreshed row never shows stale rights.

## 6. Related

- Web server & store: `04-Web-Bridge-Server.md`
- SSE delivery of replies: `04-Web-Bridge-Server.md` § SSE
- Use cases: `docs/FlowUseCase/02-Use-Cases.md` UC-007, UC-011, UC-012
