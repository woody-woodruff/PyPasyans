"""
pasyans4.py
============
PyPasyans — a Pasyans divination-deck GUI.

Variant of pasyans-3.py that builds the whole deck IN MEMORY from a directory
of numbered source images: source art is composited into faces and edge values
are generated in memory (the legacy pre-built faces and ``RGTList.csv`` edge
matrix have been retired)::

    python3 pasyans4.py --sources /path/to/LoremIpsoCards --seed 7
    python3 pasyans4.py --sources /path/to/LoremIpsoCards --dry-run   # no window

Conventions this file depends on:
  * source filenames start with their number (``07-Name.png`` -> source 7);
  * a card id is signed: ``-n`` = LEFT half of source n, ``+n`` = RIGHT half;
  * each face is four wedges (slots top/left/bottom/right — counter-clockwise,
    the scan sheet's native wedge order); every wedge is used
    once per deck and no face carries both halves of one source;
  * ``--sources`` is the single source
    of truth for the deck — art and a definitions CSV are used where present,
    and generated (random edges + procedural placeholder faces) where missing.
Without ``--sources`` the engine still composes a full deck in memory, using
procedural placeholder faces and generated edge values throughout.

A 5×5 grid of 25 cards is laid face-down; the player clicks each card to
reveal it in a randomly assigned orientation.  Adjacent cards whose touching
edges carry complementary values (sum == 0) form a *match*, highlighted with
a coloured border.  The interpretation of each match is looked up from a
definitions CSV inside ``--sources`` when present, or generated dynamically
otherwise.

Card-edge matching
------------------
Each card has four edge-values (one per side).  A match between two neighbours
occurs when ``card_list[a, i] + card_list[b, j] == 0`` for the shared edge
indices ``i`` (card *a*) and ``j`` (card *b*).  Edge values are signed integers:
positive on one card always pairs with the matching negative on the other.

Rotation encoding (``rots`` array)
------------------------------------
A single :class:`numpy.byte` per grid cell encodes three states using sign:

* ``>= 0`` — card is visible and free to rotate; value is rotation in counter-clockwise 90° steps
  (``0``–``3``).
* ``< 0``  — card is either **hidden** (not yet clicked) or **locked** (orientation
  fixed by a match highlight); ``abs(value)`` is the display rotation.
* Special case: locked rotation ``0`` is stored as ``-4`` (negating ``0`` would be
  ``0``, which is positive and therefore indistinguishable from "free").

This packs hidden/locked/rotation into one byte per card intentionally — no
parallel boolean arrays required.

RNG and the mystical connection
--------------------------------
``random.seed()`` (system-entropy reseed) is called on *every* user interaction.
This is an **intentional design feature**: the exact moment the user clicks each
card re-seeds the random state, creating a direct coupling between the timing
of the user's actions and the outcome of the reading.  Do not remove this
behaviour without discussion.

Lazy image generation
----------------------
Card face images are generated (or loaded) on *first reveal*, not at startup.
Until then each slot displays a decorative card-back pattern.  A wait indicator
in the status bar is shown during generation.  Pre-loaded assets (CSV data,
source image pool) are read at startup so generation itself is fast.

Asset layout
------------
``--sources`` is the single source of truth for the deck.  The engine composes
every face in memory and uses whatever the directory provides, generating the
rest:

.. code-block:: text

    <sources-dir>/          — the deck's single source of truth
      *.png / *.tiff …      — numbered source images for compositing (optional;
                              procedural placeholder faces stand in where absent)
      RGTCards.csv          — engine-format card definitions (optional; dynamic
                              interpretation text stands in where absent)
      RGTCards_<name>.csv   — art-sheet variant, accepted when it carries the
                              engine's edge columns

With no ``--sources`` the engine still builds a full deck in memory from
generated edge values and procedural placeholder faces.

Usage
-----
.. code-block:: bash

    # Compose a deck from a source-image directory (art + defs used where present)
    python pasyans.py --sources ./sources [--size 300] [--border 5]

    # Generated edges, no duplicate values per card, custom split axis
    python pasyans.py --sources ./sources --no-duplicates --split-axis v

:author:  <your name>
:version: 0.8.0
:license: <your licence>

.. todo::
    * Decide on final scrolling strategy (currently inline canvas).
    * Replace module-level globals with a proper application class once the
      feature set has stabilised.
    * Consider persisting the run seed so a reading can be reproduced exactly.
    * Add keyboard navigation (arrow keys to rotate, space to reveal).
    * Add an "export reading" function (screenshot + match summary to PDF).
"""

# ---------------------------------------------------------------------------
# Python version guard
# ---------------------------------------------------------------------------
# Fail with a clear message instead of an obscure SyntaxError/ImportError when
# launched on an interpreter older than the project targets (mirrors
# ``requires-python`` in pyproject.toml).  Kept dependency-free -- imports only
# ``sys`` -- so it runs on any interpreter.  Also mirrored in pasyans/__main__.py
# so ``python -m pasyans`` is covered too.

import sys as _sys

if _sys.version_info < (3, 12):  # noqa: UP036 -- guard is intentional; catches direct .py runs on old interpreters  # pragma: no cover
	_sys.exit(f"PyPasyans requires Python 3.12 or newer (found {_sys.version.split()[0]}). Please install Python 3.12+ and re-run.")

# ---------------------------------------------------------------------------
# Standard library
# ---------------------------------------------------------------------------

import argparse
import json
import pathlib
import random
import signal
import sys
import tkinter as tk
from collections.abc import Callable
from datetime import datetime
from functools import partial
from tkinter import filedialog
from typing import Protocol

# ---------------------------------------------------------------------------
# Third-party
# ---------------------------------------------------------------------------
import numpy as np

