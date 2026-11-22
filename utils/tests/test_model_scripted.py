#!/usr/bin/env python3
"""utils/tests/test_model_scripted.py -- Phase 0 safety net (PLAN-no-aliasing-refactor).

Drives ``BoardModel`` rule methods through a full scripted game via the public
interface and pins the *actual* version-bump contract before Phase 1 moves board
state onto the model.  Deterministic: the match scan, locking, reset and zero are
pure; RNG-dependent draws are exercised only for their version-bump effect.

Key contract pinned here (differs from the plan prose): ``find_matches`` does
**not** bump ``version``.  Only ``click`` / ``reset`` / ``zero`` / ``match_cards``
bump it (each by exactly 1).
"""

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
	sys.path.insert(0, ROOT)

import unittest

from pasyans.model import BoardModel


def _card_list(edges):
	"""Build a (n, 4) numpy.byte edge matrix from a list of 4-edge rows."""
	return np.array(edges, dtype=np.byte)


class TestScriptedGameSafetyNet(unittest.TestCase):
	"""A deterministic natural-match board walked through the full lifecycle."""

	def _natural_match_model(self):
		"""2x2 board, card 0 at (0,0) and card 1 at (1,0) dealt already in the
		rotations that make their shared edges sum to zero (a *natural* match).

		card 0 edge 0 = 5, card 1 edge 1 = -5 -> horizontal pair (i=0, j=1).
		_MP00[0] = 3 (left card rotation), _MP10[1] = 0 (right card rotation).
		"""
		cl = _card_list(
			[
				[5, 7, 8, 9],
				[11, -5, 12, 13],
				[1, 2, 3, 4],
				[1, 2, 3, 4],
			]
		)
		m = BoardModel(cl, 2, 2)
		m.spread[0, 0] = 0
		m.spread[1, 0] = 1
		m.org_rots[0, 0] = 3
		m.org_rots[1, 0] = 0
		m.rots[:] = m.org_rots
		return m

	def test_find_matches_does_not_bump_version(self):
		m = self._natural_match_model()
		self.assertEqual(m.version, 0)
		m.find_matches()
		# A match is found, yet version is untouched -- pins the real contract.
		self.assertEqual(m.matches, [[5, 4, 1]])
		self.assertEqual(m.version, 0)

	def test_match_scan_populates_match_buffers(self):
		m = self._natural_match_model()
		m.find_matches()
		self.assertEqual(int(m.match_count[0, 0]), 1)
		self.assertEqual(int(m.match_count[1, 0]), 1)
		self.assertEqual(int(m.current_values[0, 0]), 5)
		self.assertEqual(int(m.current_values[1, 0]), -5)
		self.assertEqual(int(m.match_rotations[0, 0]), 3)
		self.assertEqual(int(m.match_rotations[1, 0]), 0)

	def test_natural_match_flags_both_cells(self):
		m = self._natural_match_model()
		m.find_matches()
		self.assertEqual(int(m.natural_matches[0, 0]), 1)
		self.assertEqual(int(m.natural_matches[1, 0]), 1)

	def test_full_lifecycle_version_and_locking(self):
		m = self._natural_match_model()
		self.assertEqual(m.version, 0)

		m.find_matches()
		self.assertEqual(m.version, 0)  # scan does not bump

		m.match_cards()
		self.assertEqual(m.version, 1)  # match_cards bumps by 1
		# Matched cells are locked: positive match rotation negated, 0 -> -4.
		self.assertLess(int(m.rots[0, 0]), 0)
		self.assertLess(int(m.rots[1, 0]), 0)

		m.reset()
		self.assertEqual(m.version, 2)  # reset bumps by 1
		self.assertEqual(int(m.rots[0, 0]), 3)  # back to deal rotation
		self.assertEqual(int(m.rots[1, 0]), 0)

		m.zero()
		self.assertEqual(m.version, 3)  # zero bumps by 1
		self.assertTrue((m.rots == 0).all())

	def test_click_on_free_card_bumps_version_by_one(self):
		cl = _card_list([[1, 2, 3, 4]] * 4)
		m = BoardModel(cl, 2, 2)
		m.spread[0, 0] = 0
		m.rots[0, 0] = 0
		before = m.version
		m.click(0, 0)
		self.assertEqual(m.version, before + 1)
		self.assertIn(int(m.rots[0, 0]), range(5))


if __name__ == "__main__":
	unittest.main()
