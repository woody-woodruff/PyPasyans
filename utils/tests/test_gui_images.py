#!/usr/bin/env python3
"""utils/tests/test_gui_images.py -- the image seams extracted from the entry point.

:func:`~pasyans.app.compose_match_face` is pure PIL and runs everywhere.  The other two build
:class:`PIL.ImageTk.PhotoImage` objects, so their cases skip when no display is reachable.
"""

from __future__ import annotations

import tkinter as tk
import unittest
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

from PIL import Image, ImageTk

from pasyans.app import (
	BackAnimator,
	SlotBackAnimation,
	build_base_images,
	compose_match_face,
	paint_rotation,
	start_back_animation,
)
from pasyans.backs import BackAsset, BackAssigner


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
		pixel: Any = img.convert("RGB").getpixel((x, y))  # stubs type this per-mode; pixel is RGB here
		return tuple(pixel)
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


def _animation(colors: tuple[tuple[int, int, int], ...] = ((255, 0, 0), (0, 0, 255)), durations: tuple[int, ...] = (80, 120)) -> BackAsset:
	"""An in-memory animation whose frames are distinguishable by colour alone."""
	return BackAsset(
		kind="animated",
		mime="image/gif",
		raw=b"",
		frames=[Image.new("RGB", (8, 8), color) for color in colors],
		durations=list(durations),
	)


class _CountingPhotoImage(ImageTk.PhotoImage):
	"""A real ``PhotoImage`` that also remembers how often something was pasted into it."""

	paste_count: int = 0  # class default, because Pillow pastes once inside PhotoImage.__init__

	def __init__(self, image: Image.Image) -> None:
		super().__init__(image)
		self.paste_count = 0  # count only what happens afterwards

	def paste(self, *args: Any, **kwargs: Any) -> Any:
		self.paste_count += 1
		return super().paste(*args, **kwargs)


@unittest.skipUnless(_tk_reachable(), "needs a reachable Tk display")
class BackAnimatorTest(unittest.TestCase):
	"""The animator writes real pixels, so it is checked against real ``PhotoImage`` objects."""

	def setUp(self) -> None:
		self.root = tk.Tk()
		self.root.withdraw()

	def tearDown(self) -> None:
		self.root.destroy()

	def _slot(self, index: int = 0, x: int = 0, y: int = 0, *, asset: BackAsset | None = None, size: int = 8) -> SlotBackAnimation:
		chosen = asset if asset is not None else _animation()
		return SlotBackAnimation(slot_index=index, x=x, y=y, asset=chosen, frames=chosen.sized_frames(size))

	def test_the_frame_due_at_that_moment_is_the_one_painted(self) -> None:
		slot = self._slot()
		target = ImageTk.PhotoImage(Image.new("RGB", (8, 8), (0, 255, 0)))  # green: whatever the base back looked like
		animator = BackAnimator(pimages=[target], slots=[slot], showing_back=lambda x, y: True)
		animator.tick(0)
		self.assertEqual(_px(self.root, target, 4, 4), (255, 0, 0))  # first frame covers 0..79 ms
		animator.tick(90)
		self.assertEqual(_px(self.root, target, 4, 4), (0, 0, 255))  # second frame covers 80..199 ms
		animator.tick(210)
		self.assertEqual(_px(self.root, target, 4, 4), (255, 0, 0))  # folded back into the cycle, never stuck on the last frame

	def test_a_slot_showing_a_card_is_left_alone(self) -> None:
		slot = self._slot()
		target = ImageTk.PhotoImage(Image.new("RGB", (8, 8), (0, 255, 0)))
		revealed = {"at": False}
		animator = BackAnimator(pimages=[target], slots=[slot], showing_back=lambda x, y: not revealed["at"])
		animator.tick(0)
		self.assertEqual(_px(self.root, target, 4, 4), (255, 0, 0))
		revealed["at"] = True  # a card lands here
		for elapsed in (90, 210, 330):
			animator.tick(elapsed)
		self.assertEqual(_px(self.root, target, 4, 4), (255, 0, 0))  # the face survives every later tick

	def test_the_back_returns_when_the_slot_empties_again(self) -> None:
		slot = self._slot()
		target = ImageTk.PhotoImage(Image.new("RGB", (8, 8), (0, 255, 0)))
		has_card = {"at": True}
		animator = BackAnimator(pimages=[target], slots=[slot], showing_back=lambda x, y: not has_card["at"])
		animator.tick(90)
		self.assertEqual(_px(self.root, target, 4, 4), (0, 255, 0))  # untouched while covered
		has_card["at"] = False
		animator.tick(90)
		self.assertEqual(_px(self.root, target, 4, 4), (0, 0, 255))  # resumes at the frame the clock says is due

	def test_a_frame_already_shown_is_not_painted_twice(self) -> None:
		slot = self._slot()
		target = _CountingPhotoImage(Image.new("RGB", (8, 8), (0, 255, 0)))
		animator = BackAnimator(pimages=[target], slots=[slot], showing_back=lambda x, y: True)
		animator.tick(0)
		animator.tick(10)  # still inside the first frame's window
		self.assertEqual(target.paste_count, 1)
		animator.tick(90)
		self.assertEqual(target.paste_count, 2)

	def test_it_reports_how_long_until_the_next_frame_changes(self) -> None:
		slot = self._slot()
		target = ImageTk.PhotoImage(Image.new("RGB", (8, 8), (0, 255, 0)))
		animator = BackAnimator(pimages=[target], slots=[slot], showing_back=lambda x, y: True)
		self.assertEqual(animator.tick(0), 80)  # first frame holds until 80 ms
		self.assertEqual(animator.tick(90), 110)  # second frame holds until 200 ms

	def test_a_covered_slot_does_not_keep_the_timer_busy(self) -> None:
		slot = self._slot()
		target = ImageTk.PhotoImage(Image.new("RGB", (8, 8), (0, 255, 0)))
		animator = BackAnimator(pimages=[target], slots=[slot], showing_back=lambda x, y: False)
		self.assertEqual(animator.tick(0), 0)  # nothing left to animate, so nothing to wait for


