"""
pasyans.webserver -- embedded REST + minimal HTML layer (Web Server Plan).

Phase 1 of ``docs/archive/WEB_BRIDGE_PLAN.md``: identity & pairing, plus the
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

Routes served today: ``GET /`` (the board document -- it shows the pairing flow
until its token is approved), ``POST /pair`` (mint a pending token), ``GET /board``,
``GET /events`` (SSE) and ``POST /op``; asset routes
(``/card/``, ``/slot/``, ``/back/``); ``GET /health``; and the localhost-only
operator surface under ``/operator/*`` (approve, deny, block, open, close,
pending, clicks, reply).

Walled-garden note (called out per project convention): this binds a TCP port
and mints bearer tokens with **no transport encryption**.  It is intended for a
trusted LAN / localhost only.  Tokens travel in cleartext and the operator
approve route trusts the loopback interface as the operator boundary.  Do not
expose this to an untrusted network without a TLS-terminating reverse proxy.
"""

from __future__ import annotations

import json
import mimetypes
import os
import pathlib
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import numpy as np

from ._version import __version__
from .backs import BackAssigner
from .model import UNSET_CARD, BoardModel

__all__ = ["Client", "PairingStore", "start_server"]


# --------------------------------------------------------------------------- #
# Pairing / identity store (Phase 1)
# --------------------------------------------------------------------------- #

#: Status values a client can hold.
PENDING = "pending"
APPROVED = "approved"
DENIED = "denied"

#: How many recent browser clicks the store keeps for the operator to read.
#: Bounded so a long session cannot grow the log without limit.
_CLICK_LOG_MAX = 200
#: Safety bound on the SSE watcher's wait for a change signal.  A push
#: normally lands the instant the app notifies; this only bounds the damage
#: of a notify that was missed, and doubles as the keep-alive comment
#: interval (LAN, so a generous bound is fine).
SSE_WAIT_SECONDS = 10.0
# How long a paired web session stays valid before it must re-pair (E4). Overridable
# via --session-ttl / config 'session-ttl'. Default: four hours.
DEFAULT_SESSION_TTL = 14400.0


@dataclass
class ClickEvent:
	"""One card-turn request from a paired browser, recorded for the operator.

	``seq`` is a store-wide monotonic counter so the Tk app can poll for
	"everything after the last click I showed" without missing or repeating
	entries.  ``name`` is captured at record time (not looked up later) so the
	log stays accurate even if the client is renamed or denied afterwards.
	"""

	seq: int
	token: str
	name: str
	x: int
	y: int
	ts: float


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
	allow_play: bool = False
	# Wall-clock time the operator approved this device (None until approved); used
	# for session-expiry (E4). Re-approval refreshes it.
	approved_at: float | None = None


