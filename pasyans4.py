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

import json
import pathlib
import random
import signal
import sys
import tkinter as tk
from datetime import datetime
from tkinter import filedialog

# ---------------------------------------------------------------------------
# Third-party
# ---------------------------------------------------------------------------
import numpy as np
from PIL import Image, ImageDraw, ImageTk

from pasyans import backs as _backs
from pasyans.app import (
	AppController,
	BodyCallbacks,
	Bridge,
	StatusBar,
	attach_content_to_canvas,
	build_body,
	build_debug_panel,
	build_shell,
	build_status_bar,
	clear_busy,
	clear_labels,
	render_label_table,
	show_busy,
	start_bridge,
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
	default_void_slot_images,
	parse_args,
	resolve_back_mode,
	resolve_slot_images,
	resolve_void_pairs,
)
from pasyans.deck import (
	DECK_SIZE,
	DEFAULT_GRID_COLS,
	DEFAULT_GRID_ROWS,
	GRID_SIZE,
	MATCH_COLORS,
	UNSET_CARD,
	UNSET_ROT,
	WedgeCompositor,
)
from pasyans.faces import FaceStore, FaceWorker
from pasyans.gui_data import find_defs_csv, load_card_defs, load_or_generate_card_list
from pasyans.gui_dialogs import open_pairing_dialog
from pasyans.imageio import require_readable
from pasyans.log import configure_logging, level_from_name
from pasyans.model import BoardModel, rotation_angle
from pasyans.resources import bundled_sources_dir
from pasyans.session_store import build_payload, parse_session
from pasyans.webserver import PairingStore
from pasyans.webview import make_card_png_provider

# ---------------------------------------------------------------------------
# Module metadata  (consumed by setuptools, Sphinx autodoc, and CI pipelines)
# ---------------------------------------------------------------------------
__all__: list[str] = []  # nothing is intended to be imported from this module

#: Board geometry (rows x cols).  Defaults to a square GRID_SIZE grid and is
#: overwritten from --rows/--cols in main().  Independent of DECK_SIZE: cards
#: run out (cells > cards) or go unused (cards > cells).
GRID_ROWS: int = DEFAULT_GRID_ROWS
GRID_COLS: int = DEFAULT_GRID_COLS

#: Purple inset ring drawn just inside the match-count border on a *natural*
#: match (a pair dealt already in its matching rotation).  Thinner than the
#: match border so both rings stay visible.
NATURAL_COLOR = (128, 0, 128)
nat_border: int = 3

