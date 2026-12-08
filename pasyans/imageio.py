"""
pasyans.imageio -- one answer to "can this picture actually be used?"
=====================================================================

PIL identifies a file from its magic bytes and decodes it later, so those are two
different moments.  ``Image.open`` happily accepts a header that overstates how
much data follows, and only ``load()`` discovers the lie -- raising whatever PIL
happens to throw in that release: ``UnidentifiedImageError``, plain ``OSError``,
``ValueError('buffer is not large enough')``, or ``IndexError`` when a frame count
points past the end.  Callers should not have to know that list, and card-back
discovery cannot afford to crash on any of it, so both questions live here:

``open_rgb(path)``   read it, or raise :class:`~pasyans.errors.ImageReadError`
``readable(path)``   ask first, get a bool, never raise

Two policies sit on top of the same question, which is why they are separate
functions rather than one function with a flag: artwork found by hunting is skipped
when it will not load, while art named explicitly by the player is reported back by
name.  The shipped ``pasyans/web/favicon.ico`` is the regression that motivated this
module -- PIL opens it cheerfully and then dies on load -- and it stays in-tree as
real evidence rather than a fixture someone has to imagine.
"""

from __future__ import annotations

import pathlib
from collections.abc import Iterable
from typing import cast

from PIL import Image

from pasyans.errors import ImageReadError


def open_rgb(path: str | pathlib.Path) -> Image.Image:
	"""Open *path* as an 8-bit RGB image, or raise :class:`ImageReadError`.

	The pixels are decoded here rather than left lazy -- ``convert`` forces the
	load -- so an image returned successfully is safe to draw from later without a
	second surprise.  An animated file yields frame 0, where PIL parks it after
	opening; promising that *every* frame decodes is :func:`readable`'s job, because
	only callers that walk frames need that, and decoding a whole GIF to find out
	does not come free at startup.  Any failure becomes ``ImageReadError`` naming the
	file -- including a missing file, which is a perfectly reasonable thing for a
	caller to mean by 'unreadable'.
	"""
	path = pathlib.Path(path)
	try:
		with Image.open(path) as im:
			# Pillow's stubs type convert() loosely; an RGB conversion is an RGB image.
			return cast("Image.Image", im.convert("RGB"))
	except (OSError, ValueError, IndexError) as exc:
		# The three shapes a bad picture actually arrives as.  ``UnidentifiedImageError``
		# subclasses OSError and covers garbage or truncated headers; ``ValueError`` is
		# PIL saying the header lied about the pixel data ('buffer is not large enough'
		# on the shipped favicon.ico); ``IndexError`` when a frame count points past the
		# end.  Naming them keeps genuine programming errors loud -- :func:`readable`
		# carries the wide net for callers that cannot afford one.
		raise ImageReadError(f"{path}: {exc}") from exc


def require_readable(paths: Iterable[str | pathlib.Path]) -> None:
	"""Raise :class:`ImageReadError` on the first path in *paths* that will not load.

	The other half of the split this module makes: artwork found by hunting is
	filtered with :func:`readable`, art the player pointed at explicitly -- a slot
	image named in ``--slot-img-file`` -- has to say so out loud rather than be
	quietly dropped.  Asking here, while arguments are still being resolved, is what
	stops a bad file surfacing later as a raw PIL traceback mid-startup; the caller
	turns the raise into one line naming the file.
	"""
	for path in paths:
		open_rgb(path)


def readable(path: pathlib.Path) -> bool:
	"""True when Pillow can use *path* right now -- never raises.

	Deliberately stronger than :func:`open_rgb` in two ways, because whoever asks
	this goes on to hand the path to something that walks every frame
	(``backs._read_asset`` seeks through ``n_frames``): it steps to the **last**
	declared frame, which catches a header that promises frames the file does not
	have, and it swallows anything else PIL invents in a future release rather than
	trading one bad file for a traceback during GUI startup.
	"""
	try:
		with Image.open(path) as im:
			im.load()
			frames = int(getattr(im, "n_frames", 1))
			if frames > 1:
				im.seek(frames - 1)
				im.load()
	except Exception:  # noqa: BLE001 - any failure at all means 'not usable', absent files included
		return False
	else:
		return True
