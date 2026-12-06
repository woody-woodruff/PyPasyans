#!/usr/bin/env python3
"""utils/tests/test_model.py -- unittest suite for the pure pasyans BoardModel.

Pins the behaviour extracted verbatim from ``pasyans4.py`` during Phase 0 of
the Web Server Plan (docs/archive/WEB_BRIDGE_PLAN.md): the match scan, the click state
machine, reset/zero, match locking, and the session round-trip.  The model uses
the global ``random`` module and re-seeds on interaction, so the draw test
asserts only RNG-independent invariants.

Run from anywhere:
    python3 -m unittest discover -s tests -v
"""

import pathlib
import sys
import unittest

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "utils"):
	if str(p) not in sys.path:
		sys.path.insert(0, str(p))

from pasyans.deck import UNSET_CARD, UNSET_ROT
from pasyans.model import BoardModel


def _card_list(edges):
	"""Build a (n, 4) numpy.byte edge matrix from a list of 4-edge rows."""
	return np.array(edges, dtype=np.byte)


class TestFindMatches(unittest.TestCase):
	def test_clear_sentinel_on_empty_board(self):
		cl = _card_list([[1, 2, 3, 4]] * 4)
		m = BoardModel(cl, 2, 2)
		m.find_matches()
		self.assertEqual(m.matches, [])
		self.assertTrue((m.match_rotations == -5).all())
		self.assertTrue((m.current_values == UNSET_ROT).all())
		self.assertTrue((m.match_count == 0).all())

	def test_horizontal_pair(self):
		cl = _card_list(
			[
				[5, 7, 8, 9],  # card 0
				[11, -5, 12, 13],  # card 1 (edge 1 = -5 complements card 0 edge 0)
				[1, 2, 3, 4],
				[1, 2, 3, 4],
			]
		)
		m = BoardModel(cl, 2, 2)
		m.spread[0, 0] = 0
		m.spread[1, 0] = 1
		m.find_matches()
		# Single match: edge value 5, positive faces right (code 4), position 1.
		self.assertEqual(m.matches, [[5, 4, 1]])
		self.assertEqual(int(m.match_count[0, 0]), 1)
		self.assertEqual(int(m.match_count[1, 0]), 1)
		self.assertEqual(int(m.current_values[0, 0]), 5)
		self.assertEqual(int(m.current_values[1, 0]), -5)
		# mp00[0] = 3 (left card), mp10[1] = 0 (right card).
		self.assertEqual(int(m.match_rotations[0, 0]), 3)
		self.assertEqual(int(m.match_rotations[1, 0]), 0)

	def test_vertical_pair(self):
		cl = _card_list(
			[
				[5, 7, 8, 9],  # card 0
				[11, 12, -5, 13],  # card 1 (edge 2 = -5 complements card 0 edge 0)
				[1, 2, 3, 4],
				[1, 2, 3, 4],
			]
		)
		m = BoardModel(cl, 2, 2)
		m.spread[0, 0] = 0
		m.spread[0, 1] = 1
		m.find_matches()
		# Single match: edge value 5, positive faces down (code 2), position 1.
		self.assertEqual(m.matches, [[5, 2, 1]])
		# mp01[0] = 2 (top card), mp11[2] = 2 (bottom card).
		self.assertEqual(int(m.match_rotations[0, 0]), 2)
		self.assertEqual(int(m.match_rotations[0, 1]), 2)

	def test_permissive_any_edge_sum_zero(self):
		# A card matches a neighbour when ANY pair of edges sums to zero.
		cl = _card_list(
			[
				[1, 2, 3, -9],
				[9, 11, 12, 13],
				[1, 2, 3, 4],
				[1, 2, 3, 4],
			]
		)
		m = BoardModel(cl, 2, 2)
		m.spread[0, 0] = 0
		m.spread[1, 0] = 1
		m.find_matches()
		self.assertEqual([mt[0] for mt in m.matches], [9])  # edge value abs(-9)