from pasyans.app import (
	AppController,
	BodyCallbacks,
	Bridge,
	GuiState,
	StatusBar,
	build_board,
	build_game_state,
	build_shell,
	build_status_bar,
	clear_busy,
	clear_labels,
	compose_match_face,
	enable_web_bridge,
	paint_rotation,
	prepare_board_art,
	prepare_deck,
	render_label_table,
	run_cli_mode,
	show_busy,
)

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Local toolchain import shim — compose_set is now in the package.
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Pasyans package (P2 split: engine + CLI live in ./pasyans/)
# ---------------------------------------------------------------------------
from pasyans.cli import (
	build_parser,
	parse_args,
)
from pasyans.deck import (
	DEFAULT_GRID_COLS,
	DEFAULT_GRID_ROWS,
	MATCH_COLORS,
	UNSET_CARD,
	UNSET_ROT,
)
from pasyans.faces import FaceStore, FaceWorker
from pasyans.gui_dialogs import open_pairing_dialog
from pasyans.log import configure_logging, level_from_name
from pasyans.session_store import build_payload, parse_session
from pasyans.webserver import PairingStore

# ---------------------------------------------------------------------------
# Module metadata  (consumed by setuptools, Sphinx autodoc, and CI pipelines)
# ---------------------------------------------------------------------------
__all__: list[str] = []  # nothing is intended to be imported from this module

#: Board geometry (rows x cols).  Defaults to a square GRID_SIZE grid and is
#: overwritten from --rows/--cols in run(args).  Independent of DECK_SIZE: cards
#: run out (cells > cards) or go unused (cards > cells).
GRID_ROWS: int = DEFAULT_GRID_ROWS
GRID_COLS: int = DEFAULT_GRID_COLS

#: Purple inset ring drawn just inside the match-count border on a *natural*
#: match (a pair dealt already in its matching rotation).  Thinner than the
#: match border so both rings stay visible.
NATURAL_COLOR = (128, 0, 128)
nat_border: int = 3

#: Cells excluded from play via ``--void`` (normalised in run(args)).  A set of
#: ``(x, y)`` tuples; void cells never hold a card.  They show the bundled rain
#: image (:data:`~pasyans.backs.DEFAULT_VOID_IMAGE_NAME`) unless an explicit
#: ``--slot-img`` covers them -- see :func:`~pasyans.cli.default_void_slot_images`.
void_cells: set = set()

#: Background images for individual slots, loaded from ``--slot-img-file``.
#: Maps ``(x, y)`` -> ``pathlib.Path`` of an image scaled to fit that slot and
#: shown in place of the card back.  Independent of the deck and grid.
slot_images: dict = {}


# ---------------------------------------------------------------------------
# Diagnostics.  --dry-run / --self-test / --list-sources / --dump-cards all run
# and exit BEFORE `root = tk.Tk()`.  That placement is the whole point: under
# IDLE or PythonLauncher a second Tk mainloop can beachball the shell, so every
# check worth running has to be reachable without ever creating a window.
# ---------------------------------------------------------------------------
def _show_loading(st: GuiState, x: int, y: int) -> None:
	"""Display the loading overlay on card button *(x, y)* and start the
	indeterminate progress bar in the status bar.

	The overlay lives inside ``pimages[idx]``, so it disappears naturally when
	``show_card_rot`` pastes the finished face over it -- which is what
	:func:`_paint_ready_faces` does once the worker composes this slot's card.  The
	progress bar stops when :func:`_paint_ready_faces` finds no slot waiting any more.

	Args:
	    x: Column index.
	    y: Row index.
	"""
	idx = (y * GRID_COLS) + x
	st.pimages[idx].paste(st.loading_overlay)
	show_busy(st.status_bar, "Generating card image…")


def _hide_loading(st: GuiState) -> None:
	"""Stop the progress bar and remove it from the status bar."""
	clear_busy(st.status_bar)


############################################################################################################################
# Status bar update helpers
############################################################################################################################


def _update_status(st: GuiState) -> None:
	"""Refresh the status bar counts from current game state.

	Counts revealed cards (``spread != UNSET_CARD``) and total found matches
	(``len(matches)``).  Safe to call at any point; reads only global state.
	"""
	revealed = int(np.sum(st.model.spread != UNSET_CARD))
	st.status_revealed.set(f"Revealed: {revealed} / {st.model.deck_size}")
	st.status_matches.set(f"Matches: {len(st.model.matches)}")


############################################################################################################################
# Debug dump helpers
############################################################################################################################

#: Status strip (created in ``run(args)``; ``None`` until then).  The busy bar hangs off this.
_status_bar: StatusBar | None = None

#: Debug text widget (created in ``run(args)``; ``None`` until then).
_debug_text: tk.Text | None = None

#: Web bridge pairing store + server (created in ``run(args)`` only when
#: ``--port`` is supplied; ``None`` means the web layer is off).  The operator
#: approval dialog reads the store to list/approve/deny pending friends.
_pairing_store: "PairingStore | None" = None
_web_server = None
#: Everything the web layer needs installed as one unit -- server, store, bus, controller
#: (see :func:`pasyans.app.start_bridge`).  Set in ``run(args)`` only when ``--port`` is given;
#: ``None`` means there is no loop to notify and version stamping is a no-op.
_bridge: "Bridge | None" = None
#: The pump itself, so callbacks can wake it after stamping a model version.
_app: "AppController | None" = None
# Owned by run(args): set from the status bar once the shell exists.
_status_msg: "tk.StringVar"

