"""Tk-thread application controller — the event-pump loop extracted from ``pasyans4``.

The front-end used to own three interleaved concerns inside its Tk ``after`` callback:
moving queued browser clicks onto the bus, draining and applying commands, and noticing
out-of-band model changes made by another device. :class:`AppController` owns all three as
one explicit, ordered step so the loop can be driven (and asserted against) without a GUI,
while every *rendering* side effect stays injected in the front-end.

Ordering within :meth:`AppController.step` matters and is the contract the refactor relies
on: publish inbound remote clicks first, then drain-and-apply the whole queue FIFO, then
reconcile. Applying before publishing would let a browser click skip past an operator reply
that was already queued ahead of it.

The remote-change check is version-guarded (:attr:`last_version`). The model bumps
``version`` on every mutation, including ones made by this very thread, so without the guard
the local player's own click would trigger a redundant full-grid repaint. Front-end paint
sites call :meth:`stamp_version` to record "Tk has accounted for state up to here".
"""

from __future__ import annotations

import argparse
import json
import logging
import pathlib
import random
import sys
import threading
import time
import tkinter as tk
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from tkinter import ttk
from typing import Any, NamedTuple, Protocol

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from pasyans.backs import (
	BackAsset,
	BackAssigner,
	build_back_assigner,
	frame_index_at,
	next_frame_delay_ms,
	total_duration_ms,
)
from pasyans.cli import (
	default_void_slot_images,
	resolve_back_mode,
	resolve_slot_images,
	resolve_void_pairs,
)
from pasyans.deck import (
	CLR_BG,
	CLR_BORDER,
	CLR_GOLD,
	CLR_MUTED,
	CLR_SURFACE,
	CLR_TEXT,
	DECK_SIZE,
	DEFAULT_GRID_COLS,
	DEFAULT_GRID_ROWS,
	GRID_SIZE,
	WedgeCompositor,
)
from pasyans.events import EventBus, RemoteClick
from pasyans.faces import FaceStore, FaceWorker
from pasyans.gui_data import find_defs_csv, load_card_defs, load_or_generate_card_list
from pasyans.imageio import require_readable
from pasyans.model import BoardModel, rotation_angle
from pasyans.pump import ClickSink, ClickSource, ResetSink, dispatch
from pasyans.resources import bundled_sources_dir
from pasyans.webserver import PairingStore, start_server
from pasyans.webview import make_card_png_provider

logger = logging.getLogger(__name__)

#: Zero-argument rendering hook owned by the front-end (repaint borders, refresh status).
PaintFn = Callable[[], None]

#: A widget command: takes nothing, returns nothing.
CommandFn = Callable[[], None]


class PumpResult(NamedTuple):
	"""What one :meth:`AppController.step` did, for logging and for tests.

	``applied`` counts commands taken off the bus; ``repainted`` is whether the
	version-guarded reconciliation ran, i.e. whether an out-of-band change was noticed.
	"""

	applied: int
	repainted: bool


class AppController:
	"""Owns one Tk-thread pump pass over the bus and the model.

	Args:
		model: The board whose ``version`` drives remote reconciliation.
		bus: The single event bus every input funnels through.
		click_sink: Applies one board click at ``(x, y)`` — production wires this to the
			canvas helper that also repaints, so the controller never touches Tk itself.
		reset_sink: Starts a fresh deal.
		repaint_fn: Brings the view up to date with the model after an out-of-band change. Injected
			as *one* hook rather than separate border/status callbacks because the front-end's repaint
			is a single ordered pass (regenerate any missing card face, redraw each cell, refresh
			counts); splitting it here would invite callers to reorder work that must stay together.
		pairing_store: Safe-keep for browser clicks, or ``None`` when the web bridge is
			off. Kept optional so a headless run has nothing to publish.
	"""

	def __init__(
		self,
		model: BoardModel,
		bus: EventBus,
		*,
		click_sink: ClickSink,
		reset_sink: ResetSink,
		repaint_fn: PaintFn,
		pairing_store: ClickSource | None = None,
	) -> None:
		self._model = model
		self._bus = bus
		self._click_sink = click_sink
		self._reset_sink = reset_sink
		self._repaint_fn = repaint_fn
		self._pairing_store = pairing_store
		#: Model version last acknowledged as painted by the Tk thread. Seeded to the
		#: current value so construction alone never looks like a remote change.
		self.last_version = model.version

	@property
	def model(self) -> BoardModel:
		"""The board this controller pumps."""
		return self._model

	def stamp_version(self) -> None:
		"""Record that Tk has just painted the current model state.

		Called by front-end mutators (a card reveal, a reset) so the next
		:meth:`reconcile_remote` skips its own work. Without it every local action would
		look like an out-of-band change and repaint the whole grid.
		"""
		self.last_version = self._model.version

	def publish_queued_remote_clicks(self) -> int:
		"""Move browser clicks from the pairing store onto the bus; return how many.

		Browser clicks are inherently asynchronous, so they enter the queue as
		:class:`~pasyans.events.RemoteClick` commands here — on the Tk thread, since this
		loop owns the store's queue — and the dispatcher applies them like any other
		command. Returns early when there is no web bridge.
		"""
		if self._pairing_store is None:
			return 0
		published = 0
		for x, y in self._pairing_store.take_clicks():
			self._bus.publish(RemoteClick(token="", x=x, y=y))
			published += 1
		return published

	def reconcile_remote(self) -> bool:
		"""Repaint if the model changed by something other than this thread.

		Returns whether a repaint happened. The normal push path is the pairing store's
		change signal reaching the SSE stream; this is the safety net for a missed notify,
		which is why it is cheap enough to run on the fast click cadence.
		"""
		if self._model.version == self.last_version:
			return False
		logger.debug("remote change detected: v%s -> v%s", self.last_version, self._model.version)
		self._repaint_fn()
		self.stamp_version()
		return True

	def step(self) -> PumpResult:
		"""Run one pump pass: publish inbound clicks, apply the queue, reconcile.

		Returns the counts for this pass. Never raises on a bad command — the sinks own
		their own error handling, since a dropped frame must not kill the loop.
		"""
		self.publish_queued_remote_clicks()
		applied = dispatch(self._bus, click=self._click_sink, reset=self._reset_sink)
		repainted = self.reconcile_remote()
		return PumpResult(applied=applied, repainted=repainted)


# ---------------------------------------------------------------------------
# Window shell construction
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class UiShell:
	"""The window furniture built by :func:`build_shell`.

	Returned as a bundle rather than written into module globals: ``pasyans4`` still keeps
	its callbacks bound to bare names, so ``run()`` unpacks this once at startup and every
	widget stays where the callbacks expect it.
	"""

	root: tk.Tk
	container: ttk.Frame
	canvas: tk.Canvas
	content_frame: ttk.Frame
	x_scrollbar: ttk.Scrollbar
	y_scrollbar: ttk.Scrollbar
	header_frm: tk.Frame
	seed_var: tk.StringVar