#: Cells excluded from play via ``--void`` (normalised in main()).  A set of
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
def _diag_self_test() -> int:
	"""Verify the invariants that, if broken, silently produce bad cards.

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
	plan = getattr(compositor, "plan", None)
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
		g = GRID_SIZE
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
				card_list.shape == (DECK_SIZE, 4) and card_list.dtype == np.byte,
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


def _show_loading(x: int, y: int) -> None:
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
	pimages[idx].paste(_loading_overlay)
	show_busy(_status_bar, "Generating card image…")


def _hide_loading() -> None:
	"""Stop the progress bar and remove it from the status bar."""
	clear_busy(_status_bar)


############################################################################################################################
# Status bar update helpers
############################################################################################################################


def _update_status() -> None:
	"""Refresh the status bar counts from current game state.

	Counts revealed cards (``spread != UNSET_CARD``) and total found matches
	(``len(matches)``).  Safe to call at any point; reads only global state.
	"""
	revealed = int(np.sum(model.spread != UNSET_CARD))
	_status_revealed.set(f"Revealed: {revealed} / {model.deck_size}")
	_status_matches.set(f"Matches: {len(model.matches)}")


############################################################################################################################
# Debug dump helpers
############################################################################################################################

#: Status strip (created in ``main()``; ``None`` until then).  The busy bar hangs off this.
_status_bar: StatusBar | None = None

#: Debug text widget (created in ``main()``; ``None`` until then).
_debug_text: tk.Text | None = None

#: Web bridge pairing store + server (created in ``main()`` only when
#: ``--port`` is supplied; ``None`` means the web layer is off).  The operator
#: approval dialog reads the store to list/approve/deny pending friends.
_pairing_store: "PairingStore | None" = None
_web_server = None
#: Everything the web layer needs installed as one unit -- server, store, bus, controller
#: (see :func:`pasyans.app.start_bridge`).  Set in ``main()`` only when ``--port`` is given;
#: ``None`` means there is no loop to notify and version stamping is a no-op.
_bridge: "Bridge | None" = None
#: The pump itself, so callbacks can wake it after stamping a model version.
_app: "AppController | None" = None
# Owned by main(): set from the status bar once the shell exists.
_status_msg: "tk.StringVar"

#: Native-resolution PIL faces, composed the first time a card is revealed and shared with
#: the web bridge's HTTP worker threads.  Owned by main(); see :mod:`pasyans.faces` for why
#: this is one object with its own lock rather than a list plus a module-level lock.
_faces: "FaceStore"
#: Composes faces off the UI thread once :func:`main` builds it; ``_face_pump`` paints
#: what arrives.  Same lifecycle as ``_faces``, so just as non-Optional in practice.
_face_worker: "FaceWorker | None" = None
#: Slots waiting on a composed face: card index -> ``(x, y)``.  Touched from the Tk
#: thread only -- by :func:`_request_face` and :func:`_paint_ready_faces` -- so it
#: needs no lock of its own.
_waiting_faces: dict[int, tuple[int, int]] = {}


def _stamp_version() -> None:
	"""Tell the pump that Tk has painted the current model state.

	Tk mutators call this after they repaint so :class:`~pasyans.app.AppController`
	skips its own redundant full-grid refresh.  A no-op when there is no web bridge, since
	then nothing reads the version cursor.
	"""
	if _app is not None:
		_app.stamp_version()


def _debug_dump(x: int, y: int) -> None:
	"""Append one line of debug info about the card at *(x, y)*.

	Reports card index, native edge values ``[T,L,B,R]``, display rotation
	(with sign encoding intact), original deal rotation, match state
	(``match_count``/``match_rotations``) and the image source.  Safe to call before
	the widget exists (no-op).
	"""
	if _debug_text is None:
		return
	card = int(model.spread[x, y])
	if card == UNSET_CARD:
		line = f"({x},{y}) hidden"
	else:
		edges = list(map(int, card_list[card])) if card_list is not None else "?"
		line = f"({x},{y}) card={card} edges={edges} rots={int(model.rots[x, y])} org={int(model.org_rots[x, y])} mat={int(model.match_count[x, y])}/{int(model.match_rotations[x, y])} src={_faces.source_of(card)}"
		# Compositor cards carry the *source* image numbers in their corners
		# (baked before the wedge split), which are a different ID space from
		# the card-list index above.  Report the plan entry so the dump line
		# names the numbers actually visible on the card.  ``WedgeCompositor``
		# fills its plan at build time; until then this part is absent.
		comp = globals().get("compositor")
		plan = getattr(comp, "plan", None)
		if plan is not None and card < len(plan):
			line += f" wedges={[int(w) for w in plan[card]]}"
	_debug_text.configure(state="normal")
	_debug_text.insert("1.0", line + "\n")
	_debug_text.see("1.0")
	_debug_text.configure(state="disabled")


############################################################################################################################
# UI callbacks
############################################################################################################################


def quit_clicked() -> None:
	"""Destroy the Tk root and exit the process cleanly."""
	root.destroy()
	sys.exit(69)


def show_card_rot(x: int, y: int, r: int) -> None:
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
	card = model.spread[x, y]
	if card == UNSET_CARD:
		return
	face = _faces.get(card)
	if face is None:
		return
	imgobj = face.rotate(rotation_angle(r))
	pimages[(y * GRID_COLS) + x].paste(imgobj)


def reset_cards() -> None:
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
	_seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			model.rots[x, y] = model.org_rots[x, y]
			show_card_rot(x, y, model.rots[x, y])
	_status_msg.set("Cards reset to deal rotation.")
	model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version()


def zero_cards() -> None:
	"""Set every revealed card to rotation ``0`` (upright).

	Re-seeds the RNG for the same mystical-coupling reason as
	:func:`reset_cards`.

	INTENTIONAL: User timing when clicking Zero becomes part of the reading's
	entropy chain, consistent with the "mystical connection" design.
	"""
	# INTENTIONAL: Re-seed from system entropy on user action
	# See module docstring "RNG and the mystical connection"
	random.seed()
	_seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	model.rots.fill(0)
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			show_card_rot(x, y, model.rots[x, y])
	_status_msg.set("All cards zeroed.")
	model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version()


def set_bttn_clrs() -> None:
	"""Apply match-highlight borders to all matched cards.

	INTENTIONAL OVERLOAD: Uses sign encoding in ``rots`` to lock match-highlighted
	cards. A positive rotation value means "free to rotate"; a negative value means
	"locked" (rotation fixed by match). To distinguish locked rotation 0 from a
	"free" card, locked rotation 0 is stored as -4 (negating 0 would give 0,
	which is positive and indistinguishable from free).

	For each cell where ``match_count[x, y] > 0``:

	* Locks the card's rotation into ``match_rotations[x, y]`` by storing it as
	  a negative value in ``rots``.  Rotation ``0`` is stored as ``-4``
	  to avoid ``-0 == 0`` (which would be indistinguishable from "free").
	* Shrinks the card image by ``mat_border`` pixels on each side.
	* Composites a solid-colour border using :data:`MATCH_COLORS`.

	.. todo::
	    When the compositor is active, verify that the composite seam stays
	    visually centred after the ``(inner × inner)`` shrink.
	"""
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			if model.match_count[x, y] > 0:
				card = model.spread[x, y]
				native = _faces.get(card)
				if native is None:
					continue
				r = model.match_rotations[x, y]
				if r == 0:
					r = 4  # -0 == 0 would be "free"; store as -4 instead
				model.rots[x, y] = -r

				inner = card_size - (2 * mat_border)
				imgobj = native.resize((inner, inner))
				imgobj = imgobj.rotate(rotation_angle(abs(int(model.rots[x, y]))))

				color = MATCH_COLORS.get(int(model.match_count[x, y]), (200, 200, 200))
				timg = Image.new("RGB", (card_size, card_size), color)
				if model.natural_matches[x, y]:
					# Natural match: a purple inset ring just inside the match
					# border.  The card face is inset one ``nat_border`` further
					# so both rings stay visible.
					ImageDraw.Draw(timg).rectangle(
						[
							mat_border,
							mat_border,
							card_size - 1 - mat_border,
							card_size - 1 - mat_border,
						],
						outline=NATURAL_COLOR,
						width=nat_border,
					)
					face = inner - (2 * nat_border)
					imgobj = native.resize((face, face))
					imgobj = imgobj.rotate(rotation_angle(abs(int(model.rots[x, y]))))

					timg.paste(imgobj, (mat_border + nat_border, mat_border + nat_border))
				else:
					timg.paste(imgobj, (mat_border, mat_border))
				pimages[(y * GRID_COLS) + x].paste(timg)


def match_cards() -> None:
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
	_seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	find_matches()
	set_bttn_clrs()
	_update_status()
	_status_msg.set(f"{len(model.matches)} match(es) found.")
	model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version()


def find_matches() -> None:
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
	model.find_matches()


def click_card(x: int, y: int) -> None:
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
	result = model.click(x, y)

	if result.kind == "void":
		# Void cells are out of play: a click on one does nothing at all —
		# no reseed, no draw, no bump.  They are permanently-unassigned slots.
		return

	_seed_var.set(f"seed: {random.getstate()[1][0]:010d}")

	if result.kind == "deck_empty":
		_status_msg.set("Deck empty — no cards left to deal")
		# The model bumped version (option (a)); Tk has nothing to paint, so
		# stamp our poll cursor.  The SSE watcher keeps its own cursor, so
		# wake it to push the new deck state to browsers now.
		_stamp_version()
		if _pairing_store is not None:
			_pairing_store.notify_changed()
		return

	if result.kind == "drawn":
		card = result.drawn
		# ---- Lazy image generation ----------------------------------------
		# Hand the face to the worker thread; this never blocks.  If the face
		# must be composed the slot wears the loading overlay until
		# ``_face_pump`` paints the finished card, and if it is cached nothing
		# is queued -- either way the common tail below draws whatever exists
		# right now, instantly in the cached case.
		_request_face(x, y)
		_status_msg.set(f"Card {card} revealed at ({x}, {y}).")

	_update_status()
	show_card_rot(x, y, model.rots[x, y])
	_debug_dump(x, y)
	_stamp_version()
	if _pairing_store is not None:
		# Browser-visible state settled: push it.  A face still being composed
		# may briefly 404 its PNG; ``_face_pump`` bumps the version when one
		# lands, which re-pushes the board so browsers re-fetch and find it.
		_pairing_store.notify_changed()


def show_match_details() -> None:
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
	if card_defs is None:
		_status_msg.set("No card definitions loaded (RGTCards.csv not found).")
		return

	# INTENTIONAL: Re-seed from system entropy on user action
	# See module docstring "RNG and the mystical connection"
	random.seed()
	_seed_var.set(f"seed: {random.getstate()[1][0]:010d}")
	clear_labels(frm)
	find_matches()

	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			show_card_rot(x, y, abs(model.rots[x, y]))

	start_row = 10  # the table starts below the cards
	records: list[dict] = []
	rows: list[tuple[str, str]] = []
	for c in sorted(model.matches):
		# ``location`` encodes the cell as ``GRID_COLS * y + (x + 1)``; decode it
		# and read ``natural_matches`` so the marker matches the purple inset border.
		_loc = int(c[2]) - 1
		_nat = model.natural_matches[_loc % GRID_COLS, _loc // GRID_COLS]
		_nat_tag = "  ·  NATURAL" if _nat else ""
		_head = f"{c[0]} - {card_defs[c[0] - 1, 6]} in position {c[1]}    (location {c[2]}){_nat_tag}"
		_body = f"{card_defs[c[0] - 1, c[1]]}  [{card_defs[c[0] - 1, 5]}]"
		# Structured record for the browser: the same text Tk paints, but in
		# named fields so the page can lay it out (and read ``natural``) rather
		# than parse a blob.  Derived once, here, on the Details click.
		records.append(
			{
				"card": int(c[0]),
				"name": str(card_defs[c[0] - 1, 6]),
				"position": int(c[1]),
				"location": int(c[2]),
				"natural": bool(_nat),
				"interpretation": str(card_defs[c[0] - 1, c[1]]),
				"short_title": str(card_defs[c[0] - 1, 5]),
			}
		)
		rows.append((_head, _body))

	# Broadcast the same table to paired browser sessions as structured fields.
	# Per Q1 the match table itself stays Tk-only; the browser only ever sees
	# this revealed text.  Re-clicking recomputes against the cards on the board
	# now and pushes the fresh table.  No-op when the web bridge is off.
	if _pairing_store is not None:
		_pairing_store.set_details(records)

	render_label_table(frm, rows, columns=GRID_COLS, start_row=start_row)

	_update_status()
	_status_msg.set(f"Details shown for {len(model.matches)} match(es).")


def save_session() -> None:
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
		card_list,
		model.spread,
		model.rots,
		grid_rows=GRID_ROWS,
		grid_cols=GRID_COLS,
		deck_size=model.deck_size,
		saved_at=datetime.now().isoformat(timespec="seconds"),
		stamp=stamp,
	)
	sessions_dir = pathlib.Path(__file__).resolve().parent / "sessions"
	sessions_dir.mkdir(exist_ok=True)
	out_path = sessions_dir / f"pasyans_{stamp}.json"
	out_path.write_text(json.dumps(payload, indent=2))
	_status_msg.set(f"Session saved → {out_path.name}")


def load_session() -> None:
	"""Open a previously saved session and restore the board from it.

	Shows a file dialog over the ``sessions/`` directory, then restores
	``card_list``, ``spread``, ``rots``, ``org_rots`` (and the seed display
	when the file carries one).  Locked negative rotations are re-displayed
	with ``abs()`` semantics, matching the lock handler, and match
	highlights are recomputed afterwards.  A file whose grid or deck size
	does not match this build is refused with a status message.
	"""
	global card_list, mystic_seed
	sessions_dir = pathlib.Path(__file__).resolve().parent / "sessions"
	path = filedialog.askopenfilename(
		title="Open session",
		initialdir=str(sessions_dir),
		filetypes=[("JSON sessions", "*.json"), ("All files", "*")],
	)
	if not path:
		_status_msg.set("Open cancelled")
		return
	try:
		data = json.loads(pathlib.Path(path).read_text())
		parsed = parse_session(data, grid_rows=GRID_ROWS, grid_cols=GRID_COLS, deck_size=model.deck_size)
	except (OSError, ValueError, KeyError) as exc:
		_status_msg.set(f"Open failed: {exc}")
		return
	card_list = parsed.card_list
	model.card_list = card_list
	model.spread.fill(UNSET_CARD)
	model.rots.fill(UNSET_ROT)
	model.org_rots.fill(UNSET_ROT)
	for entry in parsed.board:
		if entry is None:
			continue
		x, y = int(entry["x"]), int(entry["y"])
		model.spread[x, y] = int(entry["card"])
		model.rots[x, y] = int(entry["rot"])
		model.org_rots[x, y] = int(entry["rot"])
	if parsed.seed is not None:
		mystic_seed = parsed.seed
		_seed_var.set(f"seed: {mystic_seed:010d}")
	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			if model.spread[x, y] != UNSET_CARD:
				show_card_rot(x, y, abs(int(model.rots[x, y])))
	set_bttn_clrs()
	_status_msg.set(f"Session opened \u2190 {pathlib.Path(path).name}")
	model.version += 1  # push Tk change to all web views via the SSE poll
	_stamp_version()


#: How often the Tk thread runs :func:`_event_pump`. This is the browser's
#: perceived input latency -- one lock, an empty list most ticks. The
#: remote-change check inside it is version-guarded, so sharing the fast
#: cadence costs nothing extra.
EVENT_PUMP_MS = 100

#: How often the Tk thread paints faces the worker has finished composing.  Faces
#: arrive rarely -- a reveal every few seconds at most -- so this latency is invisible;
#: the cost of draining an empty queue is a list swap under one small lock.
FACE_PUMP_MS = 100


def repaint_after_remote_change() -> None:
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
	if model is None or root is None:
		return

	for x in range(GRID_COLS):
		for y in range(GRID_ROWS):
			card = int(model.spread[x, y])
			if card == UNSET_CARD:
				continue  # empty slot: left as drawn
			# ``rots`` sign-encodes state: positive is free, negative is match-locked,
			# so the magnitude is the rotation and every placed card shows its face.
			r = abs(int(model.rots[x, y]))
			if card >= _faces.deck_size:  # see click_card: same guard
				print(f"[warn] repaint: card {card} outside face store", file=sys.stderr)
				continue
			_request_face(x, y)
			show_card_rot(x, y, r)  # skips slots whose face is still being composed
	_update_status()


def _request_face(x: int, y: int) -> bool:
	"""Ask the face worker for *slot*'s card face; never block the UI on it.

	Empty and out-of-range slots are left alone.  When this call queues real work the
	slot gets the loading overlay and is remembered in ``_waiting_faces`` so
	:func:`_paint_ready_faces` can draw it when the composite lands.

	Returns:
	    ``True`` if a composite was queued -- the caller must not expect a drawable
	    face yet.  ``False`` means the face already exists (or someone asked first),
	    and drawing now works as well as ever.
	"""
	assert model is not None and _face_worker is not None
	card = int(model.spread[x, y])
	if card == UNSET_CARD or card >= _faces.deck_size:
		return False
	if _face_worker.request(card):
		_waiting_faces[card] = (x, y)
		_show_loading(x, y)
		return True
	return False


def _paint_ready_faces() -> int:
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
	assert model is not None and _face_worker is not None
	ready = _face_worker.take_ready()
	painted = 0
	for card in ready:
		slot = _waiting_faces.pop(card, None)
		if slot is None:
			continue
		x, y = slot
		if int(model.spread[x, y]) != card:
			continue  # the card moved on or away; the cache keeps the face anyway
		show_card_rot(x, y, abs(int(model.rots[x, y])))
		painted += 1
	if ready:
		if _waiting_faces:
			# more faces still landing; keep the bar alive past this batch
			show_busy(_status_bar, "Generating card faces...")
		else:
			clear_busy(_status_bar)  # last waiter served
	if painted:
		model.version += 1
		_stamp_version()
		if _pairing_store is not None:
			_pairing_store.notify_changed()
	return painted


def _face_pump() -> None:
	"""Paint arrived faces, then reschedule.

	Unlike :func:`_event_pump` this runs whether or not the web bridge does: keeping
	the window from waiting on PIL is the whole point, with or without viewers.
	"""
	_paint_ready_faces()
	root.after(FACE_PUMP_MS, _face_pump)


def _arm_signal_handlers() -> None:
	"""Route SIGINT/SIGTERM through :func:`quit_clicked`.

	A Ctrl-C in the terminal then takes the same path as clicking the close box:
	the mainloop returns and :func:`_shutdown_bridge` gets to stop the web server
	cleanly, so the process exits without a traceback.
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


