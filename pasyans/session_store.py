"""Pure session serialization for Pasyans games.

This module owns the *shape* of a saved-session document so the format is unit-
testable headlessly and future schema changes have one home. It performs no file
I/O, reads no clock, and touches no Tkinter -- callers supply timestamps and do
the disk/dialog work. The surrounding glue stays in ``pasyans4``.

A saved session looks like::

	{
	  "saved_at": "<iso8601>",
	  "stamp":    "<YYYYmmdd_HHMMSS>",
	  "grid_rows": 5, "grid_cols": 5, "deck_size": 25,
	  "card_list": [ ... ],
	  "board":     [ {"x": 0, "y": 0, "card": 7, "rot": -3}, ... ]
	}

Empty cells carry ``"card": null`` / ``"rot": null``. An optional top-level
``"seed"`` is honoured on load but not currently written by the app (see plan
§9.8); ``build_payload`` mirrors that behaviour rather than silently changing it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .deck import UNSET_CARD

__all__ = ["ParsedSession", "build_board", "build_payload", "parse_session"]


@dataclass(frozen=True)
class ParsedSession:
	"""Validated contents of a saved-session document."""

	card_list: np.ndarray
	board: list[dict[str, Any]]
	seed: int | None


def build_board(
	spread: np.ndarray,
	rots: np.ndarray,
	grid_rows: int,
	grid_cols: int,
) -> list[dict[str, Any]]:
	"""Return the grid as a flat list of cell dicts, column-major (x then y).

	Occupied cells record their card id and rotation; empty cells are ``None``.
	Iteration order matches the historical writer exactly (outer ``x``, inner ``y``).
	"""
	board: list[dict[str, Any]] = []
	for x in range(grid_cols):
		for y in range(grid_rows):
			card = int(spread[x][y])
			occupied = card != UNSET_CARD
			board.append(
				{
					"x": x,
					"y": y,
					"card": card if occupied else None,
					"rot": int(rots[x][y]) if occupied else None,
				}
			)
	return board


def build_payload(
	card_list: np.ndarray,
	spread: np.ndarray,
	rots: np.ndarray,
	*,
	grid_rows: int,
	grid_cols: int,
	deck_size: int,
	saved_at: str,
	stamp: str,
) -> dict[str, Any]:
	"""Assemble a JSON-ready session document from current game state.

	Deterministic given its inputs: timestamps are passed in by the caller so tests
	need no clock. Field set/order intentionally matches what ``load_session`` reads.
	"""
	return {
		"saved_at": saved_at,
		"stamp": stamp,
		"grid_rows": int(grid_rows),
		"grid_cols": int(grid_cols),
		"deck_size": int(deck_size),
		"card_list": np.asarray(card_list).tolist(),
		"board": build_board(spread, rots, grid_rows, grid_cols),
	}


def parse_session(
	data: dict[str, Any],
	*,
	grid_rows: int,
	grid_cols: int,
	deck_size: int,
) -> ParsedSession:
	"""Validate a decoded session document against this build's dimensions.

	Raises ``ValueError`` on a dimension mismatch and ``KeyError`` on missing
	required keys -- both surface to the user through the caller's status line.
	"""
	if int(data["grid_rows"]) != grid_rows or int(data["grid_cols"]) != grid_cols or int(data["deck_size"]) != deck_size:
		raise ValueError(f"session is {data['grid_rows']}x{data['grid_cols']} / {data['deck_size']} cards, this build is {grid_rows}x{grid_cols} / {deck_size}")
	new_card_list = np.array(data["card_list"], dtype=np.byte)
	seed = int(data["seed"]) if "seed" in data else None
	return ParsedSession(new_card_list, data["board"], seed)