def build_shell(on_close: CommandFn | None = None) -> UiShell:
	"""Create the root window, theme, header and scrolling canvas.

	Everything here is static furniture: no model, no deck, no callbacks. It is the part of
	``main()`` that can move out without dragging front-end state along, which is why it goes
	first. The card grid and control bar stay behind until their own increment.

	*on_close*, when given, becomes the window manager close action. The entry point supplies
	it rather than wiring the protocol itself so that closing always means the same thing as
	the Quit button -- without it the WM simply tears Tk down and skips saving.
	"""
	root = tk.Tk()
	root.title("PyPasyans — Pasyans Divination Deck")
	root.geometry("1550x1650")
	root.configure(bg=CLR_BG)
	root.resizable(True, True)

	# ---------------------------------------------------------------------------
	# ttk style sheet  (dark mystical theme throughout all ttk widgets)
	# ---------------------------------------------------------------------------
	_style = ttk.Style(root)
	_style.theme_use("clam")  # 'clam' gives the most predictable canvas for re-styling

	_style.configure(
		".",
		background=CLR_BG,
		foreground=CLR_TEXT,
		bordercolor=CLR_BORDER,
		troughcolor=CLR_SURFACE,
		selectbackground=CLR_GOLD,
		selectforeground=CLR_BG,
		font=("Georgia", 14),
	)
	_style.configure("TFrame", background=CLR_BG)
	_style.configure("TLabel", background=CLR_BG, foreground=CLR_TEXT, font=("Georgia", 14))
	_style.configure(
		"Status.TLabel",
		background=CLR_SURFACE,
		foreground=CLR_MUTED,
		font=("Courier", 9),
		padding=(6, 2),
	)
	_style.configure(
		"Title.TLabel",
		background=CLR_BG,
		foreground=CLR_GOLD,
		font=("Georgia", 14, "bold"),
		padding=(0, 4),
	)
	_style.configure("Seed.TLabel", background=CLR_BG, foreground=CLR_MUTED, font=("Courier", 9))

	_style.configure(
		"Gold.TButton",
		background=CLR_SURFACE,
		foreground=CLR_GOLD,
		bordercolor=CLR_GOLD,
		relief="flat",
		padding=(10, 5),
		font=("Georgia", 14),
	)
	_style.map(
		"Gold.TButton",
		background=[("active", CLR_GOLD), ("pressed", CLR_BORDER)],
		foreground=[("active", CLR_BG), ("pressed", CLR_TEXT)],
	)

	_style.configure(
		"Danger.TButton",
		background=CLR_SURFACE,
		foreground="#c0504a",
		bordercolor="#c0504a",
		relief="flat",
		padding=(10, 5),
		font=("Georgia", 14),
	)
	_style.map(
		"Danger.TButton",
		background=[("active", "#c0504a"), ("pressed", CLR_BORDER)],
		foreground=[("active", CLR_BG), ("pressed", CLR_TEXT)],
	)

	_style.configure(
		"TProgressbar",
		background=CLR_GOLD,
		troughcolor=CLR_SURFACE,
		bordercolor=CLR_BORDER,
		thickness=4,
	)

	_style.configure("TSeparator", background=CLR_BORDER)

	# ---------------------------------------------------------------------------
	# Header bar
	# ---------------------------------------------------------------------------
	header_frm = tk.Frame(root, bg=CLR_BG, bd=0)
	header_frm.pack(fill=tk.X, side=tk.TOP, padx=12, pady=(8, 0))

	tk.Label(
		header_frm,
		text="✦  P Y P A S Y A N S  ✦",
		bg=CLR_BG,
		fg=CLR_GOLD,
		font=("Georgia", 15, "bold"),
	).pack(side=tk.LEFT)

	#: StringVar shown in the header — updated each time the RNG is re-seeded so
	#: the player can see that their timing is influencing the reading.
	_seed_var = tk.StringVar(value="seed: —")
	tk.Label(
		header_frm,
		textvariable=_seed_var,
		bg=CLR_BG,
		fg=CLR_MUTED,
		font=("Courier", 9),
	).pack(side=tk.RIGHT, padx=8)

	# Thin gold rule under the header
	tk.Frame(root, bg=CLR_GOLD, height=1).pack(fill=tk.X, side=tk.TOP, padx=0, pady=(4, 0))

	# ---------------------------------------------------------------------------
	# Scrollable card canvas
	# ---------------------------------------------------------------------------
	container = ttk.Frame(root, padding=0)
	container.pack(fill=tk.BOTH, expand=1)

	sec = tk.Frame(container, bg=CLR_BG)
	sec.pack(fill=tk.X, side=tk.BOTTOM)

	canvas = tk.Canvas(container, bg=CLR_BG, highlightthickness=0)
	canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=1)

	x_scrollbar = ttk.Scrollbar(sec, orient=tk.HORIZONTAL, command=canvas.xview)
	x_scrollbar.pack(side=tk.BOTTOM, fill=tk.X)

	y_scrollbar = ttk.Scrollbar(container, orient=tk.VERTICAL, command=canvas.yview)
	y_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

	canvas.configure(xscrollcommand=x_scrollbar.set, yscrollcommand=y_scrollbar.set)
	canvas.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))

	# ``frm`` is the inner frame holding the card grid and controls.
	# Embedded into the canvas via ``create_window`` at the bottom of this file.
	frm = ttk.Frame(canvas, padding=6)

	frm.grid()
	if on_close is not None:
		root.protocol("WM_DELETE_WINDOW", on_close)

	return UiShell(
		root=root,
		container=container,
		canvas=canvas,
		content_frame=frm,
		x_scrollbar=x_scrollbar,
		y_scrollbar=y_scrollbar,
		header_frm=header_frm,
		seed_var=_seed_var,
	)


#: Starts an HTTP server and returns it.  A parameter rather than a direct call so tests can
#: wire a bridge without binding a port.
ServerLauncher = Callable[..., Any]


@dataclass(frozen=True)
class Bridge:
	"""The web layer built by :func:`start_bridge`.

	Replaces four module globals in the front-end -- server, pairing store, event bus,
	controller -- which only ever made sense installed together, in this construction order.
	Holding them as one value means there is no window where the buttons are enabled but the
	store behind them is not yet built.
	"""

	server: Any
	pairing_store: PairingStore
	bus: EventBus
	controller: AppController


def start_bridge(
	model: BoardModel,
	*,
	port: int,
	session_ttl: float,
	card_defs: np.ndarray | None,
	card_png: Callable[[int, int], bytes | None] | None,
	slot_images: Mapping[tuple[int, int], Any] | None,
	card_size: int,
	back_assigner: BackAssigner | None,
	click_sink: ClickSink,
	reset_sink: ResetSink,
	repaint_fn: PaintFn,
	launch: ServerLauncher = start_server,
) -> Bridge:
	"""Start the phone-pairing layer and hand it a controller of its own.

	Order matters and is the whole point of keeping it in one place: the store exists before
	the server because the server is handed it, and the controller comes last because it drains
	clicks that the server's handler queues into that same store.  ``launch`` defaults to the
	real server; passing something else lets tests exercise the wiring without a socket.
	"""
	store = PairingStore(session_ttl=session_ttl)
	server = launch(store, port, model=model, card_defs=card_defs, card_png=card_png, slot_images=slot_images, card_size=card_size, back_assigner=back_assigner)
	bus = EventBus()
	controller = AppController(model, bus, click_sink=click_sink, reset_sink=reset_sink, repaint_fn=repaint_fn, pairing_store=store)
	return Bridge(server=server, pairing_store=store, bus=bus, controller=controller)


def enable_web_bridge(
	args: argparse.Namespace,
	*,
	model: BoardModel,
	faces: FaceStore,
	card_defs: np.ndarray | None,
	slot_images: Mapping[tuple[int, int], Any] | None,
	card_size: int,
	back_assigner: BackAssigner | None,
	click_sink: ClickSink,
	reset_sink: ResetSink,
	repaint_fn: PaintFn,
	launch: ServerLauncher = start_server,
) -> Bridge | None:
	"""Start the phone-pairing layer if ``--port`` names one, otherwise return ``None``.

	The flag test belongs here rather than at the call site: "no port, no web layer" is the bridge's
	contract, and everything downstream -- publishing clicks, enabling the pairing button, arming the
	event pump -- only has to check for ``None`` instead of knowing how a server gets built.  *faces*
	is taken rather than a PNG provider because serving a face means reading the same store the Tk
	view paints from, and that coupling should be stated once.
	"""
	if args.port is None:
		return None
	return start_bridge(
		model,
		port=args.port,
		session_ttl=args.session_ttl,
		card_defs=card_defs,
		card_png=make_card_png_provider(faces),
		slot_images=slot_images,
		card_size=card_size,
		back_assigner=back_assigner,
		click_sink=click_sink,
		reset_sink=reset_sink,
		repaint_fn=repaint_fn,
		launch=launch,
	)


