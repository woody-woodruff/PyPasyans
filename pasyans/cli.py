"""
pasyans.cli -- command-line argument parser for the Pasyans engines.

Extracted verbatim from pasyans4.py during the P2 module split.
"""

import argparse
import pathlib
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from pasyans import backs

############################################################################################################################
# Command-line arguments
############################################################################################################################


def build_parser() -> argparse.ArgumentParser:
	"""Construct and return the CLI argument parser.

	Keeping argument construction in its own function makes it independently
	testable (``build_parser().parse_args([...])``) and isolates
	module-level side-effects.

	Returns:
	    argparse.ArgumentParser: Configured parser.
	"""
	p = argparse.ArgumentParser(
		prog="pypasyans",
		description="PyPasyans — Pasyans divination deck GUI.",
		formatter_class=argparse.ArgumentDefaultsHelpFormatter,
	)

	# ---- display -------------------------------------------------------
	p.add_argument(
		"-s",
		"--size",
		help="Width and height of each card in pixels.",
		default=300,
		type=int,
	)
	p.add_argument(
		"--seed",
		help="Determinism for the in-memory wedge deck and edge values.",
		default=None,
		type=int,
	)
	p.add_argument(
		"--back-dir",
		help="Extra directory of card-back images (repeatable). Also auto-discovers ./backs/ under the web and source-image directories.",
		default=[],
		action="append",
		dest="back_dir",
	)
	p.add_argument(
		"--back-seed",
		help="Seed for random per-slot back assignment; defaults to --seed, else a fresh value each run.",
		default=None,
		type=int,
		dest="back_seed",
	)
	p.add_argument(
		"--card-backs",
		help=(
			"What goes on the back of a card. 'pattern' (the default) draws the procedural patterned back; "
			"'gifs' spreads the bundled animated backs across slots, one per slot by seed; 'sources' uses your "
			"own art (--source-images/--back-dir and auto-discovery), falling back to the bundled set. "
			"'random' is accepted as a synonym for 'sources'."
		),
		choices=["pattern", "gifs", "sources", "random"],
		default=None,
		dest="card_backs",
	)
	p.add_argument(
		"--no-card-back-images",
		help="Deprecated alias for --card-backs pattern.",
		action="store_true",
		dest="no_card_back_images",
	)
	p.add_argument(
		"--dry-run",
		help="Build the deck, print it, and exit before opening any window.",
		action="store_true",
		dest="dry_run",
	)
	p.add_argument(
		"--self-test",
		help="Check the geometry and deck-discipline invariants, print PASS/FAIL, exit 0/1. Runs before any window, so it works from IDLE.",
		action="store_true",
		dest="self_test",
	)
	p.add_argument(
		"--dump-cards",
		help="Compose every face into this directory (plus sheet.png) and exit, without opening the game window.",
		default=None,
		type=pathlib.Path,
		dest="dump_cards",
	)
	p.add_argument(
		"--list-sources",
		help="Report which source files the pool loader accepted or rejected, and exit.",
		action="store_true",
		dest="list_sources",
	)
	p.add_argument(
		"--idle-safe",
		help="Re-exec this script as an independent process and return "
		"immediately. Under IDLE a second Tk mainloop inside the shell can "
		"beachball it; this keeps the shell free. Combine with --dry-run to "
		"test the hand-off without opening a window.",
		action="store_true",
		dest="idle_safe",
	)

	p.add_argument(
		"--rows",
		help="Number of grid rows on the board.  Independent of the deck size; cards run out (cells > cards) or go unused (cards > cells).",
		default=5,
		type=int,
	)
	p.add_argument(
		"--cols",
		help="Number of grid columns on the board.  Independent of the deck size.",
		default=5,
		type=int,
	)
	p.add_argument(
		"--cards",
		help="Number of cards to generate (the deck size). Defaults to 25, which "
		"fills a 5x5 board; set to rows*cols (e.g. 36 for 6x6) to fill a larger "
		"grid. Ignored when a bundled card set is loaded.",
		default=None,
		type=int,
	)
	p.add_argument(
		"--void",
		help="JSON list of [col, row] pairs that are out of play: cells that "
		"never hold a card and show the plain background instead of a "
		"card back.  Positive indices count from the top/left, negative "
		"from the bottom/right, e.g. '[[0,0],[-1,-1]]'.",
		default=None,
		type=str,
	)
	p.add_argument(
		"--void-file",
		help="Path to a JSON file holding the void list (same format as --void: a "
		"list of [col, row] pairs).  Independent of the deck and grid -- any void "
		"file can be loaded with any deck/grid.  If both --void-file and --void are "
		"given, the file is read first and --void is merged on top.",
		default=None,
		type=pathlib.Path,
	)
	p.add_argument(
		"--slot-img-file",
		help="Path to a JSON file mapping board slots to background images.  A list "
		'of [col, row, "imgpath"] entries (imgpath may be null to skip a slot).  '
		"Each image is scaled to fit its slot and shown in place of the card back.  "
		"Independent of the deck and grid -- any slot-image file can be loaded with "
		"any deck/grid.  Also passed to the web board.",
		default=None,
		type=pathlib.Path,
	)
	p.add_argument(
		"--debug",
		help="Show the debug text panel at the bottom of the window (hidden by default).  Card clicks log state lines to it, newest first.",
		action="store_true",
		dest="debug",
	)
	p.add_argument(
		"--log-level",
		"--log",
		dest="log_level",
		metavar="LEVEL",
		choices=["debug", "info", "warning", "error"],
		default="info",
		help=("console verbosity (default: info); '--log' is an alias. A config-file 'log-level' key sets the default; this flag overrides it."),
	)
	p.add_argument(
		"--log-file",
		default=None,
		help=("write size-rotating diagnostics to this file, in addition to the console. A config-file 'log' key sets the default; this flag overrides it."),
	)
	p.add_argument(
		"--log-max-bytes",
		type=int,
		default=1_048_576,
		help="rotate the '--log-file' once it would exceed this many bytes.",
	)
	p.add_argument(
		"--log-backup-count",
		type=int,
		default=3,
		help="number of rotated '--log-file' backups to retain.",
	)
	p.add_argument(
		"--session-ttl",
		type=int,
		default=14400,
		help=("seconds a paired web session stays valid before it must re-pair (default: 14400 = 4h). A config-file 'session-ttl' key sets the default."),
	)
	p.add_argument(
		"-c",
		"--config",
		metavar="PATH",
		help=(
			"path to a TOML config file supplying defaults for the options below "
			"(explicit flags on the command line still win). Keys are the long-flag "
			"names, e.g. port = 8080, edge-range = 12, match-once = true."
		),
	)
	p.add_argument(
		"--version",
		action="version",
		version=f"%(prog)s {__import__('pasyans').__version__}",
	)
	p.add_argument(
		"-b",
		"--border",
		help="Highlight-border thickness in pixels for matched cards.",
		default=5,
		type=int,
	)

	# ---- random card-data generation -----------------------------------
	p.add_argument(
		"--no-duplicates",
		help="Ensure no edge value appears twice on the same card.  Requires --edge-range >= 4.",
		action="store_true",
		default=False,
	)
	p.add_argument(
		"--match-once",
		help="Build cards so any two cards share at "
		"most one edge magnitude (a pair can match at most once).  Applied "
		"best-effort: when the magnitude pool is too small to satisfy every "
		"pair, the least-overlapping deck is produced.  Requires "
		"--edge-range >= 4.",
		action="store_true",
		default=False,
	)
	p.add_argument(
		"--edge-range",
		help="Maximum absolute edge value for the generated deck.  Values are drawn from [-N, -1] ∪ [1, N].",
		default=12,
		type=int,
		dest="edge_range",
	)

	# ---- image compositor ----------------------------------------------
	p.add_argument(
		"--sources",
		help="Directory of source images used to composite card faces.  Each file "
		"must be numbered with LEADING digits (e.g. 07-SomeName.png); that "
		"number is its source id, and -n/+n pick its left/right half.  "
		"Falls back to procedural placeholders if omitted or if too few "
		"numbered images are found.",
		default=None,
		type=pathlib.Path,
		dest="source_images",
	)
	p.add_argument(
		"--split-axis",
		help="Axis along which source images are split when compositing: 'h' (horizontal), 'v' (vertical), 'random' (per card).",
		default="random",
		choices=["h", "v", "random"],
		dest="split_axis",
	)

	# ---- web bridge ----------------------------------------------------
	p.add_argument(
		"--port",
		help="Start the embedded web bridge (REST + minimal HTML) on this TCP "
		"port.  When omitted, no web layer starts and the app behaves exactly "
		"as before.  Binds loopback by default; see docs/archive/WEB_BRIDGE_PLAN.md.",
		default=None,
		type=int,
		dest="port",
	)

	return p


