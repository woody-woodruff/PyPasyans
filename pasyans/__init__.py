"""
pasyans -- Pasyans divination-deck package.

Architecture:
    pasyans/
    ├── __init__.py   — package entry point, exports
    ├── deck.py       — composition engine (CardDataGenerator, WedgeCompositor)
    ├── model.py      — pure board state + RNG
    ├── cli.py        — command-line argument parser
    └── webserver.py  — REST + SSE API server

Design decisions:
    - High-randomness, non-repeatable divination deck: each run produces a
      unique configuration. Reproducibility is intentionally NOT supported;
      the deck is a one-time ritual object.
    - The core engine (deck.py, model.py) performs no I/O and trusts its
      inputs; all validation happens at the CLI/webserver boundary.

Security note: Input sanitization lives at the boundaries (cli.py,
webserver.py). The core engine is pure computation.
"""

__version__ = "0.5.0"
__author__ = "woody-woodruff"

# --- deck: composition engine + theme/grid constants ---
# --- cli: command-line argument parser ---
from .cli import _build_arg_parser
from .deck import (
	CLR_BG,
	CLR_BORDER,
	CLR_GOLD,
	CLR_GOLD_LT,
	CLR_MUTED,
	CLR_SURFACE,
	CLR_TEXT,
	DECK_SIZE,
	GRID_SIZE,
	MATCH_COLORS,
	UNSET_CARD,
	UNSET_ROT,
	CardDataGenerator,
	WedgeCompositor,
)

# --- model: board state ---
from .model import BoardModel

# --- webserver: server entrypoint ---
from .webserver import PairingStore, start_server

__all__ = [
	# deck
	"CardDataGenerator",
	"WedgeCompositor",
	"GRID_SIZE",
	"DECK_SIZE",
	"UNSET_CARD",
	"UNSET_ROT",
	"MATCH_COLORS",
	"CLR_BG",
	"CLR_SURFACE",
	"CLR_GOLD",
	"CLR_GOLD_LT",
	"CLR_TEXT",
	"CLR_MUTED",
	"CLR_BORDER",
	# model
	"BoardModel",
	# cli
	"_build_arg_parser",
	# webserver
	"start_server",
	"PairingStore",
]