def main() -> None:
	"""Build the deck, construct the GUI, and run the Tk mainloop.

	All state lives in module globals (declared below) because the Tk
	callbacks defined above reference them by name at call time.
	"""
	global \
		_app, \
		_bridge, \
		_card_back_pil, \
		_debug_text, \
		_details_btn, \
		_face_worker, \
		_faces, \
		_ld_cx, \
		_ld_cy, \
		_ld_drw, \
		_ld_r, \
		_loading_overlay, \
		_parser, \
		_pairing_store, \
		_status_bar, \
		_seed_var, \
		_status_matches, \
		_status_msg, \
		_status_revealed, \
		_web_server, \
		args, \
		bttn_spread, \
		c, \
		card_defs, \
		card_list, \
		card_size, \
		cols, \
		compositor, \
		container, \
		f, \
		face, \
		faces, \
		flat, \
		frm, \
		gap, \
		h, \
		header_frm, \
		i, \
		ids, \
		mat_border, \
		model, \
		on_disk, \
		out, \
		pimages, \
		plan, \
		pool, \
		r, \
		root, \
		rows, \
		sheet, \
		status_frm, \
		t0, \
		w, \
		x_scrollbar, \
		y_scrollbar

	_parser = build_parser()
	args = parse_args(_parser)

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

	global GRID_ROWS, GRID_COLS
	GRID_ROWS = args.rows
	GRID_COLS = args.cols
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
			void_cells.update(resolve_void_pairs(_parsed, rows=GRID_ROWS, cols=GRID_COLS))
		except OSError as exc:
			_parser.error(f"--void-file: {exc}")
		except (TypeError, ValueError) as exc:
			_parser.error(f"--void-file: {exc}")
	if args.void:
		try:
			_parsed = json.loads(args.void)
			if not isinstance(_parsed, list):
				raise TypeError("expected a JSON list of [col, row] pairs")
			void_cells.update(resolve_void_pairs(_parsed, rows=GRID_ROWS, cols=GRID_COLS))
		except (json.JSONDecodeError, TypeError, ValueError) as exc:
			_parser.error(f"--void: {exc}")

	# Per-slot background images, same shape as --void-file but each entry carries an
	# image path: [[col, row, "imgpath"], ...].  A null imgpath clears that slot.
	if args.slot_img_file is not None:
		try:
			_slot_raw = json.loads(args.slot_img_file.read_text(encoding="utf-8"))
			if not isinstance(_slot_raw, list):
				raise TypeError("expected a JSON list of [col, row, imgpath] entries")
			_slots = resolve_slot_images(_slot_raw, rows=GRID_ROWS, cols=GRID_COLS)
			# Named art has to decode now: an unreadable path is reported by name through the
			# ValueError arm below instead of surfacing as a PIL traceback when the board builds.
			require_readable(_slots.values())
			slot_images.update(_slots)
		except OSError as exc:
			_parser.error(f"--slot-img-file: {exc}")
		except (TypeError, ValueError) as exc:
			_parser.error(f"--slot-img-file: {exc}")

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
	card_defs_csv = find_defs_csv(pathlib.Path(args.source_images)) if args.source_images is not None else None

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

	if args.dry_run:
		plan = getattr(compositor, "plan", None)
		if plan is None:
			print("dry run: no in-memory deck (--sources not given); faces come from procedural placeholders.")
		else:
			flat = [w for card in plan for w in card]
			print(f"dry run: {len(plan)} faces, {len(flat)} wedge slots, {len(set(flat))} distinct wedges   seed={args.seed}")
			print(f"  wedge-once   : {len(set(flat)) == len(flat)}")
			print(f"  sibling-free : {all(len({abs(w) for w in c}) == 4 for c in plan)}")
			for i, ids in enumerate(plan):
				print(f"  face {i:2d}   T{ids[0]:+4d}  R{ids[1]:+4d}  B{ids[2]:+4d}  L{ids[3]:+4d}")
		raise SystemExit(0)

	if args.self_test:
		raise SystemExit(1 if _diag_self_test() else 0)

	if args.list_sources:
		if args.source_images is None:
			print("--list-sources needs --sources <dir>", file=sys.stderr)
			raise SystemExit(2)
		from pasyans import compose as _cs

		pool = _cs.load_pool(args.source_images)  # rejections are warned on stderr
		print(f"{args.source_images}: {len(pool)} sources accepted")
		on_disk = len(list(args.source_images.glob("*.png")))
		print(f"{on_disk} png files on disk, {len(pool)} accepted, {on_disk - len(pool)} skipped or duplicate-numbered")
		if len(pool) < 2 * deck_size:
			print(f"NOTE: a sibling-free deck of {deck_size} cards needs {2 * deck_size} distinct images; have {len(pool)}.")
		raise SystemExit(0)

	if args.dump_cards:
		plan = getattr(compositor, "plan", None)
		if plan is None:
			print(
				"--dump-cards needs --sources <dir> so a deck exists in memory",
				file=sys.stderr,
			)
			raise SystemExit(2)
		import time as _time

		from pasyans import compose as _cs

		out = args.dump_cards
		out.mkdir(parents=True, exist_ok=True)
		t0 = _time.time()
		faces = []
		for i in range(len(compositor.plan)):
			face = compositor.generate_face(i).convert("RGB")  # the engine's own path
			_cs.label_card(face, plan[i]).save(out / f"face-{i:02d}.png")
			faces.append(face)
		cols, gap = GRID_SIZE, 8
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
		print(f"wrote {len(faces)} faces + sheet.png + back.png to {out} in {_time.time() - t0:.1f}s")
		raise SystemExit(0)

	# ---------------------------------------------------------------------------
	# --dry-run: report the in-memory deck and exit BEFORE any Tk window exists.
	# Composing faces is lazy, so this stays fast -- it prints the deck plan and the
	# two deck disciplines without touching a single pixel.
	# ---------------------------------------------------------------------------
	if args.dry_run:
		plan = getattr(compositor, "plan", None)
		if plan is None:
			print("dry run: no in-memory deck (--sources not given); faces come from procedural placeholders.")
		else:
			flat = [w for card in plan for w in card]
			print(f"dry run: {len(plan)} faces, {len(flat)} wedge slots, {len(set(flat))} distinct wedges")
			print(f"  wedge-once    : {len(set(flat)) == len(flat)}")
			print(f"  sibling-free  : {all(len({abs(w) for w in c}) == 4 for c in plan)}")
			print(f"  seed          : {args.seed}")
			for i, ids in enumerate(plan):
				print(f"  face {i:2d}   T{ids[0]:+4d}  R{ids[1]:+4d}  B{ids[2]:+4d}  L{ids[3]:+4d}")

	############################################################################################################################
	# Tkinter window, theme, and layout
	############################################################################################################################

	shell = build_shell(on_close=quit_clicked)
	root = shell.root
	container = shell.container
	frm = shell.content_frame
	x_scrollbar = shell.x_scrollbar
	y_scrollbar = shell.y_scrollbar
	header_frm = shell.header_frm
	_seed_var = shell.seed_var

	# ---------------------------------------------------------------------------
	# Status bar  (sits below the canvas container, above the window bottom)
	# ---------------------------------------------------------------------------
	bar = build_status_bar(root)
	status_frm = bar.frame
	_status_revealed = bar.revealed
	_status_matches = bar.matches
	_status_msg = bar.message
	_status_bar = bar  # the busy bar comes and goes through app.show_busy()/clear_busy()

	############################################################################################################################
	# Game state
	############################################################################################################################

	# No seed here — intentional.  The first user click will seed via random.seed()
	# creating the mystical link between player timing and the reading.
	# See module docstring section "RNG and the mystical connection".

	#: Flat list of card-grid :class:`tk.Button` widgets in row-major order
	#: (index = ``y * GRID_SIZE + x``).
	bttn_spread = []

	#: Single shared engine (``pasyans.model.BoardModel``).  It owns all board
	#: buffers outright (spread, rots, org_rots, current_values, match_rotations,
	#: natural_matches, match_count, matches, deck) -- there is no separate set of
	#: module globals to alias.  The view functions read/write ``model.X``.
	model = BoardModel(card_list, GRID_ROWS, GRID_COLS, void_cells)

	#: Card faces, generated lazily on first reveal and cached here; owns the lock that
	#: web workers share.  Index = card number.  See :mod:`pasyans.faces`.
	_faces = FaceStore(model.deck_size, compositor)

	#: Composes requested faces off this thread so no click ever waits on PIL;
	#: ``_face_pump`` paints what lands.  Daemon thread -- see :class:`FaceWorker`.
	_face_worker = FaceWorker(_faces)

	# Shared GUI card-back provider: auto-discovers ./backs/ under the web dir and
	# --source-images (plus any --back-dir), falling back to the procedural lattice.
	# Built once here so the Tk view and any web viewers agree per face-down slot.
	# Card-back mode comes from --card-backs; the roots below are only consulted by
	# modes that use your own art ('sources').
	_back_mode = resolve_back_mode(args)
	_back_roots = [str(pathlib.Path(__file__).resolve().parent / "pasyans" / "web")]
	if args.source_images:
		_back_roots.append(args.source_images)
	_back_seed = args.back_seed if args.back_seed is not None else (args.seed if args.seed is not None else random.randrange(1 << 30))
	_back_assigner = _backs.build_back_assigner(
		mode=_back_mode,
		roots=_back_roots,
		extra_dirs=args.back_dir,
		seed=_back_seed,
		sz=card_size,
	)
	print(f"[gui] card backs: {_back_mode}; {len(_back_assigner)} asset(s); seed={_back_seed}", file=sys.stderr)
	#: Tk photo images for every slot, filled below (module global: reveal paths paste into them).
	pimages = []
	#: One back image at card size, used as the base of the "loading" overlay.
	_card_back_pil = _back_assigner.assign(0, 0).frames[0].convert("RGBA")

	############################################################################################################################
	# Image initialisation — card backs for all slots
	############################################################################################################################

	# All slots start showing the card-back pattern.  The actual face is pasted in
	# lazily when the player first reveals that slot.
	for _y in range(GRID_ROWS):
		for _x in range(GRID_COLS):
			if (_x, _y) in slot_images:
				# Custom slot background, scaled to fit (deck/grid independent).
				_base = Image.open(slot_images[(_x, _y)]).convert("RGB").resize((card_size, card_size))
			else:
				_base = _back_assigner.assign(_x, _y).frames[0].convert("RGB").resize((card_size, card_size))
			pimages.append(ImageTk.PhotoImage(_base.copy()))

	############################################################################################################################
	# Loading indicator helpers
	############################################################################################################################

	#: Loading overlay PIL image — card back with a semi-transparent "..." centre.
	_loading_overlay = _card_back_pil.copy()
	_ld_drw = ImageDraw.Draw(_loading_overlay)
	_ld_cx = card_size // 2
	_ld_cy = card_size // 2
	_ld_r = card_size // 6
	_ld_drw.ellipse(
		[_ld_cx - _ld_r, _ld_cy - _ld_r, _ld_cx + _ld_r, _ld_cy + _ld_r],
		fill=(30, 22, 60, 200),
		outline=(180, 145, 60),
		width=2,
	)
	_ld_drw.text((_ld_cx - 10, _ld_cy - 8), "...", fill=(180, 145, 60))

	############################################################################################################################
	# Widget construction
	############################################################################################################################

	# ---------------------------------------------------------------------------
	# Card grid + control bar (built by :func:`pasyans.app.build_body`)
	# ---------------------------------------------------------------------------
	store = _pairing_store  # local alias: mypy keeps the None-guard inside the closure below
	body = build_body(
		shell,
		rows=GRID_ROWS,
		cols=GRID_COLS,
		card_size=card_size,
		void_cells=void_cells,
		images=pimages,
		callbacks=BodyCallbacks(
			click=click_card,
			reset=reset_cards,
			zero=zero_cards,
			matches=match_cards,
			details=None if card_defs is None else show_match_details,  # no definitions CSV -> button built but disabled
			save=save_session,
			open_session=load_session,
			friends=(lambda: open_pairing_dialog(root, store, _web_server)) if store is not None else None,
			quit=quit_clicked,
		),
	)
	bttn_spread = list(body.card_buttons)
	_details_btn = body.details
	# by _debug_dump() on every card click.  Disabled for typing; _debug_dump
	# enables it only for the duration of each insert.
	# ---------------------------------------------------------------------------
	# Read-only transcript that _debug_dump() appends to on every card click; None without
	# --debug, which is what keeps the dumper silent.
	_debug_text = build_debug_panel(frm, row=body.control_row + 2, columnspan=GRID_COLS, visible=args.debug)

	# ---------------------------------------------------------------------------
	# Embed the finished body in the scrollable canvas (must be last)
	# ---------------------------------------------------------------------------
	attach_content_to_canvas(shell)

	# ---------------------------------------------------------------------------
	# Web bridge (D12: starts only when --port is supplied; otherwise no web
	# layer and the app behaves exactly as before).  Loopback-bound by default.
	# ---------------------------------------------------------------------------
	if args.port is not None:
		_bridge = start_bridge(
			model,
			port=args.port,
			session_ttl=args.session_ttl,
			card_defs=card_defs,
			card_png=make_card_png_provider(_faces),
			slot_images=slot_images,
			card_size=card_size,
			back_assigner=_back_assigner,
			click_sink=click_card,
			reset_sink=reset_cards,
			repaint_fn=repaint_after_remote_change,
		)
		_web_server, _pairing_store, _app = _bridge.server, _bridge.pairing_store, _bridge.controller
		body.enable_pairing(lambda: open_pairing_dialog(root, _pairing_store, _web_server))
		print(f"[web] bridge listening on http://127.0.0.1:{args.port}/", file=sys.stderr)
		# The pump now owns remote clicks: it moves them off the store onto the bus each tick.
		root.after(EVENT_PUMP_MS, _event_pump)
	_arm_signal_handlers()
	# Paint faces the worker finishes composing; unlike the event pump this always
	# runs, because not waiting on PIL matters with or without viewers.
	root.after(FACE_PUMP_MS, _face_pump)
	root.mainloop()
	_shutdown_bridge()


def _event_pump() -> None:
	"""Run one :class:`~pasyans.app.AppController` pass, then re-arm.

	The ordering, the FIFO drain and the version guard all live in the controller so they can
	be exercised headlessly; this function only keeps the Tk ``after`` loop turning. It is
	scheduled solely while the web bridge is up, so ``_app`` is always set when it fires.
	"""
	_app.step()  # type: ignore[union-attr]  # scheduled only while the bridge is up
	root.after(EVENT_PUMP_MS, _event_pump)


if __name__ == "__main__":
	main()
