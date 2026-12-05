#!/usr/bin/env python3
"""utils/tests/test_compose_set.py -- unittest suite for the compose_set toolchain.

Covers the pure logic of utils/compose_set.py: source-pool loading, wedge
universe construction, plan sampling (including its DeckError guards), plan
validation failures, and the rotation solver.  No card rendering happens here
beyond tiny throwaway PNGs for load_pool, so the suite stays fast.

Run from anywhere:
    python3 -m unittest discover -s tests -v
"""

import pathlib
import random
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "utils"):
	if str(p) not in sys.path:
		sys.path.insert(0, str(p))

from pasyans import compose as cs

#: Highest card id in the fixture set: a property of ./LoremIpsoCards, deliberately
#: not derived from compose.ID_LIMIT (which is unbounded).
FIXTURE_MAX_ID = 50
FIXTURES = ROOT / "LoremIpsoCards"  # 50 numbered sources; '15-*' appears 3x
#: Highest card id present in the fixture set -- a property of the fixtures,
#: deliberately not derived from compose.ID_LIMIT, which is unbounded.


class TestLoadPool(unittest.TestCase):
	"""Fixtures come from the real ./LoremIpsoCards source set."""

	def test_loads_full_numbered_set(self):
		pool = cs.load_pool(FIXTURES)
		self.assertEqual(sorted(pool), list(range(1, FIXTURE_MAX_ID + 1)))

	def test_duplicate_number_keeps_first(self):
		"""'15-SerpantsVine', '...VineB', '...VIneC' all parse to 15; the first
		in filename sort order wins."""
		pool = cs.load_pool(FIXTURES)
		self.assertEqual(pool[15].path.name, "15-SerpantsVine.png")

	def test_paths_point_at_fixture_dir(self):
		pool = cs.load_pool(FIXTURES)
		self.assertTrue(all(s.path.parent == FIXTURES for s in pool.values()))

	def test_missing_dir_raises_deckerror(self):
		with tempfile.TemporaryDirectory() as td:
			missing = pathlib.Path(td) / "nope"
			with self.assertRaises(cs.DeckError):
				cs.load_pool(missing)


class TestWedgeUniverse(unittest.TestCase):
	def test_two_wedges_per_source_sorted_by_abs(self):
		# Actual convention: sorted by ABSOLUTE value, each image contributing
		# its left (-n) then right (+n) half.
		self.assertEqual(cs.wedge_universe([3, 1, 2]), [-1, 1, -2, 2, -3, 3])

	def test_full_set_capacity_arithmetic(self):
		"""50 sources -> 100 wedges == 25 cards x 4 slots (README invariant)."""
		self.assertEqual(len(cs.wedge_universe(list(range(1, 51)))), cs.DECK_SIZE * 4)


class TestHalfTriangle(unittest.TestCase):
	def test_negative_is_left_half(self):
		pts = cs.half_triangle(-7)
		self.assertEqual(pts, [cs.DIAM["L"], cs.DIAM["T"], cs.DIAM["B"]])

	def test_positive_is_right_half(self):
		pts = cs.half_triangle(7)
		self.assertEqual(pts, [cs.DIAM["R"], cs.DIAM["T"], cs.DIAM["B"]])


class TestSolveRotation(unittest.TestCase):
	# NB solve_rotation maps a SOURCE TRIANGLE to a DEST TRIANGLE and returns
	# (inverse_coeffs, angle_deg, is_pure_90) -- not a single angle.

	def test_identity_is_zero(self):
		tri = cs.half_triangle(-7)
		_, angle, ok90 = cs.solve_rotation(tri, tri)
		self.assertEqual(angle % 360, 0)
		self.assertTrue(ok90)

	def test_rotated_triangle_recovers_angle(self):
		"""Rotate a triangle 90 deg about the centre; the solver recovers it."""

		def rot90(p):
			x, y = p
			cx, cy = cs.CEN
			return (cx - (y - cy), cy + (x - cx))

		tri = cs.half_triangle(-7)
		dst = [rot90(p) for p in tri]
		_, angle, ok90 = cs.solve_rotation(tri, dst)
		self.assertIn(angle % 360, (90, 270))  # direction convention: either sign solves it
		self.assertTrue(ok90)