def parse_args(parser: argparse.ArgumentParser, argv: list[str] | None = None) -> argparse.Namespace:
	"""Parse *argv* with an optional TOML config layer applied as defaults.

	Two passes: first discover ``--config`` (and any explicit flags), then load
	that file and set its values as parser defaults, then re-parse so the usual
	precedence holds — **built-in defaults < config file < explicit CLI flags**.
	When no ``--config`` is given, ``pasyans.toml`` in the CWD is discovered via
	:func:`pasyans.config.find_config`; with neither, this is exactly
	``parser.parse_args(argv)``.

	Args:
	    parser: A parser built by :func:`build_parser` (kept by the caller for
	        ``parser.error(...)`` during validation).
	    argv: Argument list (defaults to ``sys.argv[1:]``).

	Returns:
	    The parsed namespace.
	"""
	from pasyans.config import apply_config_defaults, find_config, load_config  # local import: avoids import cycle at module load

	pre, _ = parser.parse_known_args(argv)
	config_path = getattr(pre, "config", None)
	if not config_path:
		# No explicit --config: discover ./pasyans.toml (CWD only).  An explicit
		# --config above always wins, since discovery is skipped when one is set.
		config_path = find_config()
	if config_path:
		apply_config_defaults(parser, load_config(config_path))
	return parser.parse_args(argv)


