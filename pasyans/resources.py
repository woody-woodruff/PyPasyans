"""pasyans.resources -- locate data files that ship with a packaged build.

PyInstaller bundles data files into a temporary directory exposed as
``sys._MEIPASS`` (onefile) or next to the executable (onedir); a plain source
checkout keeps them beside the ``pasyans`` package.  This module resolves either
layout from one place so entry scripts can auto-load bundled card art without
changing behaviour when run straight from a checkout.

The auto-load path is deliberately gated behind :func:`_bundle_enabled`: it is
true only for a frozen (PyInstaller) build or an explicit container opt-in via
the ``PASYANS_BUNDLE_ASSETS=1`` environment variable.  A normal
``python pasyans4.py`` from a repository checkout therefore stays completely
unaffected and still falls back to procedural art unless ``--sources`` is given.
"""

from __future__ import annotations

import os
import pathlib
import sys


def bundle_root() -> pathlib.Path:
	"""Directory holding data files shipped alongside the app."""
	if getattr(sys, "frozen", False):  # PyInstaller onefile / onedir
		meipass = getattr(sys, "_MEIPASS", None)
		if meipass:
			return pathlib.Path(meipass)
		return pathlib.Path(sys.executable).resolve().parent
	# Source checkout: parent of the ``pasyans`` package == repo root.
	return pathlib.Path(__file__).resolve().parent.parent


def _bundle_enabled() -> bool:
	"""True only in packaged/container runs, never in a plain source run."""
	return bool(getattr(sys, "frozen", False)) or os.environ.get("PASYANS_BUNDLE_ASSETS") == "1"


def bundled_sources_dir() -> pathlib.Path | None:
	"""Bundled ``LoremIpsoCards`` directory, or ``None``.

	Returns ``None`` unless this is a packaged/container run **and** the card
	directory actually exists there.  Callers use this to default ``--sources``
	in distributed builds while leaving source runs untouched.
	"""
	if not _bundle_enabled():
		return None
	candidate = bundle_root() / "LoremIpsoCards"
	return candidate if candidate.is_dir() else None
