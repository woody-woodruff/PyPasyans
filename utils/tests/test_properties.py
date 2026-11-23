#!/usr/bin/env python3
"""utils/tests/test_properties.py -- property-based tests (Hypothesis).

Backlog item P1.  Where the unittest suites pin *example* behaviour, these pin
*invariants* that must hold for every input Hypothesis can conjure:

  * deck engine   -- any seed/size/range produces a valid edge matrix
                     (right shape/dtype, every edge non-zero and in range,
                      edges distinct within a row when duplicates are off).
  * id mapping    -- ``stem_to_card_id(card_id_to_stem(n)) == n`` for every
                     legal card id.
  * board model   -- arbitrary click sequences never corrupt state: ``spread``
                     stays within {-1} u card indices, ``rots`` stays within
                     the sentinel/active/locked set, ``find_matches`` is
                     idempotent, and match counts stay sane.
  * match locking -- clicking an *empty* cell can only add matches, never
                     remove existing ones (the backlog's "matched cells stay
                     matched": a match's two cells are untouched by a draw
                     elsewhere, so its magnitude survives the re-scan).

The model and the deck engine both use the global ``random`` module, so each
example seeds it up front to stay reproducible when Hypothesis shrinks a
failure.

Run from anywhere:
    python3 -m pytest utils/tests/test_properties.py -v
"""

import pathlib
import random
import sys
import unittest

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
	sys.path.insert(0, str(ROOT))

from pasyans.deck import UNSET_CARD, UNSET_ROT, CardDataGenerator
from pasyans.model import BoardModel
from utils.make_set import ID_LIMIT, card_id_to_stem, stem_to_card_id

#: Square board side used by the board-model property tests.
GRID = 3
#: Locked-rotation sentinel written by the model when a pair locks.
LOCKED_ROT = 63

# A small hand-built deck with deliberate shared edges so matches actually
# occur during random click sequences.  Each row is [top, right, bottom, left].
TEST_DECK = [
	[1, -2, 3, -4],
	[-1, 2, -3, 4],
	[2, -1, 4, -3],
	[-2, 1, -4, 3],
]
N_CARDS = len(TEST_DECK)


class TestDeckProperties(unittest.TestCase):
	"""Property tests for the deck engine."""

	@given(
		seed=st.integers(min_value=0, max_value=2**32 - 1),
		deck_size=st.integers(min_value=1, max_value=40),
		edge_range=st.integers(min_value=2, max_value=12),
		allow_dupes=st.booleans(),
	)
	@settings(deadline=None, max_examples=200)
	def test_generate_always_valid_matrix(self, seed, deck_size, edge_range, allow_dupes):
		random.seed(seed)
		gen = CardDataGenerator(deck_size=deck_size, edge_range=edge_range, allow_duplicates=allow_dupes)
		matrix = gen.generate()

		assert matrix.shape == (deck_size, 4)
		assert matrix.dtype == np.byte
		# Every edge is non-zero and within +/- edge_range.
		assert np.all(matrix != 0)
		assert np.all(np.abs(matrix) <= edge_range)
		# With duplicates off, the four edges of a row are pairwise distinct.
		if not allow_dupes:
			for row in matrix:
				assert len({int(v) for v in row}) == 4


class TestIdMappingProperties(unittest.TestCase):
	"""Round-trip property for the id <-> filename-stem encoding."""

	@given(c=st.integers(min_value=-ID_LIMIT, max_value=ID_LIMIT).filter(lambda n: n != 0))
	@settings(deadline=None, max_examples=200)
	def test_id_roundtrip(self, c):
		assert stem_to_card_id(card_id_to_stem(c)) == c


class TestBoardModelProperties(unittest.TestCase):
	"""Invariants that must survive arbitrary click sequences."""

	def _fresh(self, seed):
		random.seed(seed)
		card_list = np.array(TEST_DECK, dtype=np.byte)
		return BoardModel(card_list, GRID, GRID)

	@given(
		seed=st.integers(min_value=0, max_value=2**32 - 1),
		clicks=st.lists(
			st.tuples(
				st.integers(min_value=0, max_value=GRID - 1),
				st.integers(min_value=0, max_value=GRID - 1),
			),
			max_size=40,
		),
	)
	@settings(deadline=None, max_examples=100)
	def test_clicks_never_corrupt_state(self, seed, clicks):
		model = self._fresh(seed)
		valid_rots = {UNSET_ROT, LOCKED_ROT, 0, 1, 2, 3}
		for x, y in clicks:
			model.click(x, y)
			model.find_matches()

			# spread holds only unset cells or valid card_list indices.
			assert np.all((model.spread == UNSET_CARD) | np.isin(model.spread, list(range(N_CARDS))))
			# rotations are always a valid quarter-turn, the sentinel, or locked.
			assert set(np.unique(model.rots)) <= valid_rots
			# match bookkeeping stays sane.
			assert np.all(model.match_count >= 0)
			assert set(np.unique(model.natural_matches)) <= {0, 1}

			# find_matches is idempotent: a second scan changes nothing.
			snap1 = [list(e) for e in model.matches]
			model.find_matches()
			snap2 = [list(e) for e in model.matches]
			assert snap1 == snap2

	@given(
		seed=st.integers(min_value=0, max_value=2**32 - 1),
		clicks=st.lists(
			st.tuples(
				st.integers(min_value=0, max_value=GRID - 1),
				st.integers(min_value=0, max_value=GRID - 1),
			),
			max_size=20,
		),
	)
	@settings(deadline=None, max_examples=100)
	def test_empty_cell_click_never_removes_matches(self, seed, clicks):
		"""Drawing into an empty cell cannot destroy an existing match.

		A draw only fills the clicked cell; every other cell keeps its card and
		rotation, so any match that existed before still exists after.  The
		matches list de-duplicates by edge magnitude, so we assert on the set of
		magnitudes rather than exact triples.
		"""
		model = self._fresh(seed)
		for x, y in clicks:
			model.click(x, y)
			model.find_matches()

		mags_before = {int(e[0]) for e in model.matches}
		if not mags_before:
			return  # nothing matched yet -- nothing to preserve

		empties = [(x, y) for x in range(GRID) for y in range(GRID) if model.spread[x, y] == UNSET_CARD]
		if not empties:
			return  # board full -- no empty cell to draw into

		cx, cy = empties[0]
		model.click(cx, cy)
		model.find_matches()
		mags_after = {int(e[0]) for e in model.matches}

		assert mags_before <= mags_after, f"clicking empty ({cx},{cy}) lost match magnitudes {sorted(mags_before - mags_after)}"


if __name__ == "__main__":
	import pytest

	raise SystemExit(pytest.main([__file__, "-v"]))