class PairingStore:
	"""Thread-safe registry of pending/approved/denied clients.

	The HTTP server is a ``ThreadingHTTPServer`` so handlers run concurrently;
	all mutation goes through a single lock.  Tokens are the only capability a
	web client holds, so lookup is by token and is O(1).
	"""

	def __init__(self, session_ttl: float = DEFAULT_SESSION_TTL) -> None:
		self._session_ttl = session_ttl
		self._lock = threading.Lock()
		self._by_token: dict[str, Client] = {}
		#: Master door.  Closed until the operator opens it (see open_session).
		self._session_open: bool = False
		#: IPs the operator has blocked.  Requests from these are silently
		#: dropped for the remainder of the process (see :meth:`block`).
		self._blocked_ips: set[str] = set()
		#: Browser card-clicks, oldest first, bounded so a long session cannot
		#: grow without limit.  The operator reads them with :meth:`clicks_since`
		#: (the Tk app polls, matching the SSE version-poll convention).
		self._clicks: deque[ClickEvent] = deque(maxlen=_CLICK_LOG_MAX)
		self._click_seq: int = 0
		#: E8 metrics counters: pairing requests served and live SSE streams.
		self._pair_requests: int = 0
		self._sse_connections: int = 0
		#: Operator replies awaiting delivery, keyed by client token.
		self._replies: dict[str, list[str]] = {}
		#: Broadcast match-details text (Tk "Show Details"), plus a sequence so
		#: each SSE stream emits only on change.  Same shape as ``model.version``.
		self._details: list[dict[str, str]] = []
		self._details_seq: int = 0
		#: Browser card-clicks awaiting the app's event loop, oldest first.
		#: ``POST /op`` enqueues here instead of mutating the model itself; the
		#: Tk thread drains via :meth:`take_clicks` and plays each click through
		#: the same ``click_card`` handler a local click uses -- so graphics are
		#: built and the board redraws no matter who clicked.
		self._pending_clicks: deque[tuple[int, int]] = deque()
		#: Set when state browsers care about changed (board version, queued
		#: reply, details text).  The SSE watcher waits on this instead of
		#: polling, so a push lands as soon as the app is done with a change --
		#: and never mid-change, when a card exists but its face does not yet.
		self._changed = threading.Event()

	def pair(self, name: str, ip: str) -> Client:
		"""Mint a **pending** client and return it (D6: approval is separate)."""
		token = secrets.token_urlsafe(32)
		client = Client(token=token, name=name, ip=ip, first_seen=time.time())
		with self._lock:
			self._by_token[token] = client
			self._pair_requests += 1
		return client

	def approve(self, token: str, allow_edits: bool = False, allow_play: bool = False) -> Client | None:
		"""Approve a pending client by token; returns it, or ``None`` if unknown.

		Two independent permissions are granted at approval time:

		* ``allow_edits`` -- may turn an **occupied** card (``POST /op`` on a cell
		  that already holds one).
		* ``allow_play`` -- may assign a card to an **empty** slot (``POST /op`` on
		  an unassigned cell, which draws from the deck).

		Both default ``False`` (read-only: watch only).  They are kept separate so
		a friend may be granted one without the other.  Re-approving updates both.
		"""
		with self._lock:
			client = self._by_token.get(token)
			if client is not None:
				client.status = APPROVED
				client.approved_at = time.time()
				client.allow_edits = bool(allow_edits)
				client.allow_play = bool(allow_play)
			return client

	def deny(self, token: str) -> Client | None:
		"""Deny a pending client by token; returns it, or ``None`` if unknown."""
		with self._lock:
			client = self._by_token.get(token)
			if client is not None:
				client.status = DENIED
			return client

	def block(self, token: str) -> Client | None:
		"""Block the IP behind ``token`` and deny it.

		Like :meth:`deny`, but additionally records the client's IP so every
		later request from it is silently dropped for the remainder of the
		process (see :meth:`is_blocked`).  Returns the client, or ``None`` if
		the token is unknown.
		"""
		with self._lock:
			client = self._by_token.get(token)
			if client is None:
				return None
			client.status = DENIED
			self._blocked_ips.add(client.ip)
			return client

	def is_blocked(self, ip: str) -> bool:
		"""True iff ``ip`` has been blocked by the operator this session."""
		with self._lock:
			return ip in self._blocked_ips

	def get(self, token: str) -> Client | None:
		"""Look up a client by token regardless of status."""
		with self._lock:
			return self._by_token.get(token)

	def is_approved(self, token: str | None) -> bool:
		"""True iff ``token`` maps to an approved, non-expired client."""
		if not token:
			return False
		with self._lock:
			return self._active_locked(self._by_token.get(token), time.time())

	def _active_locked(self, client: Client | None, now: float) -> bool:
		"""Approved *and* within the session TTL. Caller must hold the lock."""
		if client is None or client.status != APPROVED:
			return False
		if client.approved_at is not None and (now - client.approved_at) > self._session_ttl:
			return False
		return True

	def is_expired(self, token: str | None, now: float | None = None) -> bool:
		"""True once an approved session has aged past ``session_ttl`` (E4).

		A never-approved/unknown token reports not-expired (it simply isn't
		authorized). The SSE stream polls this to emit ``session_expired`` and
		close so the client re-pairs.
		"""
		stamp = time.time() if now is None else now
		with self._lock:
			client = self._by_token.get(token) if token else None
			if client is None or client.status != APPROVED or client.approved_at is None:
				return False
			return (stamp - client.approved_at) > self._session_ttl

	def can_edit(self, token: str | None) -> bool:
		"""True iff ``token`` maps to an approved client granted edit rights.

		Stricter than :meth:`is_approved`: read-only friends are approved but may
		not mutate, so ``POST /op`` checks this instead.
		"""
		if not token:
			return False
		with self._lock:
			client = self._by_token.get(token)
			if client is None:
				return False
			return self._active_locked(client, time.time()) and client.allow_edits

	def can_play(self, token: str | None) -> bool:
		"""True iff ``token`` maps to an approved client granted play rights.

		Independent of :meth:`can_edit`: a friend may be granted one without the
		other.  ``POST /op`` checks this when the target cell is **empty** (the
		action assigns a card to an unassigned slot).
		"""
		if not token:
			return False
		with self._lock:
			client = self._by_token.get(token)
			if client is None:
				return False
			return self._active_locked(client, time.time()) and client.allow_play

	def stats(self, uptime_s: float) -> dict:
		"""Snapshot of live counters for ``GET /metrics`` (E8).

		One lock acquisition so every number in the snapshot belongs to the
		same instant -- a Prometheus scrape whose numbers disagree with each
		other is worse than no scrape at all.
		"""
		with self._lock:
			return {
				"uptime_seconds": uptime_s,
				"session_open": self._session_open,
				"clients_approved": sum(1 for c in self._by_token.values() if c.approved_at is not None),
				"clients_pending": sum(1 for c in self._by_token.values() if c.approved_at is None),
				"pair_requests_total": self._pair_requests,
				"clicks_total": self._click_seq,
				"sse_connections": self._sse_connections,
				"blocked_ips": len(self._blocked_ips),
			}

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

	# ---- browser clicks / operator replies --------------------------------- #

	def record_click(self, token: str, x: int, y: int) -> ClickEvent | None:
		"""Record a browser card-turn for the operator to read.

		Returns the :class:`ClickEvent`, or ``None`` if the token is unknown.
		The client's name is snapshotted here so the log stays readable even if
		the client is later renamed, denied or blocked.
		"""
		with self._lock:
			client = self._by_token.get(token)
			if client is None:
				return None
			self._click_seq += 1
			event = ClickEvent(seq=self._click_seq, token=token, name=client.name, x=x, y=y, ts=time.time())
			self._clicks.append(event)
			return event

	def clicks_since(self, since: int = 0) -> list[ClickEvent]:
		"""Clicks with ``seq > since``, oldest first (the Tk app polls this)."""
		with self._lock:
			return [e for e in self._clicks if e.seq > since]

	def queue_reply(self, token: str, text: str) -> bool:
		"""Queue an operator reply for ``token``; True if the token is known."""
		text = (text or "").strip()
		if not text:
			return False
		with self._lock:
			if token not in self._by_token:
				return False
			self._replies.setdefault(token, []).append(text)
			self._changed.set()
			return True

	def take_replies(self, token: str) -> list[str]:
		"""Pop and return any pending operator replies for ``token``."""
		with self._lock:
			return self._replies.pop(token, [])

	def set_details(self, records: list[dict[str, str]]) -> None:
		"""Publish the broadcast match-details records (Tk "Show Details").

		Broadcast, not per-token: the match table is the same for every paired
		session, so it rides a single monotonically-increasing sequence rather
		than a per-client queue.  Each ``/events`` stream emits it on change.
		``records`` is a list of plain dicts (card/name/position/location/
		natural/interpretation/short_title) derived once in the Tk app.
		"""
		with self._lock:
			self._details = records
			self._details_seq += 1
			self._changed.set()

	def details_state(self) -> tuple[int, list]:
		"""Current ``(seq, records)`` of the broadcast details, for the SSE poll."""
		with self._lock:
			return self._details_seq, self._details

	def enqueue_click(self, x: int, y: int) -> None:
		"""Queue a browser card-click for the app's event loop.

		Does **not** touch the model: the Tk thread drains the queue via
		:meth:`take_clicks` and plays each click through ``click_card``, the
		same handler a local click uses -- so the face graphic is built and the
		canvas redraws no matter who clicked.  Returns as soon as the click is
		safe-kept; the browser's authoritative update arrives over SSE.
		"""
		with self._lock:
			self._pending_clicks.append((int(x), int(y)))

	def take_clicks(self) -> list[tuple[int, int]]:
		"""Drain and return queued browser clicks, oldest first (app thread)."""
		with self._lock:
			clicks = list(self._pending_clicks)
			self._pending_clicks.clear()
		return clicks

	def notify_changed(self) -> None:
		"""Signal that browser-visible state changed (see ``_changed``)."""
		self._changed.set()

	def wait_for_change(self, timeout: float) -> bool:
		"""Block until :meth:`notify_changed` fires or *timeout* seconds pass.

		Returns True if a change was signalled.  Consumes the signal, so every
		wake re-reads state; a missed notify is caught by the timeout, which is
		why callers pass a modest safety bound rather than waiting forever.
		"""
		hit = self._changed.wait(timeout)
		self._changed.clear()
		return hit


