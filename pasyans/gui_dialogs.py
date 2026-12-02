"""
pasyans.gui_dialogs -- Tk dialog windows extracted from ``pasyans4.py``.

Phase 4 module extraction.  These are self-contained Tk ``Toplevel`` dialogs that
take the widgets/state they need (the root window, the pairing store, the live
web server) as **parameters** rather than reading the app's module globals.  The
dependency direction stays one-way: this module imports Tkinter and the package's
colour constants, but never ``pasyans4``.

Security note (Walled Garden): the pairing dialog exposes operator approve/deny
controls for the web bridge, which assumes a trusted loopback/LAN operator network
(no TLS / rate-limiting).  Keep the app on a trusted network.
"""

from __future__ import annotations

import socket
import tkinter as tk
from collections.abc import Sequence
from datetime import datetime
from tkinter import ttk
from typing import TYPE_CHECKING, Any

from pasyans.deck import CLR_SURFACE, CLR_TEXT

if TYPE_CHECKING:
	from pasyans.webserver import ClickEvent, Client, PairingStore


def copy_share_link(win: tk.Toplevel, web_server: Any) -> None:
	"""Copy the LAN share link (http://<host>.local:<port>) to the clipboard.

	The port is read from the live server so it stays correct even when the
	operator passed --port 0 (an OS-assigned port). Falls back to a no-op
	message if the web bridge is somehow not running.
	"""
	if web_server is None:
		return
	port = web_server.server_address[1]
	# gethostname() on macOS already returns the mDNS name ("Woody.local"), so
	# strip a trailing ".local" before appending it -- otherwise we emit
	# "Woody.local.local".
	_host = socket.gethostname()
	if _host.endswith(".local"):
		_host = _host[: -len(".local")]
	link = f"http://{_host}.local:{port}"
	win.clipboard_clear()
	win.clipboard_append(link)


def format_time(ts: float) -> str:
	"""Format a wall-clock timestamp as ``HH:MM:SS``.

	Shared by the Recent-clicks feed and the client list.  Pure (no Tk), so it is
	unit-testable without a display.
	"""
	return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def format_click_line(event: ClickEvent) -> str:
	"""Render one browser card-turn as a single Recent-clicks feed line.

	Uses the event's wall-clock ``ts`` (not the monotonic ``seq`` counter) for the
	time.  Pure (no Tk), so the feed's formatting is unit-testable headlessly.
	"""
	return f"{format_time(event.ts)}  {event.name}  turned ({event.x},{event.y})"


def next_reply_target(events: Sequence[ClickEvent]) -> tuple[str, str] | None:
	"""Return ``(token, name)`` of whoever turned a card most recently.

	The operator's reply is retargeted to the newest clicker on each poll; returns
	``None`` when there are no events (nothing to retarget to).  Pure, so the
	targeting rule is testable without a display.
	"""
	if not events:
		return None
	last = events[-1]
	return last.token, last.name