def _no_op() -> None:
	"""Stand-in for a disabled button's command, which the user can never reach."""


@dataclass(frozen=True)
class BodyCallbacks:
	"""What the body widgets do when used — all logic stays in ``pasyans4``.

	``details`` and ``friends`` are :data:`None` when the feature they drive is
	unavailable (no definitions CSV, no web bridge); the button is still built,
	but disabled, exactly as before.
	"""

	click: Callable[[int, int], None]
	reset: CommandFn
	zero: CommandFn
	matches: CommandFn
	details: CommandFn | None
	save: CommandFn
	open_session: CommandFn
	friends: CommandFn | None
	quit: CommandFn


@dataclass(frozen=True)
class GuiState:
	"""Board-side state shared by the callbacks wired in ``run()``.

	Built once right after the board exists and passed explicitly to every
	callback that touches it, replacing the module globals those callbacks used
	to reach into (docs/PLAN-modular-event-loop-refactor.md section 14.3).
	Frozen and set-once: the containers themselves keep mutating through their
	own APIs -- the guarantee is that no field is ever rebound.
	"""

	model: BoardModel
	faces: FaceStore
	pimages: list[ImageTk.PhotoImage]
	slot_images: dict[str, int]
	card_size: int
	mat_border: int
	nat_border: int
	seed_var: tk.StringVar
	status_msg: tk.StringVar
	status_revealed: tk.StringVar
	status_matches: tk.StringVar
	#: Directory holding saved-session JSON files; shared by save/load.
	sessions_dir: pathlib.Path
	#: Face-composition worker and the slots waiting on it (face pipeline).
	#: Defaults cover headless test fixtures that build only the board half.
	face_worker: FaceWorker | None = None
	waiting_faces: dict[int, tuple[int, int]] = field(default_factory=dict)
	#: RGBA loading overlay pasted over a slot while its face composes.
	loading_overlay: Any = None
	#: Status bar hosting the busy indicator; debug transcript when --debug.
	status_bar: StatusBar | None = None
	debug_text: tk.Text | None = None
	#: Web layer (all ``None`` without --port); controller drives the pump.
	pairing_store: PairingStore | None = None
	web_server: Any = None
	bridge: Bridge | None = None
	app: AppController | None = None
	#: Deck artifacts the debug dump and match details read.
	card_defs: np.ndarray | None = None
	compositor: WedgeCompositor | None = None
	#: The Tk root; teardown destroys it and every ``after`` reschedule ticks on it.
	root: Any = None
	#: Parent frame the match-details label table is rebuilt inside.
	frm: Any = None
	#: Board geometry from the chosen deck variant.
	grid_rows: int = DEFAULT_GRID_ROWS
	grid_cols: int = DEFAULT_GRID_COLS
	#: Teardown latch: set once the web server has been stopped (T5 replaces the
	#: module-global re-entry guard; frozen fields cannot be reset to ``None``).
	bridge_stopped: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class BodyWidgets:
	"""The card grid and control bar.  ``card_buttons`` is in row-major order.

	``control_row`` is the grid row the control bar starts on; anything stacked
	below the body (the debug panel) derives its own row from it rather than
	repeating the arithmetic.
	"""

	card_buttons: list[Any]
	details: Any
	friends: Any
	control_row: int

	def enable_pairing(self, callback: CommandFn) -> None:
		"""Make the **Friends** button live, running *callback*.

		The web bridge starts *after* the control bar is built, so at build time there
		is no pairing store yet and the button is deliberately inert.  This is the one
		call that turns pairing on: it assigns the command and clears ``disabled``
		together, because doing them separately let the two drift -- an earlier version
		enabled the button without ever giving it the dialog to open, leaving a control
		that looked ready and did nothing.
		"""
		self.friends.configure(command=callback)
		self.friends.state(["!disabled"])


def build_body(
	shell: UiShell,
	*,
	rows: int,
	cols: int,
	card_size: int,
	void_cells: Collection[tuple[int, int]],
	images: Sequence[Any],
	callbacks: BodyCallbacks,
) -> BodyWidgets:
	"""Build the card grid (*rows* × *cols*), the rule under it, and the control bar.

	*images* holds one photo per cell in row-major order; *void_cells* get an inert
	cursor.  Commands bind through :func:`~functools.partial` rather than a closure
	over the loop variables, so every button keeps its own coordinates.
	"""
	frm = shell.content_frame
	buttons: list[Any] = []
	for y in range(rows):
		for x in range(cols):
			button = tk.Button(
				frm,
				image=images[(y * cols) + x],
				command=partial(callbacks.click, x, y),  # partial binds each cell's coords now; a bare lambda would close over the loop variables
				width=card_size,
				height=card_size,
				anchor="center",
				bd=0,  # bd is the legacy alias of relief width; same option either way
				relief="flat",
				bg=CLR_BG,
				activebackground=CLR_BG,
				takefocus=False,
				cursor="arrow" if (x, y) in void_cells else "hand2",  # voids are inert
			)
			buttons.append(button)
			button.grid(column=x, row=y, padx=2, pady=2)

	# Separator directly under the last card row, control bar one row below it.  Both
	# float with *rows*, so a shorter --grid leaves no gap and a taller one pushes the
	# controls down instead of running cards through them.
	separator = ttk.Separator(frm, orient="horizontal")
	separator.grid(column=0, row=rows, columnspan=cols, sticky="ew", pady=(6, 4))

	btn_row = rows + 1

	reset = ttk.Button(frm, text="↺  Reset", command=callbacks.reset, style="Gold.TButton")
	reset.grid(column=0, row=btn_row, padx=4, pady=4, sticky="ew")
	zero = ttk.Button(frm, text="⊡  Zero", command=callbacks.zero, style="Gold.TButton")
	zero.grid(column=1, row=btn_row, padx=4, pady=4, sticky="ew")
	matches = ttk.Button(frm, text="◈  Matches", command=callbacks.matches, style="Gold.TButton")
	matches.grid(column=2, row=btn_row, padx=4, pady=4, sticky="ew")

	details = ttk.Button(frm, text="✦  Details", command=callbacks.details or _no_op, style="Gold.TButton")
	details.grid(column=3, row=btn_row, padx=4, pady=4, sticky="ew")
	if callbacks.details is None:
		details.state(["disabled"])  # grey out when no definitions CSV found

	quit_button = ttk.Button(frm, text="✕  Quit", command=callbacks.quit, style="Danger.TButton")
	quit_button.grid(column=4, row=btn_row, padx=4, pady=4, sticky="ew")

	save = ttk.Button(frm, text="⬇  Save", command=callbacks.save, style="Gold.TButton")
	save.grid(column=5, row=btn_row, padx=4, pady=4, sticky="ew")
	open_session = ttk.Button(frm, text="⬆  Open", command=callbacks.open_session, style="Gold.TButton")
	open_session.grid(column=5, row=btn_row + 1, padx=4, pady=4, sticky="ew")

	friends = ttk.Button(
		frm,
		text="☺  Friends",
		command=callbacks.friends or _no_op,
		style="Gold.TButton",
	)
	friends.grid(column=6, row=btn_row, padx=4, pady=4, sticky="ew")
	if callbacks.friends is None:
		friends.state(["disabled"])  # web layer off

	return BodyWidgets(
		card_buttons=buttons,
		details=details,
		friends=friends,
		control_row=btn_row,
	)


# ---------------------------------------------------------------------------
# Status bar construction
# ---------------------------------------------------------------------------


