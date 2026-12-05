#!/usr/bin/env python3
"""utils/tests/test_wizard.py — headless tests for the launch wizard.

The wizard is a top-level script with a dash in its filename, so it is
loaded via importlib rather than a plain import.  Importing it only pulls
in tkinter at module level (no Tk() window is created at import time), so
these tests are safe to run headless.  Everything tested here is the pure
``build_argv`` argument assembler — no GUI is instantiated.

Run from anywhere:
    python3 -m pytest utils/tests/test_wizard.py
or: python3 utils/tests/test_wizard.py
"""

import importlib.util
import pathlib
import sys
import tempfile
import unittest

# Repo root: utils/tests/test_wizard.py -> parents[2]
ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
	sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("pasyans_wizard", ROOT / "pasyans-wizard.py")
assert _spec is not None and _spec.loader is not None
wizard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wizard)


def _argv(cfg):
	return wizard.build_argv(dict(cfg), ROOT)


class TestVoidSlotImageFlags(unittest.TestCase):
	"""--void-file / --slot-img-file pass through build_argv when set."""

	def test_absent_when_unset(self):
		argv = _argv({"mode": "play"})
		self.assertNotIn("--void-file", argv)
		self.assertNotIn("--slot-img-file", argv)

	def test_present_when_set(self):
		argv = _argv(
			{
				"mode": "play",
				"void_file": "v.json",
				"slot_img_file": "s.json",
			}
		)
		self.assertIn("--void-file", argv)
		self.assertEqual(argv[argv.index("--void-file") + 1], "v.json")
		self.assertIn("--slot-img-file", argv)
		self.assertEqual(argv[argv.index("--slot-img-file") + 1], "s.json")

	def test_other_sentinel_is_not_emitted(self):
		# An untouched/cancelled file picker leaves the "Other…" sentinel in
		# the StringVar; it must never reach the engine command line.
		argv = _argv(
			{
				"mode": "play",
				"void_file": wizard._OTHER,
				"slot_img_file": wizard._OTHER,
			}
		)
		self.assertNotIn("--void-file", argv)
		self.assertNotIn("--slot-img-file", argv)


if __name__ == "__main__":
	unittest.main()


class TestCards(unittest.TestCase):
	"""``--cards`` is the deck size, and it does not follow the grid on its own."""

	def test_absent_when_unset(self) -> None:
		self.assertNotIn("--cards", _argv({"mode": "play"}))

	def test_auto_fills_the_chosen_grid(self) -> None:
		argv = _argv({"mode": "play", "rows": "6", "cols": "6", "cards": wizard.CARDS_AUTO})
		self.assertEqual(argv[argv.index("--cards") + 1], "36")

	def test_auto_without_a_full_grid_leaves_it_to_the_engine(self) -> None:
		argv = _argv({"mode": "play", "rows": "6", "cards": wizard.CARDS_AUTO})
		self.assertNotIn("--cards", argv)

	def test_an_explicit_count_wins_over_the_grid(self) -> None:
		argv = _argv({"mode": "play", "rows": "6", "cols": "6", "cards": "25"})
		self.assertEqual(argv[argv.index("--cards") + 1], "25")

	def test_abandoned_other_prompt_is_not_emitted(self) -> None:
		self.assertNotIn("--cards", _argv({"mode": "play", "cards": wizard._OTHER}))

	def test_non_numeric_is_rejected(self) -> None:
		with self.assertRaises(wizard.ConfigError):
			_argv({"mode": "play", "cards": "lots"})


class TestBackDir(unittest.TestCase):
	def test_absent_when_unset(self) -> None:
		self.assertNotIn("--back-dir", _argv({"mode": "play"}))

	def test_existing_directory_is_passed_through(self) -> None:
		with tempfile.TemporaryDirectory() as d:
			argv = _argv({"mode": "play", "back_dir": d})
			self.assertEqual(argv[argv.index("--back-dir") + 1], d)

	def test_missing_directory_is_refused_before_launch(self) -> None:
		with self.assertRaises(wizard.ConfigError):
			_argv({"mode": "play", "back_dir": "/no/such/back/dir"})

	def test_abandoned_other_prompt_is_not_emitted(self) -> None:
		self.assertNotIn("--back-dir", _argv({"mode": "play", "back_dir": wizard._OTHER}))
