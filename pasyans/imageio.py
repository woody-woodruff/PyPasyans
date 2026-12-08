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

``open_rgb(path)``     read frame 0, or raise :class:`~pasyans.errors.ImageReadError`
``iter_frames(path)``  decode *every* frame with its duration, for animated artwork
``readable(path)``     ask first, get a bool, never raise

Two policies sit on top of the same question, which is why they are separate
functions rather than one function with a flag: artwork found by hunting is skipped
when it will not load, while art named explicitly by the player is reported back by
name.  ``iter_frames`` follows the second policy -- an animation the player chose has
to say so if a late frame will not decode -- and shares its error handling with
``open_rgb`` rather than restating it.  The shipped ``pasyans/web/favicon.ico`` is the regression that motivated this
module -- PIL opens it cheerfully and then dies on load -- and it stays in-tree as
real evidence rather than a fixture someone has to imagine.
"""

from __future__ import annotations

import pathlib
from collections.abc import Callable, Iterable, Iterator
from typing import cast

from PIL import Image

from pasyans.errors import ImageReadError

#: Duration credited to a frame whose file does not say how long it lasts, matching what
#: GIF encoders conventionally write.
DEFAULT_FRAME_MS = 100

#: Floor for a frame that claims no time at all.  A Tk ``after()`` timer told to wait
#: 0 ms reschedules itself without ever drawing, so such a frame would never be seen.
MIN_FRAME_MS = 20


def _read[T](path: str | pathlib.Path, action: Callable[[Image.Image], T]) -> T:
	"""Open *path*, hand the handle to *action*, and name the file if PIL complains.

	The one place this module converts a PIL failure into :class:`ImageReadError`, so
	that error's promise holds for every way of reading a picture here instead of being
	re-typed per entry point.  The handle is closed before returning, which is why
	*action* returns what the caller wants rather than the handle itself.
	"""
	path = pathlib.Path(path)
	try:
		with Image.open(path) as im:
			return action(im)
	except (OSError, ValueError, IndexError) as exc:
		# The three shapes a bad picture actually arrives as.  ``UnidentifiedImageError``
		# subclasses OSError and covers garbage or truncated headers; ``ValueError`` is
		# PIL saying the header lied about the pixel data ('buffer is not large enough'
		# on the shipped favicon.ico); ``IndexError`` when a frame count points past the
		# end.  Naming them keeps genuine programming errors loud -- :func:`readable`
		# carries the wide net for callers that cannot afford one.
		raise ImageReadError(f"{path}: {exc}") from exc


def open_rgb(path: str | pathlib.Path) -> Image.Image:
	"""Open *path* as an 8-bit RGB image, or raise :class:`ImageReadError`.

	The pixels are decoded here rather than left lazy -- ``convert`` forces the
	load -- so an image returned successfully is safe to draw from later without a
	second surprise.  An animated file yields frame 0, where PIL parks it after
	opening; promising that *every* frame decodes is :func:`iter_frames`'s and
	:func:`readable`'s job, because only callers that walk frames need that, and
	decoding a whole GIF to find out does not come free at startup.
	"""
	return _read(path, lambda im: cast("Image.Image", im.convert("RGB")))


def _collect_frames(im: Image.Image, mode: str) -> list[tuple[Image.Image, int]]:
	"""Decode every frame of an already-open *im* into *mode*, oldest first."""
	n_frames = int(getattr(im, "n_frames", 1))
	frames: list[tuple[Image.Image, int]] = []
	for index in range(n_frames):
		if n_frames > 1:
			# Seeking also makes PIL composite this frame over the ones before it, which
			# is how a GIF storing only the changed rectangle still yields a whole picture.
			im.seek(index)
		duration = _frame_duration_ms(im)
		frames.append((cast("Image.Image", im.convert(mode)), duration))
	return frames


def _frame_duration_ms(im: Image.Image) -> int:
	"""How long *im*'s current frame lasts, floored so a timer can actually show it."""
	try:
		duration = int(im.info.get("duration", DEFAULT_FRAME_MS))
	except (TypeError, ValueError):
		duration = DEFAULT_FRAME_MS
	return max(MIN_FRAME_MS, duration)


def iter_frames(path: str | pathlib.Path, mode: str = "RGB") -> Iterator[tuple[Image.Image, int]]:
	"""Yield ``(frame, duration_ms)`` for every frame of *path*; a still yields one pair.

	*mode* is the colour space the frames come back in.  ``"RGBA"`` matters to anything
	that will composite an animation onto other artwork: converted to RGB on the way in,
	a transparent GIF frame arrives as a black rectangle.

	Frames are decoded eagerly, while the file is open, for two reasons: each GIF frame
	is composited over the previous one, so handing back half-drawn frames the moment a
	caller stopped iterating early would be wrong, and the handle cannot stay open across
	a suspension whose end nobody can predict.  Callers want all the frames anyway --
	:class:`~pasyans.backs.BackAsset` keeps them for the life of the session.

	Durations come from the file itself; see :data:`DEFAULT_FRAME_MS` and
	:data:`MIN_FRAME_MS` for the two cases where it does not answer sensibly.
	"""
	return iter(_read(path, lambda im: _collect_frames(im, mode)))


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
