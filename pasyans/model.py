"""
pasyans.model -- pure board state for the Pasyans engines.

Phase 0 of the Web Server Plan (docs/archive/WEB_BRIDGE_PLAN.md): a faithful, Tk-free
extraction of the board state and rules that currently live as module globals
and free functions in ``pasyans4.py``.  This module holds **only** the model
(numpy state + the mystical RNG); it imports no Tkinter, PIL, or file-dialog
code.  The GUI keeps its own globals for now and is *not* yet rewired to use
this class -- that is a later, behaviour-preserving slice.

State arrays (all ``(grid_cols, grid_rows)`` numpy.byte unless noted)
    spread    card id sitting in each cell; ``UNSET_CARD`` (-1) when empty.
    rots      display rotation, sign-encoded (see below).
    org_rots  rotation assigned at deal time (``reset`` restores to this).
    match_count   how many matches a cell participates in.
    match_rotations  rotation that displays a match; cleared to the sentinel ``-5``.
    current_values     the edge value that produced the match.
    natural_matches      1 when a cell is part of a *natural* match — both cards of the
              pair were dealt already in their match rotation; else 0.
    matches   list of ``[edge_value, position_code, grid_position]``.
    deck      list of remaining card ids (drawn from on first click).
    void_cells  set of ``(x, y)`` slots excluded from play.

``rots`` sign encoding (INTENTIONAL OVERLOAD, copied from pasyans4.py)
    ``rots < 0``   hidden (``UNSET_ROT`` sentinel) or locked by a match.
    ``rots >= 0``  visible and free to rotate.
    A locked rotation-0 is stored as ``-4`` because ``-0 == 0`` would be
    indistinguishable from a free card.

RNG and the mystical connection
--------------------------------
``random.seed()`` (system-entropy reseed) is called on *every* user interaction.
This is an **intentional design feature**: the exact moment the user clicks each
card re-seeds the random state, creating a direct coupling between the timing
of the user's actions and the outcome of the reading.  Do not remove this
behaviour without discussion.

The model reseeds the *global* ``random`` module exactly as ``pasyans4.py``
does, so a later rewire of the GUI onto this class is behaviour-identical.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from typing import NamedTuple

import numpy as np

from pasyans.deck import UNSET_CARD, UNSET_ROT

__all__ = ["BoardModel"]

#: ``match_rotations`` clear sentinel (INTENTIONAL: not ``UNSET_ROT``; copied verbatim
#: from ``find_matches`` in pasyans4.py so the extraction stays faithful).
_MAT_ROTS_CLEAR = -5

# Edge-to-rotation maps (INTENTIONAL OVERLOAD).  Edge column ``i`` sits at slot
# ``i`` at rotation 0 and rotation ``r`` moves slot ``s`` to ``(s + r) % 4``.
# Each table gives the CCW rotation bringing a matching edge to face its
# partner: ``(edge + r) % 4 == facing`` (pinned by tests/test_deck.py).
_MP00 = [3, 2, 1, 0]  # left card  of horizontal pair: edge i faces right (slot 3)
_MP10 = [1, 0, 3, 2]  # right card of horizontal pair: edge j faces left  (slot 1)
_MP01 = [2, 1, 0, 3]  # top card   of vertical pair:   edge i faces down  (slot 2)
_MP11 = [0, 3, 2, 1]  # bottom card of vertical pair:  edge j faces up    (slot 0)


def rotation_angle(rot: int) -> int:
	"""Convert a ``rots`` step to clockwise degrees in ``[0, 360)``.

	Both front-ends and the web bridge need this to draw a rotated face, and each used to
	write ``rot * 90`` by hand.  The conversion is here because it belongs to the sign
	encoding above: callers reach it straight after reading ``rots``, which is an integer
	Numpy array, and multiplying a narrow dtype by 90 overflows -- ``np.int8(4) * 90``
	wraps to ``160`` instead of ``360``.  Widening through :func:`int` first keeps that
	silent corruption out of every call site.

	Args:
	    rot: Rotation step, typically ``rots[x, y]`` with ``rots >= 0``.

	Returns:
	    Degrees to rotate the native-resolution image clockwise.
	"""
	return (int(rot) * 90) % 360


class ClickResult(NamedTuple):
	"""Outcome of one :meth:`BoardModel.click`.

	``drawn`` is the id of a newly drawn card, else ``None``.  ``kind`` is one
	of ``"drawn"`` / ``"deck_empty"`` / ``"rotated"`` / ``"void"`` so the view can tell an
	empty-deck click from a rotation without re-deriving it.
	"""

	drawn: int | None
	kind: str


class BoardModel:
	"""Pure Pasyans board: numpy state + rules, no Tkinter.

	Args:
	    card_list: ``(DECK_SIZE, 4)`` numpy.byte edge matrix (source of truth
	        for wedge values; column ``i`` is CCW slot ``i``).
	    grid_rows: number of grid rows.
	    grid_cols: number of grid columns.
	    void_cells: iterable of ``(x, y)`` slots excluded from play.
	"""

	def __init__(
		self,
		card_list: np.ndarray,
		grid_rows: int,
		grid_cols: int,
		void_cells: Iterable[tuple[int, int]] | None = None,
	) -> None:
		self.card_list = card_list
		self.grid_rows = grid_rows
		self.grid_cols = grid_cols
		self.void_cells = set(void_cells) if void_cells else set()
		self.deck_size = int(card_list.shape[0])

		self.spread = np.full((grid_cols, grid_rows), UNSET_CARD, dtype=np.byte)
		self.rots = np.full((grid_cols, grid_rows), UNSET_ROT, dtype=np.byte)
		self.org_rots = np.zeros((grid_cols, grid_rows), dtype=np.byte)
		self.match_rotations = np.zeros((grid_cols, grid_rows), dtype=np.byte)
		self.natural_matches = np.zeros((grid_cols, grid_rows), dtype=np.byte)
		self.current_values = np.full((grid_cols, grid_rows), UNSET_ROT, dtype=np.byte)
		self.match_count = np.zeros((grid_cols, grid_rows), dtype=np.byte)
		self.matches: list[list[int]] = []
		self.deck: list[int] = list(range(self.deck_size))

		#: Monotonic change counter.  Bumped by every board-mutating operation
		#: so the web bridge can push ``{version}`` over SSE (Web Server Plan,
		#: Phase 2 / D10).  Never reset, even across ``reset()``/``zero()``.
		self.version: int = 0

	def find_matches(self) -> None:
		"""Scan all placed cards for adjacent edge-complement matches.

		Clears and repopulates :attr:`matches`, :attr:`match_count`,
		:attr:`match_rotations`, and :attr:`current_values`.  Permissive matching: ANY edge on
		card ``a`` matches ANY edge on an adjacent card ``b`` when the values
		sum to zero.  Position codes in :attr:`matches` are
		``[edge_value, position_code, grid_position]`` where ``position_code``
		is ``1``/``4`` (neg/pos faces right, horizontal) or ``3``/``2``
		(neg/pos faces down, vertical) and ``grid_position`` is
		``grid_cols * y + (x + 1)`` (INTENTIONAL TRIXY DATA USE: the same
		formula is used for both orientations).
		"""
		self.matches.clear()
		self.current_values.fill(UNSET_ROT)
		self.match_count.fill(0)
		self.match_rotations.fill(_MAT_ROTS_CLEAR)
		self.natural_matches.fill(0)

		for x in range(self.grid_cols):
			for y in range(self.grid_rows):
				a = self.spread[x, y]
				if a < 0:
					continue

				# ---- Right neighbour (horizontal pair) ----
				if x < self.grid_cols - 1:
					b = self.spread[x + 1, y]
					if b >= 0:
						for i in range(4):
							for j in range(4):
								if (self.card_list[a, i] + self.card_list[b, j]) == 0:
									x1, y1 = x + 1, y
									self.match_count[x, y] += 1
									self.match_count[x1, y1] += 1
									a1 = abs(self.card_list[a, i])
									self.current_values[x, y] = self.card_list[a, i]
									self.current_values[x1, y1] = self.card_list[b, j]
									self.match_rotations[x, y] = _MP00[i]
									self.match_rotations[x1, y1] = _MP10[j]
									# Natural match: both cards were dealt already
									# in the rotation that produces this match.
									if self.org_rots[x, y] == _MP00[i] and self.org_rots[x1, y1] == _MP10[j]:
										self.natural_matches[x, y] = 1
										self.natural_matches[x1, y1] = 1
									if not any(a2[0] == a1 for a2 in self.matches):
										self.matches.append(
											[
												a1,
												1 if (self.card_list[a, i] < 0) else 4,
												self.grid_cols * y + (x + 1),
											]
										)

				# ---- Bottom neighbour (vertical pair) ----
				if y < self.grid_rows - 1:
					b = self.spread[x, y + 1]
					if b >= 0:
						for i in range(4):
							for j in range(4):
								if (self.card_list[a, i] + self.card_list[b, j]) == 0:
									x1, y1 = x, y + 1
									self.match_count[x, y] += 1
									self.match_count[x1, y1] += 1
									a1 = abs(self.card_list[a, i])
									self.current_values[x, y] = self.card_list[a, i]
									self.current_values[x1, y1] = self.card_list[b, j]
									self.match_rotations[x, y] = _MP01[i]
									self.match_rotations[x1, y1] = _MP11[j]
									# Natural match: both cards were dealt already
									# in the rotation that produces this match.
									if self.org_rots[x, y] == _MP01[i] and self.org_rots[x1, y1] == _MP11[j]:
										self.natural_matches[x, y] = 1
										self.natural_matches[x1, y1] = 1
									if not any(a2[0] == a1 for a2 in self.matches):
										self.matches.append(
											[
												a1,
												3 if (self.card_list[a, i] < 0) else 2,
												self.grid_cols * y + (x + 1),
											]
										)

	def click(self, x: int, y: int) -> ClickResult:
		"""Handle a click on cell *(x, y)*; mutate state only (no rendering).

		Re-seeds the global RNG (mystical connection).  Reveals/unlocks a hidden
		or locked card (``rots < 0`` -> ``abs``), otherwise advances a free
		card's rotation.  On the first click of an empty cell, draws a card from
		:attr:`deck` and assigns its deal rotation.

		Returns a :class:`ClickResult`: ``drawn`` is the id of a newly drawn card
		(else ``None``); ``kind`` is ``"drawn"`` / ``"deck_empty"`` / ``"rotated"`` / ``"void"``
		so the view can branch without re-deriving the outcome.
		(void cell, deck empty, or the cell was already occupied).  The GUI uses
		the return value to trigger lazy image generation.
		"""
		if (x, y) in self.void_cells:
			return ClickResult(None, "void")

		# INTENTIONAL: re-seed from system entropy on every interaction.
		random.seed()

		card = self.spread[x, y]
		r = self.rots[x, y]

		if r < 0:
			# Hidden (UNSET_ROT sentinel) or locked (negative match rotation):
			# reveal / unlock without changing the stored rotation.
			self.rots[x, y] = abs(r)
		else:
			# Visible and free: advance rotation.
			self.rots[x, y] = (r + 1) % 4
		if card == UNSET_CARD:
			# ---- First click on this slot: draw ----------------------------
			if not self.deck:
				self.version += 1
				return ClickResult(None, "deck_empty")
			card_idx = random.randrange(len(self.deck))
			r1 = random.randrange(4)
			self.rots[x, y] = r1
			self.org_rots[x, y] = r1
			self.spread[x, y] = self.deck[card_idx]
			del self.deck[card_idx]
			# Bump version LAST, after the draw has mutated spread/deck, so a
			# Tk/browser poll that observes the new version always sees a
			# fully-drawn cell (no lost update where the version changed but
			# the draw hadn't landed yet).
			self.version += 1
			return ClickResult(int(self.spread[x, y]), "drawn")

		self.version += 1
		return ClickResult(None, "rotated")

	def reset(self) -> None:
		"""Restore every placed card to its deal-time rotation (re-seeds RNG)."""
		random.seed()
		self.rots[:] = self.org_rots
		self.version += 1

	def zero(self) -> None:
		"""Set every revealed card to rotation ``0`` (re-seeds RNG)."""
		random.seed()
		self.rots.fill(0)
		self.version += 1

	def set_bttn_clrs(self) -> None:
		"""Lock match-highlighted cards by negating ``rots`` (pure state part).

		A positive ``rots`` means free; a negative value means locked by a match.
		Locked rotation 0 is stored as ``-4`` (negating 0 gives 0, which would be
		indistinguishable from a free card).
		The GUI used to skip cells whose card face had not been composed yet, which would
		have left such a cell unlocked here; that gap closed when faces moved into
		:class:`~pasyans.faces.FaceStore`, whose ``ensure`` generates on demand, so
		locking every matched cell is now simply correct.
		"""
		for x in range(self.grid_cols):
			for y in range(self.grid_rows):
				if self.match_count[x, y] > 0:
					r = int(self.match_rotations[x, y])
					if r == 0:
						r = 4  # -0 == 0 would be "free"; store as -4 instead
					self.rots[x, y] = -r

	def match_cards(self) -> None:
		"""Find all matches and lock their borders (re-seeds RNG)."""
		random.seed()
		self.find_matches()
		self.set_bttn_clrs()
		self.version += 1

	# ---- Serialization (pure; file I/O stays in the GUI for now) -----------

	def board_dict(self) -> dict:
		"""Serializable board: grid dims, deck size, edge matrix, and cells.

		Each board cell is ``{"x", "y", "card", "rot", "natural", "void"}`` with
		``card``/``rot`` ``None`` for empty cells.  Mirrors the ``board`` list
		written by ``save_session`` in ``pasyans4.py``.
		"""
		board = []
		for x in range(self.grid_cols):
			for y in range(self.grid_rows):
				card = int(self.spread[x, y])
				occupied = card != UNSET_CARD
				board.append(
					{
						"x": x,
						"y": y,
						"card": card if occupied else None,
						"rot": int(self.rots[x, y]) if occupied else None,
						"natural": bool(self.natural_matches[x, y]) if occupied else False,
						# Out-of-play slot: nothing can be dealt or played here.
						"void": (x, y) in self.void_cells,
					}
				)
		return {
			"grid_rows": int(self.grid_rows),
			"grid_cols": int(self.grid_cols),
			"deck_size": int(self.deck_size),
			"card_list": self.card_list.tolist(),
			"board": board,
		}

	def to_session_dict(self) -> dict:
		"""Full session payload (adds wall-clock stamps around :meth:`board_dict`)."""
		from datetime import datetime

		stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
		payload = self.board_dict()
		payload["saved_at"] = datetime.now().isoformat(timespec="seconds")
		payload["stamp"] = stamp
		return payload

	def load_session_dict(self, data: dict) -> None:
		"""Restore board state from a session payload (pure; no file I/O).

		Validates grid/deck dimensions, then repopulates ``card_list``,
		``spread``, and ``rots``.  Mirrors the state mutation in
		``load_session`` in ``pasyans4.py`` (minus the file dialog).
		"""
		if int(data["grid_rows"]) != self.grid_rows or int(data["grid_cols"]) != self.grid_cols or int(data["deck_size"]) != self.deck_size:
			raise ValueError(f"session is {data['grid_cols']}x{data['grid_rows']} deck {data['deck_size']}, app is {self.grid_cols}x{self.grid_rows} deck {self.deck_size}")
		self.card_list = np.array(data["card_list"], dtype=np.byte)
		self.spread[:] = UNSET_CARD
		self.rots[:] = UNSET_ROT
		for cell in data["board"]:
			if cell["card"] is not None:
				x, y = int(cell["x"]), int(cell["y"])
				self.spread[x, y] = int(cell["card"])
				self.rots[x, y] = int(cell["rot"])