# --------------------------------------------------------------------------- #
# HTTP layer (Phase 1)
# --------------------------------------------------------------------------- #

#: Single-file board page.  One document drives the whole client flow:
#: pairing (no token yet) -> waiting (pending / session closed) -> board.
#: All explanatory text comes from ``card_defs`` served through ``/board`` —
#: nothing is hard-coded here, keeping i18n open (Q19).  Faces are pulled from
#: ``/card/<n>.png?rot=`` and the view live-refreshes off the ``/events`` SSE
#: stream (D10).  Clicking a card issues the single web mutation, ``POST /op``
#: rotate_ccw (D13), and only when the server reports this token may edit.
# Board page template lives in pasyans/web/board.html and is read fresh
# at serve time, so the HTML/JS can be edited without touching Python.
_WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def _load_board_html() -> str:
	"""Read the board page template from pasyans/web/board.html."""
	with open(os.path.join(_WEB_DIR, "board.html"), encoding="utf-8") as f:
		return f.read()


class RateLimiter:
	"""Sliding-window request-rate limiter keyed by an arbitrary string (E5).

	Thread-safe: a single shared instance guards every connection on a server. A
	given key may take up to ``max_requests`` hits within any rolling
	``window_seconds`` span; further hits are refused until older ones age out.
	Used to blunt a prankster flooding requests/reconnects while leaving normal
	interactive use untouched.
	"""

	def __init__(self, max_requests: int, window_seconds: float) -> None:
		self.max_requests = max_requests
		self.window_seconds = window_seconds
		self._hits: dict[str, deque[float]] = {}
		self._lock = threading.Lock()

	def allow(self, key: str, now: float | None = None) -> bool:
		"""Record a hit for ``key``; return ``True`` if it stays under the limit."""
		if self.max_requests <= 0:
			return False
		stamp = time.monotonic() if now is None else now
		with self._lock:
			hits = self._hits.setdefault(key, deque())
			cutoff = stamp - self.window_seconds
			while hits and hits[0] <= cutoff:
				hits.popleft()
			if len(hits) >= self.max_requests:
				return False
			hits.append(stamp)
			return True

	def reset(self) -> None:
		"""Forget all recorded hits (mainly for tests)."""
		with self._lock:
			self._hits.clear()


