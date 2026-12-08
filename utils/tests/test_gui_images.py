#!/usr/bin/env python3
"""utils/tests/test_gui_images.py -- the image seams extracted from the entry point.

:func:`~pasyans.app.compose_match_face` is pure PIL and runs everywhere.  The other two build
:class:`PIL.ImageTk.PhotoImage` objects, so their cases skip when no display is reachable.
"""

from __future__ import annotations

import tkinter as tk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

from PIL import Image, ImageTk

from pasyans.app import build_base_images, compose_match_face, paint_rotation


def _tk_reachable() -> bool:
	try:
		probe = tk.Tk()
	except tk.TclError:
		return False
	probe.destroy()
	return True


def _px(root: tk.Tk | None, img: object, x: int, y: int) -> tuple[int, ...]:
	"""Pixel read that works on both PIL images and Tk ``PhotoImage``s."""
	if isinstance(img, Image.Image):
		return tuple(img.convert("RGB").getpixel((x, y)))
	assert root is not None
	return tuple(int(v) for v in root.tk.splitlist(root.tk.call(str(img), "get", x, y)))


class ComposeMatchFaceTest(unittest.TestCase):
	def test_plain_path_pastes_the_face_inside_the_mat_border(self) -> None:
		native = Image.new("RGB", (32, 32), (200, 0, 0))
		composed = compose_match_face(native, 0, card_size=20, mat_border=4, nat_border=2, natural=None, color=(0, 0, 255), natural_color=(128, 0, 128))
		self.assertEqual(composed.size, (20, 20))
		self.assertEqual(_px(None, composed, 0, 0), (0, 0, 255))  # canvas fill
		self.assertEqual(_px(None, composed, 4, 4), (200, 0, 0))  # face starts at the mat border

	def test_natural_path_draws_the_ring_and_insets_the_face(self) -> None:
		native = Image.new("RGB", (32, 32), (200, 0, 0))
		composed = compose_match_face(native, 0, card_size=20, mat_border=4, nat_border=2, natural=True, color=(0, 0, 255), natural_color=(128, 0, 128))
		self.assertEqual(_px(None, composed, 0, 0), (0, 0, 255))  # fill outside the ring
		self.assertEqual(_px(None, composed, 4, 4), (128, 0, 128))  # ring just inside the mat border
		self.assertEqual(_px(None, composed, 6, 6), (200, 0, 0))  # face inset by one more border

	def test_rotation_changes_the_face_orientation(self) -> None:
		native = Image.new("RGB", (32, 32), (10, 10, 10))
		for x in range(8):
			for y in range(8):
				native.putpixel((x, y), (255, 255, 0))
		common = {"card_size": 20, "mat_border": 4, "nat_border": 2, "natural": None, "color": (0, 0, 255), "natural_color": (128, 0, 128)}
		plain = compose_match_face(native, 0, **common)  # type: ignore[arg-type]
		turned = compose_match_face(native, 1, **common)  # type: ignore[arg-type]
		self.assertNotEqual(list(plain.getdata()), list(turned.getdata()))


class _StubAssigner:
	"""Stands in for :class:`~pasyans.backs.BackAssigner`: every cell gets the same flat back."""

	def __init__(self) -> None:
		self.back = Image.new("RGB", (16, 16), (200, 30, 30))

	def assign(self, x: int, y: int) -> SimpleNamespace:
		del x, y
		return SimpleNamespace(frames=[self.back])


@unittest.skipUnless(_tk_reachable(), "no Tk display reachable")
class BaseImagesAndRotationTest(unittest.TestCase):
	def setUp(self) -> None:
		self.root = tk.Tk()
		self.root.withdraw()
		self.tmp = TemporaryDirectory()

	def tearDown(self) -> None:
		self.tmp.cleanup()
		self.root.destroy()

	def test_build_base_images_custom_cell_wins_and_overlay_is_marked(self) -> None:
		_stub: Any = _StubAssigner()
		custom = Path(self.tmp.name) / "blue.png"
		Image.new("RGB", (8, 8), (0, 0, 255)).save(custom)
		pimages, overlay = build_base_images(slot_images={(0, 1): str(custom)}, back_assigner=_stub, size=48, rows=2, cols=3)
		self.assertEqual(len(pimages), 6)
		self.assertIsInstance(pimages[0], ImageTk.PhotoImage)
		self.assertEqual((pimages[0].width(), pimages[0].height()), (48, 48))
		self.assertEqual(_px(self.root, pimages[3], 2, 2), (0, 0, 255))  # row-major: y * cols + x == 1 * 3 + 0
		self.assertEqual(_px(self.root, pimages[0], 2, 2), (200, 30, 30))
		self.assertIsInstance(overlay, Image.Image)  # plain PIL: pasted INTO the slot PhotoImages, never displayed directly
		self.assertEqual(overlay.size, (48, 48))
		self.assertEqual(overlay.getpixel((0, 0)), (200, 30, 30, 255))  # corner untouched by the mark
		self.assertEqual(overlay.getpixel((24, 29)), (30, 22, 60, 200))  # ellipse fill disc: inside the outline ring, below the dots

	def test_overlay_pastes_into_a_slot_photo_image(self) -> None:
		# The runtime contract from _show_loading: ImageTk.PhotoImage.paste takes a PIL image.
		_stub: Any = _StubAssigner()
		pimages, overlay = build_base_images(slot_images={}, back_assigner=_stub, size=48, rows=1, cols=1)
		pimages[0].paste(overlay)
		self.assertEqual(_px(self.root, pimages[0], 24, 29), (30, 22, 60))

	def test_paint_rotation_mutates_the_photo_image_in_place(self) -> None:
		base = ImageTk.PhotoImage(Image.new("RGB", (16, 16), (200, 0, 0)))
		face = Image.new("RGB", (16, 16), (0, 0, 255))
		paint_rotation(base, face, 0)
		self.assertEqual(_px(self.root, base, 8, 8), (0, 0, 255))
		paint_rotation(base, face, -4)  # locked rotation encodes as negative multiples of four
		self.assertEqual(_px(self.root, base, 8, 8), (0, 0, 255))


if __name__ == "__main__":
	unittest.main()
