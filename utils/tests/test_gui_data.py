"""
utils.tests.test_gui_data -- tests for the extracted data-loading helpers.

Covers :mod:`pasyans.gui_data`: the CSV / card-list loaders pulled out of
``pasyans4.py`` in the Phase 4 module extraction.  Headless (no Tk) — they build
real CSV fixtures under ``tmp_path`` and assert the loaders find/parse them the
same way the original in-script helpers did (engine format, art-sheet remap,
canonical vs. variant selection, and the absent-file fallbacks).
"""

from __future__ import annotations

import numpy as np

from pasyans.deck import DECK_SIZE
from pasyans.gui_data import find_defs_csv, load_card_defs, load_or_generate_card_list


def _write(path, lines):
	path.write_text("\n".join(lines) + "\n", encoding="utf-8")
	return path


def _engine_rows():
	# header + DECK_SIZE data rows, 7 columns -> engine format.
	return ["name,e1,e2,e3,e4,dur,extra"] + [f"c{i},{i % 5},{(i + 1) % 5},{(i + 2) % 5},{(i + 3) % 5},3,x" for i in range(DECK_SIZE)]


def _art_rows():
	# Art-sheet schema: header names 'Image Name' and 'ID'; wider than the
	# engine layout; DECK_SIZE + 3 data rows (extra IDs size the table).
	hdr = "Image Name,ID,blank,blank2,Title,I1,I2,I3,I4,Meaning"
	return [hdr] + [f"Name{i},{i + 1},,,Title {i},a,b,c,d,Meaning {i}" for i in range(DECK_SIZE + 3)]


def test_find_defs_csv_canonical(tmp_path):
	canonical = _write(tmp_path / "RGTCards.csv", _engine_rows())
	assert find_defs_csv(tmp_path) == canonical


def test_find_defs_csv_art_sheet_variant(tmp_path):
	variant = _write(tmp_path / "RGTCards_Lorem.csv", _art_rows())
	assert find_defs_csv(tmp_path) == variant


def test_find_defs_csv_empty_dir(tmp_path):
	assert find_defs_csv(tmp_path) is None


def test_find_defs_csv_skips_non_engine_variant(tmp_path):
	# A RGTCards*.csv that is neither engine-shaped nor an art sheet is ignored.
	_write(tmp_path / "RGTCards_junk.csv", ["just,a,header", "1,2,3"])
	assert find_defs_csv(tmp_path) is None


def test_load_card_defs_engine_format(tmp_path):
	csv_path = _write(tmp_path / "RGTCards.csv", _engine_rows())
	defs = load_card_defs(csv_path)
	assert defs is not None
	# np.loadtxt keeps the header row, so DECK_SIZE + 1 rows x 7 cols.
	assert defs.shape == (DECK_SIZE + 1, 7)
	assert defs.dtype == np.dtype(str) or defs.dtype.kind in "US"


def test_load_card_defs_art_sheet_remaps(tmp_path):
	csv_path = _write(tmp_path / "RGTCards_Lorem.csv", _art_rows())
	defs = load_card_defs(csv_path)
	assert defs is not None
	# Table sized to the largest ID (DECK_SIZE + 3), 7 engine columns.
	assert defs.shape == (DECK_SIZE + 3, 7)
	# Row for ID 1 (index 0) carries the title in col 0 and the name in col 6.
	assert defs[0][0] == "Title 0"
	assert defs[0][6] == "Name0"


def test_load_card_defs_art_sheet_blank_interp_falls_back_to_title(tmp_path):
	# Blank interps (cols 5..8) fall back to the title so Details has text.
	rows = ["Image Name,ID,blank,blank2,Title,I1,I2,I3,I4,Meaning", "N1,1,,,T1,,,,,M1"]
	defs = load_card_defs(_write(tmp_path / "RGTCards.csv", rows))
	assert defs is not None
	# The four interp columns (1..4) all equal the title when blank.
	assert all(defs[0][c] == "T1" for c in range(1, 5))


def test_load_card_defs_none_and_missing(tmp_path):
	assert load_card_defs(None) is None
	assert load_card_defs(tmp_path / "absent.csv") is None


def test_load_or_generate_card_list_shape_and_dtype():
	mat = load_or_generate_card_list(edge_range=12, allow_duplicates=False, match_once=False)
	assert mat.shape == (DECK_SIZE, 4)
	assert mat.dtype == np.byte


# --- deck-size parameter (--cards / 6x6 readiness) --------------------------------


def test_default_deck_size_unchanged():
	"""Omitting deck_size keeps today's behaviour exactly (no regression)."""
	cl = load_or_generate_card_list(12, False, True)
	assert cl.shape == (DECK_SIZE, 4)


def test_load_or_generate_scales_to_requested_deck_size():
	"""A larger deck_size yields more cards -- the 6x6 fill path."""
	cl = load_or_generate_card_list(12, False, True, deck_size=36)
	assert cl.shape == (36, 4)


def test_scaled_generation_is_deterministic_for_a_seed():
	# Generation draws entirely from stdlib ``random`` (see CardDataGenerator):
	# faces, edge values and signs all come from it. Pinning that stream makes
	# output reproducible. The app deliberately reseeds ``random`` on every user
	# interaction, so reproducibility holds only under a controlled seed.
	import random

	random.seed(9)
	a = load_or_generate_card_list(12, False, True, deck_size=36)
	random.seed(9)
	b = load_or_generate_card_list(12, False, True, deck_size=36)
	assert np.array_equal(a, b)