class _RecordingRoot:
	"""Stands in for a Tk widget, capturing what would have been scheduled."""

	def __init__(self) -> None:
		self.scheduled: list[tuple[int, Any]] = []

	def after(self, ms: int, func: Callable[..., object]) -> str:  # matches tkinter.Misc.after, names included
		self.scheduled.append((ms, func))
		return "job"


class StartBackAnimationTest(unittest.TestCase):
	"""Scheduling is decided before any pixel moves, so these cases need no display."""

	def test_a_board_of_still_backs_schedules_nothing(self) -> None:
		root = _RecordingRoot()
		still = BackAsset.procedural()
		start_back_animation(root=root, pimages=[], back_assigner=BackAssigner([still], seed=0), showing_back=lambda x, y: True, size=8, rows=2, cols=2)
		self.assertEqual(root.scheduled, [])

	def test_an_animated_back_starts_immediately_and_keeps_its_own_time(self) -> None:
		root = _RecordingRoot()
		painted: list[Image.Image] = []

		class _Slot:
			def paste(self, image: Image.Image) -> None:
				painted.append(image)

		start_back_animation(
			root=root,
			pimages=[_Slot()],
			back_assigner=BackAssigner([_animation()], seed=0),
			showing_back=lambda x, y: True,
			size=8,
			rows=1,
			cols=1,
		)
		self.assertEqual(len(root.scheduled), 1)
		delay_ms, callback = root.scheduled[0]
		self.assertGreaterEqual(delay_ms, 1)  # never zero, which would spin the mainloop instead of waiting
		callback()  # fire the timer as Tk would
		self.assertEqual(len(painted), 1)
		self.assertEqual(len(root.scheduled), 2)  # and it asked to be called again
		self.assertEqual(root.scheduled[1][0], 80)  # exactly when the first frame expires

	def test_a_fully_covered_board_waits_instead_of_spinning(self) -> None:
		"""With every animation hidden behind a card, the timer must idle rather than fire continuously."""
		root = _RecordingRoot()

		class _Slot:
			def paste(self, image: Image.Image) -> None:
				raise AssertionError("a covered slot must never be painted")

		start_back_animation(root=root, pimages=[_Slot()], back_assigner=BackAssigner([_animation()], seed=0), showing_back=lambda x, y: False, size=8, rows=1, cols=1)
		_delay, callback = root.scheduled[0]
		callback()
		idle_ms = root.scheduled[-1][0]
		self.assertGreater(idle_ms, 1)  # not a hot loop


if __name__ == "__main__":
	unittest.main()