def _make_handler(
	store: PairingStore,
	model: BoardModel | None = None,
	card_defs: np.ndarray | None = None,
	card_png: Callable[[int, int], bytes | None] | None = None,
	slot_images: Mapping[tuple[int, int], Any] | None = None,
	card_size: int | None = None,
	back_assigner: BackAssigner | None = None,
	rate_limit_max: int = 60,
	rate_limit_window: float = 5.0,
) -> type[BaseHTTPRequestHandler]:
	"""Build a request-handler class bound to ``store`` (and the board model).

	Kept as a factory so the handler closes over the store/model without
	module-level globals, mirroring the model-extraction style used elsewhere.
	``model`` is the authoritative ``BoardModel``; ``card_defs`` is the optional
	``(DECK_SIZE, 7)`` definitions array (Title/Interp1-4/Short Title/Name)
	served verbatim so explanatory text is never hard-coded in HTML (Q19).
	"""

	limiter = RateLimiter(rate_limit_max, rate_limit_window)

	def _rate_exempt(path: str) -> bool:
		return path in ("/health", "/metrics") or path.startswith("/operator/")

	class Handler(BaseHTTPRequestHandler):
		# Silence the default stderr access log; the Tk app owns the console.
		def log_message(self, fmt: str, *args: object) -> None:
			return

		# -- helpers ---------------------------------------------------------- #
		def _is_local(self) -> bool:
			"""True when the peer is loopback (the operator boundary, D6)."""
			return self.client_address[0] in ("127.0.0.1", "::1")

		def _auth_reason(self, token: str | None) -> str:
			"""Why ``token`` is not usable, so the page can route correctly.

			``"pending"`` means an operator approval is still outstanding, so the
			waiting screen is the right place to be.  Every other value means the
			token will never become usable and the friend must pair again — a
			``"stale"`` token is one the store has no record of (the usual case
			after a server restart, when a browser still holds an old token),
			``"denied"`` and ``"blocked"`` are operator decisions.  Without this
			distinction all of those look like a bare 401 and the page waits
			forever on an approval that will never arrive.
			"""
			if store.is_blocked(self.client_address[0]):
				return "blocked"
			if not token:
				return "stale"
			client = store.get(token)
			if client is None:
				return "stale"
			return "denied" if client.status == DENIED else "pending"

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
			hdr_tok = self.headers.get("x-auth-token")
			if hdr_tok:
				return hdr_tok
			# Lazy import keeps the module import-time surface small.
			from urllib.parse import parse_qs, urlparse

			qs = parse_qs(urlparse(self.path).query)
			vals = qs.get("token")
			return vals[0] if vals else None

		def _send_sse(self, model: BoardModel) -> None:
			"""Stream the board over Server-Sent Events until the client drops.

			D10 primary push channel, event-driven: rather than polling a timer
			the watcher waits on the store's change signal, so a frame lands the
			moment the app finishes a change -- and, because the app signals only
			after compositing the card face, a pushed board never names a card
			whose PNG would 404.  The frame carries the full ``/board`` payload,
			so the browser renders without a follow-up GET.  The wait's timeout
			only bounds a missed notify.  Kept short-lived per request: the client
			reconnects (re-syncing via ``/board``), so a dropped socket unwinds on
			the next write.
			"""
			token = self._token() or ""
			self.send_response(200)
			self.send_header("content-type", "text/event-stream")
			self.send_header("cache-control", "no-cache")
			self.send_header("connection", "close")
			self.end_headers()
			# Reconnect after 1.5 s (LAN); the browser's EventSource default
			# is longer and we would rather re-sync quickly.
			self.wfile.write(b"retry: 1500\n\n")
			last = None
			last_dseq = 0
			try:
				while True:
					# E4: once this session ages past the TTL, notify and close so the
					# client re-pairs instead of streaming forever.
					if store.is_expired(token):
						self.wfile.write(b"event: session_expired\ndata: {}\n\n")
						self.wfile.flush()
						return
					version = model.version
					if version != last:
						last = version
						payload = _board_payload(
							model,
							card_defs,
							can_edit=store.can_edit(token),
							can_play=store.can_play(token),
							slot_images=slot_images,
							card_size=card_size,
						)
						self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
						self.wfile.flush()
					for text in store.take_replies(token):
						self.wfile.write(f"event: msg\ndata: {json.dumps({'text': text})}\n\n".encode())
						self.wfile.flush()
					dseq, drecs = store.details_state()
					if dseq != last_dseq:
						last_dseq = dseq
						self.wfile.write(f"event: details\ndata: {json.dumps({'matches': drecs})}\n\n".encode())
						self.wfile.flush()
					# Nothing to send: sleep on the change signal.  A notify
					# (the app finished a change) wakes us immediately; the
					# timeout only bounds a missed notify.
					store.wait_for_change(SSE_WAIT_SECONDS)
			except (BrokenPipeError, ConnectionResetError, OSError):
				# Client disconnected; end the stream quietly.
				return

		def _send_card_png(self, card_png: Callable[[int, int], bytes | None]) -> None:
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

		def _send_slot_png(self, slot_images: Mapping[tuple[int, int], Any] | None) -> None:
			"""Serve a custom slot background image (--slot-img-file).

			Path is ``/slot/<x>/<y>.png``.  The raw file bytes are sent as-is with
			a ``mimetypes``-derived content type; the browser scales to fit via CSS
			``object-fit``.  404 when that slot has no image or the file is gone.
			"""
			stem = self.path.split("?", 1)[0]
			_parts = stem.split("/")
			if len(_parts) < 4:
				self._send_json(400, {"error": "bad slot path"})
				return
			try:
				x = int(_parts[2])
				y = int(_parts[3].split(".", 1)[0])
			except ValueError:
				self._send_json(400, {"error": "bad slot coords"})
				return
			_img = (slot_images or {}).get((x, y))
			if _img is None:
				self._send_json(404, {"error": "no slot image"})
				return
			try:
				data = pathlib.Path(_img).read_bytes()
			except OSError:
				self._send_json(404, {"error": "slot image unreadable"})
				return
			ctype = mimetypes.guess_type(str(_img))[0] or "application/octet-stream"
			self.send_response(200)
			self.send_header("content-type", ctype)
			self.send_header("content-length", str(len(data)))
			self.send_header("cache-control", "public, max-age=86400")
			self.end_headers()
			self.wfile.write(data)

		def _send_back(self, back_assigner: BackAssigner) -> None:
			"""Serve a face-down slot's assigned GUI card-back (``/back/<x>/<y>``).

			Static/procedural assets render to PNG; animated GIFs stream their original
			bytes so the browser animates them natively. Chosen purely by (slot, seed).
			"""
			stem = self.path.split("?", 1)[0]
			_parts = stem.split("/")
			if len(_parts) < 4:
				self._send_json(400, {"error": "bad back path"})
				return
			try:
				x = int(_parts[2])
				y = int(_parts[3].split(".", 1)[0])
			except ValueError:
				self._send_json(400, {"error": "bad back coords"})
				return
			asset = back_assigner.assign(x, y)
			data = asset.raw if asset.raw is not None else asset.png_bytes()
			ctype = asset.mime if asset.raw is not None else "image/png"
			self.send_response(200)
			self.send_header("content-type", ctype)
			self.send_header("content-length", str(len(data)))
			self.send_header("cache-control", "public, max-age=86400")
			self.end_headers()
			self.wfile.write(data)

		def _send_favicon(self) -> None:
			"""Return ``pasyans/web/favicon.ico`` for any favicon request."""
			fav = os.path.join(_WEB_DIR, "favicon.ico")
			if not os.path.exists(fav):
				self.send_response(404)
				self.end_headers()
				return
			with open(fav, "rb") as fh:
				data = fh.read()
			self.send_response(200)
			self.send_header("content-type", "image/x-icon")
			self.send_header("content-length", str(len(data)))
			self.send_header("cache-control", "public, max-age=86400")
			self.end_headers()
			self.wfile.write(data)

		def _handle_op(self, model: BoardModel, data: dict) -> None:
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
			# The two rights are independent and chosen by the target cell's
			# state: an empty slot is a *play* (assign a card from the deck), an
			# occupied cell is an *edit* (turn the card already there).  Bounds
			# are validated above, so ``spread[x, y]`` is safe here.  Arrays are
			# shaped ``(grid_cols, grid_rows)`` -- index ``[x, y]`` like the model;
			# ``[y, x]`` reads the transposed cell and misclassifies the op.
			if model.spread[x, y] == UNSET_CARD:
				if not store.can_play(self._token()):
					self._send_json(403, {"error": "not permitted to play cards"})
					return
			elif not store.can_edit(self._token()):
				self._send_json(403, {"error": "not permitted to edit"})
				return
			store.record_click(self._token() or "", x, y)
			store.enqueue_click(x, y)
			self._send_json(200, {"ok": True, "queued": True})

		# -- routes ----------------------------------------------------------- #
		def do_GET(self) -> None:
			if store.is_blocked(self.client_address[0]):
				self.close_connection = True
				return
			path = self.path.split("?", 1)[0]
			# E5: per-token (per-IP when unauthenticated) sliding-window rate limit —
			# a cheap guard against a prankster flooding requests/reconnects. Health
			# checks and the localhost operator surface are exempt so monitoring and
			# the Tk operator poll never trip it.
			if not _rate_exempt(path):
				key = self._token() or self.client_address[0]
				if not limiter.allow(key):
					self._send_json(429, {"error": "rate limit exceeded"})
					return
			if path == "/health":
				uptime = time.monotonic() - self.server._start_time  # type: ignore[attr-defined]
				self._send_json(
					200,
					{"status": "ok", "version": __version__, "uptime_s": round(uptime, 1)},
				)
				return
			if path == "/metrics":
				# E8: Prometheus text exposition, localhost-only like every other
				# operator surface (D6 posture) -- a remote Prometheus needs an
				# explicit tunnel, which is a decision rather than a default.
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				st = store.stats(time.monotonic() - self.server._start_time)  # type: ignore[attr-defined]
				lines = [
					"# HELP pypasyans_up Server process is up.",
					"# TYPE pypasyans_up gauge",
					"pypasyans_up 1",
					"# HELP pypasyans_uptime_seconds Seconds since server start.",
					"# TYPE pypasyans_uptime_seconds gauge",
					f"pypasyans_uptime_seconds {st['uptime_seconds']:.1f}",
					"# HELP pypasyans_session_open Bridge session window is open.",
					"# TYPE pypasyans_session_open gauge",
					f"pypasyans_session_open {1 if st['session_open'] else 0}",
					"# HELP pypasyans_clients_approved Approved bridge clients.",
					"# TYPE pypasyans_clients_approved gauge",
					f"pypasyans_clients_approved {st['clients_approved']}",
					"# HELP pypasyans_clients_pending Clients awaiting approval.",
					"# TYPE pypasyans_clients_pending gauge",
					f"pypasyans_clients_pending {st['clients_pending']}",
					"# HELP pypasyans_pair_requests_total Pairing requests served.",
					"# TYPE pypasyans_pair_requests_total counter",
					f"pypasyans_pair_requests_total {st['pair_requests_total']}",
					"# HELP pypasyans_clicks_total Click events recorded.",
					"# TYPE pypasyans_clicks_total counter",
					f"pypasyans_clicks_total {st['clicks_total']}",
					"# HELP pypasyans_sse_connections Live SSE event streams.",
					"# TYPE pypasyans_sse_connections gauge",
					f"pypasyans_sse_connections {st['sse_connections']}",
					"# HELP pypasyans_blocked_ips IPs blocked by the rate limiter.",
					"# TYPE pypasyans_blocked_ips gauge",
					f"pypasyans_blocked_ips {st['blocked_ips']}",
				]
				data = ("\n".join(lines) + "\n").encode()
				self.send_response(200)
				self.send_header("Content-Type", "text/plain; version=0.0.4")
				self.send_header("Content-Length", str(len(data)))
				self.end_headers()
				self.wfile.write(data)
				return
			if path == "/":
				self._send_html(200, _load_board_html())
				return
			# Any favicon request gets the bundled icon, unconditionally and
			# unauthenticated: browsers ask for it before pairing/session opens.
			if path.endswith("/favicon.ico"):
				self._send_favicon()
				return
			if path == "/operator/pending":
				# Localhost-only operator surface (D6).
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				pending = [{"id": c.token, "name": c.name, "ip": c.ip} for c in store.pending()]
				self._send_json(200, {"pending": pending})
				return
			if path == "/operator/clicks":
				# Localhost-only operator surface (D6).  The Tk app polls this to
				# see which friend turned which card, then answers via POST
				# /operator/reply.  ``since`` is the caller's cursor so repeated
				# polls return only what is new and never repeat a line.
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				# Lazy import keeps the module import-time surface small (same
				# convention as ``_token``).
				from urllib.parse import parse_qs, urlparse

				qs = parse_qs(urlparse(self.path).query)
				try:
					since = int(qs.get("since", ["0"])[0])
				except ValueError:
					since = 0
				events = store.clicks_since(since)
				self._send_json(
					200,
					{
						"clicks": [{"seq": e.seq, "name": e.name, "x": e.x, "y": e.y, "ts": e.ts} for e in events],
						"last": events[-1].seq if events else since,
					},
				)
				return
			# Phase 2 data routes (GET /board, GET /events).  The operator session
			# gate is the master door: while closed, NO friend sees anything — not
			# even whether they are approved — so it is checked BEFORE approval.
			if path == "/board":
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not store.is_approved(self._token()):
					# ``reason`` is what lets the page tell "the operator still
					# has to approve you" from "this token will never work".
					# Without it both are a bare 401 and a dead token sits on the
					# waiting screen forever.
					self._send_json(
						401,
						{"error": "not paired/approved", "reason": self._auth_reason(self._token())},
					)
					return
				if model is None:
					self._send_json(503, {"error": "no board attached"})
					return
				self._send_json(
					200,
					_board_payload(
						model, card_defs, can_edit=store.can_edit(self._token()), can_play=store.can_play(self._token()), slot_images=slot_images, card_size=card_size
					),
				)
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
				store._sse_connections += 1
				try:
					self._send_sse(model)
				finally:
					store._sse_connections -= 1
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
			if path.startswith("/slot/"):
				# Custom slot background image (--slot-img-file).  Gated like the
				# board: open session + approved token (read-only friends may view
				# slot art too).  The raw file bytes are served as-is; the browser
				# scales to fit via CSS ``object-fit``.
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not store.is_approved(self._token()):
					self._send_json(401, {"error": "not paired/approved"})
					return
				self._send_slot_png(slot_images)
				return
			if path.startswith("/back/"):
				# Face-down = unassigned slot: serve its randomly-assigned GUI card-back.
				# Decoupled from cards/images; needs an open, approved session (like /slot).
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not store.is_approved(self._token()):
					self._send_json(401, {"error": "not paired/approved"})
					return
				if back_assigner is None:
					self._send_json(503, {"error": "no back provider attached"})
					return
				self._send_back(back_assigner)
				return
			self._send_json(404, {"error": "not found"})

		def do_POST(self) -> None:
			if store.is_blocked(self.client_address[0]):
				self.close_connection = True
				return
			path = self.path.split("?", 1)[0]
			# E5: same per-token/per-IP rate limit as GET (see do_GET).
			if not _rate_exempt(path):
				key = self._token() or self.client_address[0]
				if not limiter.allow(key):
					self._send_json(429, {"error": "rate limit exceeded"})
					return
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
				appr = store.approve(token, allow_edits=bool(data.get("allow_edits")), allow_play=bool(data.get("allow_play")))
				if appr is None:
					self._send_json(404, {"error": "unknown token"})
					return
				self._send_json(200, {"id": appr.token, "status": appr.status, "allow_edits": appr.allow_edits, "allow_play": appr.allow_play})
				return
			if path == "/operator/reply":
				# Operator's answer to a friend's click.  Localhost-only (D6); the
				# text is queued on the store and pushed to that one appr over
				# its existing SSE stream as ``event: msg`` — no new connection,
				# and no reply ever reaches a different friend.
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				data = self._read_json()
				token = str(data.get("id") or "")
				if not store.queue_reply(token, str(data.get("text") or "")):
					# Unknown token, or blank text (nothing worth delivering).
					self._send_json(404, {"error": "unknown token or empty reply"})
					return
				self._send_json(200, {"queued": True})
				return
			if path == "/operator/deny":
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				data = self._read_json()
				token = str(data.get("id") or "")
				den = store.deny(token)
				if den is None:
					self._send_json(404, {"error": "unknown token"})
					return
				self._send_json(200, {"id": den.token, "status": den.status})
				return
			if path == "/operator/block":
				if not self._is_local():
					self._send_json(403, {"error": "operator route is localhost-only"})
					return
				data = self._read_json()
				token = str(data.get("id") or "")
				blk = store.block(token)
				if blk is None:
					self._send_json(404, {"error": "unknown token"})
					return
				self._send_json(200, {"id": blk.token, "status": blk.status, "blocked": True})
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
				# Phase 3: the only web mutation (D13) — turn a card or play into
				# an empty slot.  Session gate first: while closed, no friend
				# mutates anything.
				if not store.is_open():
					self._send_json(423, {"error": "session closed"})
					return
				if not (store.can_edit(self._token()) or store.can_play(self._token())):
					# Covers "not approved" and "approved read-only" (neither
					# privilege).  The specific right needed is decided per-cell
					# in ``_handle_op`` (empty slot -> play, occupied -> edit).
					self._send_json(403, {"error": "not permitted"})
					return
				if model is None:
					self._send_json(503, {"error": "no board attached"})
					return
				data = self._read_json()
				self._handle_op(model, data)
				return
			self._send_json(404, {"error": "not found"})

	return Handler


