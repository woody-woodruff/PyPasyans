"""
pasyans.webserver -- embedded REST + minimal HTML layer (Web Server Plan).

Phase 1 of ``docs/WEB_BRIDGE_PLAN.md``: identity & pairing, plus the
``--port``-gated server bootstrap.  The server runs **in the same process** as
the Tk app and is a thin view onto the single authoritative ``BoardModel``.

Design decisions honoured here (see the plan's "Decisions" section):

* D2  -- stdlib only (``http.server.ThreadingHTTPServer``); no new deps.
* D6  -- operator approval surfaces both on a localhost-only operator route
         (implemented here) and in the Tk app (wired in a later phase).
* D12 -- the server starts only when a port is supplied on the CLI; the flag
         being absent means no web layer at all.
* D14 -- unapproved clients see only the pairing page; every data route is
         gated on an approved token.

Phase 1 scope: ``GET /`` (pairing page), ``POST /pair`` (mint a pending token),
and the localhost-only operator approve/deny routes.  ``GET /board`` and the
``/events`` SSE stream land in Phase 2; ``POST /op`` in Phase 3.

Walled-garden note (called out per project convention): this binds a TCP port
and mints bearer tokens with **no transport encryption**.  It is intended for a
trusted LAN / localhost only.  Tokens travel in cleartext and the operator
approve route trusts the loopback interface as the operator boundary.  Do not
expose this to an untrusted network without a TLS-terminating reverse proxy.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

__all__ = ["Client", "PairingStore", "start_server"]


# --------------------------------------------------------------------------- #
# Pairing / identity store (Phase 1)
# --------------------------------------------------------------------------- #

#: Status values a client can hold.
PENDING = "pending"
APPROVED = "approved"
DENIED = "denied"


@dataclass
class Client:
	"""A paired web client.

	``token`` is a bearer credential (``secrets.token_urlsafe(32)``).  ``ip`` and
	``first_seen`` are recorded for the operator's approval decision (D6).
	``allow_edits`` is the per-friend permission the operator grants at approval
	time: read-only friends may watch (``/board`` + ``/events``) but not turn
	cards; only ``allow_edits`` friends may issue ``POST /op``.
	"""

	token: str
	name: str
	ip: str
	first_seen: float
	status: str = PENDING
	allow_edits: bool = False


class PairingStore:
	"""Thread-safe registry of pending/approved/denied clients.

	The HTTP server is a ``ThreadingHTTPServer`` so handlers run concurrently;
	all mutation goes through a single lock.  Tokens are the only capability a
	web client holds, so lookup is by token and is O(1).
	"""

	def __init__(self) -> None:
		self._lock = threading.Lock()
		self._by_token: dict[str, Client] = {}
		#: Master door.  Closed until the operator opens it (see open_session).
		self._session_open: bool = False

	def pair(self, name: str, ip: str) -> Client:
		"""Mint a **pending** client and return it (D6: approval is separate)."""
		token = secrets.token_urlsafe(32)
		client = Client(token=token, name=name, ip=ip, first_seen=time.time())
		with self._lock:
			self._by_token[token] = client
		return client

	def approve(self, token: str, allow_edits: bool = False) -> Client | None:
		"""Approve a pending client by token; returns it, or ``None`` if unknown.

		``allow_edits`` is the per-friend permission granted at approval time:
		``False`` (default) is read-only (watch only), ``True`` lets the friend
		issue ``POST /op``.  Re-approving updates the permission.
		"""
		with self._lock:
			client = self._by_token.get(token)
			if client is not None:
				client.status = APPROVED
				client.allow_edits = bool(allow_edits)
			return client

	def deny(self, token: str) -> Client | None:
		"""Deny a pending client by token; returns it, or ``None`` if unknown."""
		with self._lock:
			client = self._by_token.get(token)
			if client is not None:
				client.status = DENIED
			return client

	def get(self, token: str) -> Client | None:
		"""Look up a client by token regardless of status."""
		with self._lock:
			return self._by_token.get(token)

	def is_approved(self, token: str | None) -> bool:
		"""True iff ``token`` maps to an approved client."""
		if not token:
			return False
		with self._lock:
			client = self._by_token.get(token)
			return client is not None and client.status == APPROVED

	def can_edit(self, token: str | None) -> bool:
		"""True iff ``token`` maps to an approved client granted edit rights.

		Stricter than :meth:`is_approved`: read-only friends are approved but may
		not mutate, so ``POST /op`` checks this instead.
		"""
		if not token:
			return False
		with self._lock:
			client = self._by_token.get(token)
			return client is not None and client.status == APPROVED and client.allow_edits

	def pending(self) -> list[Client]:
		"""Snapshot of pending clients (for the operator surface)."""
		with self._lock:
			return [c for c in self._by_token.values() if c.status == PENDING]

	def approved(self) -> list[Client]:
		"""Snapshot of approved clients."""
		with self._lock:
			return [c for c in self._by_token.values() if c.status == APPROVED]

	# ---- operator session gate ----------------------------------------- #
	# The interactive (local) user is the authority and drives everything.
	# Until they explicitly OPEN the session, no friend sees anything — not
	# even whether their own pairing was approved.  This is a coarser switch
	# than per-client approval: open/close is the master door, approval is the
	# per-friend key behind it.

	def open_session(self) -> None:
		"""Open the board to approved clients (operator action)."""
		with self._lock:
			self._session_open = True

	def close_session(self) -> None:
		"""Close the board to everyone except the operator (operator action)."""
		with self._lock:
			self._session_open = False

	def is_open(self) -> bool:
		"""True once the operator has opened the session."""
		with self._lock:
			return self._session_open


# --------------------------------------------------------------------------- #
# HTTP layer (Phase 1)
# --------------------------------------------------------------------------- #

#: Minimal pairing page.  Name entry lives here (Phase 1 item 1); the board
#: view is added in Phase 2.
#: Single-file board page.  One document drives the whole client flow:
#: pairing (no token yet) -> waiting (pending / session closed) -> board.
#: All explanatory text comes from ``card_defs`` served through ``/board`` —
#: nothing is hard-coded here, keeping i18n open (Q19).  Faces are pulled from
#: ``/card/<n>.png?rot=`` and the view live-refreshes off the ``/events`` SSE
#: stream (D10).  Clicking a card issues the single web mutation, ``POST /op``
#: rotate_ccw (D13), and only when the server reports this token may edit.
_BOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pasyans</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; padding: 16px;
         background: #1e1b2e; color: #e8e6f0; }
  h1 { font-size: 1.3rem; margin: 0 0 12px; }
  #status { color: #b9b4d0; }
  #pair input { padding: 6px; font-size: 1rem; }
  #pair button, .cell { cursor: pointer; }
  #board { display: grid; gap: 6px; margin-top: 12px; }
  .cell { background: #2c2842; border-radius: 6px; aspect-ratio: 0.7;
          display: flex; align-items: center; justify-content: center;
          overflow: hidden; }
  .cell img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .cell.empty { cursor: default; }
  #detail { margin-top: 14px; max-width: 520px; }
  #detail h2 { font-size: 1.1rem; margin: 0 0 4px; }
  #detail .interp { color: #c9c4e0; margin: 2px 0; }
  .hidden { display: none; }
</style>
</head>
<body>
<h1>Pasyans</h1>

<!-- pairing: shown when there is no token yet -->
<div id="pair">
  <p>Enter your name to request access to the board.</p>
  <form id="pairForm" autocomplete="off">
    <input id="name" name="name" placeholder="Your name" required>
    <button type="submit">Request access</button>
  </form>
</div>

<!-- waiting: shown when paired but not yet able to see the board -->
<div id="waiting" class="hidden">
  <p id="status">Waiting for approval…</p>
</div>

<!-- board: shown once the operator has opened the session and approved us -->
<div id="boardView" class="hidden">
  <p id="role"></p>
  <div id="board"></div>
  <div id="detail"></div>
</div>

<script>
const TOKEN_KEY = 'pasyans_token';
let token = localStorage.getItem(TOKEN_KEY);
let canEdit = false;
let boardDims = null;

const $ = (id) => document.getElementById(id);
function show(which) {
  $('pair').classList.toggle('hidden', which !== 'pair');
  $('waiting').classList.toggle('hidden', which !== 'waiting');
  $('boardView').classList.toggle('hidden', which !== 'board');
}

async function api(path, opts) {
  opts = opts || {};
  opts.headers = Object.assign({'x-auth-token': token || ''}, opts.headers || {});
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (e) {}
  return {status: res.status, body};
}

// Pairing form.
$('pairForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const name = $('name').value.trim();
  if (!name) return;
  const {status, body} = await api('/pair', {
    method: 'POST',
    headers: {'content-type': 'application/json'},
    body: JSON.stringify({name})
  });
  if (status === 200 && body && body.id) {
    token = body.id;
    localStorage.setItem(TOKEN_KEY, token);
    show('waiting');
    $('status').textContent = 'Requested access as ' + name + ' — waiting for approval.';
    connect();
  }
});

// Render the board grid from a /board payload.
function render(payload) {
  boardDims = payload;
  canEdit = !!payload.can_edit;
  $('role').textContent = canEdit ? 'You can turn cards (click one).' : 'Read-only: watching the board.';
  const grid = $('board');
  grid.style.gridTemplateColumns = 'repeat(' + payload.grid_cols + ', 1fr)';
  grid.innerHTML = '';
  for (const cell of payload.board) {
    const box = document.createElement('div');
    box.className = 'cell' + (cell.card === null ? ' empty' : '');
    if (cell.card !== null) {
      const img = document.createElement('img');
      img.src = '/card/' + cell.card + '.png?rot=' + (cell.rot % 4) + '&token=' + encodeURIComponent(token);
      img.alt = 'card ' + cell.card;
      box.appendChild(img);
      box.addEventListener('click', () => onCell(cell.x, cell.y, cell.card));
    }
    grid.appendChild(box);
  }
}

// Click a card -> the single web mutation (rotate CCW).  Read-only -> ignored.
async function onCell(x, y, card) {
  showDetail(card);
  if (!canEdit) return;
  const {status} = await api('/op', {
    method: 'POST',
    headers: {'content-type': 'application/json'},
    body: JSON.stringify({op: 'rotate_ccw', x: x, y: y})
  });
  // A 200 bumps the model version; the SSE tick re-renders.  403 -> lost edit.
  if (status === 403) { canEdit = false; $('role').textContent = 'Read-only: watching the board.'; }
}

// Card detail (explanatory text straight from card_defs — never hard-coded).
function showDetail(card) {
  const defs = boardDims && boardDims.card_defs;
  if (!defs || !defs[card]) { $('detail').innerHTML = ''; return; }
  const d = defs[card];
  let html = '<h2>' + escapeHtml(d.name || d.title) + '</h2>';
  (d.interpretations || []).forEach((t) => { html += '<p class="interp">' + escapeHtml(t) + '</p>'; });
  $('detail').innerHTML = html;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

// Fetch the board; route to the right view based on the status code.
async function refresh() {
  if (!token) { show('pair'); return; }
  const {status, body} = await api('/board');
  if (status === 200) { show('board'); render(body); }
  else if (status === 401) { show('waiting'); $('status').textContent = 'Waiting for approval…'; }
  else if (status === 423) { show('waiting'); $('status').textContent = 'The board is closed right now.'; }
  else { show('waiting'); $('status').textContent = 'Something went wrong.'; }
}

// Live refresh off the SSE stream (D10).  Reconnect if it drops; if SSE keeps
// failing (a proxy that buffers the stream, etc.) fall back to plain polling so
// the board still updates.  The poll is bounded to a few seconds and stops the
// moment SSE recovers.
let es = null;
let sseFails = 0;
let pollTimer = null;
function startPolling() {
  if (pollTimer) return;
  pollTimer = setInterval(refresh, 4000);
}
function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}
function connect() {
  if (!token || es) return;
  es = new EventSource('/events?token=' + encodeURIComponent(token));
  es.onopen = () => { sseFails = 0; stopPolling(); };
  es.onmessage = (ev) => { try { refresh(); } catch (e) {} };
  es.onerror = () => {
    es.close(); es = null; sseFails++;
    if (sseFails >= 2) startPolling();  // SSE looks broken; poll meanwhile.
    setTimeout(connect, 3000);          // keep trying to upgrade back to SSE.
  };
}

// Boot.
if (!token) { show('pair'); } else { show('waiting'); refresh(); connect(); }
</script>
</body>
</html>
"""


