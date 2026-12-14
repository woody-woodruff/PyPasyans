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
import shutil
import sys
import tempfile
import unittest
from typing import Any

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


class TestBackSeedFlag(unittest.TestCase):
	"""--back-seed (the reproducibility knob) passes through build_argv when set."""

	def test_absent_when_unset(self):
		self.assertNotIn("--back-seed", _argv({"mode": "play"}))
		self.assertNotIn("--back-seed", _argv({"mode": "play", "back_seed": ""}))

	def test_present_after_seed_when_set(self):
		argv = _argv({"mode": "play", "seed": 7, "back_seed": 42})
		self.assertIn("--back-seed", argv)
		self.assertEqual(argv[argv.index("--back-seed") + 1], "42")
		self.assertLess(argv.index("--seed"), argv.index("--back-seed"))

	def test_string_value_passes_and_garbage_is_rejected(self):
		argv = _argv({"mode": "play", "back_seed": "99"})
		self.assertEqual(argv[argv.index("--back-seed") + 1], "99")
		with self.assertRaises(wizard.ConfigError):
			_argv({"mode": "play", "back_seed": "nope"})


class FindDirsTest(unittest.TestCase):
	"""Directory discovery drives the wizard's browse defaults, so its filters matter."""

	def setUp(self) -> None:
		self.root = pathlib.Path(tempfile.mkdtemp())
		self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

	def _make(self, name: str, filename: str) -> None:
		target = self.root / name
		target.mkdir(parents=True)
		(target / filename).write_text("x", encoding="utf-8")

	def test_source_dirs_need_the_defs_csv(self) -> None:
		self._make("alpha", "RGTCards104.csv")
		self._make("beta", "notes.txt")
		self.assertEqual(wizard.find_source_dirs(self.root), ["alpha"])

	def test_hidden_and_cache_directories_are_skipped(self) -> None:
		self._make(".hidden", "RGTCards104.csv")
		self._make("__pycache__", "RGTCards104.csv")
		self.assertEqual(wizard.find_source_dirs(self.root), [])

	def test_output_dirs_offer_every_visible_subdirectory(self) -> None:
		self._make("beta", "card_back.png")
		self._make("alpha", "anything.txt")
		self._make(".hidden", "card_back.png")
		self.assertEqual(wizard.find_output_dirs(self.root), ["alpha", "beta"])

	def test_files_are_never_reported_as_directories(self) -> None:
		(self.root / "RGTCards104.csv").write_text("x", encoding="utf-8")
		self.assertEqual(wizard.find_source_dirs(self.root), [])

	def test_missing_root_yields_nothing(self) -> None:
		self.assertEqual(wizard.find_source_dirs(self.root / "nope"), [])
		self.assertEqual(wizard.find_output_dirs(self.root / "nope"), [])

	def test_looks_like_sources_dir(self) -> None:
		self._make("alpha", "RGTCards104.csv")
		self.assertTrue(wizard.looks_like_sources_dir(self.root / "alpha"))
		self.assertFalse(wizard.looks_like_sources_dir(self.root))


class RequireIntTest(unittest.TestCase):
	"""Numeric fields are validated here before any subprocess is launched."""

	def test_integers_pass_through_as_ints(self) -> None:
		self.assertEqual(wizard._require_int(7, "Cards", 1, 20), 7)
		self.assertEqual(wizard._require_int("7", "Cards", 1, 20), 7)

	def test_non_integral_numbers_are_refused(self) -> None:
		for value in ("3.5", "abc", "", None, 3.5):
			with self.subTest(value=value):
				with self.assertRaises(wizard.ConfigError):
					wizard._require_int(value, "Cards", 1, 20)

	def test_bounds_are_inclusive(self) -> None:
		self.assertEqual(wizard._require_int(1, "Cards", 1, 20), 1)
		self.assertEqual(wizard._require_int(20, "Cards", 1, 20), 20)

	def test_out_of_range_names_the_label_and_bound(self) -> None:
		with self.assertRaises(wizard.ConfigError) as ctx:
			wizard._require_int(99, "Cards", 1, 20)
		self.assertIn("Cards", str(ctx.exception))
		self.assertIn("<= 20", str(ctx.exception))
		with self.assertRaises(wizard.ConfigError):
			wizard._require_int(0, "Cards", 1, 20)

	def test_open_ended_bounds(self) -> None:
		self.assertEqual(wizard._require_int(-5, "Delay", None, None), -5)
		with self.assertRaises(wizard.ConfigError):
			wizard._require_int(-5, "Delay", 0, None)