#: Native-resolution PIL faces, composed the first time a card is revealed and shared with
#: the web bridge's HTTP worker threads.  Owned by run(args); see :mod:`pasyans.faces` for why
#: this is one object with its own lock rather than a list plus a module-level lock.
_faces: "FaceStore"
#: Composes faces off the UI thread once :func:`main` builds it; ``_face_pump`` paints
#: what arrives.  Same lifecycle as ``_faces``, so just as non-Optional in practice.
_face_worker: "FaceWorker | None" = None
#: Slots waiting on a composed face: card index -> ``(x, y)``.  Touched from the Tk
#: thread only -- by :func:`_request_face` and :func:`_paint_ready_faces` -- so it
#: needs no lock of its own.
_waiting_faces: dict[int, tuple[int, int]] = {}


def _stamp_version(st: GuiState) -> None:
	"""Tell the pump that Tk has painted the current model state.

	Tk mutators call this after they repaint so :class:`~pasyans.app.AppController`
	skips its own redundant full-grid refresh.  A no-op when there is no web bridge, since
	then nothing reads the version cursor.
	"""
	if st.app is not None:
		st.app.stamp_version()


def _debug_dump(st: GuiState, x: int, y: int) -> None:
	"""Append one line of debug info about the card at *(x, y)*.

	Reports card index, native edge values ``[T,L,B,R]``, display rotation
	(with sign encoding intact), original deal rotation, match state
	(``match_count``/``match_rotations``) and the image source.  Safe to call before
	the widget exists (no-op).
	"""
	dt = st.debug_text
	if dt is None:
		return
	card = int(st.model.spread[x, y])
	if card == UNSET_CARD:
		line = f"({x},{y}) hidden"
	else:
		cl = st.model.card_list
		edges = list(map(int, cl[card])) if cl is not None else "?"
		line = f"({x},{y}) card={card} edges={edges} rots={int(st.model.rots[x, y])} org={int(st.model.org_rots[x, y])} mat={int(st.model.match_count[x, y])}/{int(st.model.match_rotations[x, y])} src={st.faces.source_of(card)}"
		# Compositor cards carry the *source* image numbers in their corners
		# (baked before the wedge split), which are a different ID space from
		# the card-list index above.  Report the plan entry so the dump line
		# names the numbers actually visible on the card.  ``WedgeCompositor``
		# fills its plan at build time; until then this part is absent.
		comp = st.compositor
		plan = getattr(comp, "plan", None)
		if plan is not None and card < len(plan):
			line += f" wedges={[int(w) for w in plan[card]]}"
	dt.configure(state="normal")
	dt.insert("1.0", line + "\n")
	dt.see("1.0")
	dt.configure(state="disabled")


############################################################################################################################
# UI callbacks
############################################################################################################################


def quit_clicked() -> None:
	"""Stop the web layer, destroy the Tk root and exit the process.

	The bridge is stopped first and from here rather than after ``mainloop``, because this is
	the only way the loop ends -- the close box (``WM_DELETE_WINDOW``), the Quit button and
	SIGINT/SIGTERM all arrive here -- so a caller that merely returned from ``mainloop`` would
	leave the server answering browser requests whose widgets had already been destroyed.
	:func:`_shutdown_bridge` is idempotent, so the fallback in :func:`run_gui_loop`'s teardown stays
	harmless if some future path does return instead.
	"""
	_shutdown_bridge()
	root.destroy()
	sys.exit(69)


def show_card_rot(st: GuiState, x: int, y: int, r: int) -> None:
	"""Rotate the card face at *(x, y)* and paste the result into ``pimages``.

		The :class:`~PIL.ImageTk.PhotoImage` is mutated in-place so the
		:class:`tk.Button` referencing it updates without an explicit
		``configure(image=…)`` call.

		Args:
		    x: Column index ``[0, GRID_SIZE)``.
		    y: Row index ``[0, GRID_SIZE)``.
		    r: Rotation in 90° steps (PIL convention: positive = CCW).

	Note:
		    * Does nothing if ``spread[x, y] == UNSET_CARD``.
		    * Does nothing if the card has no face yet (lazy generation has not run for this
		      index -- should not occur in normal flow because :func:`click_card` generates the
		      image before calling here).  It deliberately does not generate one itself: this
		      runs from repaint loops that must not block behind a composite.
	"""
	card = st.model.spread[x, y]
	if card == UNSET_CARD:
		return
	face = st.faces.get(card)
	if face is None:
		return
	paint_rotation(st.pimages[(y * GRID_COLS) + x], face, r)


def reset_cards(st: GuiState) -> None:
	"""Restore all placed cards to the rotation assigned at deal time.

	Re-seeds the RNG (mystical connection — user's timing of clicking Reset
	becomes part of the reading's entropy).

	INTENTIONAL: The user's timing when clicking Reset influences the reading
	by re-seeding the RNG. This is consistent with the "mystical connection"
	design where user interactions directly shape the entropy of the reading.
	"""
	# INTENTIONAL: Re-seed from system entropy on user action
	# See module docstring "RNG and the mystical connection"
	random.seed()
	st.seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			st.model.rots[x, y] = st.model.org_rots[x, y]
			show_card_rot(st, x, y, st.model.rots[x, y])
	st.status_msg.set("Cards reset to deal rotation.")
	st.model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version(st)


def zero_cards(st: GuiState) -> None:
	"""Set every revealed card to rotation ``0`` (upright).

	Re-seeds the RNG for the same mystical-coupling reason as
	:func:`reset_cards`.

	INTENTIONAL: User timing when clicking Zero becomes part of the reading's
	entropy chain, consistent with the "mystical connection" design.
	"""
	# INTENTIONAL: Re-seed from system entropy on user action
	# See module docstring "RNG and the mystical connection"
	random.seed()
	st.seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	st.model.rots.fill(0)
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			show_card_rot(st, x, y, st.model.rots[x, y])
	st.status_msg.set("All cards zeroed.")
	st.model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version(st)


