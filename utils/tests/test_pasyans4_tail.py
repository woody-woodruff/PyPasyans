"""Tests for the Tk-interaction tail of ``pasyans4`` (Bucket B, Phase 3c).

These exercise the statements that live *after* :func:`main` -- the callbacks
wired into buttons and menus.  None of them needs a real display: every
callback takes an explicit :class:`GuiState`, so a stand-in state built from
fakes drives the whole surface headlessly.  Genuine Tk touchpoints are all
neutralised: ``PhotoImage.paste`` (recorded), widget ``configure``/``grid``
(recorded stubs), the open-dialog (monkeypatched) and ``sys.exit`` (caught).

Written against the verified runtime contract, notably:

* ``GuiState`` is frozen -- field swaps go through :func:`dataclasses.replace`
  (``with_`` below); mutable members (ndarrays, dicts) are edited in place.
* ``loading_overlay`` is a PIL *image* pasted over the busy cell, not an object.
* ``set_bttn_clrs`` encodes a locked rotation-0 match as ``rots = -4``
  (INTENTIONAL OVERLOAD: negative means locked; ``-0`` does not exist).
* ``repaint_after_remote_change(st)`` polls ``st.model`` itself -- there is no
  payload argument; out-of-range cards print a warning to stderr.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

try:
	import pasyans4
except Exception as exc:  # pragma: no cover - environment-dependent
	raise unittest.SkipTest(f"pasyans4 not importable here: {exc}") from exc

from pasyans.deck import DECK_SIZE, GRID_SIZE, UNSET_CARD
from pasyans.faces import FaceStore
from pasyans.model import BoardModel
from pasyans4 import GuiState

# ===========================================================================
# Stubs -- everything the tail touches besides numpy/PIL is faked
# ===========================================================================


class Var:
	"""Minimal ``tkinter`` variable stand-in."""

	def __init__(self, value=""):
		self.value = value

	def set(self, value):
		self.value = value

	def get(self):
		return self.value


class FakeText:
	"""Stand-in for the debug panel ``tk.Text`` (prepends at "1.0")."""

	def __init__(self):
		self.content = ""
		self.state = "normal"

	def configure(self, **kw):
		if "state" in kw:
			self.state = kw["state"]

	config = configure

	def insert(self, index, chars):
		assert self.state == "normal", "insert while panel is disabled"
		self.content = chars + self.content

	def see(self, index):
		pass


class FakePaste:
	"""Stand-in for the per-cell ``PhotoImage``: records pastes."""

	def __init__(self):
		self.calls = []

	def paste(self, image):
		self.calls.append(image)


class FakeRoot:
	"""Stand-in for ``Tk``: records destroy, swallows ``after``."""

	def __init__(self):
		self.destroyed = False
		self.after_calls = []

	def destroy(self):
		self.destroyed = True

	def after(self, ms, fn=None):
		self.after_calls.append((ms, fn))
		return ("after", len(self.after_calls))

	def after_cancel(self, handle):
		pass


class FakeFrame:
	"""Stand-in for the interpretation-label frame."""

	def winfo_children(self):
		return ["child"]


class FakeWorker:
	"""Stand-in for :class:`pasyans.faces.FaceWorker`.

	``request`` returns True (queued) only for cards neither cached nor
	refused -- mirroring the real worker's dedup; ``mark_ready`` feeds the
	next :meth:`take_ready` drain.
	"""

	def __init__(self, running=True, cached=()):
		self.running = running
		self.requested = []
		self.refused = set()
		self.cached = set(cached)
		self._ready = []

	def request(self, card):
		# Like the real FaceWorker: cards already in the face cache or
		# explicitly refused are declined without queueing anything.
		if card in self.refused or card in self.cached:
			return False
		self.requested.append(card)
		return True

	def take_ready(self):
		ready, self._ready = list(self._ready), []
		return ready

	def mark_ready(self, *cards):
		self._ready.extend(cards)


class AppStub:
	"""Stand-in for :class:`pasyans.app.AppController`."""

	def __init__(self):
		self.version_stamped = 0

	def stamp_version(self):
		self.version_stamped += 1


def make_state(tmp_path=None, deck=DECK_SIZE, rows=GRID_SIZE, cols=GRID_SIZE,
               faces=None, root=False, worker=False):
	"""Build a :class:`GuiState` whose every field is a cheap stand-in.

	Default ``faces`` is pre-seeded with one shared image per card so paint
	paths proceed instead of returning early; pass an empty :class:`FaceStore`
	to drive the lazy-generation branches.
	"""
	from PIL import Image

	if faces is None:
		img = Image.new("RGBA", (64, 96))
		faces = FaceStore(deck, compositor=None, initial=[img] * deck)
	card_list = np.zeros((deck, 4), dtype=np.int64)  # native edges per card
	model = BoardModel(card_list, rows, cols)
	pimages = [FakePaste() for _ in range(rows * cols)]
	slots = [FakePaste() for _ in range(rows * cols)]
	return GuiState(
		model=model,
		faces=faces,
		pimages=pimages,
		slot_images=slots,
		card_size=64,
		mat_border=2,
		nat_border=1,
		seed_var=Var(),
		status_msg=Var(""),
		status_revealed=Var(""),
		status_matches=Var(""),
		sessions_dir=tmp_path if tmp_path is not None else pathlib.Path("."),
		face_worker=(FakeWorker(cached={c for c in range(deck) if faces.get(c) is not None})
		            if worker else None),
		waiting_faces={},
		loading_overlay=Image.new("RGBA", (64, 96), (255, 0, 0, 128)),
		status_bar=None,
		debug_text=None,
		pairing_store=None,
		web_server=None,
		bridge=None,
		app=None,
		card_defs=None,
		compositor=None,
		root=FakeRoot() if root else None,
		frm=None,
		grid_rows=rows,
		grid_cols=cols,
		bridge_stopped=threading.Event(),
	)


def with_(st, **kw):
	"""Return a copy of the frozen *st* with fields replaced."""
	return dataclasses.replace(st, **kw)


def reveal(st, x, y, card):
	"""Place *card* on the board the way the engine would."""
	st.model.spread[x, y] = card
	st.model.rots[x, y] = 0


# ===========================================================================
# Shutdown / lifecycle
# ===========================================================================


class QuitClickedTest(unittest.TestCase):
	def test_destroys_root_and_exits(self):
		st = make_state(root=True)
		with self.assertRaises(SystemExit):
			pasyans4.quit_clicked(st)
		self.assertTrue(st.root.destroyed)

	def test_shuts_down_web_server_once(self):
		calls = []

		class Server:
			def shutdown(self):
				calls.append("shutdown")

			def server_close(self):
				calls.append("server_close")

		st = with_(make_state(root=True), web_server=Server())
		with self.assertRaises(SystemExit):
			pasyans4.quit_clicked(st)
		self.assertEqual(calls, ["shutdown", "server_close"])
		self.assertTrue(st.bridge_stopped.is_set())
		pasyans4._shutdown_bridge(st)  # idempotent: guarded by bridge_stopped
		self.assertEqual(calls, ["shutdown", "server_close"])

	def test_no_server_is_a_silent_shutdown(self):
		st = make_state()
		pasyans4._shutdown_bridge(st)  # must not raise
		self.assertFalse(st.bridge_stopped.is_set())  # nothing was ever up




# ===========================================================================
# Status bar + debug panel
# ===========================================================================


class UpdateStatusTest(unittest.TestCase):
	def test_counts_revealed_and_matches(self):
		st = make_state()
		reveal(st, 0, 0, 3)
		st.model.matches = [[7, 3, 5], [9, 1, 2]]
		pasyans4._update_status(st)
		self.assertIn("Revealed:", st.status_revealed.get())
		self.assertIn(f"1 / {DECK_SIZE}", st.status_revealed.get())
		self.assertIn("Matches:", st.status_matches.get())
		self.assertIn("2", st.status_matches.get())


class StampVersionTest(unittest.TestCase):
	def test_delegates_to_app(self):
		st = make_state()
		pasyans4._stamp_version(st)  # no app -> silent
		app = AppStub()
		pasyans4._stamp_version(with_(st, app=app))
		self.assertEqual(app.version_stamped, 1)


class DebugDumpTest(unittest.TestCase):
	def test_hidden_line(self):
		dt = FakeText()
		st = with_(make_state(), debug_text=dt)
		pasyans4._debug_dump(st, 0, 0)
		self.assertIn("(0,0)", dt.content)
		self.assertIn("hidden", dt.content.lower())

	def test_revealed_line_carries_rotation(self):
		dt = FakeText()
		st = with_(make_state(), debug_text=dt)
		reveal(st, 0, 0, 3)
		st.model.rots[0, 0] = -2
		pasyans4._debug_dump(st, 0, 0)
		first = dt.content.splitlines()[0]
		self.assertTrue(first.startswith("(0,0)"), first)
		self.assertIn("-2", first)

	def test_none_widget_is_silent(self):
		pasyans4._debug_dump(make_state(), 0, 0)  # debug_text None


# ===========================================================================
# Click flow
# ===========================================================================


class ClickCardTest(unittest.TestCase):
	def test_void_cell_is_silent(self):
		st = make_state(worker=True)
		st.model.void_cells.add((0, 0))
		pasyans4.click_card(st, 0, 0)
		self.assertEqual(int(st.model.spread[0, 0]), UNSET_CARD)
		self.assertEqual(st.status_msg.get(), "")  # void returns untouched

	def test_deck_empty_reports(self):
		st = make_state(worker=True)
		st.model.deck.clear()
		pasyans4.click_card(st, 0, 0)
		self.assertIn("deck empty", st.status_msg.get().lower())
		self.assertEqual(int(st.model.spread[0, 0]), UNSET_CARD)

	def test_drawn_updates_board_status_and_painting(self):
		st = make_state(worker=True)
		with mock.patch.object(pasyans4, "_debug_dump") as dump:
			pasyans4.click_card(st, 0, 0)
		card = int(st.model.spread[0, 0])
		self.assertNotEqual(card, UNSET_CARD)
		self.assertIn(f"Card {card} revealed at (0, 0).", st.status_msg.get())
		self.assertTrue(st.pimages[0].calls, "cached face should be pasted")
		dump.assert_called_once_with(st, 0, 0)  # every non-void click dumps

	def test_seed_var_tracks_clicks(self):
		st = make_state(worker=True)
		pasyans4.click_card(st, 0, 0)
		self.assertNotEqual(st.seed_var.get(), "")


# ===========================================================================
# Match highlighting (INTENTIONAL OVERLOAD territory)
# ===========================================================================


class MatchCardsTest(unittest.TestCase):
	def test_engine_pass_then_highlight(self):
		st = make_state()
		with mock.patch.object(pasyans4, "find_matches") as fm, \
		     mock.patch.object(pasyans4, "set_bttn_clrs") as clrs:
			pasyans4.match_cards(st)
		fm.assert_called_once_with(st)
		clrs.assert_called_once_with(st)
		self.assertNotEqual(st.seed_var.get(), "")


class SetBttnClrsTest(unittest.TestCase):
	def _match_cell(self):
		st = make_state()
		reveal(st, 0, 0, 3)
		st.model.match_count[0, 0] = 1
		st.model.natural_matches[0, 0] = 1
		return st

	def test_match_cell_gets_composed_image(self):
		st = self._match_cell()
		st.model.match_rotations[0, 0] = 1
		pasyans4.set_bttn_clrs(st)
		self.assertTrue(st.pimages[0].calls)
		self.assertFalse(st.pimages[1].calls, "non-match cells stay put")

	def test_locked_rotation_zero_stores_minus_four(self):
		# INTENTIONAL OVERLOAD: negative rots mean "locked by a match"; since
		# -0 does not exist, a locked rotation 0 is stored as -4 so abs() still
		# names a legal quarter-turn downstream.
		st = self._match_cell()
		st.model.match_rotations[0, 0] = 0
		pasyans4.set_bttn_clrs(st)
		self.assertEqual(int(st.model.rots[0, 0]), -4)


class ResetZeroCardsTest(unittest.TestCase):
	def test_reset_restores_org_rots(self):
		st = make_state()
		st.model.org_rots.fill(1)
		st.model.rots.fill(2)
		version_before = st.model.version
		pasyans4.reset_cards(st)
		self.assertTrue((st.model.rots == st.model.org_rots).all())
		self.assertIn("reset", st.status_msg.get().lower())
		self.assertEqual(st.model.version, version_before + 1)

	def test_zero_uprights_everything(self):
		st = make_state()
		st.model.rots.fill(-2)
		pasyans4.zero_cards(st)
		self.assertFalse((st.model.rots != 0).any())
		self.assertIn("zeroed", st.status_msg.get().lower())


class ShowCardRotTest(unittest.TestCase):
	def test_pastes_rotated_face(self):
		st = make_state()
		reveal(st, 0, 0, 3)
		pasyans4.show_card_rot(st, 0, 0, 1)
		self.assertTrue(st.pimages[0].calls)

	def test_unseen_cell_returns_early(self):
		st = make_state()
		pasyans4.show_card_rot(st, 0, 0, 1)
		self.assertFalse(st.pimages[0].calls)

	def test_uncached_face_returns_early(self):
		st = make_state(faces=FaceStore(DECK_SIZE, compositor=None))
		reveal(st, 0, 0, 3)
		pasyans4.show_card_rot(st, 0, 0, 1)
		self.assertFalse(st.pimages[0].calls)


# ===========================================================================
# Sessions (save auto-names; load goes through the open-dialog)
# ===========================================================================


class SessionRoundTripTest(unittest.TestCase):
	def setUp(self):
		self.dirpath = pathlib.Path(tempfile.mkdtemp())

	def test_save_writes_timestamped_json(self):
		st = make_state(tmp_path=self.dirpath)
		reveal(st, 1, 2, 4)
		pasyans4.save_session(st)
		files = list(self.dirpath.glob("pasyans_*.json"))
		self.assertEqual(len(files), 1)
		self.assertIn("saved", st.status_msg.get().lower())
		data = json.loads(files[0].read_text())
		self.assertEqual(data["grid_rows"], GRID_SIZE)
		self.assertEqual(data["deck_size"], DECK_SIZE)

	def test_load_restores_buffers(self):
		saver = make_state(tmp_path=self.dirpath)
		reveal(saver, 1, 2, 4)
		saver.model.rots[1, 2] = -1
		pasyans4.save_session(saver)
		path = next(iter(self.dirpath.glob("pasyans_*.json")))
		fresh = make_state(tmp_path=self.dirpath)
		with mock.patch.object(pasyans4.filedialog, "askopenfilename",
		                       return_value=str(path)):
			pasyans4.load_session(fresh)
		self.assertEqual(int(fresh.model.spread[1, 2]), 4)
		self.assertEqual(int(fresh.model.rots[1, 2]), -1)
		self.assertNotEqual(fresh.status_msg.get(), "")

	def test_load_cancelled_reports_cancel(self):
		st = make_state()
		with mock.patch.object(pasyans4.filedialog, "askopenfilename",
		                       return_value=""):
			pasyans4.load_session(st)
		self.assertIn("cancelled", st.status_msg.get().lower())
		self.assertEqual(int(st.model.spread[1, 2]), UNSET_CARD)

	def test_load_bad_json_reports_failure(self):
		path = self.dirpath / "bad.json"
		path.write_text("{not json")
		st = make_state(tmp_path=self.dirpath)
		with mock.patch.object(pasyans4.filedialog, "askopenfilename",
		                       return_value=str(path)):
			pasyans4.load_session(st)
		self.assertIn("failed", st.status_msg.get().lower())


# ===========================================================================
# Remote-change repaint (polls st.model; needs root + worker)
# ===========================================================================


class RepaintPollTest(unittest.TestCase):
	def test_without_root_it_is_a_no_op(self):
		st = with_(make_state(worker=True), root=None)
		reveal(st, 0, 0, 4)
		pasyans4.repaint_after_remote_change(st)
		self.assertEqual(st.face_worker.requested, [])

	def test_out_of_range_warns_to_stderr_and_skips(self):
		st = make_state(root=True, worker=True)
		st.model.spread[0, 0] = DECK_SIZE + 50  # np.byte-safe nonsense value
		stderr = io.StringIO()
		with contextlib.redirect_stderr(stderr):
			pasyans4.repaint_after_remote_change(st)
		self.assertIn("[warn]", stderr.getvalue())
		self.assertEqual(st.waiting_faces, {})

	def test_uncached_cell_queues_generation(self):
		st = make_state(root=True, worker=True,
		                faces=FaceStore(DECK_SIZE, compositor=None))
		reveal(st, 0, 0, 4)
		pasyans4.repaint_after_remote_change(st)
		self.assertEqual(st.face_worker.requested, [4])
		self.assertEqual(st.waiting_faces.get(4), (0, 0))
		self.assertTrue(st.pimages[0].calls, "busy overlay should be pasted")

	def test_cached_cell_paints_directly(self):
		st = make_state(root=True, worker=True)  # faces pre-seeded
		reveal(st, 1, 1, 4)
		idx = 1 * GRID_SIZE + 1
		pasyans4.repaint_after_remote_change(st)
		self.assertEqual(st.face_worker.requested, [])
		self.assertTrue(st.pimages[idx].calls)


# ===========================================================================
# Lazy-face pipeline: request -> busy overlay -> drain -> paint
# ===========================================================================


class FacePipelineTest(unittest.TestCase):
	def test_request_queues_and_pastes_overlay(self):
		st = make_state(worker=True, faces=FaceStore(DECK_SIZE, compositor=None))
		reveal(st, 0, 0, 4)
		self.assertTrue(pasyans4._request_face(st, 0, 0))
		self.assertEqual(st.face_worker.requested, [4])
		self.assertEqual(st.waiting_faces.get(4), (0, 0))
		self.assertTrue(st.pimages[0].calls, "overlay image pasted over the cell")

	def test_refused_request_leaves_nothing_behind(self):
		st = make_state(worker=True, faces=FaceStore(DECK_SIZE, compositor=None))
		st.face_worker.refused.add(4)
		reveal(st, 0, 0, 4)
		self.assertFalse(pasyans4._request_face(st, 0, 0))
		self.assertEqual(st.waiting_faces, {})

	def test_cached_face_needs_no_request(self):
		st = make_state(worker=True)  # seeded faces
		reveal(st, 0, 0, 4)
		self.assertFalse(pasyans4._request_face(st, 0, 0))
		self.assertEqual(st.face_worker.requested, [])
		self.assertEqual(st.waiting_faces, {})

	def test_hidden_or_out_of_range_cells_are_ignored(self):
		st = make_state(worker=True)
		self.assertFalse(pasyans4._request_face(st, 0, 0))  # still UNSET
		st.model.spread[0, 0] = DECK_SIZE + 50
		self.assertFalse(pasyans4._request_face(st, 0, 0))

	def test_paint_drains_ready_cards(self):
		st = make_state(worker=True)
		reveal(st, 0, 0, 4)
		st.waiting_faces[4] = (0, 0)
		st.face_worker.mark_ready(4)
		painted = pasyans4._paint_ready_faces(st)
		self.assertEqual(painted, 1)
		self.assertEqual(st.waiting_faces, {})
		self.assertTrue(st.pimages[0].calls)

	def test_paint_drops_slots_the_board_moved_on_from(self):
		st = make_state(worker=True)
		reveal(st, 0, 0, 7)  # board says 7, queue still expects 4
		st.waiting_faces[4] = (0, 0)
		st.face_worker.mark_ready(4)
		painted = pasyans4._paint_ready_faces(st)
		self.assertEqual(painted, 0)
		self.assertEqual(st.waiting_faces, {})

	def test_pump_repaints_then_reschedules(self):
		st = make_state(root=True)
		with mock.patch.object(pasyans4, "_paint_ready_faces") as paint:
			pasyans4._face_pump(st)
		paint.assert_called_once_with(st)
		self.assertEqual(len(st.root.after_calls), 1)


# ===========================================================================
# Match interpretation labels
# ===========================================================================


class ShowMatchDetailsTest(unittest.TestCase):
	def test_no_definitions_shortcircuits_before_rendering(self):
		st = make_state()
		with mock.patch.object(pasyans4, "render_label_table") as render, \
		     mock.patch.object(pasyans4, "find_matches"):
			pasyans4.show_match_details(st)  # card_defs None
		render.assert_not_called()

	def test_full_render_feeds_natural_flagged_rows(self):
		st = with_(make_state(),
		           card_defs=np.full((DECK_SIZE, 8), "X", dtype=object),
		           frm=FakeFrame())
		st.model.matches = [[7, 3, 5]]
		st.model.natural_matches[(5 - 1) % GRID_SIZE, (5 - 1) // GRID_SIZE] = 1
		with mock.patch.object(pasyans4, "clear_labels") as cleared, \
		     mock.patch.object(pasyans4, "render_label_table") as render, \
		     mock.patch.object(pasyans4, "find_matches"), \
		     mock.patch.object(pasyans4, "show_card_rot"), \
		     mock.patch.object(pasyans4, "_update_status"):
			pasyans4.show_match_details(st)
		cleared.assert_called_once_with(st.frm)
		render.assert_called_once()
		blob = str(render.call_args)
		self.assertIn("in position 3", blob)   # head line names the position code
		self.assertIn("(location 5)", blob)    # raw location echoed
		self.assertIn("NATURAL", blob)         # natural-match suffix present


if __name__ == "__main__":
	unittest.main()
