"""Guards for export_set's variable-size (N x M) generalisation.

Two promises:
  * the default 5x5 output stays BYTE-IDENTICAL to the pre-refactor engine
    contract (golden hash below), so reshaping never broke the consumer; and
  * rectangular grids derive correct geometry (adjacency counts, edge shapes).
"""
import hashlib
import sys
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # utils/

import numpy as np  # noqa: E402

import export_set as ex  # noqa: E402

# Captured from the original fixed-25 implementation; must never change.
GOLDEN_5X5_SHA = "a3e70d94f4c04558"


def _sha(arr):
	return hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()[:16]


def _expected_adj(rows, cols):
	# horizontal touching pairs + vertical touching pairs
	return rows * (cols - 1) + (rows - 1) * cols


class TestAdjacencyGeometry:
	def test_default_is_5x5(self):
		assert len(ex.adjacencies()) == 40

	def test_square_and_rect_counts(self):
		for rows, cols in ((5, 5), (6, 6), (4, 7), (7, 4), (2, 3)):
			assert len(ex.adjacencies(rows, cols)) == _expected_adj(rows, cols)

	def test_neighbours_in_range(self):
		rows, cols = 4, 6
		deck = rows * cols
		for a, sa, b, sb in ex.adjacencies(rows, cols):
			assert 0 <= a < deck and 0 <= b < deck
			assert {sa, sb} in ({"right", "left"}, {"bottom", "top"})


class TestBuildEdgesGolden:
	def test_default_output_unchanged(self):
		be = ex.build_edges(Random(99), 6, 14)
		assert be.shape == (ex.DECK, 4)
		assert _sha(be) == GOLDEN_5X5_SHA, "default 5x5 edges drifted -> engine contract broken!"

	def test_deterministic_for_seed(self):
		a = ex.build_edges(Random(7), 6, 14)
		b = ex.build_edges(Random(7), 6, 14)
		assert np.array_equal(a, b)


class TestBuildEdgesRectangular:
	def test_shape_tracks_deck(self):
		for deck, rows, cols in ((28, 4, 7), (36, 6, 6), (24, 4, 6)):
			e = ex.build_edges(Random(3), 6, 14, deck=deck, rows=rows, cols=cols)
			assert e.shape == (deck, 4)
			assert np.all(e != 0)
			assert int(np.abs(e).max()) <= 6

	def test_forced_matches_present(self):
		import compose_set as cs
		rows, cols, deck = 4, 7, 28
		e = ex.build_edges(Random(11), 6, 14, deck=deck, rows=rows, cols=cols)
		idx = cs.SLOTS.index
		# Edges are signed complements: touching sides must sum to zero (as verify checks).
		matches = sum(
			1 for a, sa, b, sb in ex.adjacencies(rows, cols)
			if int(e[a][idx(sa)]) + int(e[b][idx(sb)]) == 0
		)
		assert matches >= 14  # every forced pair yields a complementary match
