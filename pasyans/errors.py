"""
pasyans.errors
==============
Structured exception hierarchy for the PyPasyans package (backlog item P5).

Every domain error derives from :class:`PasyansError`, so callers can catch the
whole family with one clause::

    try:
        ...
    except pasyans.PasyansError as exc:
        log.warning("pasyans failure: %s", exc)

For backward compatibility each concrete error *also* inherits the stdlib
exception it replaced, so pre-existing ``except ValueError`` / ``except
RuntimeError`` call sites keep working unchanged::

    DeckError    -> PasyansError, ValueError
    ConfigError  -> PasyansError, ValueError
    ComposeError -> PasyansError, RuntimeError
    WebServerError -> PasyansError

Truly stdlib-level failures raised by the runtime itself (e.g. ``open()``
raising ``FileNotFoundError`` during real I/O) are left untouched -- these
classes are for *domain* validation, not for wrapping every OS error.
"""

from __future__ import annotations

__all__ = [
	"PasyansError",
	"ConfigError",
	"DeckError",
	"WebServerError",
	"ComposeError",
]


class PasyansError(Exception):
	"""Base class for all PyPasyans domain errors."""


class ConfigError(PasyansError, ValueError):
	"""Invalid or unusable configuration (bad value, unknown key, bad type)."""


class DeckError(PasyansError, ValueError):
	"""Invalid deck parameters or malformed card data."""


class WebServerError(PasyansError):
	"""Web-server / session / pairing failures."""


class ComposeError(PasyansError, RuntimeError):
	"""Card-image composition failures."""