def _board_payload(
	model: BoardModel,
	card_defs: np.ndarray | None,
	can_edit: bool = False,
	can_play: bool = False,
	slot_images: Mapping[tuple[int, int], Any] | None = None,
	card_size: int | None = None,
) -> dict:
	"""Build the ``GET /board`` JSON body from the model + optional card defs.

	Board cells come straight from ``model.board_dict()`` (the single authority).
	``card_defs`` is passed through verbatim as ``card_defs`` (name / short title
	/ interpretations) so explanatory text is never hard-coded in HTML — keeps
	i18n open (Q19): translating later means translating the card-list CSV, not
	the page.  ``version`` is included so a client can reconcile against the SSE
	stream (D10).  Each cell that has a custom background image (from
	``--slot-img-file``) is flagged ``img: true`` so the view fetches
	``/slot/<x>/<y>.png`` for it.
	"""
	payload = {"version": model.version, "can_edit": bool(can_edit), "can_play": bool(can_play), **model.board_dict()}
	# The Tk app renders each card as a square ``card_size`` px; the page sizes
	# its slots from this so the two views match (defect 1).  ``None`` when the
	# server was started without a model, in which case the page falls back to
	# its own default.
	if card_size is not None:
		payload["card_size"] = int(card_size)
	# The card *face* is served by ``GET /image?card=<n>`` and is available for
	# any cell that holds a card. Flag ``img`` whenever a number is present so
	# the browser requests the face; the ``/image`` route 404s until the Tk app
	# has built that face, and the browser retries on the next SSE tick -- so
	# the image appears in the browser shortly after the Tk app renders it.
	# (``slot`` is the per-cell picture the browser shows instead of a card-back:
	# either the ``--slot-img-file`` override or the bundled art marking a VOID
	# cell -- both arrive pre-resolved in ``slot_images``, exactly as the Tk app
	# sees them.  The URL must match what ``GET /slot/<x>/<y>`` actually parses.)
	for cell in payload["board"]:
		if cell["card"] is not None:
			cell["img"] = True
		if slot_images and (cell["x"], cell["y"]) in slot_images:
			cell["slot"] = f"/slot/{cell['x']}/{cell['y']}"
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


