"""Headless tests for the pure session-store format layer."""

from __future__ import annotations

import numpy as np
import pytest

from pasyans.deck import UNSET_CARD
from pasyans.session_store import (
	ParsedSession,
	build_board,
	build_payload,
	parse_session,
)


def _grid(rows: int, cols: int, placed: dict[tuple[int, int], tuple[int, int]]):
	"""Build (spread, rots) int8 grids of shape [cols, rows] with sentinels empty."""
	spread = np.full((cols, rows), UNSET_CARD, dtype=np.int8)
	rots = np.full((cols, rows), 0, dtype=np.int8)
	for (x, y), (card, rot) in placed.items():
		spread[x][y] = card
		rots[x][y] = rot
	return spread, rots


def test_build_board_is_column_major_with_none_for_empty():
	spread, rots = _grid(2, 2, {(0, 0): (7, -3), (1, 1): (4, 2)})
	board = build_board(spread, rots, grid_rows=2, grid_cols=2)
	assert len(board) == 4
	# outer x, inner y -> (0,0),(0,1),(1,0),(1,1)
	assert board[0] == {"x": 0, "y": 0, "card": 7, "rot": -3}
	assert board[1] == {"x": 0, "y": 1, "card": None, "rot": None}
	assert board[3] == {"x": 1, "y": 1, "card": 4, "rot": 2}


def test_default_grid_shape_still_works():
	spread, rots = _grid(5, 5, {(2, 2): (12, 1)})
	payload = build_payload(
		np.arange(25, dtype=np.int8),
		spread,
		rots,
		grid_rows=5,
		grid_cols=5,
		deck_size=25,
		saved_at="2026-11-30T00:00:00",
		stamp="20261130_000000",
	)
	assert payload["grid_rows"] == 5 and payload["grid_cols"] == 5
	assert payload["deck_size"] == 25
	assert len(payload["board"]) == 25


def test_six_by_six_thirtysix_is_supported_without_code_changes():
	"""Prove the format is ready for the planned 6x6 / 36-card layout."""
	rows = cols = 6
	spread, rots = _grid(rows, cols, {(0, 0): (35, -5), (5, 5): (0, 4)})
	card_list = np.arange(36, dtype=np.int8)
	payload = build_payload(
		card_list,
		spread,
		rots,
		grid_rows=rows,
		grid_cols=cols,
		deck_size=36,
		saved_at="2026-11-30T00:00:00",
		stamp="20261130_000000",
	)
	assert payload["grid_rows"] == 6 and payload["grid_cols"] == 6
	assert payload["deck_size"] == 36
	assert len(payload["board"]) == 36
	assert len(payload["card_list"]) == 36
	parsed = parse_session(payload, grid_rows=6, grid_cols=6, deck_size=36)
	assert isinstance(parsed, ParsedSession)
	assert parsed.board[-1] == {"x": 5, "y": 5, "card": 0, "rot": 4}


def test_rectangular_grid_is_handled():
	spread, rots = _grid(3, 4, {})  # rows=3, cols=4
	board = build_board(spread, rots, grid_rows=3, grid_cols=4)
	assert len(board) == 12
	assert all(cell["card"] is None for cell in board)


def test_payload_has_no_wall_clock_and_is_deterministic():
	spread, rots = _grid(2, 2, {(1, 0): (9, 0)})
	src = np.arange(4, dtype=np.int8)
	first = build_payload(
		src,
		spread,
		rots,
		grid_rows=2,
		grid_cols=2,
		deck_size=4,
		saved_at="X",
		stamp="Y",
	)
	second = build_payload(
		src,
		spread,
		rots,
		grid_rows=2,
		grid_cols=2,
		deck_size=4,
		saved_at="X",
		stamp="Y",
	)
	assert first == second


def test_parse_rejects_dimension_mismatch_with_clear_message():
	doc = {
		"grid_rows": 5,
		"grid_cols": 5,
		"deck_size": 25,
		"card_list": [0] * 25,
		"board": [],
	}
	with pytest.raises(ValueError) as exc:
		parse_session(doc, grid_rows=6, grid_cols=6, deck_size=36)
	assert "session is 5x5 / 25 cards" in str(exc.value)
	assert "this build is 6x6 / 36" in str(exc.value)


def test_seed_optional_on_load():
	base = {
		"grid_rows": 2,
		"grid_cols": 2,
		"deck_size": 4,
		"card_list": [0, 1, 2, 3],
		"board": [],
	}
	assert parse_session(base, grid_rows=2, grid_cols=2, deck_size=4).seed is None
	assert parse_session({**base, "seed": 123}, grid_rows=2, grid_cols=2, deck_size=4).seed == 123


def test_parsed_card_list_is_byte_typed():
	doc = {
		"grid_rows": 1,
		"grid_cols": 1,
		"deck_size": 1,
		"card_list": [5],
		"board": [],
	}
	parsed = parse_session(doc, grid_rows=1, grid_cols=1, deck_size=1)
	assert parsed.card_list.dtype == np.byte
