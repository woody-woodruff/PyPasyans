"""
pasyans.log -- shared logging for the package (Phase 6: structured logging).

Library convention: modules obtain a logger with :func:`get_logger` and emit
records, but the package never installs handlers itself — the *application*
(``pasyans4.py`` / the wizard) calls :func:`configure_logging` once at startup to
decide where diagnostics go and at what level.  A ``NullHandler`` is attached to
the package root so importing the library without configuring logging stays quiet
(no "no handlers could be found" noise).

Output format mirrors the historical ``[LEVEL] message`` diagnostics so existing
startup output is recognisable: ``INFO``/``DEBUG`` go to stdout, ``WARNING`` and
above to stderr.
"""

from __future__ import annotations

import logging
import sys

_ROOT = "pasyans"


class _BelowLevel(logging.Filter):
	"""Pass only records *below* ``max_level`` (so stdout stays INFO-and-below)."""

	def __init__(self, max_level: int) -> None:
		super().__init__()
		self.max_level = max_level

	def filter(self, record: logging.LogRecord) -> bool:
		return record.levelno < self.max_level


# Attach a NullHandler once at import so library use without app configuration
# never warns.  The app's configure_logging() adds the real handlers alongside.
logging.getLogger(_ROOT).addHandler(logging.NullHandler())


def get_logger(name: str | None = None) -> logging.Logger:
	"""Return a logger namespaced under the ``pasyans`` package root.

	Args:
	    name: Child name, usually ``__name__`` split off the package, or a short
	        module tag (e.g. ``"deck"``).  ``None`` returns the package root.
	"""
	if name is None:
		return logging.getLogger(_ROOT)
	# Accept both "deck" and "pasyans.deck" / "pasyans.webserver".
	short = name[len(_ROOT) + 1 :] if name.startswith(_ROOT + ".") else name
	return logging.getLogger(f"{_ROOT}.{short}")


def configure_logging(level: int = logging.INFO) -> logging.Logger:
	"""Install stdout/stderr handlers on the package root (idempotent).

	Call once from the application entry point before doing work that logs.
	``INFO``/``DEBUG`` are written to stdout; ``WARNING`` and above to stderr,
	matching the historical ``print`` behaviour.  Safe to call more than once —
	handlers are added only the first time; later calls just adjust the level.

	Args:
	    level: Minimum level to emit (default ``INFO``).

	Returns:
	    The package root logger.
	"""
	root = logging.getLogger(_ROOT)
	if getattr(root, "_pasyans_configured", False):
		root.setLevel(level)
		return root

	formatter = logging.Formatter("[%(levelname)s] %(message)s")

	stdout_handler = logging.StreamHandler(sys.stdout)
	stdout_handler.setLevel(logging.DEBUG)
	stdout_handler.addFilter(_BelowLevel(logging.WARNING))
	stdout_handler.setFormatter(formatter)

	stderr_handler = logging.StreamHandler(sys.stderr)
	stderr_handler.setLevel(logging.WARNING)
	stderr_handler.setFormatter(formatter)

	root.addHandler(stdout_handler)
	root.addHandler(stderr_handler)
	root.setLevel(level)
	root.propagate = False
	root._pasyans_configured = True  # type: ignore[attr-defined]
	return root


def level_from_name(name: str | None, default: int = logging.INFO) -> int:
	"""Map a level *name* (e.g. ``"debug"``) to its numeric logging level.

	Accepts any case and surrounding whitespace.  Unknown, empty, or ``None``
	names fall back to ``default`` so a bad config value degrades gracefully at
	startup rather than crashing — config-file values are not validated by the
	argument parser's ``choices`` (they arrive via ``set_defaults``), so this is
	the place that absorbs a typo like ``log = "verbose"``.

	Args:
	    name: Level name such as ``"debug"`` / ``"info"`` / ``"warning"`` /
	        ``"error"`` (case-insensitive), or ``None``.
	    default: Level returned when *name* is missing or unrecognised.

	Returns:
	    The corresponding ``logging`` level int (e.g. ``10`` for ``"debug"``).
	"""
	if not name:
		return default
	level = logging.getLevelName(str(name).strip().upper())
	# getLevelName returns the int for a known name, or a "Level X" string for
	# an unknown one; only accept the int.
	return level if isinstance(level, int) else default