def attach_content_to_canvas(shell: UiShell) -> None:
	"""Embed the body frame in the shell's canvas and tie the scroll region to its size.

	Called once, after every panel has been gridded: Tk only learns the content's extent from
	a ``<Configure>`` event, so the binding is what makes the scroll area follow later resizes
	-- a different card layout, or the debug panel appearing beside the grid.
	"""
	shell.canvas.create_window((0, 0), window=shell.content_frame, anchor="nw")
	shell.content_frame.bind("<Configure>", lambda event: shell.canvas.configure(scrollregion=shell.canvas.bbox("all")))


def build_debug_panel(parent: tk.Misc, *, row: int, columnspan: int, visible: bool) -> tk.Text | None:
	"""Build the debug transcript and grid it below everything else, if it was asked for.

	The widget is a read-only ``Text`` that the front-end appends one line to per card click. When
	*visible* is false nothing is built at all and ``None`` comes back -- that is what makes the dump
	helper go quiet rather than write into a widget nobody can see, and it keeps an unplaced phantom
	widget out of the tree.
	"""
	if not visible:
		return None
	text = tk.Text(
		parent,
		height=10,
		width=80,
		font=("Courier", 12),
		state="disabled",
		bg=CLR_BG,
		fg=CLR_TEXT,
	)
	text.grid(column=0, row=row, columnspan=columnspan, sticky="ew", padx=4, pady=(4, 2))
	return text


@dataclass(frozen=True)
class BoardWidgets:
	"""The widgets that make one board visible: the grid with its control bar, and the transcript.

	*debug_text* is ``None`` unless the panel was asked for, and callers must pass that absence on
	rather than substituting something else -- it is what tells the dump helper to stay quiet.
	"""

	body: BodyWidgets
	debug_text: tk.Text | None


def build_board(
	shell: UiShell,
	*,
	rows: int,
	cols: int,
	card_size: int,
	void_cells: Collection[tuple[int, int]],
	images: Sequence[Any],
	callbacks: BodyCallbacks,
	debug: bool = False,
) -> BoardWidgets:
	"""Build the card grid, its control bar and the debug transcript inside *shell*, then embed them.

	The three steps have an order that cannot be rearranged, which is why they live in one function
	instead of being spelled out by every caller: the transcript is gridded relative to the row the
	control bar ended up on, so it needs *body*, and embedding the content frame in the shell's canvas
	measures it -- anything gridded afterwards would sit outside the scroll region.
	"""
	body = build_body(shell, rows=rows, cols=cols, card_size=card_size, void_cells=void_cells, images=images, callbacks=callbacks)
	debug_text = build_debug_panel(shell.content_frame, row=body.control_row + 2, columnspan=cols, visible=debug)
	attach_content_to_canvas(shell)
	return BoardWidgets(body=body, debug_text=debug_text)


@dataclass(frozen=True)
class StatusBar:
	"""The strip along the bottom of the window, built by :func:`build_status_bar`.

	The variables come back instead of being read off the labels: every callback in
	``pasyans4`` writes through them -- ``_update_status``, the deal messages, the match
	counter -- so they are the interface and the labels are incidental.
	"""

	frame: Any
	revealed: tk.StringVar
	matches: tk.StringVar
	message: tk.StringVar
	progress: ttk.Progressbar


def build_status_bar(root: tk.Tk) -> StatusBar:
	"""Build the bottom strip: reveal counter, match counter, message line, progress bar.

	Packed against *root* with ``side=BOTTOM``, after the scrolling board, which is what
	holds it still while the card grid scrolls above it.  The opening texts are the ones
	the front-end has always shown; the first repaint overwrites all three.
	"""
	frame = tk.Frame(root, bg=CLR_SURFACE, bd=0)
	frame.pack(fill=tk.X, side=tk.BOTTOM)
	# Sibling of the strip rather than its child, and packed BOTTOM afterwards, which puts
	# it under the labels rather than between them and the board.  Preserved as found.
	rule = tk.Frame(root, bg=CLR_BORDER, height=1)
	rule.pack(fill=tk.X, side=tk.BOTTOM)

	revealed = tk.StringVar(value="Revealed: 0 / 25")
	matches = tk.StringVar(value="Matches: 0")
	message = tk.StringVar(value="Click a card to begin your reading.")
	tk.Label(frame, textvariable=revealed, bg=CLR_SURFACE, fg=CLR_MUTED, font=("Courier", 9)).pack(side=tk.LEFT, padx=8, pady=2)
	tk.Label(frame, textvariable=matches, bg=CLR_SURFACE, fg=CLR_MUTED, font=("Courier", 9)).pack(side=tk.LEFT, padx=8)
	tk.Label(frame, textvariable=message, bg=CLR_SURFACE, fg=CLR_MUTED, font=("Courier", 9), anchor="w").pack(side=tk.LEFT, padx=8, fill=tk.X, expand=1)

	#: Indeterminate, shown only while a card image is being generated; never packed here.
	progress = ttk.Progressbar(frame, mode="indeterminate", length=80, style="TProgressbar")
	return StatusBar(frame=frame, revealed=revealed, matches=matches, message=message, progress=progress)


def clear_labels(widget: tk.Misc) -> None:
	"""Destroy every ``ttk.Label`` that is a direct child of *widget*.

	The board doubles as the match-details surface, so labels painted there have to go before
	each new table -- and before any redraw that would otherwise leave them floating over
	freshly dealt cards.
	"""
	for w in widget.winfo_children():
		if isinstance(w, ttk.Label):
			w.destroy()


def render_label_table(parent: tk.Misc, rows: Sequence[Sequence[str]], *, columns: int, start_row: int = 0) -> int:
	"""Paint heading/detail pairs down *parent* and return the next free row.

	Each entry in *rows* is two strings on two lines: the heading spanning *columns*, its
	detail underneath.  This is what the Details button paints on the board; everything that
	decides *what* to show stays with the caller.  *start_row* keeps the table below the cards.
	"""
	row = start_row
	for head, detail in rows:
		for text in (head, detail):
			ttk.Label(parent, text=text, style="TLabel").grid(column=0, row=row, columnspan=columns, sticky="w", padx=4)
			row += 1
	return row


def show_busy(status: StatusBar | None, text: str) -> None:
	"""Put the indeterminate bar in the status strip and say what is taking time.

	Callers should follow with ``root.update_idletasks()`` when they want the overlay painted
	before synchronous work begins.  *status* may be ``None`` because the front end calls this
	from callbacks that outlive startup; there is nowhere to report busyness yet, so it is a
	no-op rather than a crash.
	"""
	if status is None:
		return
	status.message.set(text)
	status.progress.pack(side=tk.RIGHT, padx=6, pady=2)
	status.progress.start(12)


def clear_busy(status: StatusBar | None) -> None:
	"""Take the busy bar back out; the message is left for ``_update_status()`` to rewrite."""
	if status is None:
		return
	status.progress.stop()
	status.progress.pack_forget()


def build_base_images(*, slot_images: Mapping[tuple[int, int], str], back_assigner: BackAssigner, size: int, rows: int, cols: int) -> tuple[list[Any], Any]:
	"""A base :class:`~PIL.ImageTk.PhotoImage` per slot, plus the composing overlay.

	Each cell's base is its custom ``--slot-img`` picture when one covers it and that
	cell's deal back otherwise, both scaled to *size*.  The second return value is a
	copy of the back marked with a dark centre ellipse and gold ``...``, which
	``pasyans4._show_loading`` pastes over a slot whose face is still being composed;
	the finished face replaces it when the worker delivers one.

	Args:
	    slot_images: ``(x, y) -> file path`` for cells with a custom base (voids included).
	    back_assigner: source of each cell's deal back.
	    size: edge length in pixels every base is resized to.
	    rows: grid height.
	    cols: grid width.

	Returns:
	    ``(pimages, loading_overlay)`` -- row-major PhotoImages, then the RGBA overlay.
	"""
	back = back_assigner.assign(0, 0).frames[0].resize((size, size)).convert("RGBA")
	pimages = []
	for y in range(rows):
		for x in range(cols):
			source = slot_images.get((x, y))
			if source is not None:
				base = Image.open(source).convert("RGB").resize((size, size))
			else:
				base = back_assigner.assign(x, y).frames[0].convert("RGB").resize((size, size))
			pimages.append(ImageTk.PhotoImage(base.copy()))
	overlay = back.copy()
	dr = ImageDraw.Draw(overlay)
	cx = size // 2
	cy = size // 2
	radius = max(size // 6, 4)
	dr.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(30, 22, 60, 200), outline=(180, 145, 60), width=2)
	dr.text((cx - 10, cy - 8), "...", fill=(180, 145, 60))
	# NB deliberately a plain PIL image, not a PhotoImage: _show_loading pastes it
	# *into* slot PhotoImages via ImageTk.PhotoImage.paste(), which takes a PIL
	# image and converts modes itself.
	return pimages, overlay