def _make_handler(store: PairingStore, model=None, card_defs=None, card_png=None):
	"""Build a request-handler class bound to ``store`` (and the board model).

	Kept as a factory so the handler closes over the store/model without
	module-level globals, mirroring the model-extraction style used elsewhere.
	``model`` is the authoritative ``BoardModel``; ``card_defs`` is the optional
	``(DECK_SIZE, 7)`` definitions array (Title/Interp1-4/Short Title/Name)
	served verbatim so explanatory text is never hard-coded in HTML (Q19).
	"""

	class Handler(BaseHTTPRequestHandler):
		# Silence the default stderr access log; the Tk app owns the console.
		def log_message(self, fmt, *args):
			return

		# -- helpers ---------------------------------------------------------- #
		def _is_local(self) -> bool:
			"""True when the peer is loopback (the operator boundary, D6)."""
			return self.client_address[0] in ("127.0.0.1", "::1")

		def _send_json(self, code: int, payload: dict) -> None:
			body = json.dumps(payload).encode("utf-8")
			self.send_response(code)
			self.send_header("content-type", "application/json")
			self.send_header("content-length", str(len(body)))
			self.end_headers()
			self.wfile.write(body)

		def _send_html(self, code: int, html: str) -> None:
			body = html.encode("utf-8")
			self.send_response(code)
			self.send_header("content-type", "text/html; charset=utf-8")
			self.send_header("content-length", str(len(body)))
			self.end_headers()
			self.wfile.write(body)

		def _read_json(self) -> dict:
			length = int(self.headers.get("content-length") or 0)
			if not length:
				return {}
			raw = self.rfile.read(length)
			try:
				data = json.loads(raw.decode("utf-8"))
			except (ValueError, UnicodeDecodeError):
				return {}
			return data if isinstance(data, dict) else {}

		def _token(self) -> str | None:
			"""Bearer token from the request, in priority order.

			Accepts the plan's ``Authorization: Bearer <tok>`` first, then the
			``X-Auth-Token`` header, then a ``?token=`` query.  The query path is
			kept because ``EventSource`` and ``<img>`` cannot set request headers,
			so the SSE stream and card faces must pass the token in the URL.
			"""
			auth = self.headers.get("authorization")
			if auth and auth.lower().startswith("bearer "):
				tok = auth[7:].strip()
				if tok:
					return tok
			tok = self.headers.get("x-auth-token")
			if tok:
				return tok
			# Lazy import keeps the module import-time surface small.
			from urllib.parse import parse_qs, urlparse

			qs = parse_qs(urlparse(self.path).query)
			vals = qs.get("token")
			return vals[0] if vals else None

		def _send_sse(self, model) -> None:
			"""Stream ``{version}`` over Server-Sent Events until the client drops.

			D10 primary push channel.  Polls ``model.version`` on a short tick and
			emits only on change; the model has no event object, so a low-frequency
			poll is the simplest correct bridge (a Condition would require threading
			a notifier through every Tk mutator).  Kept short-lived per request: the
			client reconnects, so a dropped socket unwinds on the next write.
			"""
			self.send_response(200)
			self.send_header("content-type", "text/event-stream")
			self.send_header("cache-control", "no-cache")
			self.send_header("connection", "close")
			self.end_headers()
			last = None
			try:
				while True:
					version = model.version
					if version != last:
						self.wfile.write(f"data: {json.dumps({'version': version})}\n\n".encode())
						self.wfile.flush()
						last = version
					time.sleep(0.5)
			except (BrokenPipeError, ConnectionResetError, OSError):
				# Client disconnected; end the stream quietly.
				return

		def _send_card_png(self, card_png) -> None:
			"""Serve a native-resolution card face as PNG (D11).

			Path is ``/card/<n>.png`` with an optional ``?rot=<0-3>`` (the browser
			asks for the face at the cell's current rotation).  ``card_png`` returns
			cached PNG bytes or ``None`` when that face isn't built yet — in which
			case we answer 404 and the browser retries on the next SSE tick.
			"""
			from urllib.parse import parse_qs, urlparse

			parsed = urlparse(self.path)
			stem = parsed.path.rsplit("/", 1)[-1]  # "<n>.png"
			digits = stem.split(".", 1)[0]
			if not digits.isdigit():
				self._send_json(400, {"error": "bad card id"})
				return
			rot = 0
			qs = parse_qs(parsed.query)
			if qs.get("rot"):
				try:
					rot = int(qs["rot"][0]) % 4
				except ValueError:
					rot = 0
			data = card_png(int(digits), rot)
			if data is None:
				self._send_json(404, {"error": "face not built yet"})
				return
			self.send_response(200)
			self.send_header("content-type", "image/png")
			self.send_header("content-length", str(len(data)))
			# Faces are immutable per (card, rot); cache hard on the client.
			self.send_header("cache-control", "public, max-age=86400")
			self.end_headers()
			self.wfile.write(data)

		def _handle_op(self, model, data: dict) -> None:
			"""Apply the single web mutation (D13): ``rotate_ccw`` on a cell.

			Validates the op name and cell bounds **before** touching the model
			(``model.click`` does no bounds-checking and would raise on a bad cell),
			then delegates to ``model.click`` — which advances a card's rotation by
			``(r + 1) % 4``, the counter-clockwise turn under the engine's display
			convention.  No move / CW / void ops are exposed to the web (D13); CCW×3
			reaches any CW target.  The bump in ``model.version`` fans the change out
			to every SSE client (collaborative board).
			"""
			op = str(data.get("op") or "")
			if op != "rotate_ccw":
				self._send_json(400, {"error": f"unsupported op: {op!r}"})
				return
			try:
				x = int(data["x"])
				y = int(data["y"])
			except (KeyError, TypeError, ValueError):
				self._send_json(400, {"error": "x and y must be integers"})
				return
			if not (0 <= x < model.grid_cols and 0 <= y < model.grid_rows):
				self._send_json(400, {"error": "cell out of bounds"})
				return
			drawn = model.click(x, y)
			self._send_json(200, {
				"ok": True,
				"version": model.version,
				"cell": {"x": x, "y": y, "drawn": drawn},
			})

		# -- routes ----------------------------------------------------------- #
		# -- routes ----------------------------------------------------------- #
		def do_GET(self):
			path = self.path.split("?", 1)[0]
			if path == "/":
				self._send_html(200, _BOARD_HTML)
				return
			if path == "/operator/pending":
				# Localhost-only operator surface (D6).
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				pending = [
					{"id": c.token, "name": c.name, "ip": c.ip}
					for c in store.pending()
				]
				self._send_json(200, {"pending": pending})
				return
			# Phase 2 data routes (GET /board, GET /events).  The operator session
			# gate is the master door: while closed, NO friend sees anything — not
			# even whether they are approved — so it is checked BEFORE approval.
			if path == "/board":
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not store.is_approved(self._token()):
					self._send_json(401, {"error": "not paired/approved"})
					return
				if model is None:
					self._send_json(503, {"error": "no board attached"})
					return
				self._send_json(200, _board_payload(model, card_defs, can_edit=store.can_edit(self._token())))
				return
			if path == "/events":
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not store.is_approved(self._token()):
					self._send_json(401, {"error": "not paired/approved"})
					return
				if model is None:
					self._send_json(503, {"error": "no board attached"})
					return
				self._send_sse(model)
				return
			if path.startswith("/card/"):
				# Native-resolution card face (D11).  Gated like the board: the
				# session must be open and the token approved (read-only friends
				# may watch faces too).  ``card_png`` serialises the lazily-built
				# PIL cache off the Tk thread; 404 if that face isn't built yet.
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not store.is_approved(self._token()):
					self._send_json(401, {"error": "not paired/approved"})
					return
				if card_png is None:
					self._send_json(503, {"error": "no image provider attached"})
					return
				self._send_card_png(card_png)
				return
			self._send_json(404, {"error": "not found"})

		def do_POST(self):
			path = self.path.split("?", 1)[0]
			if path == "/pair":
				data = self._read_json()
				name = str(data.get("name") or "").strip()
				if not name:
					self._send_json(400, {"error": "name required"})
					return
				client = store.pair(name, self.client_address[0])
				self._send_json(200, {"id": client.token, "status": client.status})
				return
			if path == "/operator/approve":
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				data = self._read_json()
				token = str(data.get("id") or "")
				client = store.approve(token, allow_edits=bool(data.get("allow_edits")))
				if client is None:
					self._send_json(404, {"error": "unknown token"})
					return
				self._send_json(200, {"id": client.token, "status": client.status, "allow_edits": client.allow_edits})
				return
			if path == "/operator/deny":
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				data = self._read_json()
				token = str(data.get("id") or "")
				client = store.deny(token)
				if client is None:
					self._send_json(404, {"error": "unknown token"})
					return
				self._send_json(200, {"id": client.token, "status": client.status})
				return
			if path == "/operator/open":
				# Master door.  Localhost-only: the interactive user drives this.
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				store.open_session()
				self._send_json(200, {"open": True})
				return
			if path == "/operator/close":
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				store.close_session()
				self._send_json(200, {"open": False})
				return
			if path == "/op":
				# Phase 3: the only web mutation (D13) — rotate a card CCW.
				# Session gate first: while closed, no friend mutates anything.
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not store.can_edit(self._token()):
					# Covers both "not approved" and "approved read-only".
					self._send_json(403, {"error": "not permitted to edit"})
					return
				if model is None:
					self._send_json(503, {"error": "no board attached"})
					return
				data = self._read_json()
				self._handle_op(model, data)
				return
			self._send_json(404, {"error": "not found"})

	return Handler


