"""
pasyans -- Pasyans divination-deck package.

Architecture:
    pasyans/
    ├── __init__.py   — package entry point, exports
    ├── cli.py        — command-line argument parser
    ├── config.py     — TOML config resolution
    ├── deck.py       — composition engine (CardDataGenerator, WedgeCompositor)
    ├── model.py      — pure board state + RNG
    ├── webserver.py  — REST + SSE API server
    ├── webview.py    — card face provider protocol
    ├── gui_data.py   — data-loading helpers (Tk-free)
    ├── gui_dialogs.py — Tk dialog windows (requires display)
    └── log.py        — structured JSONL logging

Design decisions:
    - High-randomness, non-repeatable divination deck: each run produces a
      unique configuration. Reproducibility is intentionally NOT supported;
      the deck is a one-time ritual object.
    - The core engine (deck.py, model.py) performs no I/O and trusts its
      inputs; all validation happens at the CLI/webserver boundary.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .cli import build_parser, parse_args
from .config import apply_config_defaults, find_config, load_config
from .deck import CardDataGenerator, WedgeCompositor
from .errors import ComposeError, ConfigError, DeckError, PasyansError, WebServerError
from .gui_data import find_defs_csv, load_card_defs, load_or_generate_card_list
from .log import configure_logging, get_logger, level_from_name
from .model import BoardModel
from .webserver import Client, PairingStore, start_server
from .webview import make_card_png_provider

if TYPE_CHECKING:
	from .gui_dialogs import open_pairing_dialog

from ._version import __version__

__all__ = [
	# errors
	"PasyansError",
	"ConfigError",
	"DeckError",
	"WebServerError",
	"ComposeError",
	"__version__",
	# deck
	"CardDataGenerator",
	"WedgeCompositor",
	# model
	"BoardModel",
	# cli
	"build_parser",
	"parse_args",
	# config
	"load_config",
	"find_config",
	"apply_config_defaults",
	# log
	"get_logger",
	"configure_logging",
	"level_from_name",
	# webserver
	"Client",
	"PairingStore",
	"start_server",
	# webview
	"make_card_png_provider",
	# gui_data
	"load_or_generate_card_list",
	"find_defs_csv",
	"load_card_defs",
	# gui_dialogs (lazy — require tkinter at runtime)
	"open_pairing_dialog",
]

# Lazy imports for modules that require tkinter.
_LAZY: dict[str, tuple[str, str]] = {
	"open_pairing_dialog": ("pasyans.gui_dialogs", "open_pairing_dialog"),
}


def __getattr__(name: str) -> Any:
	if name in _LAZY:
		module_path, attr = _LAZY[name]
		import importlib

		mod = importlib.import_module(module_path)
		return getattr(mod, attr)
	raise AttributeError(f"module 'pasyans' has no attribute {name!r}")
