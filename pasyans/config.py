"""
pasyans.config -- optional TOML configuration layer for the CLI.

Lets the engine's options come from a config file as well as the command line,
with the precedence **built-in defaults < config file < explicit CLI flags**.
Uses ``tomllib`` (stdlib on 3.11+), so no new dependency.

A config file is a flat TOML table whose keys are the parser *dest* names (the
same names as the long flags with dashes turned to underscores), e.g.::

    # pasyans.toml
    port = 8080
    edge-range = 12          # dashes or underscores both accepted
    seed = 42
    match-once = true
    source-images = "RGTCards"
    rows = [2, 2]            # grid shorthand as a [rows, cols] pair

Unknown keys are reported and ignored (so a typo never silently changes a real
option).  The grid ``rows``/``cols`` may be given as a ``[r, c]`` pair; they are
converted to the same ``(rows, cols)`` tuple the ``--rows``/``--cols`` flags
produce.  Everything else is taken as-is (TOML ints/bools/strings line up with
the parser's typed defaults).

When no ``--config`` is passed, ``pasyans.toml`` in the current working
directory is discovered automatically via :func:`find_config`; pass an explicit
``--config`` to override that or point elsewhere.
"""

from __future__ import annotations

import argparse
import pathlib
import tomllib

from .log import get_logger

_log = get_logger("config")


def load_config(path: str | pathlib.Path) -> dict[str, object]:
	"""Read a TOML config file into a ``{key: value}`` dict.

	Accepts either a flat top-level table or a ``[pasyans]`` table.  A missing or
	unreadable file yields an empty dict (with a diagnostic) rather than raising,
	so a bad ``--config`` path degrades to CLI-only rather than crashing the app.

	Args:
	    path: Path to the TOML file.

	Returns:
	    The config mapping (empty if absent/unreadable).
	"""
	p = pathlib.Path(path)
	if not p.is_file():
		_log.warning("config file not found: %s", p)
		return {}
	try:
		with p.open("rb") as fh:
			data = tomllib.load(fh)
	except (OSError, tomllib.TOMLDecodeError) as exc:
		_log.error("could not read config %s: %s", p, exc)
		return {}
	# Allow grouping under a [pasyans] table; otherwise treat top-level keys.
	table = data.get("pasyans")
	if not isinstance(table, dict):
		table = data
	return dict(table)


def find_config(start: pathlib.Path | None = None) -> pathlib.Path | None:
	"""Locate an optional ``pasyans.toml`` config file, or ``None``.

	Looks in *start* (default: the current working directory) for a
	``pasyans.toml``.  This backs automatic discovery when no ``--config`` is
	given; an explicit ``--config`` always wins, because :func:`pasyans.cli.parse_args`
	only calls this when no ``--config`` was supplied.  Discovery is limited to
	the CWD (no upward search) so a stray file elsewhere can't silently change a
	run.

	Args:
	    start: Directory to search; defaults to the current working directory.

	Returns:
	    The path to ``pasyans.toml`` if it exists, else ``None``.
	"""
	base = pathlib.Path(start) if start is not None else pathlib.Path.cwd()
	candidate = base / "pasyans.toml"
	return candidate if candidate.is_file() else None


def _normalise_key(key: str) -> str:
	"""Map a config key to a parser dest (dashes -> underscores)."""
	return key.replace("-", "_")


def _convert_grid(value: object) -> tuple[int, int] | None:
	"""Convert a ``[rows, cols]`` config value to the ``(rows, cols)`` tuple."""
	if isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(v, int) for v in value):
		return (int(value[0]), int(value[1]))
	_log.error("config 'grid' must be a [rows, cols] pair of ints; got %r", value)
	return None


def apply_config_defaults(parser: argparse.ArgumentParser, config: dict[str, object]) -> dict[str, object]:
	"""Apply *config* as parser defaults, ignoring unknown keys (warned).

	Keys are matched to parser dests after dash/underscore normalisation.  The
	``config`` dest itself is never overridden from the file.  A dedicated
	``grid = [rows, cols]`` key expands to the ``rows`` and ``cols`` dests (use it
	or plain ``rows``/``cols`` ints, not both); any other known dest is taken
	as-is.

	Args:
	    parser: The argument parser to set defaults on.
	    config: Mapping from :func:`load_config`.

	Returns:
	    The subset of config actually applied (``{dest: value}``).
	"""
	known = {action.dest for action in parser._actions}
	applied: dict[str, object] = {}
	for raw_key, value in config.items():
		dest = _normalise_key(raw_key)
		# Dedicated `grid` key: a [rows, cols] pair that expands to both dests.
		# It is not itself a parser dest, so handle it before the unknown-key check.
		if dest == "grid":
			grid = _convert_grid(value)
			if grid is not None:
				applied["rows"], applied["cols"] = grid
			continue
		# Repurposed: config 'log' names the rotating log FILE (matching
		# pasyans.toml.example); console verbosity lives under the separate
		# 'log-level' key. An empty value leaves file logging off.
		if dest == "log":
			if not value:
				continue
			dest = "log_file"
		if dest == "config" or dest not in known:
			_log.warning("ignoring unknown config key: %s", raw_key)
			continue
		applied[dest] = value
	if applied:
		parser.set_defaults(**applied)
		_log.info("applied %d option(s) from config", len(applied))
	return applied
