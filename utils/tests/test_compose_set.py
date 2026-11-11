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
for p in (ROOT, ROOT / 'utils'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import compose_set as cs


def _touch_png(path):
    """Create a minimal valid PNG so load_pool can open it."""
    from PIL import Image
    Image.new('RGBA', (4, 4), (0, 0, 0, 0)).save(path)


class TestLoadPool(unittest.TestCase):
    def test_filename_conventions(self):
        """All four documented naming conventions parse to the right number."""
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            for name in ('01-A.png', '02_B.png', 'src-03.png', '4.png'):
                _touch_png(d / name)
            pool = cs.load_pool(d)
        self.assertEqual(sorted(pool), [1, 2, 3, 4])

    def test_skips_unusable_names(self):
        """No digits, or a number outside 1..ID_LIMIT, is skipped."""
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            _touch_png(d / 'no-digits-here.png')
            _touch_png(d / '0.png')
            _touch_png(d / f'{cs.ID_LIMIT + 1}.png')
            _touch_png(d / '5.png')
            pool = cs.load_pool(d)
        self.assertEqual(list(pool), [5])

    def test_duplicate_number_keeps_first(self):
        """Same number twice: first in filename sort order wins."""
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            _touch_png(d / '06-A.png')
            _touch_png(d / '06-B.png')
            pool = cs.load_pool(d)
        self.assertEqual(list(pool), [6])
        self.assertEqual(pool[6].path.name, '06-A.png')

    def test_missing_dir_raises_deckerror(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / 'nope'
            with self.assertRaises(cs.DeckError):
                cs.load_pool(missing)


class TestWedgeUniverse(unittest.TestCase):
    def test_two_wedges_per_source_sorted_by_abs(self):
        # Actual convention: sorted by ABSOLUTE value, each image contributing
        # its left (-n) then right (+n) half.
        self.assertEqual(cs.wedge_universe([3, 1, 2]), [-1, 1, -2, 2, -3, 3])

    def test_full_set_capacity_arithmetic(self):
        """50 sources -> 100 wedges == 25 cards x 4 slots (README invariant)."""
        self.assertEqual(len(cs.wedge_universe(list(range(1, 51)))),
                         cs.DECK_SIZE * 4)


class TestHalfTriangle(unittest.TestCase):
    def test_negative_is_left_half(self):
        pts = cs.half_triangle(-7)
        self.assertEqual(pts, [cs.DIAM['L'], cs.DIAM['T'], cs.DIAM['B']])

    def test_positive_is_right_half(self):
        pts = cs.half_triangle(7)
        self.assertEqual(pts, [cs.DIAM['R'], cs.DIAM['T'], cs.DIAM['B']])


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
            cs.sample_set(rng, list(range(1, 5)))

    def test_tight_pool_raises_before_sibling_guard(self):
        """30 sources: the wedge-slots guard fires (100 slots vs 60 wedges).

        NB the sibling-free guard inside sample_set can never fire -- it also
        needs len(available) < 2n, which the slots guard already rejects.
        Dead code; flagged rather than tested.
        """
        rng = random.Random(1)
        with self.assertRaises(cs.DeckError) as ctx:
            cs.sample_set(rng, list(range(1, 31)))
        self.assertIn('wedge slots', str(ctx.exception))

    def test_full_pool_is_sibling_free_by_construction(self):
        """Default sampling: every card draws its 4 wedges from 4 images."""
        plan = cs.sample_set(random.Random(3), list(range(1, 51)))
        for card in plan:
            self.assertEqual(len({abs(w) for w in card}), 4)

    def test_allow_siblings_skips_repair(self):
        """With allow_siblings the repair loop is skipped but the deal is still
        a permutation of the wedge universe (each wedge used once)."""
        plan = cs.sample_set(random.Random(7), list(range(1, 51)),
                             allow_siblings=True)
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
        self.assertTrue(any('3 wedges' in p for p in problems))

    def test_zero_id_rejected(self):
        problems = cs.validate_plan([[0, -2, 3, -4]], strict=False)
        self.assertTrue(any('id 0' in p for p in problems))

    def test_duplicate_wedge_rejected(self):
        problems = cs.validate_plan([[1, -2, 3, -4], [1, -5, 6, -7]],
                                    strict=False)
        self.assertTrue(any('wedge +1 used 2 times' in p for p in problems))

    def test_siblings_on_one_card_rejected(self):
        problems = cs.validate_plan([[5, -5, 3, -4]], strict=False)
        self.assertTrue(any('both halves' in p for p in problems))

    def test_out_of_range_only_checked_when_strict(self):
        plan = [[cs.ID_LIMIT + 1, -2, 3, -4]]
        self.assertTrue(any(f'ids outside 1..{cs.ID_LIMIT}' in p
                            for p in cs.validate_plan(plan, strict=True)))
        self.assertEqual(cs.validate_plan(plan, strict=False), [])


if __name__ == '__main__':
    unittest.main()