# --------------------------------------------------------------------------- #
#  advanced / operator flags (cli.py parity)                                   #
# --------------------------------------------------------------------------- #


def _adv(**over: object) -> list[str]:
	return list(wizard.build_argv({"mode": "play", **over}, ROOT))


def _pair(argv: list[str], flag: str) -> str:
	i = argv.index(flag)
	return argv[i + 1]


class TestAdvancedFlags(unittest.TestCase):
	def test_defaults_emit_nothing_extra(self) -> None:
		argv = _adv()
		for flag in (
			"--config",
			"--log-level",
			"--log-file",
			"--log-max-bytes",
			"--log-backup-count",
			"--session-ttl",
			"--no-card-back-images",
		):
			self.assertNotIn(flag, argv)

	def test_no_card_back_images(self) -> None:
		self.assertIn("--no-card-back-images", _adv(no_card_back_images=True))
		self.assertNotIn("--no-card-back-images", _adv(no_card_back_images=False))

	def test_config_blank_omitted_and_missing_path_rejected(self) -> None:
		self.assertNotIn("--config", _adv(config=""))
		with self.assertRaises(wizard.ConfigError):
			_adv(config="/nonexistent/pasyans.toml")

	def test_config_emitted_when_present(self) -> None:
		with tempfile.TemporaryDirectory() as d:
			f = pathlib.Path(d) / "p.toml"
			f.write_text("", encoding="utf-8")
			argv = _adv(config=str(f))
		self.assertEqual(_pair(argv, "--config"), str(f))

	def test_log_level(self) -> None:
		self.assertNotIn("--log-level", _adv(log_level="info"))
		self.assertEqual(_pair(_adv(log_level="debug"), "--log-level"), "debug")
		self.assertEqual(_pair(_adv(log_level="WARNING"), "--log-level"), "warning")
		with self.assertRaises(wizard.ConfigError):
			_adv(log_level="verbose")

	def test_log_file_passthrough(self) -> None:
		self.assertNotIn("--log-file", _adv(log_file=""))
		self.assertEqual(_pair(_adv(log_file="-"), "--log-file"), "-")
		self.assertEqual(_pair(_adv(log_file="/tmp/p.log"), "--log-file"), "/tmp/p.log")

	def test_numeric_flags_pass_raw_values(self) -> None:
		argv = _adv(log_max_bytes="4096", log_backup_count="3", session_ttl="60")
		self.assertEqual(_pair(argv, "--log-max-bytes"), "4096")
		self.assertEqual(_pair(argv, "--log-backup-count"), "3")
		self.assertEqual(_pair(argv, "--session-ttl"), "60")

	def test_numeric_flags_validated(self) -> None:
		for key in ("log_max_bytes", "log_backup_count", "session_ttl"):
			with self.subTest(key=key):
				with self.assertRaises(wizard.ConfigError):
					_adv(**{key: "abc"})
				with self.assertRaises(wizard.ConfigError):
					_adv(**{key: "0"})


# --------------------------------------------------------------------------- #
#  cli.py parity guard                                                         #
# --------------------------------------------------------------------------- #

#: Long options the wizard deliberately never exposes.
WIZARD_EXEMPT_FLAGS = {"--version"}


class TestCliParity(unittest.TestCase):
	def test_every_cli_option_has_a_wizard_flag(self) -> None:
		"""Every long option of ``pasyans.cli.build_parser`` must appear as a
		literal in the wizard source -- either emitted by ``build_argv`` or
		present as a control.  A new engine flag breaks this test until the
		wizard grows a matching control."""
		try:
			from pasyans.cli import build_parser
		except ImportError:
			self.skipTest("pasyans package not importable from the test process")
		src = (ROOT / "pasyans-wizard.py").read_text(encoding="utf-8")
		long_opts: set[str] = set()
		for action in build_parser()._actions:
			long_opts.update(o for o in action.option_strings if o.startswith("--"))
		missing = sorted(o for o in long_opts - {"--help"} - WIZARD_EXEMPT_FLAGS if o not in src)
		self.assertEqual(missing, [], f"wizard cannot express: {missing}")