class TestClick(unittest.TestCase):
	def _model(self):
		cl = _card_list([[1, 2, 3, 4]] * 4)
		return BoardModel(cl, 2, 2)

	def test_void_cell_is_noop(self):
		m = self._model()
		m.void_cells = {(0, 0)}
		self.assertIsNone(m.click(0, 0).drawn)
		self.assertEqual(int(m.spread[0, 0]), UNSET_CARD)
		self.assertEqual(len(m.deck), 4)

	def test_free_card_advances_rotation(self):
		m = self._model()
		m.spread[0, 0] = 0
		m.rots[0, 0] = 2
		self.assertIsNone(m.click(0, 0).drawn)
		self.assertEqual(int(m.rots[0, 0]), 3)
		self.assertEqual(len(m.deck), 4)  # no draw

	def test_hidden_card_reveals_abs(self):
		m = self._model()
		m.spread[0, 0] = 0
		m.rots[0, 0] = UNSET_ROT
		self.assertIsNone(m.click(0, 0).drawn)
		self.assertEqual(int(m.rots[0, 0]), abs(UNSET_ROT))

	def test_locked_card_unlocks_abs(self):
		m = self._model()
		m.spread[0, 0] = 0
		m.rots[0, 0] = -3
		self.assertIsNone(m.click(0, 0).drawn)
		self.assertEqual(int(m.rots[0, 0]), 3)

	def test_empty_cell_draws_card(self):
		m = self._model()
		drawn = m.click(0, 0).drawn
		self.assertIsNotNone(drawn)
		self.assertIn(drawn, list(range(4)))
		self.assertEqual(int(m.spread[0, 0]), drawn)
		self.assertEqual(len(m.deck), 3)  # one card removed
		# Deal rotation is 0..3 and rots == org_rots at deal time.
		self.assertIn(int(m.rots[0, 0]), range(4))
		self.assertEqual(int(m.rots[0, 0]), int(m.org_rots[0, 0]))

	def test_deck_empty_returns_none(self):
		m = self._model()
		m.deck = []
		self.assertIsNone(m.click(0, 0).drawn)
		self.assertEqual(int(m.spread[0, 0]), UNSET_CARD)


class TestResetZeroLock(unittest.TestCase):
	def _model(self):
		cl = _card_list([[1, 2, 3, 4]] * 4)
		return BoardModel(cl, 2, 2)

	def test_reset_restores_deal_rotation(self):
		m = self._model()
		m.org_rots[0, 0] = 2
		m.rots[0, 0] = 1
		m.reset()
		self.assertEqual(int(m.rots[0, 0]), 2)

	def test_zero_fills(self):
		m = self._model()
		m.rots[0, 0] = 3
		m.zero()
		self.assertTrue((m.rots == 0).all())

	def test_lock_negates_and_special_cases_zero(self):
		cl = _card_list(
			[
				[5, 7, 8, 9],
				[11, -5, 12, 13],  # horizontal match with card 0
				[1, 2, 3, 4],
				[1, 2, 3, 4],
			]
		)
		m = BoardModel(cl, 2, 2)
		m.spread[0, 0] = 0
		m.spread[1, 0] = 1
		m.find_matches()
		m.set_bttn_clrs()
		# match_rotations[0,0]=3 -> rots -3; match_rotations[1,0]=0 -> stored as -4 (locked rot 0).
		self.assertEqual(int(m.rots[0, 0]), -3)
		self.assertEqual(int(m.rots[1, 0]), -4)


class TestSessionRoundTrip(unittest.TestCase):
	def test_board_dict_marks_void_cells(self):
		# The web bridge reads voids out of this dict, so the flag has to be here.
		cl = _card_list([[1, 2, 3, 4]] * 4)
		m = BoardModel(cl, 2, 2, void_cells={(1, 1)})
		voids = {(c["x"], c["y"]) for c in m.board_dict()["board"] if c["void"]}
		self.assertEqual(voids, {(1, 1)})

	def test_board_dict_shape(self):
		cl = _card_list([[1, 2, 3, 4]] * 4)
		m = BoardModel(cl, 2, 2)
		d = m.board_dict()
		self.assertTrue(all(c["void"] is False for c in d["board"]))
		self.assertEqual(d["grid_rows"], 2)
		self.assertEqual(d["grid_cols"], 2)
		self.assertEqual(d["deck_size"], 4)
		self.assertEqual(len(d["board"]), 4)
		self.assertTrue(all(c["card"] is None for c in d["board"]))

	def test_round_trip_preserves_board(self):
		cl = _card_list([[1, 2, 3, 4]] * 4)
		m = BoardModel(cl, 2, 2)
		m.click(0, 0)
		m.click(1, 1)
		payload = m.to_session_dict()

		m2 = BoardModel(_card_list([[1, 2, 3, 4]] * 4), 2, 2)
		m2.load_session_dict(payload)
		self.assertTrue((m2.spread == m.spread).all())
		self.assertTrue((m2.rots == m.rots).all())

	def test_load_rejects_dimension_mismatch(self):
		cl = _card_list([[1, 2, 3, 4]] * 4)
		m = BoardModel(cl, 2, 2)
		payload = m.to_session_dict()
		m3 = BoardModel(_card_list([[1, 2, 3, 4]] * 4), 3, 3)
		with self.assertRaises(ValueError):
			m3.load_session_dict(payload)


if __name__ == "__main__":
	unittest.main()