def set_bttn_clrs(st: GuiState) -> None:
	"""Apply match-highlight borders to all matched cards.

	INTENTIONAL OVERLOAD: Uses sign encoding in ``rots`` to lock match-highlighted
	cards. A positive rotation value means "free to rotate"; a negative value means
	"locked" (rotation fixed by match). To distinguish locked rotation 0 from a
	"free" card, locked rotation 0 is stored as -4 (negating 0 would give 0,
	which is positive and indistinguishable from free).

	The visual composite -- shrink, rotation-aware resize, border ring -- lives in
	:func:`pasyans.app.compose_match_face`; this function only keeps the sign-encoding
	bookkeeping and pastes the result onto each slot's PhotoImage.

	.. todo::
	    When compositor is active, verify that the composite seam stays visually centred
	    after the ``(inner × inner)`` resize.
	"""
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			if st.model.match_count[x, y] > 0:
				card = st.model.spread[x, y]
				native = st.faces.get(card)
				if native is None:
					continue
				r = st.model.match_rotations[x, y]
				if r == 0:
					r = 4  # Negative zero is still zero; encode locked-zero rotations distinctly
				st.model.rots[x, y] = -r
				color = MATCH_COLORS.get(int(st.model.match_count[x, y]), (200, 200, 200))
				timg = compose_match_face(
					native,
					abs(int(st.model.rots[x, y])),
					card_size=st.card_size,
					mat_border=st.mat_border,
					nat_border=st.nat_border,
					natural=st.model.natural_matches[x, y],
					color=color,
					natural_color=NATURAL_COLOR,
				)
				st.pimages[(y * GRID_COLS) + x].paste(timg)


def match_cards(st: GuiState) -> None:
	"""Find all matches and apply highlight borders.

	Re-seeds the RNG (user's timing of clicking Show Matches is part of the
	reading's entropy chain).

	INTENTIONAL: User timing when clicking "Show Matches" influences the reading
	by re-seeding the RNG, consistent with the "mystical connection" design.
	The match highlighting itself does not change the card values, but the
	entropy from the user action is incorporated into the reading.

	"""
	# INTENTIONAL: Re-seed from system entropy on user action
	# See module docstring "RNG and the mystical connection"
	random.seed()
	st.seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	find_matches(st)
	set_bttn_clrs(st)
	_update_status(st)
	st.status_msg.set(f"{len(st.model.matches)} match(es) found.")
	st.model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version(st)


def find_matches(st: GuiState) -> None:
	"""Scan all placed cards for adjacent edge-complement matches.

	Clears and repopulates :data:`matches`, :data:`match_count`, :data:`match_rotations`,
	and :data:`current_values`.  Clearing at the top of every call prevents duplicate
	accumulation on repeated invocations.

	Edge-to-rotation maps
	~~~~~~~~~~~~~~~~~~~~~
	``mp00``/``mp10`` orient cards for a *horizontal* pair (left / right card).
	``mp01``/``mp11`` orient cards for a *vertical* pair (top / bottom card).

	Position codes in :data:`matches`
	~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
	* ``1`` — negative edge faces right   (horizontal, left card)
	* ``4`` — positive edge faces right   (horizontal, left card)
	* ``3`` — negative edge faces down    (vertical,   top card)
	* ``2`` — positive edge faces down    (vertical,   top card)
	"""
	st.model.find_matches()


def click_card(st: GuiState, x: int, y: int) -> None:
	"""Handle a player click on the card at grid position *(x, y)*.

	**Re-seeds the RNG on every call** — this is the "mystical connection"
	feature described in the module docstring.  The exact moment the player
	clicks determines what card is drawn and how it is oriented.

	State machine
	-------------
	* ``rots < 0``         → un-negate (reveal face-down or unlock matched card).
	* ``rots >= 0``        → advance rotation by one 90° step.
	* ``spread == UNSET_CARD`` → draw a card, generate its image lazily, assign
	                              a random initial rotation.

	Lazy image generation
	~~~~~~~~~~~~~~~~~~~~~
	When a new card slot is filled, its face is requested from the worker thread
	hanging off :data:`_faces` and painted when it lands; see
	:class:`pasyans.faces.FaceWorker`.  The window never waits on PIL: the slot
	wears a loading overlay while the composite runs, and cached cards draw
	immediately as ever.

	Args:
	    x: Column index ``[0, GRID_SIZE)``.
	    y: Row index ``[0, GRID_SIZE)``.
	"""
	# All state mutation is delegated to model.click() (Phase 2b, option (a)):
	# It owns the void check, the "mystical" RNG re-seed, reveal/rotate, the
	# draw and the version bump -- including the deck-empty bump, so Tk and
	# web clicks behave identically and remote views get a (state-neutral)
	# SSE repaint after a deck-empty click.
	result = st.model.click(x, y)

	if result.kind == "void":
		# Void cells are out of play: a click on one does nothing at all —
		# no reseed, no draw, no bump.  They are permanently-unassigned slots.
		return

	st.seed_var.set(f"seed: {random.getstate()[1][0]:010d}")

	if result.kind == "deck_empty":
		st.status_msg.set("Deck empty — no cards left to deal")
		# The model bumped version (option (a)); Tk has nothing to paint, so
		# stamp our poll cursor.  The SSE watcher keeps its own cursor, so
		# wake it to push the new deck state to browsers now.
		_stamp_version(st)
		if st.pairing_store is not None:
			st.pairing_store.notify_changed()
		return

	if result.kind == "drawn":
		card = result.drawn
		# ---- Lazy image generation ----------------------------------------
		# Hand the face to the worker thread; this never blocks.  If the face
		# must be composed the slot wears the loading overlay until
		# ``_face_pump`` paints the finished card, and if it is cached nothing
		# is queued -- either way the common tail below draws whatever exists
		# right now, instantly in the cached case.
		_request_face(st, x, y)
		st.status_msg.set(f"Card {card} revealed at ({x}, {y}).")

	_update_status(st)
	show_card_rot(st, x, y, st.model.rots[x, y])
	_debug_dump(st, x, y)
	_stamp_version(st)
	if st.pairing_store is not None:
		# Browser-visible state settled: push it.  A face still being composed
		# may briefly 404 its PNG; ``_face_pump`` bumps the version when one
		# lands, which re-pushes the board so browsers re-fetch and find it.
		st.pairing_store.notify_changed()


