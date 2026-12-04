#!/usr/bin/env python3
"""utils/tests/test_gui_shell.py — tests for :func:`pasyans.app.build_shell`.

These need a real Tk interpreter, unlike the rest of the suite. When no window server is
reachable the whole class skips rather than fails, so headless runs stay green; where a
display exists this is the only thing that exercises the window furniture at all.
"""

import dataclasses
import tkinter as tk
import unittest
from tkinter import ttk

from pasyans.app import UiShell, build_shell


def _tk_reachable() -> bool:
	try:
		probe = tk.Tk()
	except tk.TclError:
		return False
	probe.destroy()
	return True


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class BuildShellTest(unittest.TestCase):
	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def test_returns_the_whole_shell(self) -> None:
		self.assertIsInstance(self.shell, UiShell)
		self.assertIn("PyPasyans", self.shell.root.title())
		self.assertIsInstance(self.shell.canvas, tk.Canvas)
		self.assertIsInstance(self.shell.content_frame, ttk.Frame)

	def test_canvas_scrolls_both_axes(self) -> None:
		self.assertTrue(str(self.shell.x_scrollbar.cget("command")), "x scrollbar is not wired to the canvas")
		self.assertTrue(str(self.shell.y_scrollbar.cget("command")), "y scrollbar is not wired to the canvas")
		self.assertNotEqual(self.shell.canvas.bind("<Configure>"), "", "canvas never learns its scrollregion")

	def test_content_frame_lives_on_the_canvas(self) -> None:
		self.assertIs(self.shell.content_frame.master, self.shell.canvas)
		self.assertIs(self.shell.container.master, self.shell.root)

	def test_seed_label_starts_blankish(self) -> None:
		self.assertIn("seed:", self.shell.seed_var.get())

	def test_header_is_populated(self) -> None:
		labels = [w for w in self.shell.header_frm.winfo_children() if isinstance(w, tk.Label)]
		self.assertGreaterEqual(len(labels), 2, "header lost its title/subtitle labels")
		texts = [str(label.cget("text")) for label in labels]
		self.assertTrue(any(t.strip() for t in texts), f"every header label is empty: {texts}")

	def test_shell_is_immutable(self) -> None:
		with self.assertRaises(dataclasses.FrozenInstanceError):
			self.shell.root = None  # type: ignore[misc,assignment]


if __name__ == "__main__":
	unittest.main()