class TestSampleSet(unittest.TestCase):
	def test_full_set_uses_every_wedge_once(self):
		rng = random.Random(42)
		plan = cs.sample_set(rng, list(range(1, 51)))
		self.assertEqual(len(plan), cs.DECK_SIZE)
		self.assertTrue(all(len(card) == 4 for card in plan))
		flat = [w for card in plan for w in card]
		self.assertEqual(len(flat), len(set(flat)))
		self.assertEqual(cs.validate_plan(plan, strict=True), [])

	def test_too_few_wedges_raises(self):
		"""25 cards need 100 wedges; 4 sources only offer 8."""
		rng = random.Random(1)
		with self.assertRaises(cs.DeckError):
			cs.sample_set(rng, list(range(1, 5)), n=25)

	def test_tight_pool_raises_deckerror(self):
		"""30 sources can't fill 100 wedge slots (60 wedges exist).

		NB this used to also document a sibling-free capacity guard inside
		sample_set; that guard was unreachable (same condition as the slots
		guard) and has been removed.
		"""
		rng = random.Random(1)
		with self.assertRaises(cs.DeckError) as ctx:
			cs.sample_set(rng, list(range(1, 31)), n=25)
		self.assertIn("wedge slots", str(ctx.exception))

	def test_full_pool_is_sibling_free_by_construction(self):
		"""Default sampling: every card draws its 4 wedges from 4 images."""
		plan = cs.sample_set(random.Random(3), list(range(1, 51)))
		for card in plan:
			self.assertEqual(len({abs(w) for w in card}), 4)

	def test_allow_siblings_skips_repair(self):
		"""With allow_siblings the repair loop is skipped but the deal is still
		a permutation of the wedge universe (each wedge used once)."""
		plan = cs.sample_set(random.Random(7), list(range(1, 51)), allow_siblings=True)
		flat = [w for card in plan for w in card]
		self.assertEqual(len(flat), len(set(flat)))

	def test_determinism_same_seed(self):
		a = cs.sample_set(random.Random(99), list(range(1, 51)))
		b = cs.sample_set(random.Random(99), list(range(1, 51)))
		self.assertEqual(a, b)


class TestValidatePlanFailures(unittest.TestCase):
	def _good_card(self, base=1):
		return [-(base), base + 1, -(base + 2), base + 3]

	def test_wrong_wedge_count(self):
		problems = cs.validate_plan([[1, -2, 3]], strict=False)
		self.assertTrue(any("3 wedges" in p for p in problems))

	def test_zero_id_rejected(self):
		problems = cs.validate_plan([[0, -2, 3, -4]], strict=False)
		self.assertTrue(any("id 0" in p for p in problems))

	def test_duplicate_wedge_rejected(self):
		problems = cs.validate_plan([[1, -2, 3, -4], [1, -5, 6, -7]], strict=False)
		self.assertTrue(any("wedge +1 used 2 times" in p for p in problems))

	def test_siblings_on_one_card_rejected(self):
		problems = cs.validate_plan([[5, -5, 3, -4]], strict=False)
		self.assertTrue(any("both halves" in p for p in problems))

	def test_large_ids_allowed_after_dropping_limit(self):
		# The 1..ID_LIMIT ceiling is gone; only ids below 1 remain invalid.
		plan = [[9999, -2, 3, -4]]
		self.assertEqual(cs.validate_plan(plan, strict=True), [])
		self.assertEqual(cs.validate_plan(plan, strict=False), [])


class TestInverseOps(unittest.TestCase):
	"""cards -> source images inverse must agree with the forward model."""

	def _plan(self):
		rng = random.Random(7)
		return cs.sample_set(rng, list(range(1, FIXTURE_MAX_ID + 1)), n=10)

	def test_round_trip_and_invariants(self):
		plan = self._plan()
		ibc = cs.images_by_card(plan)
		self.assertEqual(len(ibc), len(plan))
		total = 0
		for i, card in enumerate(plan):
			nums = cs.source_image_numbers(card)
			self.assertEqual(nums, [abs(c) for c in card])  # abs == image number
			self.assertEqual(len(nums), 4)  # four wedges per face
			self.assertEqual(cs.card_source_images(card), [(abs(c), "L" if c < 0 else "R") for c in card])
			self.assertEqual(ibc[i], nums)
			total += len(set(nums))  # distinct halves on a face
		usage = cs.cards_using_image(plan)
		self.assertEqual(sum(len(v) for v in usage.values()), total)
		# Engine rule (verified empirically): every SIGNED wedge is unique across
		# the deck, so an image number appears at most twice (its two halves).
		signed = [w for c in plan for w in c]
		self.assertEqual(len(signed), len(set(signed)))
		self.assertTrue(all(len(v) <= 2 for v in usage.values()))
		for c in plan:
			s = set(c)
			self.assertFalse(any(-w in s for w in c))  # no face carries both halves
		self.assertEqual(cs.validate_plan(plan), [])  # engine rule holds


if __name__ == "__main__":
	unittest.main()