def show_match_details(st: GuiState) -> None:
	"""Clear existing interpretation labels and render a fresh match table.

	Hidden when ``card_defs`` is ``None`` (definitions CSV not found).

	For each entry in :data:`matches` (sorted by edge value), two rows are
	added to ``frm``:

	* Row A: edge value, card name (``card_defs[:, 6]``), position code, location.
	* Row B: interpretation text (``card_defs[:, pos_code]``) + short title
	  (``card_defs[:, 5]``).

	Re-seeds the RNG — the player's timing of clicking Show Details is part of
	the entropy chain.

	INTENTIONAL: User timing when clicking "Show Details" influences the reading
	by re-seeding the RNG, consistent with the "mystical connection" design.
	"""
	if st.card_defs is None:
		st.status_msg.set("No card definitions loaded (RGTCards.csv not found).")
		return

	# INTENTIONAL: Re-seed from system entropy on user action
	# See module docstring "RNG and the mystical connection"
	random.seed()
	st.seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	clear_labels(frm)
	find_matches(st)

	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			show_card_rot(st, x, y, abs(st.model.rots[x, y]))

	start_row = 10  # the table starts below the cards
	records: list[dict] = []
	rows: list[tuple[str, str]] = []
	for c in sorted(st.model.matches):
		# ``location`` encodes the cell as ``GRID_COLS * y + (x + 1)``; decode it
		# and read ``natural_matches`` so the marker matches the purple inset border.
		_loc = int(c[2]) - 1
		_nat = st.model.natural_matches[_loc % GRID_COLS, _loc // GRID_COLS]
		_nat_tag = "  ·  NATURAL" if _nat else ""
		_head = f"{c[0]} - {st.card_defs[c[0] - 1, 6]} in position {c[1]}    (location {c[2]}){_nat_tag}"
		_body = f"{st.card_defs[c[0] - 1, c[1]]}  [{st.card_defs[c[0] - 1, 5]}]"
		# Structured record for the browser: the same text Tk paints, but in
		# named fields so the page can lay it out (and read ``natural``) rather
		# than parse a blob.  Derived once, here, on the Details click.
		records.append(
			{
				"card": int(c[0]),
				"name": str(st.card_defs[c[0] - 1, 6]),
				"position": int(c[1]),
				"location": int(c[2]),
				"natural": bool(_nat),
				"interpretation": str(st.card_defs[c[0] - 1, c[1]]),
				"short_title": str(st.card_defs[c[0] - 1, 5]),
			}
		)
		rows.append((_head, _body))

	# Broadcast the same table to paired browser sessions as structured fields.
	# Per Q1 the match table itself stays Tk-only; the browser only ever sees
	# this revealed text.  Re-clicking recomputes against the cards on the board
	# now and pushes the fresh table.  No-op when the web bridge is off.
	if st.pairing_store is not None:
		st.pairing_store.set_details(records)

	render_label_table(frm, rows, columns=GRID_COLS, start_row=start_row)

	_update_status(st)
	st.status_msg.set(f"Details shown for {len(st.model.matches)} match(es).")


def save_session(st: GuiState) -> None:
	"""Dump the current session to a timestamped JSON file for debugging and
	reload/continue.

	Captures:
	  * ``card_list`` — the in-memory edge matrix (25x4).  Saved verbatim so an
	    on-the-fly deck (``--sources``) can be inspected or
	    reloaded even though it was never written to a CSV.
	  * ``board`` — every grid position with the card id sitting there (or
	    ``null`` if the post is still empty) and the currently displayed
	    rotation of each occupied post (raw signed ``rots`` value, so the lock
	    sign is preserved).

	The file lands in ``<script dir>/sessions/pasyans_<UTC timestamp>.json``.
	"""
	stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
	payload = build_payload(
		st.model.card_list,
		st.model.spread,
		st.model.rots,
		grid_rows=GRID_ROWS,
		grid_cols=GRID_COLS,
		deck_size=st.model.deck_size,
		saved_at=datetime.now().isoformat(timespec="seconds"),
		stamp=stamp,
	)
	st.sessions_dir.mkdir(exist_ok=True)
	out_path = st.sessions_dir / f"pasyans_{stamp}.json"
	out_path.write_text(json.dumps(payload, indent=2))
	st.status_msg.set(f"Session saved → {out_path.name}")


def load_session(st: GuiState) -> None:
	"""Open a previously saved session and restore the board from it.

	Shows a file dialog over the ``sessions/`` directory, then restores
	``card_list``, ``spread``, ``rots``, ``org_rots`` (and the seed display
	when the file carries one).  Locked negative rotations are re-displayed
	with ``abs()`` semantics, matching the lock handler, and match
	highlights are recomputed afterwards.  A file whose grid or deck size
	does not match this build is refused with a status message.
	"""
	global card_list, mystic_seed
	path = filedialog.askopenfilename(
		title="Open session",
		initialdir=str(st.sessions_dir),
		filetypes=[("JSON sessions", "*.json"), ("All files", "*")],
	)
	if not path:
		st.status_msg.set("Open cancelled")
		return
	try:
		data = json.loads(pathlib.Path(path).read_text())
		parsed = parse_session(data, grid_rows=GRID_ROWS, grid_cols=GRID_COLS, deck_size=st.model.deck_size)
	except (OSError, ValueError, KeyError) as exc:
		st.status_msg.set(f"Open failed: {exc}")
		return
	card_list = parsed.card_list
	st.model.card_list = card_list
	st.model.spread.fill(UNSET_CARD)
	st.model.rots.fill(UNSET_ROT)
	st.model.org_rots.fill(UNSET_ROT)
	for entry in parsed.board:
		if entry is None:
			continue
		x, y = int(entry["x"]), int(entry["y"])
		st.model.spread[x, y] = int(entry["card"])
		st.model.rots[x, y] = int(entry["rot"])
		st.model.org_rots[x, y] = int(entry["rot"])
	if parsed.seed is not None:
		mystic_seed = parsed.seed
		st.seed_var.set(f"seed: {mystic_seed:010d}")
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			if st.model.spread[x, y] != UNSET_CARD:
				show_card_rot(st, x, y, abs(int(st.model.rots[x, y])))
	set_bttn_clrs(st)
	st.status_msg.set(f"Session opened \u2190 {pathlib.Path(path).name}")
	st.model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version(st)


#: How often the Tk thread runs :func:`_event_pump`. This is the browser's
#: perceived input latency -- one lock, an empty list most ticks. The
#: remote-change check inside it is version-guarded, so sharing the fast
#: cadence costs nothing extra.
EVENT_PUMP_MS = 100

#: How often the Tk thread paints faces the worker has finished composing.  Faces
#: arrive rarely -- a reveal every few seconds at most -- so this latency is invisible;
#: the cost of draining an empty queue is a list swap under one small lock.
FACE_PUMP_MS = 100


def repaint_after_remote_change(st: GuiState) -> None:
	"""Bring the Tk board up to date with a model changed off this paint path.

	In the click-through-the-loop flow every mutation runs on this thread (see
	:class:`~pasyans.app.AppController`), so the board is normally already painted;
	this catches changes from other mutators (operator actions, reseed) and lazily
	requests any card face the browser payload now promises (``img: true``), exactly
	as ``click_card`` does for a click.

	Faces are requested here too because a card revealed only in the browser has no
	native-resolution image yet, and drawing it needs one.  Requesting never blocks --
	anything still awaiting composition wears a loading overlay, and
	:func:`_face_pump` paints finished faces as they land and re-pushes the board so
	the ``img: true`` promise is kept a beat later instead of never.

	It deliberately does NOT call ``set_bttn_clrs`` or ``find_matches``: those mutate
	state and belong to the click path, not to a repaint.
	"""
	if st.model is None or root is None:
		return

	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			card = int(st.model.spread[x, y])
			if card == UNSET_CARD:
				continue  # empty slot: left as drawn
			# ``rots`` sign-encodes state: positive is free, negative is match-locked,
			# so the magnitude is the rotation and every placed card shows its face.
			r = abs(int(st.model.rots[x, y]))
			if card >= st.faces.deck_size:  # see click_card: same guard
				print(f"[warn] repaint: card {card} outside face store", file=sys.stderr)
				continue
			_request_face(st, x, y)
			show_card_rot(st, x, y, r)  # skips slots whose face is still being composed
	_update_status(st)


def _request_face(st: GuiState, x: int, y: int) -> bool:
	"""Ask the face worker for *slot*'s card face; never block the UI on it.

	Empty and out-of-range slots are left alone.  When this call queues real work the
	slot gets the loading overlay and is remembered in ``_waiting_faces`` so
	:func:`_paint_ready_faces` can draw it when the composite lands.

	Returns:
	    ``True`` if a composite was queued -- the caller must not expect a drawable
	    face yet.  ``False`` means the face already exists (or someone asked first),
	    and drawing now works as well as ever.
	"""
	assert st.model is not None and st.face_worker is not None
	card = int(st.model.spread[x, y])
	if card == UNSET_CARD or card >= st.faces.deck_size:
		return False
	if st.face_worker.request(card):
		st.waiting_faces[card] = (x, y)
		_show_loading(st, x, y)
		return True
	return False


def _paint_ready_faces(st: GuiState) -> int:
	"""Draw faces the worker has finished composing; return how many were drawn.

	A slot whose card moved away mid-composite is dropped rather than chased -- the
	face stays cached and whatever draws that slot next finds it.  A failed composite
	draws nothing (its overlay lingers as an honest "this one broke"; the worker
	logged why).  Painting a slot covers its loading overlay, because
	``show_card_rot`` pastes over ``pimages[idx]``.  When anything was painted the
	model takes a state-neutral version bump: browsers saw ``img: true`` for a PNG
	that briefly 404'd, and only a new version makes the SSE writers re-push so they
	can re-fetch and find it.
	"""
	assert st.model is not None and st.face_worker is not None
	ready = st.face_worker.take_ready()
	painted = 0
	for card in ready:
		slot = st.waiting_faces.pop(card, None)
		if slot is None:
			continue
		x, y = slot
		if int(st.model.spread[x, y]) != card:
			continue  # the card moved on or away; the cache keeps the face anyway
		show_card_rot(st, x, y, abs(int(st.model.rots[x, y])))
		painted += 1
	if ready:
		if st.waiting_faces:
			# more faces still landing; keep the bar alive past this batch
			show_busy(st.status_bar, "Generating card faces...")
		else:
			clear_busy(st.status_bar)  # last waiter served
	if painted:
		st.model.version += 1
		_stamp_version(st)
		if st.pairing_store is not None:
			st.pairing_store.notify_changed()
	return painted


def _face_pump(st: GuiState) -> None:
	"""Paint arrived faces, then reschedule.

	Unlike :func:`_event_pump` this runs whether or not the web bridge does: keeping
	the window from waiting on PIL is the whole point, with or without viewers.
	"""
	_paint_ready_faces(st)
	root.after(FACE_PUMP_MS, partial(_face_pump, st))


def _arm_signal_handlers() -> None:
	"""Route SIGINT/SIGTERM through :func:`quit_clicked`.

	A Ctrl-C in the terminal then takes the same path as clicking the close box: the web layer
	is stopped, the window destroyed and the process exited with 69 -- so it leaves no port
	bound and prints no traceback, which is also what `make gui-smoke` asserts on SIGTERM.
	"""

	def _signal_handler(signum: int, frame: object) -> None:
		quit_clicked()

	signal.signal(signal.SIGINT, _signal_handler)
	signal.signal(signal.SIGTERM, _signal_handler)


def _shutdown_bridge() -> None:
	"""Stop the web layer after the mainloop exits; no-op when it never started."""
	global _web_server
	if _web_server is not None:
		_web_server.shutdown()
		_web_server.server_close()
		_web_server = None


class _PumpHost(Protocol):
	"""The part of the root widget the loop touches: schedule a callback, then block.

	Structural on purpose.  ``tk.Tk`` satisfies it by having those two methods, and a test can hand in a stand-in
	without building a window -- which is what makes this tail reachable from a test at all.
	"""

	def after(self, delay_ms: int, callback: Callable[[], None], /) -> object: ...

	def mainloop(self) -> None: ...


def run_gui_loop(root: _PumpHost, pumps: list[tuple[int, Callable[[], None]]]) -> None:
	"""Arm the signal handlers and the periodic timers, block until the window closes, stop the web layer.

	``pumps`` are ``(delay_ms, callback)`` pairs scheduled on ``root`` before the loop starts.  The caller
	decides who ticks: the face pump always runs, the event pump only exists when a bridge was started.

	Every normal way out of the loop -- Quit button, close box, SIGINT/SIGTERM -- funnels into quit_clicked(),
	which stops the web layer itself and exits the process, so this tail is the fallback for a mainloop that
	returns or raises without them: an error inside a Tk callback, or an interpreter torn down from under us.
	Hence ``finally``, where the original had a straight-line call no exit path reached -- which is also why
	those two lines show as uncovered.  Stopping the web layer must not depend on which exit route was taken,
	and quit_clicked() usually got here first anyway; _shutdown_bridge() is idempotent, so twice costs nothing.
	"""
	_arm_signal_handlers()  # Ctrl-C and SIGTERM take the quit path instead of killing us mid-write
	for delay_ms, pump in pumps:
		root.after(delay_ms, pump)
	try:
		root.mainloop()
	finally:
		_shutdown_bridge()


def run(args: argparse.Namespace) -> None:
	"""Build the deck, construct the GUI and drive the Tk mainloop for parsed ``args``.

	Everything that used to be reached only by running the script is now callable: hand it an
	argument namespace -- from :func:`parse_args`, from a config file, or built directly in a
	test -- and it prepares the deck, opens the window and blocks until the loop ends. State
	that another scope resolves by name is still published to module globals below, because the
	Tk callbacks read those at call time.
	"""
	global \
		_app, \
		_bridge, \
		_debug_text, \
		_face_worker, \
		_faces, \
		_loading_overlay, \
		_pairing_store, \
		_status_bar, \
		_seed_var, \
		_status_matches, \
		_status_msg, \
		_status_revealed, \
		_web_server, \
		card_defs, \
		card_list, \
		card_size, \
		compositor, \
		frm, \
		mat_border, \
		model, \
		pimages, \
		root

	# Route the package's diagnostics (deck build, defs loading, web bridge) to
	# stdout/stderr.  Library modules log via pasyans.log; the app configures here.
	# Console level from --log-level / config 'log-level'; optional rotating log
	# file from --log-file / config 'log'. Both resolved back in parse_args().
	configure_logging(
		level_from_name(args.log_level),
		log_file=args.log_file,
		max_bytes=args.log_max_bytes,
		backup_count=args.log_backup_count,
	)

	# A parser is rebuilt here purely so prepare_deck can render its one usage-style error
	# (--void with a bad pair) exactly as argparse did before the parser moved out to ``build_parser``; nothing is
	# re-parsed.
	_deck = prepare_deck(build_parser(), args)

	GRID_ROWS, GRID_COLS = _deck.grid_rows, _deck.grid_cols
	# The live dicts are cleared before republishing so a second call (a test driving ``run()``
	# twice in one process) cannot inherit the previous run's overrides.
	void_cells.clear()
	void_cells.update(_deck.void_cells)
	slot_images.clear()
	slot_images.update(_deck.slot_images)
	card_size = _deck.card_size
	mat_border = _deck.mat_border
	card_list = _deck.card_list
	card_defs = _deck.card_defs
	compositor = _deck.compositor

	mode_code = run_cli_mode(args, _deck)
	if mode_code is not None:
		raise SystemExit(mode_code)

	############################################################################################################################
	# Tkinter window, theme, and layout
	############################################################################################################################

	shell = build_shell(on_close=quit_clicked)
	root = shell.root
	frm = shell.content_frame
	_seed_var = shell.seed_var

	# ---------------------------------------------------------------------------
	# Status bar  (sits below the canvas container, above the window bottom)
	# ---------------------------------------------------------------------------
	bar = build_status_bar(root)
	_status_revealed = bar.revealed
	_status_matches = bar.matches
	_status_msg = bar.message
	_status_bar = bar  # the busy bar comes and goes through app.show_busy()/clear_busy()

	############################################################################################################################
	# Game state
	############################################################################################################################

	# No seed here — intentional.  The first user click will seed via random.seed()
	# creating the mystical link between player timing and the reading.
	# Game state.  Nothing is seeded here on purpose (module docstring section
	# "RNG and the mystical connection"); what the three objects are for is documented on
	# :class:`pasyans.app.GameState`.
	_game = build_game_state(card_list, GRID_ROWS, GRID_COLS, void_cells, compositor)
	model, _faces, _face_worker = _game.model, _game.faces, _game.worker

	# One provider for every face-down slot, shared by the Tk view and any web viewer so both agree
	# on which art a slot shows; app.prepare_board_art covers the order these three steps have to
	# happen in and why.  pimages and the overlay stay module globals: the reveal paths paste into them.
	_art = prepare_board_art(
		args,
		root=root,
		slot_images=slot_images,
		card_size=card_size,
		rows=GRID_ROWS,
		cols=GRID_COLS,
		showing_back=lambda x, y: int(model.spread[x, y]) == UNSET_CARD,
	)
	_back_assigner = _art.assigner
	pimages, _loading_overlay = _art.pimages, _art.overlay

	############################################################################################################################
	# Widget construction
	############################################################################################################################

	# ---------------------------------------------------------------------------
	# Card grid, control bar and debug transcript (pasyans.app.build_board)
	# ---------------------------------------------------------------------------
	store = _pairing_store  # local alias: mypy keeps the None-guard inside the closure below
	_widgets = build_board(
		shell,
		rows=GRID_ROWS,
		cols=GRID_COLS,
		card_size=card_size,
		void_cells=void_cells,
		images=pimages,
		callbacks=BodyCallbacks(
			click=lambda x, y: click_card(gui_state, x, y),
			reset=lambda: reset_cards(gui_state),
			zero=lambda: zero_cards(gui_state),
			matches=lambda: match_cards(gui_state),
			details=None if card_defs is None else lambda: show_match_details(gui_state),  # no definitions CSV -> button built but disabled
			save=lambda: save_session(gui_state),
			open_session=lambda: load_session(gui_state),
			friends=(lambda: open_pairing_dialog(root, store, _web_server)) if store is not None else None,
			quit=quit_clicked,
		),
		debug=args.debug,
	)
	body = _widgets.body
	_debug_text = _widgets.debug_text  # read-only transcript; None without --debug keeps the dumper silent

	# ---------------------------------------------------------------------------
	# Web bridge (D12: starts only when --port is supplied; otherwise no web
	# layer and the app behaves exactly as before).  Loopback-bound by default.
	# ---------------------------------------------------------------------------
	_bridge = enable_web_bridge(
		args,
		model=model,
		faces=_faces,
		card_defs=card_defs,
		slot_images=slot_images,
		card_size=card_size,
		back_assigner=_back_assigner,
		# Late-bound on ``gui_state``: the state object carries the bridge, so
		# it can only be built once this call returns; the sinks fire later.
		click_sink=lambda x, y: click_card(gui_state, x, y),
		reset_sink=lambda: reset_cards(gui_state),
		repaint_fn=lambda: repaint_after_remote_change(gui_state),
	)
	if _bridge is not None:
		_web_server, _pairing_store, _app = _bridge.server, _bridge.pairing_store, _bridge.controller
		body.enable_pairing(lambda: open_pairing_dialog(root, _pairing_store, _web_server))
		print(f"[web] bridge listening on http://127.0.0.1:{args.port}/", file=sys.stderr)
	# Board-side state handed explicitly to every callback that touches the board
	# (docs/PLAN-modular-event-loop-refactor.md section 14.3).  Built once the whole
	# cluster exists -- deck, shell, bridge -- because it is frozen and carries the
	# web layer too; from here on the board callbacks read only through it.  The
	# module globals stay populated until the shutdown paths migrate off them.
	sessions_dir = pathlib.Path(__file__).resolve().parent / "sessions"
	gui_state = GuiState(
		model=model,
		faces=_faces,
		pimages=pimages,
		slot_images=slot_images,
		card_size=card_size,
		mat_border=mat_border,
		nat_border=nat_border,
		seed_var=_seed_var,
		status_msg=_status_msg,
		status_revealed=_status_revealed,
		status_matches=_status_matches,
		sessions_dir=sessions_dir,
		face_worker=_face_worker,
		waiting_faces=_waiting_faces,
		loading_overlay=_loading_overlay,
		status_bar=_status_bar,
		debug_text=_debug_text,
		pairing_store=_pairing_store,
		web_server=_web_server,
		bridge=_bridge,
		app=_app,
		card_defs=card_defs,
		compositor=compositor,
	)

	# Two timers tick while the window is open, both re-arming themselves so a burst of moves cannot stack
	# callbacks against state that has already moved on.  The face pump paints faces the worker finishes
	# composing and always runs, because not waiting on PIL matters with or without viewers; the event pump
	# only exists once a bridge is up, and then owns remote clicks by moving them off the store onto the bus.
	pumps: list[tuple[int, Callable[[], None]]] = [(FACE_PUMP_MS, partial(_face_pump, gui_state))]
	if _bridge is not None:
		pumps.append((EVENT_PUMP_MS, partial(_event_pump, gui_state)))
	run_gui_loop(root, pumps)


def _event_pump(st: GuiState) -> None:
	"""Run one :class:`~pasyans.app.AppController` pass, then re-arm.

	The ordering, the FIFO drain and the version guard all live in the controller so they can
	be exercised headlessly; this function only keeps the Tk ``after`` loop turning. It is
	scheduled solely while the web bridge is up, so ``_app`` is always set when it fires.
	"""
	st.app.step()  # type: ignore[union-attr]  # scheduled only while the bridge is up
	root.after(EVENT_PUMP_MS, partial(_event_pump, st))


def main() -> None:
	"""Console entry point: turn ``sys.argv`` into an argument namespace and run it.

	Kept thin on purpose -- ``pypasyans`` in ``pyproject.toml`` points here, and anything that
	already has an argument namespace should call :func:`run` instead.
	"""
	run(parse_args(build_parser()))


if __name__ == "__main__":
	main()
