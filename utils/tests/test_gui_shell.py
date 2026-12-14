#!/usr/bin/env python3
"""utils/tests/test_gui_shell.py — tests for the window furniture in :mod:`pasyans.app`
— :func:`~pasyans.app.build_shell`, :func:`~pasyans.app.build_body` and
:func:`~pasyans.app.build_status_bar`.

These need a real Tk interpreter, unlike the rest of the suite. When no window server is
reachable the whole class skips rather than fails, so headless runs stay green; where a
display exists this is the only thing that exercises the window furniture at all.
"""

import dataclasses
import tkinter as tk
import unittest
from tkinter import ttk

from pasyans.app import (
	BoardWidgets,
	BodyCallbacks,
	BodyWidgets,
	CommandFn,
	UiShell,
	attach_content_to_canvas,
	build_board,
	build_body,
	build_debug_panel,
	build_shell,
	build_status_bar,
	clear_busy,
	clear_labels,
	render_label_table,
	show_busy,
)
from pasyans.deck import CLR_BORDER


def _tk_reachable() -> bool:
	try:
		probe = tk.Tk()
	except tk.TclError:
		return False
	probe.destroy()
	return True


def _content(body: BodyWidgets):
	"""The content frame holding the grid, the rule and the control bar."""
	return body.card_buttons[0].master


def _control(body: BodyWidgets, label: str):
	"""The control-bar button whose text contains ``label``.

	Repeated :func:`~pasyans.app.build_body` calls share the shell's single content
	frame, so when a test rebuilds, the newest build's widgets win -- ``winfo_children``
	is in creation order.
	"""
	found = [widget for widget in _content(body).winfo_children() if isinstance(widget, ttk.Button) and label in str(widget.cget("text"))]
	assert found, f"no control button labelled {label!r}"
	return found[-1]


def _separator(parent):
	"""The horizontal separator among ``parent``'s children (newest build wins)."""
	candidates = [widget for widget in parent.winfo_children() if isinstance(widget, ttk.Separator)]
	assert candidates, f"no separator under {parent}"
	return candidates[-1]


def _rule(parent):
	"""The thin border-coloured rule among ``parent``'s plain-frame children."""
	candidates = [widget for widget in parent.winfo_children() if isinstance(widget, tk.Frame) and str(widget.cget("bg")).lower() == CLR_BORDER.lower()]
	assert len(candidates) == 1, f"expected exactly one rule under {parent}, found {len(candidates)}"
	return candidates[0]


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class BuildShellTest(unittest.TestCase):
	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def test_window_manager_close_only_destroys_by_default(self) -> None:
		"""Tk's own default destroys the root outright, skipping any saving -- hence ``on_close``."""
		self.assertTrue(self.shell.root.protocol("WM_DELETE_WINDOW").endswith("destroy"))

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


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class BuildBoardTest(unittest.TestCase):
	"""``build_board`` -- grid, controls and transcript from one call, embedded on the way out."""

	ROWS, COLS = 3, 4

	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()
		self.clicks = _Clicks()
		self.images = [None] * (self.ROWS * self.COLS)

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def _build(self, *, debug: bool = False) -> BoardWidgets:
		return build_board(
			self.shell,
			rows=self.ROWS,
			cols=self.COLS,
			card_size=90,
			void_cells=set(),
			images=self.images,
			callbacks=_callbacks(self.clicks),
			debug=debug,
		)

	def test_grid_and_controls_come_back_together(self) -> None:
		widgets = self._build()
		self.assertIsNone(widgets.debug_text)
		self.assertEqual(len(widgets.body.card_buttons), self.ROWS * self.COLS)

	def test_transcript_is_gridded_below_the_control_bar(self) -> None:
		"""Its row comes from where the bar landed, which is why it cannot be built first."""
		widgets = self._build(debug=True)
		text = widgets.debug_text
		assert text is not None
		self.assertEqual(int(text.grid_info()["row"]), widgets.body.control_row + 2)

	def test_building_embeds_the_content_frame(self) -> None:
		"""Embedding belongs to building: by the time this returns, nothing is left to grid."""
		self._build(debug=True)
		self.assertEqual(len(self.shell.canvas.find_all()), 1)