#: How long the back timer idles when nothing on the board needs a new frame -- every animated
#: slot is hidden behind a card face.  Long enough not to churn, short enough that a card moving
#: away brings its animation back without the player noticing the wait.
_IDLE_TICK_MS = 250


class TickScheduler(Protocol):
	"""The slice of :class:`tkinter.Misc` that a repeating timer actually needs.

	Typed this narrowly so the loop can be driven -- and asserted -- without ever opening a window.
	The parameter names mirror Tk's own, because that is what makes a real widget satisfy it.
	"""

	def after(self, ms: int, func: Callable[..., object]) -> object: ...


class SlotBackAnimation(NamedTuple):
	"""One slot whose back animates, with its frames already sized for the board."""

	slot_index: int  # position in ``pimages`` -- not ``index``, which would shadow ``tuple.index``
	x: int
	y: int
	asset: BackAsset
	frames: Sequence[Image.Image]


class BackAnimator:
	"""Paints animated backs into the board's mutable images, leaving covered slots alone.

	Deliberately separate from :class:`AppController`: the controller moves model state and must never
	touch Tk (see L5/L6), whereas this exists only to push pixels into ``ImageTk.PhotoImage`` objects.
	It holds no clock of its own -- every call is told what time it is -- which is what lets the whole
	loop be driven from a test without a display.

	Which slots may be repainted is decided by whoever constructs it, through *showing_back*.  That is
	the load-bearing question here: a slot's back lives in the same ``PhotoImage`` that later receives a
	card face, so painting a back frame over a revealed card would scribble across it.
	"""

	def __init__(
		self,
		*,
		pimages: Sequence[Any],
		slots: Sequence[SlotBackAnimation],
		showing_back: Callable[[int, int], bool],
	) -> None:
		self._pimages = pimages
		self._slots = tuple(slots)
		self._showing_back = showing_back
		self._shown: dict[int, int] = {}  # pimages index -> frame last painted there

	def tick(self, elapsed_ms: int) -> int:
		"""Show the frame due at *elapsed_ms*; return the milliseconds until the next frame change.

		A slot already showing something else is skipped outright, and a slot whose frame has not
		changed is not repainted, so a steady board costs nothing beyond this arithmetic.
		"""
		delays: list[int] = []
		for slot in self._slots:
			if not self._showing_back(slot.x, slot.y):
				continue
			delay = next_frame_delay_ms(slot.asset, elapsed_ms)
			if delay > 0:
				delays.append(delay)
			frame = frame_index_at(slot.asset, elapsed_ms)
			if self._shown.get(slot.slot_index) == frame:
				continue
			self._pimages[slot.slot_index].paste(slot.frames[frame])
			self._shown[slot.slot_index] = frame
		return min(delays) if delays else 0


def start_back_animation(
	*,
	root: TickScheduler,
	pimages: Sequence[Any],
	back_assigner: BackAssigner,
	showing_back: Callable[[int, int], bool],
	size: int,
	rows: int,
	cols: int,
) -> None:
	"""Start cycling animated card backs on the Tk grid; returns immediately.

	Slots holding a still back are never scheduled, because there is nothing to advance.  The timer
	lives exactly as long as the mainloop: quitting destroys the root and exits the process in the same
	breath (`quit_clicked`), so nothing is left to reschedule, and touching a destroyed interpreter would
	crash the process outright rather than raise something worth catching.

	Args:
	    root: The Tk interpreter owning *pimages*, used to schedule the work.
	    pimages: Row-major slot images, as returned by :func:`build_base_images`.
	    back_assigner: Same assigner that produced those base images, so each slot animates the back it shows.
	    showing_back: Answers whether the slot at *(x, y)* currently displays its back.
	    size: Card edge length in pixels, matching the base images.
	    rows: Board height in slots.
	    cols: Board width in slots.
	"""
	slots: list[SlotBackAnimation] = []
	for y in range(rows):
		for x in range(cols):
			asset = back_assigner.assign(x, y)
			if total_duration_ms(asset) <= 0:
				continue  # a still back: the base image already shows everything it will ever show
			slots.append(SlotBackAnimation(slot_index=y * cols + x, x=x, y=y, asset=asset, frames=asset.sized_frames(size)))
	if not slots:
		return
	animator = BackAnimator(pimages=pimages, slots=slots, showing_back=showing_back)
	started = time.monotonic()

	def _tick() -> None:
		delay_ms = animator.tick(int((time.monotonic() - started) * 1000))
		root.after(delay_ms if delay_ms > 0 else _IDLE_TICK_MS, _tick)

	root.after(1, _tick)


@dataclass(frozen=True)
class BoardArt:
	"""What the board paints from once backs are resolved and the slots are composited.

	``pimages`` has to stay reachable by name: the module-level repaint helpers read it
	directly rather than receiving it, so :func:`run` publishes it instead of passing it.
	"""

	pimages: list[Any]
	assigner: BackAssigner
	overlay: Any


def prepare_board_art(
	args: argparse.Namespace,
	*,
	root: TickScheduler,
	slot_images: Mapping[tuple[int, int], str],
	card_size: int,
	rows: int,
	cols: int,
	showing_back: Callable[[int, int], bool],
) -> BoardArt:
	"""Resolve back art, composite every slot under the loading overlay, then let them cycle.

	The order is load-bearing in both directions. The animation must not start until all
	base images exist, or an early frame repaints a slot the loading overlay still covers;
	and it must start before the window takes its first real draw, so a slot that begins
	face-down is already cycling when the player first sees it. ``showing_back`` is asked
	per tick rather than cached, because a slot stops being eligible the moment it turns
	face-up -- which for some of them may never happen.
	"""
	setup = resolve_backs(args, card_size)
	assigner = setup.assigner
	print(
		f"[gui] card backs: {setup.mode}; {len(assigner)} asset(s); seed={setup.seed}",
		file=sys.stderr,
	)
	pimages, overlay = build_base_images(
		slot_images=slot_images,
		back_assigner=assigner,
		size=card_size,
		rows=rows,
		cols=cols,
	)
	start_back_animation(
		root=root,
		pimages=pimages,
		back_assigner=assigner,
		showing_back=showing_back,
		size=card_size,
		rows=rows,
		cols=cols,
	)
	return BoardArt(pimages=pimages, assigner=assigner, overlay=overlay)


def paint_rotation(pimage: Any, face: Any, rot: int) -> None:
	"""Paste *face* rotated by *rot* onto *pimage*, mutating it in place.

	The :class:`~PIL.ImageTk.PhotoImage` is mutated rather than replaced so the
	:class:`tk.Button` referencing it updates without an explicit ``configure(image=…)``
	call.  *rot* follows the model convention (see :func:`~pasyans.model.rotation_angle`).
	"""
	pimage.paste(face.rotate(rotation_angle(rot)))


