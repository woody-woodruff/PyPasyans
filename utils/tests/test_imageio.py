"""
utils.tests.test_imageio -- reading pictures that may not be readable
=====================================================================

One question, two policies.  ``open_rgb`` reads a picture or raises
:class:`~pasyans.errors.ImageReadError` naming the file; ``readable`` answers for
callers that hunt artwork and must never raise.  Card-back discovery skips what will
not load, while art named by the player with ``--slot-img-file`` has to say so -- both
therefore need the same verdict, and these tests pin the difference between them.

The interesting case is a GIF whose header promises more frames than the file holds:
frame zero decodes happily, so a single-frame read succeeds, yet whoever walks every
frame later crashes.  Only ``readable`` looks that far, which is exactly why the two
functions are not one function with a flag.
"""

import io
import os
import pathlib

import pytest
from PIL import Image

from pasyans.errors import ImageReadError
from pasyans.imageio import open_rgb, readable, require_readable


def _png(tmp_path, name="a.png"):
	path = tmp_path / name
	buf = io.BytesIO()
	Image.new("RGB", (8, 6), "red").save(buf, format="PNG")
	path.write_bytes(buf.getvalue())
	return path


def _gif_bytes(frames=5):
	"""A genuinely multi-frame GIF: noise per frame, so nothing gets deduplicated."""
	pics = [Image.frombytes("RGB", (16, 16), os.urandom(16 * 16 * 3)) for _ in range(frames)]
	buf = io.BytesIO()
	pics[0].save(buf, format="GIF", save_all=True, append_images=pics[1:], duration=40, loop=0)
	return buf.getvalue()


def _repo_file(rel):
	return pathlib.Path(__file__).resolve().parents[2] / rel


class TestOpenRgb:
	def test_a_real_png_loads_as_rgb(self, tmp_path):
		im = open_rgb(_png(tmp_path))
		assert im.mode == "RGB"
		assert im.size == (8, 6)

	def test_garbage_raises_naming_the_file(self, tmp_path):
		bad = tmp_path / "not-a-picture.png"
		bad.write_bytes(b"\x89PNG\r\n\x1a\n")  # magic only: 'cannot identify'
		with pytest.raises(ImageReadError) as excinfo:
			open_rgb(bad)
		assert bad.name in str(excinfo.value)

	def test_missing_file_raises_instead_of_oserror(self, tmp_path):
		# A caller asking 'is this usable?' means the same thing either way, so the
		# FileNotFoundError is folded into the domain error rather than escaping raw.
		with pytest.raises(ImageReadError):
			open_rgb(tmp_path / "nope.png")

	def test_the_bundled_favicon_arrives_as_one_error_type(self):
		# Shipped artwork that PIL identifies happily, then dies on with
		# 'buffer is not large enough'.  It must arrive as ImageReadError -- whatever
		# class PIL happens to use in a given release is not the callers' business.
		favicon = _repo_file("pasyans/web/favicon.ico")
		with pytest.raises(ImageReadError):
			open_rgb(favicon)

	def test_frame_zero_of_a_short_gif_still_reads(self, tmp_path):
		"""Reading one frame out of a truncated animation is legitimate work."""
		short = tmp_path / "short.gif"
		short.write_bytes(_gif_bytes(5)[: int(len(_gif_bytes(5)) * 0.97)])
		assert open_rgb(short).mode == "RGB"


class TestRequireReadable:
	def test_a_set_of_good_pictures_passes_quietly(self, tmp_path):
		require_readable([_png(tmp_path, "a.png"), _png(tmp_path, "b.png")])  # must not raise

	def test_nothing_to_check_is_not_an_error(self):
		# Callers hand over the values of a mapping, which can legitimately be empty.
		require_readable([])  # must not raise

	def test_the_unreadable_file_is_named(self, tmp_path):
		bad = tmp_path / "corrupt.png"
		bad.write_bytes(b"\x89PNG\r\n\x1a\n")
		slot_map = {0: _png(tmp_path, "ok.png"), 1: bad}  # shaped like the real call site
		with pytest.raises(ImageReadError) as excinfo:
			require_readable(slot_map.values())
		assert bad.name in str(excinfo.value)

	def test_it_reaches_argument_handling_as_a_value_error(self):
		# Startup reports this through argparse as one line naming the file, which only
		# works because the domain error is a ValueError and not a raw PIL failure.
		with pytest.raises(ValueError):
			require_readable([_repo_file("pasyans/web/favicon.ico")])


class TestReadable:
	def test_a_real_picture_is_readable(self, tmp_path):
		assert readable(_png(tmp_path)) is True

	def test_garbage_and_absent_files_are_false_not_raised(self, tmp_path):
		junk = tmp_path / "junk.bin"
		junk.write_bytes(b"i am a text file pretending to be a picture")
		assert readable(junk) is False
		assert readable(tmp_path / "gone.png") is False

	def test_the_bundled_favicon_is_reported_unreadable(self):
		# The shipped regression: PIL opens it, then cannot decode it.  Discovery must
		# skip it instead of taking GUI startup down with it.
		assert readable(_repo_file("pasyans/web/favicon.ico")) is False

	def test_header_promising_more_frames_than_it_holds_is_false(self, tmp_path):
		"""The reason ``readable`` looks further than ``open_rgb``.

		Frame zero of this file decodes fine, but its header declares five frames and
		the data stops short of the last one.  ``backs._read_asset`` seeks through every
		frame, so offering this path would crash during asset building -- several frames
		in, long after anything could plausibly have gone wrong.
		"""
		data = _gif_bytes(5)
		lie = tmp_path / "lie.gif"
		lie.write_bytes(data[: int(len(data) * 0.97)])
		with Image.open(lie) as im:
			assert im.n_frames > 1  # the promise
		assert open_rgb(lie) is not None  # frame zero keeps its end of the bargain
		assert readable(lie) is False  # the rest of the promise does not


class TestExceptionCompatibility:
	def test_error_is_a_pasyans_error_and_a_value_error(self, tmp_path):
		from pasyans.errors import PasyansError

		bad = tmp_path / "bad.png"
		bad.write_bytes(b"x")
		with pytest.raises(PasyansError):
			open_rgb(bad)
		# ValueError is the load-bearing one: the argument resolvers report bad input
		# that way, so an unreadable slot image reaches argparse's clean exit path
		# without every call site learning a new exception type.
		with pytest.raises(ValueError):
			open_rgb(bad)