def start_server(
	store: PairingStore,
	port: int,
	host: str = "0.0.0.0",
	model: BoardModel | None = None,
	card_defs: np.ndarray | None = None,
	card_png: Callable[[int, int], bytes | None] | None = None,
	slot_images: Mapping[tuple[int, int], Any] | None = None,
	card_size: int | None = None,
	back_assigner: BackAssigner | None = None,
	rate_limit_max: int = 60,
	rate_limit_window: float = 5.0,
) -> ThreadingHTTPServer:
	"""Start a ``ThreadingHTTPServer`` on ``host:port`` and return it.

	The caller owns the returned server and must call ``shutdown()`` /
	``server_close()`` on teardown.  Binding is **``0.0.0.0`` by default** so
	friends on the LAN can reach the board; the server is started only when
	``--port`` is supplied (D12).  Bearer tokens travel in cleartext with no TLS,
	so this is trusted-LAN only (see the walled-garden note above).  ``model``
	(the authoritative ``BoardModel``) and the optional ``card_defs`` array enable
	the Phase 2 ``/board`` + ``/events`` and Phase 3 ``/op`` routes.
	"""
	httpd = ThreadingHTTPServer(
		(host, port),
		_make_handler(
			store, model, card_defs, card_png, slot_images, card_size=card_size, back_assigner=back_assigner, rate_limit_max=rate_limit_max, rate_limit_window=rate_limit_window
		),
	)
	httpd._start_time = time.monotonic()  # type: ignore[attr-defined]
	httpd.daemon_threads = True
	thread = threading.Thread(target=httpd.serve_forever, daemon=True)
	thread.start()
	httpd._pasyans_thread = thread  # type: ignore[attr-defined]  # keep a handle so it is not GC'd
	return httpd