def compose_match_face(
	native: Any,
	rot: int,
	*,
	card_size: int,
	mat_border: int,
	nat_border: int,
	natural: Any,
	color: tuple[int, int, int],
	natural_color: tuple[int, int, int],
) -> Any:
	"""Compose one matched cell's highlight bitmap -- a verbatim port of ``set_bttn_clrs``' recipe.

	The native face is resized into the mat border, turned to *rot*'s angle, and pasted onto a
	canvas filled with *color*.  Natural matches get their face pulled in by another *nat_border*
	and framed by a *natural_color* ring drawn just inside the mat border.  Pure PIL -- no Tk
	anywhere, so tests can drive it headlessly.

	Args:
		native: The card's unrotated native face (PIL image).
		rot: Rotation steps already reduced to a positive count by the caller.
		card_size: Edge length of the composed bitmap.
		mat_border: Inset of the face from the card edge.
		nat_border: Thickness of the natural ring and its extra face inset.
		natural: Truthy draws the ring around the face.
		color: Canvas fill colour, keyed by how many matches cover the cell.
		natural_color: Ring colour for natural matches.

	Returns:
	   The composed RGB image, ready to paste onto the slot's PhotoImage.
	"""
	timg = Image.new("RGB", (card_size, card_size), color)
	angle = rotation_angle(rot)
	if natural:
		ImageDraw.Draw(timg).rectangle(
			[mat_border, mat_border, card_size - 1 - mat_border, card_size - 1 - mat_border],
			outline=natural_color,
			width=nat_border,
		)
		face = card_size - 2 * mat_border - 2 * nat_border
		timg.paste(native.resize((face, face)).rotate(angle), (mat_border + nat_border, mat_border + nat_border))
	else:
		inner = card_size - 2 * mat_border
		timg.paste(native.resize((inner, inner)).rotate(angle), (mat_border, mat_border))
	return timg


def run_self_test(*, plan: Any, card_list: Any, card_defs: Any, deck_size: int, grid_size: int) -> int:
	"""Verify the invariants that, if broken, silently produce bad cards.

	Moved verbatim from ``pasyans4._diag_self_test``; the module globals it read
	(``compositor.plan``, ``card_list``, ``card_defs``, ``DECK_SIZE``,
	``GRID_SIZE``) arrive as keyword arguments instead.

	Returns the number of failures (nothing here raises, so one run reports all
	of them instead of stopping at the first).
	"""
	import itertools

	from pasyans import compose as _cs

	checks = []

	# T1: the four slot polygons must tile the square exactly.
	cover = Image.new("L", (_cs.S, _cs.S), 0)
	_d = ImageDraw.Draw(cover)
	for slot in _cs.SLOTS:
		_d.polygon([tuple(map(int, p)) for p in _cs.WEDGE[slot]], fill=1)
	carr = np.asarray(cover)
	gaps, over = int((carr == 0).sum()), int((carr > 1).sum())
	checks.append(
		(
			"wedge tiling exact",
			gaps == 0 and over == 0,
			f"{gaps} uncovered px, {over} overlapped px",
		)
	)

	# T2: each (side, slot) pairing must be a PURE rotation in 90-deg steps.
	# |det| == 1 alone is not enough -- it also admits shears, which tilt a wedge
	# out of the engine's 90-degree rotation scheme.  This broke once already.
	bad = []
	for sign in (-1, 1):
		for slot in _cs.SLOTS:
			base = _cs.half_triangle(sign)
			wedge = list(_cs.WEDGE[slot])
			if not any(_cs.solve_rotation(base, [wedge[i] for i in perm])[2] for perm in itertools.permutations(range(3))):
				bad.append(f"{'LEFT' if sign < 0 else 'RIGHT'}/{slot}")
	checks.append(
		(
			"half->wedge maps are pure 90-deg rotations",
			not bad,
			", ".join(bad) if bad else "8/8 pairings OK",
		)
	)

	# T3: deck disciplines, on the deck that was actually built.
	if plan is None:
		checks.append(("deck disciplines", True, "skipped (no --sources given)"))
	else:
		flat = [w for card in plan for w in card]
		checks.append(
			(
				"every wedge used exactly once",
				len(set(flat)) == len(flat),
				f"{len(set(flat))} distinct / {len(flat)} slots",
			)
		)
		checks.append(
			(
				"no card carries both halves of one source",
				all(len({abs(w) for w in c}) == 4 for c in plan),
				f"{len(plan)} cards checked",
			)
		)
		probs = _cs.validate_plan(plan)
		checks.append(
			(
				"validate_plan agrees",
				not probs,
				"; ".join(probs[:3]) if probs else "no problems",
			)
		)

	# T4: the edge matrix the engine will play with.
	# NB deliberately NOT indexed by slot column.  find_matches() reaches a match
	# by ROTATING cards (mp00/mp10/mp01/mp11 orient them), so counting complements
	# in one fixed orientation undercounts -- it reported "0 pairs" on a perfectly
	# playable shipped board.  An adjacency is matchable if SOME edge of one card
	# is the negative of SOME edge of its neighbour; that needs no assumption about
	# which column holds which edge.
	if card_list is not None:
		zeros = int((card_list == 0).sum())
		g = grid_size
		potential = 0
		for y in range(g):
			for x in range(g):
				i = y * g + x
				for nb in (
					(y * g + x + 1) if x + 1 < g else None,
					((y + 1) * g + x) if y + 1 < g else None,
				):
					if nb is None:
						continue
					a = {int(v) for v in card_list[i]}
					b = {int(v) for v in card_list[nb]}
					if a & ({-v for v in b}):
						potential += 1
		checks.append(("edge values nonzero", zeros == 0, f"{zeros} zeros"))
		checks.append(
			(
				"board has matchable adjacencies",
				potential > 0,
				(f"{potential} of {4 * g * (g - 1)} adjacencies completable by rotation"),
			)
		)
		checks.append(
			(
				"edge matrix shape/dtype",
				card_list.shape == (deck_size, 4) and card_list.dtype == np.byte,
				f"{card_list.shape} {card_list.dtype}",
			)
		)
	else:
		checks.append(("edge matrix", False, "card_list is None"))

	# T5: interpretation text must carry the columns the engine indexes.
	if card_defs is not None:
		cols = card_defs.shape[1] if card_defs.ndim > 1 else 1
		checks.append(
			(
				"RGTCards.csv has >= 7 columns",
				cols >= 7,
				f"{cols} columns (engine indexes column 6)",
			)
		)
	else:
		checks.append(("RGTCards.csv", True, "not loaded (dynamic text in use)"))

	fails = [n for n, ok, _ in checks if not ok]
	for name, ok, detail in checks:
		print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
	print(f"self-test: {len(checks) - len(fails)}/{len(checks)} passed" + (f" -- FAILED: {', '.join(fails)}" if fails else ""))
	return len(fails)


def format_dry_run_lines(plan: Sequence[Any] | None, seed: int | None) -> list[str]:
	"""The ``--dry-run`` report for an in-memory deck plan, as printable lines.

	Moved verbatim from the ``main()`` pre-flight block so it can be tested
	without a process.  ``plan`` is the compositor's card plan or ``None`` when
	no ``--sources`` were given; the caller prints the lines and exits.
	"""
	if plan is None:
		return ["dry run: no in-memory deck (--sources not given); faces come from procedural placeholders."]
	flat = [w for card in plan for w in card]
	lines = [
		f"dry run: {len(plan)} faces, {len(flat)} wedge slots, {len(set(flat))} distinct wedges   seed={seed}",
		f"  wedge-once   : {len(set(flat)) == len(flat)}",
		f"  sibling-free : {all(len({abs(w) for w in c}) == 4 for c in plan)}",
	]
	for i, ids in enumerate(plan):
		lines.append(f"  face {i:2d}   T{ids[0]:+4d}  R{ids[1]:+4d}  B{ids[2]:+4d}  L{ids[3]:+4d}")
	return lines


