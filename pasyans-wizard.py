"""pasyans-wizard.py -- graphical launcher for pasyans4.py.

A Tkinter front-end that builds the ``pasyans4.py`` command line from form
controls (dropdowns first, prompted text as a validated fallback) and launches
the engine as a **child process**.

Why a child process and not ``runpy``: the
engine opens its own Tk ``mainloop``.  Running a second Tk mainloop inside this
wizard's own mainloop is precisely the beachball problem ``--idle-safe`` exists
to dodge, so the wizard hands off via ``subprocess`` instead.

NOTE: deliberately NO shebang line -- PythonLauncher quotes a shebang like
``#!/usr/bin/env python3`` as a single path token and fails.  With no shebang it
uses its default interpreter, same as pasyans4.py.  Run from a shell with
``python3 pasyans-wizard.py``.

Directory dropdowns
-------------------
* ``--sources`` candidates are CWD sub-directories that carry a ``RGTCards*.csv``
  art/definitions sheet (e.g. ``LoremIpsoCards/RGTCards_Lorem.csv``).  This is
   the "directories with a RGTCards...csv" filter.


Every option is validated before launch; the assembled command is previewed so
you can see exactly what will run.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

# The engine this wizard drives, resolved next to this file.
_HERE = pathlib.Path(__file__).resolve().parent
ENGINE = _HERE / "pasyans4.py"

# Sensible dropdown presets; every numeric option also offers "Other..." which
# prompts for and validates a free value.
SIZE_PRESETS = [150, 200, 300, 400, 600, 800]
BORDER_PRESETS = [0, 2, 3, 5, 8, 10]
EDGE_RANGE_PRESETS = [4, 6, 8, 10, 12, 16, 20]
# Board dimensions are independent of the deck: cards run out (cells > cards)
# or go unused (cards > cells).  Default 5x5 matches the engine.
GRID_DIM_PRESETS = [2, 3, 4, 5, 6, 7, 8]
# The engine's deck size does not follow the grid: its default is 25 cards however big the board
# is, so choosing 6x6 leaves 11 empty cells.  "auto" fills whatever grid was picked and is
# resolved to rows*cols in build_argv().
CARDS_AUTO = "auto"
CARDS_PRESETS: list[int | str] = [CARDS_AUTO, 25, 36, 49, 64]
SPLIT_AXES = ["random", "h", "v"]
# Card-back artwork, verbatim the engine's --card-backs choices (see pasyans/backs.py
# BACK_MODES): a drawn lattice, the bundled animated set that ships with the web assets,
# or the player's own art found through --sources / --back-dir.  First entry doubles as
# "leave the flag off".
BACK_MODES = ["pattern", "gifs", "sources"]
LOG_LEVELS = ["debug", "info", "warning", "error"]

# Run modes are mutually exclusive in the engine (they are checked in precedence
# order and each exits before the game window opens), so the wizard exposes them
# as a single radio group rather than stackable checkboxes.
MODES = ["play", "dry-run", "self-test", "list-sources", "dump-cards"]

_OTHER = "Other\u2026"  # "Other…" sentinel used in numeric comboboxes


# ---------------------------------------------------------------------------
# Directory discovery (pure, testable)
# ---------------------------------------------------------------------------
def find_source_dirs(root: pathlib.Path) -> list[str]:
	"""Sub-directories of *root* that carry a ``RGTCards*.csv`` definitions sheet.

	These are valid ``--sources`` candidates: a directory of numbered card art
	that also ships its own ``RGTCards*.csv``.

	Args:
	    root: Directory to scan (non-recursive, top level only).

	Returns:
	    Sorted relative paths (as strings) of matching sub-directories.
	"""
	out: list[str] = []
	if not root.is_dir():
		return out
	for child in sorted(root.iterdir()):
		if not child.is_dir() or child.name.startswith((".", "__")):
			continue
		if looks_like_sources_dir(child):
			out.append(child.name)
	return out


def find_output_dirs(root: pathlib.Path) -> list[str]:
	"""Existing sub-directories offered as ``--dump-cards`` targets.

	Args:
	    root: Directory to scan (non-recursive, top level only).

	Returns:
	    Sorted relative paths (as strings) of sub-directories.
	"""
	out: list[str] = []
	if not root.is_dir():
		return out
	for child in sorted(root.iterdir()):
		if child.is_dir() and not child.name.startswith((".", "__")):
			out.append(child.name)
	return out


def looks_like_sources_dir(path: pathlib.Path) -> bool:
	"""True if *path* is a directory holding a ``RGTCards*.csv`` sheet."""
	return path.is_dir() and bool(list(path.glob("RGTCards*.csv")))


# ---------------------------------------------------------------------------
# Command assembly (pure, testable)
# ---------------------------------------------------------------------------
class ConfigError(ValueError):
	"""Raised when the collected wizard values cannot form a valid command."""


def build_argv(cfg: dict, cwd: pathlib.Path) -> list[str]:
	"""Assemble the ``pasyans4.py`` argv from wizard values.

	Args:
	    cfg: Mapping of collected values, keyed as :meth:`App._collect` sends them --
	    every key is optional except ``mode``.  Deck and board: ``mode``, ``size``,
	    ``border``, ``edge_range``, ``rows``, ``cols``, ``cards`` (int, or
	    :data:`CARDS_AUTO`, which resolves to rows*cols), ``back_seed`` (int or None; empty means the engine picks one and prints it),
	    ``seed`` (int or None),
	    ``split_axis`` (one of :data:`SPLIT_AXES`), ``no_duplicates``,
	    ``match_once``, ``idle_safe``, ``debug``, and the advanced/logging keys
	    ``config``, ``no_card_back_images``, ``log_level``, ``log_file``,
	    ``log_max_bytes``, ``log_backup_count``, ``session_ttl``.  Cells out of
	    play: ``void`` is handed to ``--void`` verbatim, and the engine parses that
	    value with ``json.loads`` -- a JSON list of ``[col, row]`` pairs such as
	    ``[[0,0],[-1,-1]]``, negative indices counting from the bottom/right;
	    ``void_file`` and ``slot_img_file`` point at files in that same format.
	    Artwork: ``sources``, ``back_dir``, ``back_mode`` (one of :data:`BACK_MODES`;
	    the first sends no flag at all), ``dump_cards``.  Bridge: ``port``.
	    cwd: Current working directory, used to resolve relative directory
	        values and to validate them.

	Returns:
	    Argument list beginning with the engine path, ready for
	    ``subprocess``.

	Raises:
	    ConfigError: A value is missing or fails validation.
	"""
	mode = cfg.get("mode")
	if mode not in MODES:
		raise ConfigError(f"Unknown run mode: {mode!r}")

	argv: list[str] = [str(ENGINE)]

	# --- numeric options (validated ints) --------------------------------
	size = cfg.get("size")
	if size is not None:
		_require_int(size, "Card size", lo=1, hi=4096)
		argv += ["--size", str(size)]

	border = cfg.get("border")
	if border is not None:
		_require_int(border, "Border", lo=0, hi=100)
		argv += ["--border", str(border)]

	# --- board dimensions (independent of the deck) ----------------------
	rows = cfg.get("rows")
	if rows is not None:
		_require_int(rows, "Grid rows", lo=1, hi=64)
		argv += ["--rows", str(rows)]
	cols = cfg.get("cols")
	if cols is not None:
		_require_int(cols, "Grid columns", lo=1, hi=64)
		argv += ["--cols", str(cols)]

	seed = cfg.get("seed")
	if seed not in (None, ""):
		_require_int(seed, "Seed", lo=None, hi=None)
		argv += ["--seed", str(seed)]

	back_seed = cfg.get("back_seed")
	if back_seed not in (None, ""):
		_require_int(back_seed, "Back seed", lo=None, hi=None)
		argv += ["--back-seed", str(back_seed)]

	# --- void cells & debug panel (pass-through; the engine validates) ----
	void = cfg.get("void")
	if void:
		argv += ["--void", str(void)]

	# --- void / slot-image JSON files (pass-through; the engine validates) --
	void_file = cfg.get("void_file")
	if void_file and void_file != _OTHER:
		argv += ["--void-file", str(void_file)]

	slot_img_file = cfg.get("slot_img_file")
	if slot_img_file and slot_img_file != _OTHER:
		argv += ["--slot-img-file", str(slot_img_file)]

	if cfg.get("debug"):
		argv += ["--debug"]

	# --- idle-safe (store_true; engine default False) ---------------------
	# Checked emits the flag, unchecked omits it -- which matches the engine
	# default of off, so the checkbox controls both directions.
	if cfg.get("idle_safe"):
		argv += ["--idle-safe"]

	# --- web bridge ------------------------------------------------------
	port = cfg.get("port")
	if port not in (None, ""):
		_require_int(port, "Port", lo=1, hi=65535)
		argv += ["--port", str(port)]

	# --- split axis (only meaningful without --sources, but harmless) ----
	split_axis = cfg.get("split_axis")
	if split_axis:
		if split_axis not in SPLIT_AXES:
			raise ConfigError(f"Invalid split axis: {split_axis!r}")
		argv += ["--split-axis", split_axis]

	# --- random deck options ---------------------------------------------
	edge_range = cfg.get("edge_range")
	if edge_range is not None:
		_require_int(edge_range, "Edge range", lo=1, hi=1000)
		if cfg.get("no_duplicates") and int(edge_range) < 4:
			raise ConfigError("--no-duplicates needs --edge-range >= 4 (32 distinct edges).")
		argv += ["--edge-range", str(edge_range)]

	if cfg.get("no_duplicates"):
		argv.append("--no-duplicates")

	if cfg.get("match_once"):
		argv.append("--match-once")

	# --- directories (validated) -----------------------------------------
	sources = cfg.get("sources")
	if sources:
		src = (cwd / sources) if not pathlib.Path(sources).is_absolute() else pathlib.Path(sources)
		if not src.exists():
			raise ConfigError(f"Sources directory does not exist: {src}")
		if not looks_like_sources_dir(src):
			raise ConfigError(f"{src} has no RGTCards*.csv sheet; it is not a recognised --sources directory.")
		argv += ["--sources", str(src)]

	back = cfg.get("back_dir")
	if back == _OTHER:
		back = None  # an abandoned "Other…" prompt is not a directory
	if back:
		bdir = (cwd / back) if not pathlib.Path(back).is_absolute() else pathlib.Path(back)
		if not bdir.is_dir():
			raise ConfigError(f"Card backs directory does not exist: {bdir}")
		argv += ["--back-dir", str(bdir)]

	# --- which artwork fills an undealt cell ---------------------------
	# 'pattern' is the engine's own default, so it sends nothing and the preview keeps
	# showing only what differs from a plain launch.  It also decides what the two
	# directories above are allowed to do: pattern ignores every image source, so
	# --back-dir would contribute nothing at all and --sources would reach faces only.
	back_mode = cfg.get("back_mode") or BACK_MODES[0]
	if back_mode not in BACK_MODES:
		raise ConfigError(f"Invalid card-back artwork: {back_mode!r}")
	if back_mode != BACK_MODES[0]:
		argv += ["--card-backs", back_mode]
	if cfg.get("no_card_back_images"):
		argv.append("--no-card-back-images")

	# --- deck size -------------------------------------------------------
	# The engine defaults the deck to the grid's cell count, so "auto" only
	# needs to say so when both dimensions are actually chosen; leaving it
	# unset otherwise keeps the engine's own default in charge.
	cards = cfg.get("cards")
	if cards == _OTHER:
		cards = None
	if cards == CARDS_AUTO:
		rows, cols = cfg.get("rows"), cfg.get("cols")
		if rows and cols:
			argv += ["--cards", str(int(rows) * int(cols))]
	elif cards:
		_require_int(cards, "Cards", 1, 4096)
		argv += ["--cards", str(cards)]

	# --- advanced / operator knobs (cli.py parity) ----------------------------
	config_path = str(cfg.get("config") or "").strip()
	if config_path:
		if not pathlib.Path(config_path).is_file():
			raise ConfigError(f"config file not found: {config_path}")
		argv += ["--config", config_path]
	level = str(cfg.get("log_level") or "").strip().lower()
	if level and level != "info":
		if level not in {"debug", "info", "warning", "error"}:
			raise ConfigError(
				f"log level must be debug, info, warning or error, got {level!r}",
			)
		argv += ["--log-level", level]
	log_file = str(cfg.get("log_file") or "").strip()
	if log_file:
		argv += ["--log-file", log_file]
	for key, flag, lo, hi in (
		("log_max_bytes", "--log-max-bytes", 1, 10**12),
		("log_backup_count", "--log-backup-count", 1, 1000),
		("session_ttl", "--session-ttl", 1, 86_400 * 365),
	):
		raw = str(cfg.get(key) or "").strip()
		if raw:
			_require_int(raw, key.replace("_", " "), lo, hi)
			argv += [flag, raw]

	if mode == "dry-run":
		argv.append("--dry-run")
	elif mode == "self-test":
		argv.append("--self-test")
	elif mode == "list-sources":
		if not sources:
			raise ConfigError("--list-sources needs a --sources directory.")
		argv.append("--list-sources")
	elif mode == "dump-cards":
		if not sources:
			raise ConfigError("--dump-cards needs a --sources directory.")
		dump = cfg.get("dump_cards")
		if not dump:
			raise ConfigError("Dump-cards mode needs an output directory.")
		out = (cwd / dump) if not pathlib.Path(dump).is_absolute() else pathlib.Path(dump)
		if out.exists() and not out.is_dir():
			raise ConfigError(f"Dump target exists but is not a directory: {out}")
		argv += ["--dump-cards", str(out)]

	return argv


def _require_int(value: object, label: str, lo: int | None, hi: int | None) -> int:
	"""Validate that *value* is an int (or int-like str) within optional bounds.

	Returns:
	    The value as an ``int``.

	Raises:
	    ConfigError: Not an integer, or out of range.
	"""
	if isinstance(value, int):
		ivalue = value
	elif isinstance(value, str):
		try:
			ivalue = int(value)
		except ValueError:
			raise ConfigError(f"{label} must be an integer, got {value!r}") from None
	else:
		raise ConfigError(f"{label} must be an integer, got {value!r}")
	if lo is not None and ivalue < lo:
		raise ConfigError(f"{label} must be >= {lo}, got {ivalue}")
	if hi is not None and ivalue > hi:
		raise ConfigError(f"{label} must be <= {hi}, got {ivalue}")
	return ivalue


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------
def _dialog_str(result: object) -> str | None:
	"""Normalise a tkinter file-dialog result.

	Some typeshed revisions type ``askdirectory``/``askopenfilename`` as possibly
	returning an empty tuple (legacy Tk behaviour); collapse anything that is not a
	string -- including that tuple -- to ``None`` so callers see ``str | None``.
	"""
	return result if isinstance(result, str) else None


class _Choice(tk.StringVar):
	"""A combobox value that also remembers a prompted 'Other...' entry.

	Holds the *displayed* value (a preset, a directory name, or the ``Other…``
	sentinel).  When the user picks ``Other…`` we prompt, validate, and store the
	real value in :attr:`custom`; :meth:`value` returns the real value.
	"""

	def __init__(
		self,
		master: tk.Misc | None = None,
		presets: Sequence[str] = (),
		*,
		prompt: Callable[[], str | None] | None = None,
		validate: Callable[[str], str] | None = None,
		default: str | None = None,
	) -> None:
		super().__init__(master)
		self.presets = list(presets)
		self._prompt = prompt  # callable() -> raw string or None
		self._validate = validate  # callable(raw) -> accepted value or raises
		self.custom: str | None = None  # accepted free value, or None
		# Initial value: an explicit default if given (and present in the
		# presets), else the first preset.  Keeps dropdown ordering intact
		# while letting the caller pick the starting selection.
		if default is not None and default in self.presets:
			self.set(default)
		elif self.presets:
			self.set(self.presets[0])

	def value(self) -> str:
		"""Return the effective value (custom if set, else the displayed preset)."""
		if self.get() == _OTHER and self.custom is not None:
			return self.custom
		return self.get()

	def on_selected(self, _event: tk.Event[tk.Misc] | None = None) -> None:
		"""Combobox handler: when 'Other…' is chosen, prompt and validate."""
		if self.get() != _OTHER:
			self.custom = None
			return
		raw = self._prompt() if self._prompt else None
		if raw is None or raw == "":
			# Cancelled: revert to the first preset.
			self.set(self.presets[0] if self.presets else "")
			self.custom = None
			return
		try:
			self.custom = self._validate(raw) if self._validate else raw
		except ConfigError as exc:
			messagebox.showerror("Invalid value", str(exc))
			self.set(self.presets[0] if self.presets else "")
			self.custom = None


class WizardApp(tk.Tk):
	"""Main wizard window: build a pasyans4.py command and launch it."""

	def __init__(
		self,
		cwd: pathlib.Path,
		*,
		launcher: Callable[[list[str]], object] | None = None,
	) -> None:
		super().__init__()
		self.cwd = cwd
		#: How :meth:`_launch` starts the engine; injectable for tests.
		self._launcher: Callable[[list[str]], object] = launcher or self._spawn
		self.title("Pasyans Wizard")
		self.resizable(False, False)

		self.var_mode = tk.StringVar(value="play")
		self.var_size = self._int_choice(SIZE_PRESETS, 1, 4096, "Card size (px)", default=200)
		self.var_border = self._int_choice(BORDER_PRESETS, 0, 100, "Border (px)", default=3)
		self.var_edge = self._int_choice(EDGE_RANGE_PRESETS, 1, 1000, "Edge range")
		self.var_rows = self._int_choice(GRID_DIM_PRESETS, 1, 64, "Grid rows", default=5)
		self.var_cols = self._int_choice(GRID_DIM_PRESETS, 1, 64, "Grid columns", default=5)
		self.var_cards = self._int_choice(CARDS_PRESETS, 1, 4096, "Cards", default=CARDS_AUTO)
		self.var_seed = tk.StringVar(value="")
		self.var_back_seed = tk.StringVar(value="")
		self.var_void = tk.StringVar(value="")
		self.var_debug = tk.BooleanVar(value=False)
		self.var_split = tk.StringVar(value="random")
		self.var_nodup = tk.BooleanVar(value=False)
		self.var_matchonce = tk.BooleanVar(value=False)
		self.var_idle_safe = tk.BooleanVar(value=True)
		self.var_port = tk.StringVar(value="")
		self.var_no_back_imgs = tk.BooleanVar(value=False)
		#: Advanced / operator flags (cli.py parity).  An empty string means
		#: "leave the engine default alone" -- no flag is emitted.
		self.var_config = self._file_choice("config")
		self.var_log_level = tk.StringVar(value="info")
		self.var_log_file = tk.StringVar(value="")
		self.var_log_bytes = tk.StringVar(value="")
		self.var_log_bak = tk.StringVar(value="")
		self.var_ttl = tk.StringVar(value="")
		self.var_sources = self._dir_choice(find_source_dirs(cwd), "sources")
		self.var_back_dir = self._dir_choice(find_output_dirs(cwd), "back_dir")
		#: Which artwork fills an undealt cell: the drawn lattice, the bundled animated
		#: set, or the player's own art.  Mirrors ``--card-backs``; default matches the
		#: engine's so leaving it alone sends no flag at all.
		self.var_back_mode = tk.StringVar(value=BACK_MODES[0])
		self.var_dump = self._dir_choice(find_output_dirs(cwd), "dump")
		self.var_void_file = self._file_choice("void slot list")
		self.var_slot_img = self._file_choice("slot image file")

		self._build()
		self._refresh_preview()

	# -- widget factories --------------------------------------------------
	def _int_choice(
		self,
		presets: Sequence[int | str],
		lo: int,
		hi: int,
		label: str,
		default: int | str | None = None,
	) -> _Choice:
		"""Numeric dropdown; presets are display strings ("auto" included)."""
		var = _Choice(
			self,
			[str(p) for p in presets] + [_OTHER],
			prompt=lambda: simpledialog.askstring(label, f"{label} (integer):", parent=self),
			validate=lambda raw: str(_require_int(raw, label, lo, hi)),
			default=(str(default) if default is not None else None),
		)
		return var

	def _dir_choice(self, options: Sequence[str], kind: str) -> _Choice:
		presets = [*options, _OTHER]
		var = _Choice(
			self,
			presets,
			prompt=lambda: _dialog_str(filedialog.askdirectory(title=f"Choose {kind} directory", parent=self, initialdir=str(self.cwd))),
			validate=lambda raw: raw,
		)
		if options:
			var.set(options[0])
		else:
			var.set(_OTHER)
		return var

	# -- layout ------------------------------------------------------------
	def _file_choice(self, kind: str) -> _Choice:
		"""Create a file-picker choice: no presets, Other... opens askopenfilename."""
		var = _Choice(
			self,
			[_OTHER],
			prompt=lambda: _dialog_str(
				filedialog.askopenfilename(
					title=f"Choose the {kind} file",
					parent=self,
					initialdir=str(self.cwd),
					filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
				)
			),
			validate=lambda raw: raw,
		)
		var.set("")
		return var

	def _build(self) -> None:
		pad: dict[str, Any] = {"padx": 8, "pady": 4}
		row = 0

		# Run mode
		frm = ttk.LabelFrame(self, text="Run mode")
		frm.grid(row=row, column=0, sticky="we", **pad)
		for i, mode in enumerate(MODES):
			ttk.Radiobutton(
				frm,
				text=mode,
				value=mode,
				variable=self.var_mode,
				command=self._refresh_preview,
			).grid(row=0, column=i, padx=6, pady=4)
		row += 1

		# Directories
		frm = ttk.LabelFrame(self, text="Directories")
		frm.grid(row=row, column=0, sticky="we", **pad)
		self._dir_row(frm, 0, "Sources (--sources)", self.var_sources)
		self._dir_row(frm, 1, "Dump target (--dump-cards)", self.var_dump)
		self._dir_row(frm, 2, "Void file (--void-file)", self.var_void_file)
		self._dir_row(frm, 3, "Slot images (--slot-img-file)", self.var_slot_img)
		row += 1

		# Card backs: which artwork fills an undealt cell, and where to find it
		frm = ttk.LabelFrame(self, text="Card backs")
		frm.grid(row=row, column=0, sticky="we", **pad)
		self._combo_row(frm, 0, "Artwork", self.var_back_mode, BACK_MODES)
		ttk.Label(
			frm,
			text="pattern = drawn lattice · gifs = shipped artwork · sources = your own",
		).grid(row=1, column=0, columnspan=2, sticky="w", padx=6)
		self._dir_row(frm, 2, "Own art folder (--back-dir)", self.var_back_dir)
		ttk.Checkbutton(
			frm,
			text="Disable card back images (--no-card-back-images)",
			variable=self.var_no_back_imgs,
			command=self._refresh_preview,
		).grid(row=3, column=0, columnspan=2, sticky="w", pady=2)
		row += 1

		# Deck options
		frm = ttk.LabelFrame(self, text="Deck")
		frm.grid(row=row, column=0, sticky="we", **pad)
		self._combo_row(frm, 0, "Card size", self.var_size)
		self._combo_row(frm, 1, "Border", self.var_border)
		self._combo_row(frm, 2, "Split axis", self.var_split, SPLIT_AXES)
		self._combo_row(frm, 3, "Edge range", self.var_edge)
		ttk.Label(frm, text="Seed").grid(row=4, column=0, sticky="e", padx=6, pady=2)
		ttk.Entry(frm, textvariable=self.var_seed, width=12).grid(row=4, column=1, sticky="w", pady=2)
		ttk.Label(frm, text="Back seed").grid(row=5, column=0, sticky="e", padx=6, pady=2)
		ttk.Entry(frm, textvariable=self.var_back_seed, width=12).grid(row=5, column=1, sticky="w", pady=2)
		ttk.Checkbutton(
			frm,
			text="No duplicates",
			variable=self.var_nodup,
			command=self._refresh_preview,
		).grid(row=6, column=1, sticky="w")
		ttk.Checkbutton(
			frm,
			text="Match once",
			variable=self.var_matchonce,
			command=self._refresh_preview,
		).grid(row=7, column=1, sticky="w")
		self._combo_row(frm, 8, "Cards (--cards)", self.var_cards)
		self._combo_row(frm, 9, "Grid rows", self.var_rows)
		self._combo_row(frm, 10, "Grid cols", self.var_cols)
		ttk.Label(frm, text="Void cells").grid(row=11, column=0, sticky="e", padx=6, pady=2)
		ttk.Entry(frm, textvariable=self.var_void, width=24).grid(row=11, column=1, sticky="w", pady=2)
		# The engine runs this string through json.loads, so a bare "0,0" is rejected there;
		# the example has to show the brackets as well as the pair, or the field lies.
		ttk.Label(frm, text="JSON, e.g. [[0,0],[-1,-1]]").grid(row=11, column=2, sticky="w", padx=(6, 0))
		ttk.Checkbutton(frm, text="Show debug text", variable=self.var_debug).grid(row=12, column=1, sticky="w")
		row += 1

		# Preview + actions
		# Web bridge
		frm = ttk.LabelFrame(self, text="Web bridge")
		frm.grid(row=row, column=0, sticky="we", **pad)
		ttk.Label(frm, text="Port (--port)").grid(row=0, column=0, sticky="e", padx=6, pady=2)
		ttk.Entry(frm, textvariable=self.var_port, width=10).grid(row=0, column=1, sticky="w", pady=2)
		ttk.Checkbutton(
			frm,
			text="Idle-safe (off unless checked)",
			variable=self.var_idle_safe,
			command=self._refresh_preview,
		).grid(row=1, column=1, sticky="w")
		row += 1

		# Logging & advanced (cli.py parity)
		frm = ttk.LabelFrame(self, text="Logging & advanced")
		frm.grid(row=row, column=0, sticky="we", **pad)
		frm.columnconfigure(2, weight=1)
		self._dir_row(frm, 0, "Config file (--config)", self.var_config)
		self._combo_row(frm, 1, "Log level (--log-level)", self.var_log_level, LOG_LEVELS)
		ttk.Label(frm, text="Log file (--log-file)").grid(row=2, column=0, sticky="e", padx=(8, 4), pady=2)
		ttk.Entry(frm, textvariable=self.var_log_file).grid(row=2, column=1, columnspan=2, sticky="we", padx=(0, 8))
		ttk.Label(frm, text='"-": stdout · blank: per-user log file').grid(row=3, column=1, columnspan=2, sticky="w", padx=(0, 8))
		ttk.Label(frm, text="Max bytes").grid(row=4, column=0, sticky="e", padx=(8, 4), pady=2)
		ttk.Spinbox(frm, from_=1, to=10**12, width=12, textvariable=self.var_log_bytes).grid(row=4, column=1, sticky="w")
		ttk.Label(frm, text="Backups").grid(row=5, column=0, sticky="e", padx=(8, 4), pady=2)
		ttk.Spinbox(frm, from_=1, to=1000, width=6, textvariable=self.var_log_bak).grid(row=5, column=1, sticky="w")
		ttk.Label(frm, text="Session TTL s").grid(row=6, column=0, sticky="e", padx=(8, 4), pady=2)
		ttk.Spinbox(frm, from_=1, to=31536000, width=10, textvariable=self.var_ttl).grid(row=6, column=1, sticky="w")
		row += 1

		frm = ttk.LabelFrame(self, text="Command")
		frm.grid(row=row, column=0, sticky="we", **pad)
		self.preview = ttk.Label(frm, text="", wraplength=560, justify="left")
		self.preview.grid(row=0, column=0, sticky="we", padx=6, pady=4)
		row += 1

		btns = ttk.Frame(self)
		btns.grid(row=row, column=0, sticky="we", **pad)
		ttk.Button(btns, text="Launch", command=self._launch).pack(side="left", padx=4)
		ttk.Button(btns, text="Close", command=self.destroy).pack(side="left", padx=4)

	def _bind_selection(self, box: ttk.Combobox, var: _Choice) -> None:
		"""Commit the picked value, then refresh the preview."""

		def on_select(event: tk.Event[tk.Misc]) -> None:
			var.on_selected(event)
			self._refresh_preview()

		box.bind("<<ComboboxSelected>>", on_select)

	def _dir_row(self, parent: tk.Misc, r: int, label: str, var: _Choice) -> None:
		ttk.Label(parent, text=label).grid(row=r, column=0, sticky="e", padx=6, pady=2)
		box = ttk.Combobox(parent, textvariable=var, state="readonly", width=28)
		box.grid(row=r, column=1, sticky="we", pady=2)
		self._bind_selection(box, var)

	def _combo_row(
		self,
		parent: tk.Misc,
		r: int,
		label: str,
		var: tk.StringVar,
		presets: Sequence[int | str] | None = None,
	) -> None:
		ttk.Label(parent, text=label).grid(row=r, column=0, sticky="e", padx=6, pady=2)
		if presets is not None:
			values = [str(p) for p in presets]
		elif isinstance(var, _Choice):
			values = list(var.presets)  # already carries Other…
		else:
			values = []
		box = ttk.Combobox(parent, textvariable=var, state="readonly", values=values, width=12)
		box.grid(row=r, column=1, sticky="w", pady=2)
		if presets is None and isinstance(var, _Choice):
			self._bind_selection(box, var)  # numeric row with Other… handling
		else:
			box.bind("<<ComboboxSelected>>", lambda e: self._refresh_preview())

	# -- behaviour ---------------------------------------------------------
	def _collect(self) -> dict:
		seed = self.var_seed.get().strip()
		return {
			"mode": self.var_mode.get(),
			"size": int(self.var_size.value()),
			"border": int(self.var_border.value()),
			"edge_range": int(self.var_edge.value()),
			"rows": int(self.var_rows.value()),
			"cols": int(self.var_cols.value()),
			"seed": int(seed) if seed else None,
			"back_seed": self.var_back_seed.get().strip() or None,
			"void": self.var_void.get().strip(),
			"debug": bool(self.var_debug.get()),
			"split_axis": self.var_split.get(),
			"no_duplicates": self.var_nodup.get(),
			"match_once": self.var_matchonce.get(),
			"sources": self.var_sources.value(),
			"dump_cards": self.var_dump.value(),
			"void_file": self.var_void_file.value(),
			"slot_img_file": self.var_slot_img.value(),
			"cards": self.var_cards.value(),
			"back_dir": self.var_back_dir.value(),
			"back_mode": self.var_back_mode.get(),
			"no_card_back_images": self.var_no_back_imgs.get(),
			"config": self.var_config.value(),
			"log_level": self.var_log_level.get(),
			"log_file": self.var_log_file.get().strip(),
			"log_max_bytes": self.var_log_bytes.get().strip(),
			"log_backup_count": self.var_log_bak.get().strip(),
			"session_ttl": self.var_ttl.get().strip(),
			"idle_safe": bool(self.var_idle_safe.get()),
			"port": self.var_port.get().strip(),
		}

	def _refresh_preview(self) -> None:
		try:
			argv = build_argv(self._collect(), self.cwd)
			text = " ".join(argv)
		except (ConfigError, ValueError) as exc:
			text = f"\u26a0 {exc}"
		self.preview.config(text=text)

	def _launch(self) -> None:
		try:
			argv = build_argv(self._collect(), self.cwd)
		except (ConfigError, ValueError) as exc:
			messagebox.showerror("Cannot launch", str(exc))
			return
		try:
			self._launcher(argv)
		except OSError as exc:
			messagebox.showerror("Launch failed", str(exc))
			return
		self.destroy()

	def _spawn(self, argv: list[str]) -> subprocess.Popen:
		# Run via the interpreter: pasyans4.py has no execute bit and, by
		# design, no shebang, so exec'ing it directly raises EACCES.
		return subprocess.Popen([sys.executable, *argv], cwd=str(self.cwd))


def main() -> None:
	if not ENGINE.is_file():
		print(f"[ERROR] engine not found next to wizard: {ENGINE}", file=sys.stderr)
		raise SystemExit(1)
	app = WizardApp(pathlib.Path.cwd())
	app.mainloop()


if __name__ == "__main__":
	main()