def _board_payload(model, card_defs, can_edit: bool = False) -> dict:
	"""Build the ``GET /board`` JSON body from the model + optional card defs.

	Board cells come straight from ``model.board_dict()`` (the single authority).
	``card_defs`` is passed through verbatim as ``card_defs`` (name / short title
	/ interpretations) so explanatory text is never hard-coded in HTML — keeps
	i18n open (Q19): translating later means translating the card-list CSV, not
	the page.  ``version`` is included so a client can reconcile against the SSE
	stream (D10).
	"""
	payload = {"version": model.version, "can_edit": bool(can_edit), **model.board_dict()}
	if card_defs is not None:
		payload["card_defs"] = [
			{
				"title": str(row[0]),
				"interpretations": [str(row[c]) for c in range(1, 5)],
				"short_title": str(row[5]),
				"name": str(row[6]),
			}
			for row in card_defs
		]
	return payload


def start_server(store: PairingStore, port: int, host: str = "0.0.0.0", model=None, card_defs=None, card_png=None):
	"""Start a ``ThreadingHTTPServer`` on ``host:port`` and return it.

	The caller owns the returned server and must call ``shutdown()`` /
	``server_close()`` on teardown.  Binding is **``0.0.0.0`` by default** so
	friends on the LAN can reach the board; the server is started only when
	``--port`` is supplied (D12).  Bearer tokens travel in cleartext with no TLS,
	so this is trusted-LAN only (see the walled-garden note above).  ``model``
	(the authoritative ``BoardModel``) and the optional ``card_defs`` array enable
	the Phase 2 ``/board`` + ``/events`` and Phase 3 ``/op`` routes.
	"""
	httpd = ThreadingHTTPServer((host, port), _make_handler(store, model, card_defs, card_png))
	thread = threading.Thread(target=httpd.serve_forever, daemon=True)
	thread.start()
	httpd._pasyans_thread = thread  # keep a handle so it is not GC'd
	return httpd