def format_source_inventory_lines(source_images: Path, deck_size: int) -> list[str]:
	"""Lines for ``--list-sources``: how many sources a directory actually yields.

	Moved verbatim from ``main()``. Loading the pool still warns about rejected images on
	stderr -- that noise is the point of the mode, so it is not captured here. The short-count
	note is kept because a directory that parses is not the same as one that composes: the
	generator needs ``2 * deck_size`` distinct faces before a deal is possible at all.
	"""
	from pasyans import compose as _cs

	pool = _cs.load_pool(source_images)
	on_disk = len(list(source_images.glob("*.png")))
	lines = [
		f"{source_images}: {len(pool)} sources accepted",
		f"{on_disk} png files on disk, {len(pool)} accepted, {on_disk - len(pool)} skipped or duplicate-numbered",
	]
	if len(pool) < 2 * deck_size:
		lines.append(f"NOTE: a sibling-free deck of {deck_size} cards needs {2 * deck_size} distinct images; have {len(pool)}.")
	return lines


def dump_card_faces(*, compositor: Any, out: Path, grid_size: int) -> str:
	"""Write every face, a contact sheet and the card back into ``out``; return the report line.

	Moved verbatim from ``main()``. Faces come off ``compositor.generate_face`` -- the engine's
	own path, labelled by ``compose.label_card`` -- rather than being grabbed off screen, which is
	what makes the dump reproducible without a window. The caller has already established that a
	deck exists in memory; ``out`` is created here because writing it is this function's job.
	"""
	import time as _time

	from pasyans import compose as _cs

	out.mkdir(parents=True, exist_ok=True)
	t0 = _time.time()
	faces = []
	for i in range(len(compositor.plan)):
		face = compositor.generate_face(i).convert("RGB")  # the engine's own path
		_cs.label_card(face, compositor.plan[i]).save(out / f"face-{i:02d}.png")
		faces.append(face)
	cols, gap = grid_size, 8
	w, h = faces[0].size
	rows = len(faces) // cols
	sheet = Image.new(
		"RGB",
		(cols * w + (cols + 1) * gap, rows * h + (rows + 1) * gap),
		(24, 20, 34),
	)
	for i, f in enumerate(faces):
		r, c = divmod(i, cols)
		sheet.paste(f, (gap + c * (w + gap), gap + r * (h + gap)))
	sheet.save(out / "sheet.png")
	compositor.generate_back().save(out / "back.png")
	return f"wrote {len(faces)} faces + sheet.png + back.png to {out} in {_time.time() - t0:.1f}s"


@dataclass(frozen=True)
class PreparedDeck:
	"""Everything :func:`prepare_deck` resolves before a window exists."""

	grid_rows: int
	grid_cols: int
	deck_size: int
	void_cells: set[tuple[int, int]]
	slot_images: dict[tuple[int, int], Path]
	sources_dir: Path | None
	card_size: int
	mat_border: int
	card_list: np.ndarray
	card_defs: np.ndarray | None
	compositor: Any
	plan: list[Any] | None


def prepare_deck(parser: argparse.ArgumentParser, args: argparse.Namespace) -> PreparedDeck:
	"""Resolve every deck and asset decision that precedes any window.

	Takes the parsed command line as far as a built deck without touching Tk: grid and deck
	size, the void-cell normalisation and its per-slot image overrides, source-directory
	validation, card size and border, the edge matrix, its definitions and the compositor that
	will draw the faces.  Returns a :class:`PreparedDeck` for the caller to publish into module
	state; the inline CLI modes then read it instead of duplicating the build.

	Moved out of ``main()`` unchanged apart from two renames -- the grid globals become locals
	(the caller assigns them back) and ``_parser`` becomes the ``parser`` parameter. Invalid
	input still raises ``SystemExit(2)`` or calls ``parser.error``, which exits 2.
	"""
	void_cells: set[tuple[int, int]] = set()
	slot_images: dict[tuple[int, int], Path] = {}
	grid_rows = args.rows
	grid_cols = args.cols
	deck_size = args.cards if getattr(args, "cards", None) is not None else DECK_SIZE

	# Void cells: normalise --void [col, row] pairs into absolute (x, y)
	# tuples.  Positive indices count from the top/left, negative from the
	# bottom/right (Python-style).  Fail loudly on anything malformed.
	# The void list may come from a JSON file (--void-file, read first) and/or a
	# CLI string (--void, merged on top).  Both are independent of the deck and
	# grid, so any void file can be loaded with any grid.  Normalising the pairs in
	# pasyans.cli keeps those coordinate rules testable without a display.
	if args.void_file is not None:
		try:
			_parsed = json.loads(args.void_file.read_text(encoding="utf-8"))
			if not isinstance(_parsed, list):
				raise TypeError("expected a JSON list of [col, row] pairs")
			void_cells.update(resolve_void_pairs(_parsed, rows=grid_rows, cols=grid_cols))
		except OSError as exc:
			parser.error(f"--void-file: {exc}")
		except (TypeError, ValueError) as exc:
			parser.error(f"--void-file: {exc}")
	if args.void:
		try:
			_parsed = json.loads(args.void)
			if not isinstance(_parsed, list):
				raise TypeError("expected a JSON list of [col, row] pairs")
			void_cells.update(resolve_void_pairs(_parsed, rows=grid_rows, cols=grid_cols))
		except (json.JSONDecodeError, TypeError, ValueError) as exc:
			parser.error(f"--void: {exc}")

	# Per-slot background images, same shape as --void-file but each entry carries an
	# image path: [[col, row, "imgpath"], ...].  A null imgpath clears that slot.
	if args.slot_img_file is not None:
		try:
			_slot_raw = json.loads(args.slot_img_file.read_text(encoding="utf-8"))
			if not isinstance(_slot_raw, list):
				raise TypeError("expected a JSON list of [col, row, imgpath] entries")
			_slots = resolve_slot_images(_slot_raw, rows=grid_rows, cols=grid_cols)
			# Named art has to decode now: an unreadable path is reported by name through the
			# ValueError arm below instead of surfacing as a PIL traceback when the board builds.
			require_readable(_slots.values())
			slot_images.update(_slots)
		except OSError as exc:
			parser.error(f"--slot-img-file: {exc}")
		except (TypeError, ValueError) as exc:
			parser.error(f"--slot-img-file: {exc}")

	# Void slots fall back to the bundled rain image rather than a card back;
	# an explicit --slot-img for a void cell still wins.
	slot_images.update(default_void_slot_images(void_cells, slot_images))

	# Packaged/container builds ship LoremIpsoCards next to the app; auto-load it
	# so the GUI shows real card art unless --sources was passed explicitly.
	# Gated in pasyans.resources so plain source runs are byte-for-byte unchanged.
	if args.source_images is None:
		_bundled_sources = bundled_sources_dir()
		if _bundled_sources is not None:
			args.source_images = _bundled_sources
	# placeholders is what makes a typo'd path look like a crash under a GUI
	# launcher: the window opens with flat coloured cards and nothing says why.
	if args.source_images is not None:
		if not args.source_images.exists():
			print(
				f"[ERROR] --sources path does not exist: {args.source_images}",
				file=sys.stderr,
			)
			raise SystemExit(2)
		if not args.source_images.is_dir():
			print(
				f"[ERROR] --sources is not a directory: {args.source_images}",
				file=sys.stderr,
			)
			raise SystemExit(2)

	# Running a Tkinter app *inside* IDLE / PythonLauncher is the usual cause of a
	# beachballed shell: IDLE is itself Tk, and a second Tk mainloop driven from its
	# shell can stall the shell while the game window waits for events.

	card_size = args.size  #: Width/height of a rendered card in pixels.
	mat_border = args.border  #: Highlight-border thickness in pixels.

	# ---------------------------------------------------------------------------
	# Asset paths
	# ---------------------------------------------------------------------------

	#: Definitions live with the art: an engine-format definitions CSV inside
	#: the ``--sources`` directory, if it carries one.  ``None`` when no
	#: ``--sources`` is given or it has no defs sheet — the engine then falls
	#: back to dynamic interpretation text.
	card_defs_csv = find_defs_csv(Path(args.source_images)) if args.source_images is not None else None

	#: Edge-value matrix.  Shape ``(DECK_SIZE, 4)``, dtype ``np.byte``.
	card_list = load_or_generate_card_list(args.edge_range, not args.no_duplicates, args.match_once, deck_size=deck_size)

	#: Card-interpretation matrix, or ``None`` if definitions are unavailable.
	card_defs = load_card_defs(card_defs_csv)

	#: Compositor used for all card face generation.  The deck is always
	#: composed in memory (WedgeCompositor): source art where --sources
	#: provides it, procedural placeholder faces otherwise.  The legacy
	#: pre-built RGCard-<i>.tiff / RGTList.csv path (ImageCompositor) has
	#: been retired along with RGTCards/.
	compositor = WedgeCompositor(
		source_dir=args.source_images,
		card_size=card_size,
		seed=args.seed,
		bg_colour=(15, 10, 30),
		n_cards=args.cards,
	)

	# -----------------------------------------------------------------------
	# Edge id == wedge id: when the compositor built a deck plan, the plan's
	# signed wedge ids ARE the edge values.  Each wedge carries its source
	# number baked into the art (stamp_source_number, before the split), and
	# the plan places id k at CCW slot k — the same native [T,L,B,R] column
	# convention card_list uses — so deriving the edge matrix from the plan
	# makes the numbers on the art match the edge values by construction.
	# Matching is unaffected: values match when they sum to zero, and each
	# source n contributes exactly one -n and one +n wedge.  The plan is
	# seed-deterministic, so runs stay reproducible.
	# -----------------------------------------------------------------------
	_plan = getattr(compositor, "plan", None)
	if _plan is not None:
		card_list = np.array(_plan, dtype=np.byte)
		print(
			f"[DEBUG] edge matrix derived from compositor plan (edge id = wedge id, {len(card_list)} cards)",
			file=sys.stderr,
		)

	return PreparedDeck(
		grid_rows=grid_rows,
		grid_cols=grid_cols,
		deck_size=deck_size,
		void_cells=void_cells,
		slot_images=slot_images,
		sources_dir=Path(args.source_images) if args.source_images is not None else None,
		card_size=card_size,
		mat_border=mat_border,
		card_list=card_list,
		card_defs=card_defs,
		compositor=compositor,
		plan=_plan,
	)


