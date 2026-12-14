"""Regression tests for ``pasyans4.show_card_rot`` -- what it paints, where, and how turned.

The suite previously *replaced* ``show_card_rot`` with a recorder everywhere
(``utils/tests/test_faces.py``, ``test_entrypoint.py``), so nothing pinned its actual
painting behaviour. These tests drive the real function over plain-PIL stand-in
``pimages`` and assert pixel ground truth:

* the face lands in the row-major flat slot ``(y * cols) + x`` -- never the
  transposed position (a pre-refactor build indexed ``spread[x][y]`` against a
  row-major image list and pasted neighbours' faces);
* rotation steps turn the face COUNTER-clockwise, matching the web front-end
  (``webview.card_png`` rotates ``rot * 90`` CCW, and the bridge mutation is
  literally named ``rotate_ccw``);
* empty and void cells are left alone;
* an uncached face requests a composite instead of painting;
* a negative step (the sign-encoded locked/hidden sentinel leaking through) is
  normalised to ``abs(step) % 4``, the same rule ``board.html`` applies client-side.
"""

from __future__ import annotations

import pathlib
import sys
import tkinter
from tkinter import StringVar
from typing import cast

import numpy as np
import pytest
from PIL import Image, ImageTk

_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
	sys.path.insert(0, str(_ROOT))

import pasyans4
from pasyans.faces import FaceStore
from pasyans.model import UNSET_CARD, BoardModel

SIZE = 10
ROWS, COLS = 2, 3


class _Var:
	def set(self, value: object) -> None:  # pragma: no cover - status plumbing
		pass


class _ImmediateRoot:
	"""Stand-in root whose ``after`` runs the callback inline."""

	def after(self, delay_ms: int, func=None, *args):
		if func is not None:
			func(*args)
		return "job"


class _Store:
	def __init__(self, faces: dict[int, Image.Image]) -> None:
		self.faces = faces
		self.requested: list[int] = []

	def get(self, card: int):
		return self.faces.get(card)

	def request(self, card: int) -> bool:
		self.requested.append(card)
		return True


def _marker_face() -> Image.Image:
	"""White face with a black marker filling the TOP-LEFT quadrant only."""
	img = Image.new("RGB", (SIZE, SIZE), "white")
	for x in range(SIZE // 2):
		for y in range(SIZE // 2):
			img.putpixel((x, y), (0, 0, 0))
	return img


def _quadrant(img: Image.Image) -> str:
	dark = [(x, y) for x in range(SIZE) for y in range(SIZE) if img.getpixel((x, y)) == (0, 0, 0)]
	assert dark, "no marker pixels found"
	xs = [p[0] for p in dark]
	ys = [p[1] for p in dark]
	half = SIZE // 2
	left = sum(x < half for x in xs) >= len(xs) / 2
	top = sum(y < half for y in ys) >= len(ys) / 2
	return ("T" if top else "B") + ("L" if left else "R")


@pytest.fixture()
def st(tmp_path: pathlib.Path):
	model = BoardModel(np.zeros((8, 4), dtype=np.byte), ROWS, COLS, frozenset())
	model.spread[:] = UNSET_CARD
	state = pasyans4.GuiState(
		model=model,
		faces=cast("FaceStore", _Store({7: _marker_face()})),
		face_worker=None,
		root=cast("tkinter.Misc", _ImmediateRoot()),
		grid_rows=ROWS,
		grid_cols=COLS,
		pimages=cast(
			"list[ImageTk.PhotoImage]",
			[Image.new("RGB", (SIZE, SIZE), "red") for _ in range(ROWS * COLS)],
		),
		slot_images={},
		card_size=SIZE,
		mat_border=0,
		nat_border=0,
		seed_var=cast("StringVar", _Var()),
		status_msg=cast("StringVar", _Var()),
		status_revealed=cast("StringVar", _Var()),
		status_matches=cast("StringVar", _Var()),
		sessions_dir=tmp_path,
	)
	yield state


def _slot(x: int, y: int) -> int:
	return y * COLS + x


class TestSlotTargeting:
	def test_paints_row_major_slot_not_transposed(self, st) -> None:
		state = st
		# Card 7 at column 0, row 1: flat slot is (1*COLS+0)=3, NOT the transposed
		# (0*COLS+1)=1 that a spread[x][y]-style mix-up would hit.
		state.model.spread[0, 1] = 7
		pasyans4.show_card_rot(state, 0, 1, 0)
		assert state.pimages[_slot(0, 1)].getpixel((0, 0)) == (0, 0, 0)  # marker landed
		transposed = _slot(1, 0)
		assert state.pimages[transposed].getpixel((0, 0)) == (255, 0, 0)  # untouched red

	def test_empty_cell_leaves_pimage_untouched(self, st) -> None:
		state = st
		pasyans4.show_card_rot(state, 1, 0, 1)
		assert all(im.getpixel((0, 0)) == (255, 0, 0) for im in state.pimages)


class TestRotationDirection:
	"""Steps turn CCW -- the convention both front-ends share."""

	# step: expected marker quadrant (start TL)
	@pytest.mark.parametrize(("step", "want"), [(0, "TL"), (1, "BL"), (2, "BR"), (3, "TR")])
	def test_step_turns_counter_clockwise(self, st, step: int, want: str) -> None:
		state = st
		state.model.spread[0, 1] = 7
		pasyans4.show_card_rot(state, 0, 1, step)
		assert _quadrant(state.pimages[_slot(0, 1)]) == want

	def test_negative_step_normalises_like_abs(self, st) -> None:
		"""A sign-encoded negative rot must display at ``abs`` quarters, as board.html does."""
		state = st
		state.model.spread[0, 1] = 7
		pasyans4.show_card_rot(state, 0, 1, -1)  # locked-at-1 sentinel
		assert _quadrant(state.pimages[_slot(0, 1)]) == "BL"  # same as step 1, not step 3


class TestLazyFaces:
	def test_uncached_face_is_skipped_without_painting(self, st) -> None:
		"""Documented design: repaint loops must not block behind a composite."""
		state = st
		state.model.spread[1, 0] = 5  # no face cached for card 5
		pasyans4.show_card_rot(state, 1, 0, 0)
		assert state.pimages[_slot(1, 0)].getpixel((0, 0)) == (255, 0, 0)
