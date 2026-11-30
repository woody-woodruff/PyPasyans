"""Backward-compatibility shim.

The real implementation now lives in :mod:`pasyans.compose`.  This module
re-exports the public API so that ``python utils/compose_set.py`` and
``from utils import compose_set`` keep working.

The re-exports are listed explicitly (rather than ``import *``) so static
checkers -- pyflakes and ruff -- can verify them; ``__all__`` marks them as
intentional re-exports so they are not flagged as unused.  This mirrors every
public name ``pasyans.compose`` defines (its own constants, classes and
functions); leaked stdlib imports are intentionally *not* re-exported.
"""

from __future__ import annotations

from pasyans.compose import (
	CARD_PX,
	CEN,
	DECK_SIZE,
	DIAM,
	ID_LIMIT,
	LABEL_BAR,
	SLOTS,
	SS,
	WEDGE,
	DeckError,
	S,
	Source,
	card_source_images,
	cards_using_image,
	compose_card,
	half_triangle,
	images_by_card,
	label_card,
	load_pool,
	main,
	place_mask,
	sample_set,
	solve_rotation,
	source_image_numbers,
	source_img,
	stamp_source_number,
	validate_plan,
	wedge_universe,
)

__all__ = [
	"CARD_PX",
	"CEN",
	"DECK_SIZE",
	"DIAM",
	"DeckError",
	"ID_LIMIT",
	"LABEL_BAR",
	"S",
	"SLOTS",
	"SS",
	"Source",
	"WEDGE",
	"compose_card",
	"half_triangle",
	"label_card",
	"load_pool",
	"main",
	"place_mask",
	"sample_set",
	"solve_rotation",
	"source_img",
	"stamp_source_number",
	"card_source_images",
	"cards_using_image",
	"images_by_card",
	"source_image_numbers",
	"validate_plan",
	"wedge_universe",
]