if __name__ == "__main__":
	unittest.main()


class _Clicks:
	"""Records card clicks so a button's command can be checked by invoking it."""

	def __init__(self) -> None:
		self.coords: list[tuple[int, int]] = []

	def __call__(self, x: int, y: int) -> None:
		self.coords.append((x, y))


def _callbacks(clicks: _Clicks, *, details: CommandFn | None = None, friends: CommandFn | None = None) -> BodyCallbacks:
	"""A callbacks bundle with no-op commands except the ones under test."""
	nop = lambda: None  # noqa: E731 - terse stand-in, never asserted on
	return BodyCallbacks(
		click=clicks,
		reset=nop,
		zero=nop,
		matches=nop,
		details=details,
		save=nop,
		open_session=nop,
		friends=friends,
		quit=nop,
	)


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class BuildBodyTest(unittest.TestCase):
	ROWS = 3
	COLS = 4

	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()
		self.clicks = _Clicks()
		self.images = [None] * (self.ROWS * self.COLS)

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def _build(self, *, details: CommandFn | None = None, friends: CommandFn | None = None, rows: int | None = None) -> BodyWidgets:
		height = self.ROWS if rows is None else rows
		return build_body(
			self.shell,
			rows=height,
			cols=self.COLS,
			card_size=90,
			void_cells=set(),
			images=[None] * (height * self.COLS),  # one face per cell, whatever height is asked for
			callbacks=_callbacks(self.clicks, details=details, friends=friends),
		)

	def test_grid_is_row_major(self) -> None:
		body = self._build()
		self.assertEqual(len(body.card_buttons), self.ROWS * self.COLS)
		for index, button in enumerate(body.card_buttons):
			placed = button.grid_info()
			self.assertEqual(int(placed["row"]), index // self.COLS, f"card {index} landed on the wrong row")
			self.assertEqual(int(placed["column"]), index % self.COLS, f"card {index} landed in the wrong column")

	def test_each_card_clicks_its_own_cell(self) -> None:
		# Guards the partial-binding: a closure over the loop variables would make
		# every button report the last cell.
		body = self._build()
		body.card_buttons[6].invoke()
		body.card_buttons[0].invoke()
		self.assertEqual(self.clicks.coords, [(2, 1), (0, 0)])

	def test_void_cells_look_inert(self) -> None:
		body = build_body(
			self.shell,
			rows=self.ROWS,
			cols=self.COLS,
			card_size=90,
			void_cells={(1, 1)},
			images=self.images,
			callbacks=_callbacks(self.clicks),
		)
		void = body.card_buttons[1 * self.COLS + 1]
		live = body.card_buttons[0]
		self.assertEqual(str(void.cget("cursor")), "arrow")
		self.assertEqual(str(live.cget("cursor")), "hand2")

	def test_control_bar_sits_below_the_rule(self) -> None:
		body = self._build()
		rule_row = int(_separator(_content(body)).grid_info()["row"])
		control_widgets = [_control(body, name) for name in ("Reset", "Zero", "Matches", "Save", "Quit")] + [body.friends]
		control_rows = {int(widget.grid_info()["row"]) for widget in control_widgets}
		self.assertGreater(min(control_rows), rule_row, f"controls sit on or above the separator row {rule_row}: {sorted(control_rows)}")

	def test_rule_and_controls_float_with_the_grid(self) -> None:
		"""Nothing may sit on a card row, whatever height the grid is asked for."""
		for rows in (2, 3, 7):
			with self.subTest(rows=rows):
				body = self._build(rows=rows)
				card_rows = {int(button.grid_info()["row"]) for button in body.card_buttons}
				rule_row = int(_separator(_content(body)).grid_info()["row"])
				control_widgets = [_control(body, name) for name in ("Reset", "Zero", "Matches", "Save", "Quit")] + [body.details, body.friends]
				control_rows = {int(widget.grid_info()["row"]) for widget in control_widgets}
				self.assertEqual(max(card_rows), rows - 1, "cards should fill exactly the rows requested")
				self.assertEqual(rule_row, rows, "the rule belongs directly under the last card row")
				self.assertEqual(body.control_row, rows + 1)
				self.assertEqual(min(control_rows), rows + 1, f"control bar should start at row {rows + 1}: {sorted(control_rows)}")
				self.assertFalse(card_rows & ({rule_row} | control_rows), "separator or controls overlap a card row")

	def test_missing_features_are_disabled_but_present(self) -> None:
		body = self._build()
		for widget in (body.details, body.friends):
			self.assertIn("disabled", widget.state(), "a feature-less button should be greyed out, not hidden")
		self.assertNotIn("disabled", _control(body, "Matches").state())

	def test_content_is_outside_the_canvas_until_attached(self) -> None:
		self.assertEqual(self.shell.canvas.find_all(), ())

	def test_attaching_embeds_the_body_once_and_tracks_its_size(self) -> None:
		attach_content_to_canvas(self.shell)
		self.assertEqual(len(self.shell.canvas.find_all()), 1)
		self.assertTrue(self.shell.content_frame.bind("<Configure>"))

	def test_available_features_are_live(self) -> None:
		opened: list[str] = []
		body = self._build(details=lambda: opened.append("details"), friends=lambda: opened.append("friends"))
		self.assertNotIn("disabled", body.details.state())
		self.assertNotIn("disabled", body.friends.state())
		body.details.invoke()
		body.friends.invoke()
		self.assertEqual(opened, ["details", "friends"])

	def test_enabling_pairing_late_also_wires_the_button(self) -> None:
		"""Pairing can only be switched on *after* the bar exists, since the bridge
		starts later; switching it on has to supply the command too.

		A version enabled the button while its command was still the placeholder, so
		it looked ready and did nothing -- invisible to any test that only checked the
		state flag.
		"""
		opened: list[str] = []
		body = self._build()
		self.assertIn("disabled", body.friends.state(), "no bridge yet, so pairing starts off")
		body.enable_pairing(lambda: opened.append("friends"))
		self.assertNotIn("disabled", body.friends.state())
		body.friends.invoke()
		self.assertEqual(opened, ["friends"], "enabling must also hand the button something to do")


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class StatusBarTest(unittest.TestCase):
	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()
		self.bar = build_status_bar(self.shell.root)

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def _shown(self, label: tk.Label) -> str:
		"""What *label* displays, read through its own ``-textvariable``."""
		return str(label.tk.globalgetvar(str(label.cget("textvariable"))))

	def _labels(self) -> list[tk.Label]:
		return [w for w in self.bar.frame.winfo_children() if w.winfo_class() == "Label"]

	def test_opens_with_the_standing_texts(self) -> None:
		self.assertEqual(self.bar.revealed.get(), "Revealed: 0 / 25")
		self.assertEqual(self.bar.matches.get(), "Matches: 0")
		self.assertEqual(self.bar.message.get(), "Click a card to begin your reading.")

	def test_each_label_shows_its_own_variable(self) -> None:
		self.bar.revealed.set("Revealed: 3 / 25")
		self.bar.matches.set("Matches: 1")
		self.bar.message.set("Card 7 revealed")
		self.assertEqual([self._shown(w) for w in self._labels()], ["Revealed: 3 / 25", "Matches: 1", "Card 7 revealed"])

	def test_strip_is_pinned_to_the_window_bottom(self) -> None:
		self.assertEqual(self.bar.frame.pack_info()["side"], "bottom")

	def test_rule_is_a_sibling_of_the_strip(self) -> None:
		"""The hairline hangs off the root, not the strip -- quirk preserved from the original."""
		rule = _rule(self.shell.root)
		self.assertIsNot(rule, self.bar.frame)
		self.assertNotIn(rule, self.bar.frame.winfo_children())

	def test_progress_bar_exists_but_is_unmanaged(self) -> None:
		"""Built here so _show_loading() can pack it later; packing it now would show it."""
		self.assertIsInstance(self.bar.progress, ttk.Progressbar)
		self.assertEqual(self.bar.progress.winfo_manager(), "")


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class CloseProtocolTest(unittest.TestCase):
	"""``build_shell(on_close=...)`` must be what the window manager triggers."""

	def setUp(self) -> None:
		self.closes = 0
		self.shell = build_shell(on_close=self._note_close)
		self.shell.root.withdraw()

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def _note_close(self) -> None:
		self.closes += 1

	def test_the_hook_replaces_the_destroy_default(self) -> None:
		self.assertFalse(self.shell.root.protocol("WM_DELETE_WINDOW").endswith("destroy"))

	def test_closing_runs_the_hook(self) -> None:
		self.shell.root.tk.eval(self.shell.root.protocol("WM_DELETE_WINDOW"))
		self.assertEqual(self.closes, 1)


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class DebugPanelTest(unittest.TestCase):
	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()
		self.parent = self.shell.content_frame

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def test_nothing_is_built_when_it_was_not_asked_for(self) -> None:
		"""Returning None is what keeps ``_debug_dump()`` quiet -- and leaves no phantom widget."""
		self.assertIsNone(build_debug_panel(self.parent, row=9, columnspan=4, visible=False))
		self.assertEqual(self.parent.winfo_children(), [])

	def test_the_transcript_lands_where_it_is_told(self) -> None:
		text = build_debug_panel(self.parent, row=9, columnspan=4, visible=True)
		assert text is not None
		info = text.grid_info()
		self.assertEqual((int(info["row"]), int(info["column"]), int(info["columnspan"])), (9, 0, 4))
		self.assertEqual(info["sticky"], "ew")

	def test_it_opens_read_only(self) -> None:
		text = build_debug_panel(self.parent, row=9, columnspan=4, visible=True)
		assert text is not None
		self.assertEqual(str(text.cget("state")), "disabled")


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class BoardLabelsTest(unittest.TestCase):
	"""The details table is painted on the board itself, so clearing and repainting share one row."""

	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()
		self.board = self.shell.content_frame

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def _labels(self) -> list[ttk.Label]:
		return [w for w in self.board.winfo_children() if isinstance(w, ttk.Label)]

	def test_each_pair_takes_two_rows_below_the_cards(self) -> None:
		next_row = render_label_table(self.board, [("edge 5 - The Fool", "leaping"), ("edge 9 - Death", "ending")], columns=6, start_row=10)
		self.assertEqual(next_row, 14)
		self.assertEqual([str(label.grid_info()["row"]) for label in self._labels()], ["10", "11", "12", "13"])

	def test_an_empty_table_changes_nothing(self) -> None:
		self.assertEqual(render_label_table(self.board, [], columns=6, start_row=10), 10)
		self.assertEqual(self._labels(), [])

	def test_clearing_removes_only_the_labels(self) -> None:
		render_label_table(self.board, [("head", "detail")], columns=6, start_row=10)
		ttk.Button(self.board, text="a card").grid(column=0, row=0)
		clear_labels(self.board)
		self.assertEqual(self._labels(), [])
		self.assertEqual([w.winfo_class() for w in self.board.winfo_children()], ["TButton"])


@unittest.skipUnless(_tk_reachable(), "no Tk display available")
class BusyBarTest(unittest.TestCase):
	def setUp(self) -> None:
		self.shell = build_shell()
		self.shell.root.withdraw()
		self.status = build_status_bar(self.shell.root)

	def tearDown(self) -> None:
		self.shell.root.destroy()

	def test_it_appears_with_a_reason(self) -> None:
		show_busy(self.status, "Generating card image…")
		self.assertTrue(self.status.progress.winfo_manager())
		self.assertEqual(self.status.message.get(), "Generating card image…")

	def test_hiding_leaves_the_message_for_the_next_update(self) -> None:
		show_busy(self.status, "Generating card image…")
		clear_busy(self.status)
		self.assertEqual(self.status.progress.winfo_manager(), "")
		self.assertEqual(self.status.message.get(), "Generating card image…")

	def test_no_strip_yet_is_not_fatal(self) -> None:
		"""Callbacks can fire before ``main()`` has built anything."""
		show_busy(None, "anything")
		clear_busy(None)
