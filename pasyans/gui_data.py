"""
pasyans.gui_data -- data-loading helpers for the Tk entry script.

Cohesive CSV / card-list loaders extracted from ``pasyans4.py`` (Phase 4 module
extraction).  These are *pure* data loading — numpy + csv + pathlib, no
Tkinter — so they take their runtime configuration (edge range, duplicate /
match-once flags, the defs-CSV path) as **parameters** rather than reading the
app's module globals.  The deck size is a package constant and is imported
directly.  This module never imports ``pasyans4``; the dependency direction is
one-way (app -> package).
"""

from __future__ import annotations

import csv
import pathlib

import numpy as np

from pasyans.deck import DECK_SIZE, CardDataGenerator
from pasyans.log import get_logger

_log = get_logger("gui_data")


def load_or_generate_card_list(
	edge_range: int,
	allow_duplicates: bool,
	match_once: bool,
	deck_size: int = DECK_SIZE,
) -> np.ndarray:
	"""Return the ``(DECK_SIZE, 4)`` edge-value matrix.

	The deck is always generated in memory via :class:`CardDataGenerator`,
	using whatever RNG state is current at startup (pinned by ``--seed`` when
	given).  The legacy ``RGTList.csv`` edge matrix has been retired along with
	``RGTCards/``.

	Args:
	    edge_range: Maximum absolute value of any edge number.
	    allow_duplicates: If ``True``, a card may repeat an edge value.
	    match_once: If ``True``, each matching pair is forced unique.

	Returns:
	    numpy.ndarray: Shape ``(DECK_SIZE, 4)``, dtype ``np.byte``.
	"""
	gen = CardDataGenerator(
		deck_size=deck_size,
		edge_range=edge_range,
		allow_duplicates=allow_duplicates,
		match_once=match_once,
	)
	return gen.generate()


def find_defs_csv(src_dir: pathlib.Path) -> pathlib.Path | None:
	"""Return an engine-format definitions CSV inside *src_dir*, if any.

	Card definitions belong with the art they describe.  The canonical name
	is ``RGTCards.csv``; other ``RGTCards*.csv`` variants (e.g.
	``RGTCards_Lorem.csv``) are accepted only when they carry the engine's
	shape (``DECK_SIZE`` rows x >= 7 columns) -- raw definition sheets with
	a different schema are skipped, leaving the deck on dynamic text.

	Args:
	    src_dir: The ``--sources`` directory being used for the deck.

	Returns:
	    Path to a usable definitions CSV, or ``None``.
	"""
	canonical = src_dir / "RGTCards.csv"
	if canonical.is_file():
		_log.info("card definitions: %s (same directory as sources)", canonical)
		return canonical
	for variant in sorted(src_dir.glob("RGTCards*.csv")):
		try:
			with variant.open(newline="") as fh:
				rows = list(csv.reader(fh))
		except OSError:
			continue
		if len(rows) == DECK_SIZE and rows and len(rows[0]) >= 7:
			_log.info("card definitions: %s (same directory as sources)", variant)
			return variant
		# Art-sheet format (e.g. LoremIpsoCards/RGTCards_Lorem.csv): a header
		# row naming 'Image Name' and 'ID' columns plus at least DECK_SIZE
		# data rows.  Entries beyond the deck size are ignored; load_card_defs
		# remaps the wider column set into the engine layout.
		if rows and "Image Name" in rows[0] and "ID" in rows[0] and len(rows) - 1 >= DECK_SIZE:
			_log.info("card definitions: %s (art sheet, remapped)", variant)
			return variant
	return None


def load_card_defs(card_defs_csv: pathlib.Path | None) -> np.ndarray | None:
	"""Load ``RGTCards.csv`` if it exists; return ``None`` otherwise.

	Interpretations are optional — if the CSV is missing (e.g. when running
	with no ``--sources`` directory), the "Show Details" button
	is hidden.

	Args:
	    card_defs_csv: Path to the defs CSV (as returned by :func:`find_defs_csv`),
	        or ``None``.

	Returns:
	    numpy.ndarray or None: Shape ``(DECK_SIZE, N)``, dtype ``str``, or
	    ``None`` if the file cannot be found.
	"""
	if card_defs_csv is None or not card_defs_csv.exists():
		return None

	# Art-sheet format (header naming 'Image Name'/'ID'): remap into the
	# engine layout [title, interp1..4, duration, name] with row = ID-1.
	# Since edge id == wedge id, edge values can reference ANY source id in
	# the pool (not just the first DECK_SIZE), so the table is sized to the
	# largest ID present.  Built as a list of rows first so numpy picks a
	# string width that fits the text.
	with card_defs_csv.open(newline="") as fh:
		_rows = list(csv.reader(fh))
	if _rows and "Image Name" in _rows[0] and "ID" in _rows[0]:
		_ids = []
		for _r in _rows[1:]:
			try:
				_ids.append(int(_r[1]))
			except (ValueError, IndexError):
				pass
		_n = max([DECK_SIZE, *_ids])
		_table = [[""] * 7 for _ in range(_n)]
		for _r in _rows[1:]:
			try:
				_idx = int(_r[1]) - 1
			except (ValueError, IndexError):
				continue
			if 0 <= _idx < _n and len(_r) >= 10:
				# Art-sheet interps (cols 1..4) are often blank; fall back to
				# the card's Image Meaning (title) so the Details view has
				# explanatory text to show. Explicit interps win when present.
				_title = _r[4]
				_interps = [_r[5], _r[6], _r[7], _r[8]]
				_interps = [i if i.strip() else _title for i in _interps]
				_table[_idx] = [_title, *_interps, _r[9], _r[0]]
		return np.array(_table, dtype=str)

	return np.loadtxt(
		card_defs_csv,
		dtype=str,
		comments=None,
		delimiter=",",
		converters=None,
		skiprows=0,
		usecols=None,
		unpack=False,
		ndmin=0,
		encoding=None,
		max_rows=None,
		quotechar='"',
	)