############################################################################################################################
# Grid overlays supplied as JSON: void cells and per-slot background images
############################################################################################################################
def resolve_void_pairs(
	pairs: Sequence[Sequence[Any]],
	*,
	rows: int,
	cols: int,
) -> set[tuple[int, int]]:
	"""Turn ``[col, row]`` pairs into absolute ``(x, y)`` cell coordinates.

	Values arrive straight out of ``json.load``, hence the loose input types.
	Negative indices count from the bottom/right, so ``[-1, -1]`` is the lower-right
	cell -- the convention every grid overlay shares.  Raises ValueError naming the
	offending pair when it lands outside the grid.
	"""
	out: set[tuple[int, int]] = set()
	for col, row in pairs:
		x, y = int(col), int(row)
		x = x if x >= 0 else cols + x
		y = y if y >= 0 else rows + y
		if not (0 <= x < cols and 0 <= y < rows):
			raise ValueError(f"void cell [{col}, {row}] lies outside the grid")
		out.add((x, y))
	return out


def resolve_slot_images(
	entries: Sequence[Any],
	*,
	rows: int,
	cols: int,
) -> dict[tuple[int, int], pathlib.Path]:
	"""Turn ``[col, row, imgpath]`` entries into an ``{(x, y): path}`` mapping.

	A null image path clears that slot, so it is skipped rather than stored; missing
	files are rejected here instead of surfacing later as a blank cell mid-game.
	Shares the negative-index convention with :func:`resolve_void_pairs`.
	"""
	out: dict[tuple[int, int], pathlib.Path] = {}
	for entry in entries:
		if not isinstance(entry, list) or len(entry) < 3:
			raise TypeError(f"slot entry {entry!r} is not [col, row, imgpath]")
		col, row, img = entry[0], entry[1], entry[2]
		if img is None:
			continue
		x, y = int(col), int(row)
		x = x if x >= 0 else cols + x
		y = y if y >= 0 else rows + y
		if not (0 <= x < cols and 0 <= y < rows):
			raise ValueError(f"slot [{col}, {row}] lies outside the grid")
		path = pathlib.Path(img)
		if not path.is_file():
			raise ValueError(f"slot image {img!r} not found")
		out[(x, y)] = path
	return out


def resolve_back_mode(args: argparse.Namespace) -> str:
	"""The card-back mode *args* asks for, as a :data:`~pasyans.backs.BACK_MODES` name.

	Two older spellings fold into the choice: ``random`` was what using your own art
	was called, and ``--no-card-back-images`` predates the menu entirely -- it meant
	"pattern only".  An explicit ``--card-backs`` always wins over that flag, so the
	deprecated spelling can never quietly cancel a requested mode.
	"""
	if getattr(args, "card_backs", None) is None:
		return "pattern"  # also what --no-card-back-images always meant
	mode = str(args.card_backs)
	return "sources" if mode == "random" else mode


def default_void_slot_images(
	void_cells: Collection[tuple[int, int]],
	slot_images: Mapping[tuple[int, int], pathlib.Path],
	*,
	default_path: pathlib.Path | None = None,
) -> dict[tuple[int, int], pathlib.Path]:
	"""Map every void cell without its own image to bundled art.

	*void_cells* are ``(col, row)`` pairs as normalised by :func:`resolve_void_pairs`,
	*slot_images* the explicit ``--slot-img`` assignments.  A void already covered by an
	explicit image keeps it — this only fills the gaps.  *default_path* overrides the
	packaged asset; with no asset to offer (none bundled and none passed) it returns nothing.
	"""
	path = backs.default_void_image_path() if default_path is None else default_path
	if path is None:
		return {}
	return {cell: path for cell in sorted(void_cells) if cell not in slot_images}