# --------------------------------------------------------------------------- #
#  WizardApp GUI smoke (skipped when no display is available)                  #
# --------------------------------------------------------------------------- #


class TestWizardApp(unittest.TestCase):
	#: Set in setUpClass; the module object is untyped (importlib).
	app: Any

	@classmethod
	def setUpClass(cls) -> None:
		import tkinter

		try:
			app = wizard.WizardApp(pathlib.Path.cwd())
		except tkinter.TclError:
			raise unittest.SkipTest("no display available") from None
		cls.app = app

	@classmethod
	def tearDownClass(cls) -> None:
		cls.app.destroy()

	def test_collect_returns_full_config(self) -> None:
		cfg = self.app._collect()
		for key in (
			"mode",
			"sources",
			"rows",
			"cols",
			"idle_safe",
			"back_mode",
			"log_level",
			"session_ttl",
			"no_card_back_images",
		):
			self.assertIn(key, cfg)

	def test_collected_config_feeds_build_argv(self) -> None:
		argv = wizard.build_argv(self.app._collect(), pathlib.Path.cwd())
		self.assertIn("--sources", argv)

	def test_new_controls_round_trip(self) -> None:
		self.app.var_no_back_imgs.set(True)
		self.app.var_log_level.set("debug")
		self.app.var_ttl.set("60")
		cfg = self.app._collect()
		self.assertTrue(cfg["no_card_back_images"])
		self.assertEqual(cfg["log_level"], "debug")
		self.assertEqual(cfg["session_ttl"], "60")
		argv = wizard.build_argv(cfg, pathlib.Path.cwd())
		self.assertIn("--no-card-back-images", argv)
		self.assertEqual(_pair(argv, "--session-ttl"), "60")
		self.app.var_no_back_imgs.set(False)
		self.app.var_log_level.set("info")
		self.app.var_ttl.set("")

	# Runs last (unittest sorts by name): _launch destroys the app.
	def test_zz_launch_calls_injected_launcher(self) -> None:
		calls: list[list[str]] = []
		app = wizard.WizardApp(pathlib.Path.cwd(), launcher=calls.append)
		app._launch()
		self.assertEqual(len(calls), 1)
		self.assertIn("--sources", calls[0])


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


class TestBackArtwork(unittest.TestCase):
	"""--card-backs: choosing shipped art instead of the drawn pattern."""

	def test_pattern_sends_no_flag(self) -> None:
		self.assertNotIn("--card-backs", _argv({"mode": "play"}))
		self.assertNotIn("--card-backs", _argv({"mode": "play", "back_mode": "pattern"}))

	def test_bundled_images_ask_for_the_animated_set(self) -> None:
		argv = _argv({"mode": "play", "back_mode": "gifs"})
		self.assertEqual(argv[argv.index("--card-backs") + 1], "gifs")

	def test_own_art_mode_carries_its_folder(self) -> None:
		with tempfile.TemporaryDirectory() as d:
			argv = _argv({"mode": "play", "back_mode": "sources", "back_dir": d})
			self.assertEqual(argv[argv.index("--card-backs") + 1], "sources")
			self.assertEqual(argv[argv.index("--back-dir") + 1], d)

	def test_a_folder_alone_does_not_claim_to_use_it(self) -> None:
		# The trap this control removes: a chosen folder of art used to be passed to an
		# engine that ignores every image source in pattern mode, so it silently went
		# nowhere.  The flag is still sent -- the wizard does not second-guess the
		# engine -- but the artwork choice is what gives it meaning.
		with tempfile.TemporaryDirectory() as d:
			argv = _argv({"mode": "play", "back_dir": d})
			self.assertIn("--back-dir", argv)
			self.assertNotIn("--card-backs", argv)

	def test_unknown_artwork_is_refused_before_launch(self) -> None:
		with self.assertRaises(wizard.ConfigError):
			_argv({"mode": "play", "back_mode": "hand-drawn"})

	def test_offered_choices_are_the_ones_the_engine_knows(self) -> None:
		from pasyans.backs import BACK_MODES as engine_modes

		self.assertEqual(list(engine_modes), wizard.BACK_MODES)
