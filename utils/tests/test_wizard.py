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