def open_pairing_dialog(root: tk.Tk, store: PairingStore, web_server: Any) -> None:
	"""Operator approval window (D6): approve/deny pending web friends.

	Only reachable when the web bridge is running (``store`` is set).
	Lists each pending client (name, IP, first-seen) with an **Allow edits**
	checkbox and Approve / Deny / Block buttons.  Unchecking "Allow edits" approves the
	friend read-only — they can watch the board over SSE but cannot turn cards
	(``POST /op``).  The list auto-refreshes on a timer while the window is open.
	"""
	if store is None:
		return

	win = tk.Toplevel(root)
	win.title("Web friends — pending approval")
	win.geometry("460x360")
	win.transient(root)

	header = ttk.Label(win, text="Pending requests", style="TLabel")
	header.pack(anchor="w", padx=8, pady=(8, 2))

	copy_btn = ttk.Button(win, text="Copy share link", command=lambda: copy_share_link(win, web_server))
	copy_btn.pack(anchor="w", padx=8, pady=(0, 4))

	list_frame = ttk.Frame(win)
	list_frame.pack(fill="both", expand=True, padx=8, pady=4)

	# ------------------------------------------------------------------ #
	# Browser click feed.  Friends turning cards over ``POST /op`` are
	# recorded on the store; the operator sees them here and answers with
	# a short reply, which is pushed back to that one friend over its
	# existing SSE stream (no second connection, no reply broadcast).
	# ------------------------------------------------------------------ #
	ttk.Label(win, text="Recent clicks", style="TLabel").pack(anchor="w", padx=8, pady=(6, 2))

	clicks_box = tk.Text(
		win,
		height=6,
		state="disabled",
		wrap="none",
		bg=CLR_SURFACE,
		fg=CLR_TEXT,
		relief="flat",
	)
	clicks_box.pack(fill="both", padx=8, pady=(0, 4))

	reply_row = ttk.Frame(win)
	reply_row.pack(fill="x", padx=8, pady=(0, 8))
	reply_var = tk.StringVar(master=win)
	reply_to = ttk.Label(reply_row, text="Reply to: —", style="TLabel")
	reply_to.pack(side="top", anchor="w")
	entry_row = ttk.Frame(reply_row)
	entry_row.pack(fill="x")
	ttk.Entry(entry_row, textvariable=reply_var).pack(side="left", expand=True, fill="x", padx=(0, 6))

	#: Who the reply targets: whoever turned a card most recently.  Held in a
	#: list because _poll_clicks rebinds it (plain assignment would be local).
	_last = [None, ""]
	#: Click cursor, so each poll shows only what is new and never repeats.
	_cursor = [0]

	#: "Allow edits" state, keyed by token, so a refresh rebuild keeps the
	#: operator's click.  ``_refresh`` destroys and recreates every row on a
	#: 2s tick; a fresh ``BooleanVar`` per row reset the checkbox out from
	#: under the operator before they could hit Approve.
	edit_vars: dict[str, tk.BooleanVar] = {}
	#: "Play Cards" state, keyed by token (same refresh-persistence reason as
	#: ``edit_vars``).  Independent of edits: a friend may be granted one only.
	play_vars: dict[str, tk.BooleanVar] = {}

	def _refresh() -> None:
		for child in list_frame.winfo_children():
			child.destroy()
		pending = store.pending()
		if not pending:
			ttk.Label(list_frame, text="(no pending requests)", style="TLabel").pack(anchor="w", pady=6)
		for client in pending:
			row = ttk.Frame(list_frame)
			row.pack(fill="x", pady=3)
			label = f"{client.name}  ·  {client.ip}  ·  {format_time(client.first_seen)}"
			ttk.Label(row, text=label, style="TLabel").pack(side="left", expand=True, anchor="w")
			allow = edit_vars.get(client.token)
			if allow is None:
				allow = tk.BooleanVar(master=win, value=False)
				edit_vars[client.token] = allow
			ttk.Checkbutton(row, text="Allow edits", variable=allow).pack(side="left", padx=6)
			play = play_vars.get(client.token)
			if play is None:
				play = tk.BooleanVar(master=win, value=False)
				play_vars[client.token] = play
			ttk.Checkbutton(row, text="Play Cards", variable=play).pack(side="left", padx=6)

			def _approve(c: Client = client, a: tk.BooleanVar = allow, p: tk.BooleanVar = play) -> None:
				store.approve(c.token, allow_edits=a.get(), allow_play=p.get())
				# Approving from the operator's window also opens the session gate.
				# Without this, approved peers still get 423 ("Board is closed")
				# until a separate localhost /operator/open call, which the Tk app
				# never makes -- so approval alone appeared to do nothing.
				store.open_session()
				_refresh()

			def _deny(c: Client = client) -> None:
				store.deny(c.token)
				_refresh()

			def _block(c: Client = client) -> None:
				store.block(c.token)
				_refresh()

			ttk.Button(row, text="Approve", command=_approve, style="Gold.TButton").pack(side="left", padx=2)
			ttk.Button(row, text="Deny", command=_deny, style="Danger.TButton").pack(side="left", padx=2)
			ttk.Button(row, text="Block", command=_block, style="Danger.TButton").pack(side="left", padx=2)

	def _send_reply() -> None:
		"""Push the operator's answer to whoever turned a card last."""
		token, _name = _last
		text = reply_var.get().strip()
		if not token or not text:
			return
		if store.queue_reply(token, text):
			reply_var.set("")
			reply_to.config(text="Reply sent to " + (_name or "friend"))

	ttk.Button(entry_row, text="Reply", command=_send_reply).pack(side="right")

	#: Click lines kept on screen.  The store holds more (``_CLICK_LOG_MAX``);
	#: this only bounds the Text widget so a long session cannot grow it.
	_CLICK_VIEW_MAX = 200

	def _poll_clicks() -> None:
		"""Append clicks newer than our cursor and retarget the reply box.

		Polled from ``_tick`` on the same interval as the pending list, matching
		this window's existing poll convention (Tk widgets are only ever touched
		from the Tk thread, never from a web handler thread).
		"""
		events = store.clicks_since(_cursor[0])
		if not events:
			return
		clicks_box.configure(state="normal")
		for e in events:
			clicks_box.insert("end", format_click_line(e) + "\n")
		lines = int(clicks_box.index("end-1c").split(".")[0])
		if lines > _CLICK_VIEW_MAX:
			clicks_box.delete("1.0", f"{lines - _CLICK_VIEW_MAX}.0")
		clicks_box.see("end")
		clicks_box.configure(state="disabled")
		# Reply targets whoever acted most recently; held in a list because
		# _send_reply reads it at click time.
		target = next_reply_target(events)
		if target is not None:
			_last[0], _last[1] = target
			reply_to.config(text="Reply to: " + target[1])
		_cursor[0] = events[-1].seq

	# Rebuild the list periodically while the window lives.
	def _tick() -> None:
		if not win.winfo_exists():
			return
		_refresh()
		_poll_clicks()
		win.after(2000, _tick)

	_refresh()
	_poll_clicks()
	win.after(2000, _tick)