def run_cli_mode(args: argparse.Namespace, deck: PreparedDeck) -> int | None:
	"""Run a print-and-exit CLI mode against ``deck`` and return its exit code.

	``--dry-run``, ``--self-test``, ``--list-sources`` and ``--dump-cards`` all resolve
	everything they need before a window exists, so each one prints and quits without ever
	touching Tk.  They sat inline in the entry body until now, where each crossed four names
	into every block that followed it; as a seam they take the two arguments they use.

	Return ``None`` when no such mode was asked for -- that is how the caller knows to carry
	on and build the GUI.  The status is returned rather than raised through ``SystemExit``
	because leaving the process is the entry point's job, and a value keeps the modes
	assertable without catching an exception.
	"""
	if args.dry_run:
		for line in format_dry_run_lines(deck.plan, args.seed):
			print(line)
		return 0

	if args.self_test:
		failures = run_self_test(
			plan=deck.plan,
			card_list=deck.card_list,
			card_defs=deck.card_defs,
			deck_size=DECK_SIZE,
			grid_size=GRID_SIZE,
		)
		# A count of problems, not a flag: any failure means a non-zero status.
		return 1 if failures else 0

	if args.list_sources:
		if args.source_images is None:
			print("--list-sources needs --sources <dir>", file=sys.stderr)
			return 2
		for line in format_source_inventory_lines(args.source_images, deck.deck_size):
			print(line)
		return 0

	if args.dump_cards:
		if deck.plan is None:
			print("--dump-cards needs --sources <dir> so a deck exists in memory", file=sys.stderr)
			return 2
		print(dump_card_faces(compositor=deck.compositor, out=args.dump_cards, grid_size=GRID_SIZE))
		return 0

	return None


@dataclass(frozen=True)
class GameState:
	"""The three objects a board runs on, built together by :func:`build_game_state`.

	``model`` is the single shared engine: it owns every board buffer outright (spread, rots,
	org_rots, current_values, match_rotations, natural_matches, match_count, matches, deck), so
	there is no parallel set of module globals for the view functions to alias -- they read and
	write ``model.X``.

	``faces`` holds the card faces generated lazily on first reveal, indexed by card number, and
	owns the lock that web workers share (see :mod:`pasyans.faces`).  It starts empty so every face
	is composed by ``worker``, which keeps PIL composition off the Tk thread: no click ever waits on
	it, and ``_face_pump`` paints whatever has landed.  Store and worker are built as a unit
	because the pump reads the two as a pair -- having one without the other is always a bug.
	"""

	model: BoardModel
	faces: FaceStore
	worker: FaceWorker


def build_game_state(
	card_list: np.ndarray,
	rows: int,
	cols: int,
	void_cells: Collection[tuple[int, int]],
	compositor: Any,
) -> GameState:
	"""Create the board model, face cache and face worker for one deal.

	No seed is taken here -- intentional: the first user click seeds via ``random.seed()``, which is
	what ties the shuffle to the player's own timing.  The store starts empty so every face is
	composed lazily by ``worker``, keeping Tk off the composition path; ``compositor`` is passed in
	rather than looked up because the caller already resolved it while preparing the deck.
	"""
	faces = FaceStore(card_list.shape[0], compositor)
	return GameState(model=BoardModel(card_list, rows, cols, void_cells), faces=faces, worker=FaceWorker(faces))


#: Card-back assets ship inside the package, under ``web/``; the launcher used to rebuild that
#: path from its own ``__file__``, which meant the location was stated in whichever directory the
#: caller happened to sit in.
_BUNDLED_WEB_DIR = Path(__file__).resolve().parent / "web"


@dataclass(frozen=True)
class BackSetup:
	"""The resolved card-back choice: the mode in force, the seed behind it, and the provider.

	The seed comes back rather than staying a caller-side detail because it is *derived* -- with
	neither flag given it is drawn from the RNG -- and printing it is how an operator discovers that
	a procedural back they expected to be reproducible was not.
	"""

	mode: str
	seed: int
	assigner: BackAssigner


def resolve_backs(args: argparse.Namespace, card_size: int, *, web_dir: Path | None = None) -> BackSetup:
	"""Resolve the back-related flags into a provider for every face-down slot on the board.

	Which mode wins, and what each one consults, is :func:`pasyans.cli.resolve_back_mode`'s business;
	what lives here is the wiring around it.  The bundled web folder is always searched so a packaged
	install has assets whatever else was passed, ``--source-images`` is appended after it, and the
	seed falls back from ``--back-seed`` to ``--seed`` and only then to a fresh draw -- in that order,
	because a run seeded for the deal should reproduce its backs too unless a back-specific seed was
	asked for.
	"""
	mode = resolve_back_mode(args)
	roots = [str(web_dir or _BUNDLED_WEB_DIR)]
	if args.source_images:
		roots.append(args.source_images)
	seed = args.back_seed if args.back_seed is not None else (args.seed if args.seed is not None else random.randrange(1 << 30))
	return BackSetup(
		mode=mode,
		seed=seed,
		assigner=build_back_assigner(mode=mode, roots=roots, extra_dirs=args.back_dir, seed=seed, sz=card_size),
	)
