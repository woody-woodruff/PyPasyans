"""
utils.tests.test_faces -- tests for :mod:`pasyans.faces`.

Two properties are worth pinning down, because both were wrong before this module
existed:

* a face is composed exactly once even when a browser HTTP worker races the Tk main
  thread for it -- composition is serialised against itself, but not against reads;
* generating a face never means taking that lock twice from one caller.  The old GUI
  code acquired the image lock around its whole board scan and again inside the loop to
  build a missing face, which deadlocked permanently as soon as the browser revealed a
  card Tk had not drawn yet -- see :func:`test_repaint_after_remote_change_survives_a_missing_face`.
"""

from __future__ import annotations

import pathlib
import threading
import time
from tkinter import StringVar
from typing import cast

import pytest
from PIL import Image

import pasyans4  # host module for the repaint tests; main() is never called
from pasyans.app import GuiState
from pasyans.deck import UNSET_CARD
from pasyans.faces import FaceStore, FaceWorker

############################################################################################################################
# FaceStore unit tests
############################################################################################################################


class _FakeCompositor:
	"""Stand-in for ``CardCompositor`` that counts compositions.

	With *block_first* the very first composition parks inside :meth:`generate_face`
	until the test releases it, which is how the concurrency case below forces two
	callers into the same window.
	"""

	def __init__(self, *, block_first: bool = False) -> None:
		self.calls: list[int] = []
		self.block_first = block_first
		self.entered = threading.Event()
		self.release = threading.Event()

	def generate_face(self, card: int) -> Image.Image:
		self.calls.append(card)
		if self.block_first and len(self.calls) == 1:
			self.entered.set()
			assert self.release.wait(5), "test forgot to release the compositor"
		return Image.new("RGB", (4, 3), (card % 256, 0, 0))


def test_ensure_composes_once_and_caches():
	comp = _FakeCompositor()
	store = FaceStore(3, comp)
	assert store.get(1) is None, "a face must not exist before ensure()"
	assert store.ensure(1) is True
	assert comp.calls == [1]
	assert store.get(1) is not None
	assert store.ensure(1) is False, "ensure() re-ran on an already-loaded slot"
	assert comp.calls == [1], "the compositor ran twice for one card"


def test_concurrent_ensures_compose_the_face_once():
	comp = _FakeCompositor(block_first=True)
	store = FaceStore(2, comp)
	results: list[bool] = []

	def worker():
		results.append(store.ensure(0))

	thread = threading.Thread(target=worker)
	thread.start()
	assert comp.entered.wait(2), "the first caller never reached the compositor"
	# Second caller arrives while the first still holds the lock mid-composition, so it
	# can only be served after the face is published -- and then finds it already there.
	second = threading.Thread(target=worker)
	second.start()
	comp.release.set()
	thread.join(timeout=5)
	second.join(timeout=5)
	assert not thread.is_alive() and not second.is_alive(), "a caller hung on the face lock"
	assert comp.calls == [0], f"face composed {len(comp.calls)} times under contention"
	assert sorted(results) == [False, True], f"unexpected ensure() results: {results}"


def test_out_of_range_indices_are_rejected():
	store = FaceStore(3, _FakeCompositor())
	assert store.deck_size == 3
	for bad in (-1, 3, 99):
		assert store.get(bad) is None, f"index {bad} wrapped around to a real face"
		with pytest.raises(IndexError):
			store.ensure(bad)


def test_source_of_tracks_the_generation_lifecycle():
	store = FaceStore(3, _FakeCompositor(), initial=[None, object()])
	assert store.source_of(0) == "unrevealed"
	assert store.source_of(1) == "preset", "a supplied face must not look generated"
	store.ensure(0)
	assert store.source_of(0) == "generated"
	assert store.source_of(9) == "out-of-range", "the dump must say why a card is unknown"


############################################################################################################################
# repaint_after_remote_change -- the deadlock regression
############################################################################################################################


class _Grid:
	"""Sparse grid keyed by ``(x, y)``, standing in for the numpy arrays on the model."""

	def __init__(self, default=0) -> None:
		self._cells: dict[tuple[int, int], int] = {}
		self._default = default

	# ``model.spread[x, y]`` reaches these as a single tuple key, as it does numpy.
	def __getitem__(self, key: tuple[int, int]) -> int:
		return int(self._cells.get(key, self._default))

	def __setitem__(self, key: tuple[int, int], value: int) -> None:
		self._cells[key] = value


class _Var:
	"""Enough of ``tk.StringVar`` for the status bar writes."""

	def set(self, value: str) -> None:  # pragma: no cover - trivial sink
		pass


def test_faceworker_composes_requested_faces_off_thread():
	"""A real :class:`FaceWorker` over a stub store: request -> compose -> take_ready.

	The worker thread must do the composing (not the caller), report the card exactly
	once through ``take_ready``, and treat an already-cached card as a no-op.
	"""

	class _StubStore:
		def __init__(self) -> None:
			self.faces: dict[int, object] = {}
			self.composed: list[int] = []
			self.lock = threading.Lock()

		def get(self, card: int):
			return self.faces.get(card)

		def ensure(self, card: int) -> bool:
			time.sleep(0.02)  # stand in for PIL; long enough to prove "off-thread"
			with self.lock:
				self.faces[card] = object()
				self.composed.append(card)
			return True

	store = _StubStore()
	worker = FaceWorker(store)  # type: ignore[arg-type]
	assert worker.request(3) is True, "an uncached card must queue"
	assert worker.request(3) is False, "a pending card must not queue twice"
	deadline = time.monotonic() + 5
	ready: list[int] = []
	while time.monotonic() < deadline and not ready:
		ready = worker.take_ready()
		if not ready:
			time.sleep(0.01)
	assert ready == [3], f"worker never reported the finished face: {ready!r}"
	assert store.composed == [3], f"caller thread composed instead: {store.composed!r}"
	assert worker.request(3) is False, "a cached card must be a no-op"
	assert store.composed == [3], "cached card was recomposed"


class _FakeStore:
	"""Face store double: records every ``ensure`` instead of composing anything."""

	#: Set by :func:`_install_fake_model`: the paired recording worker.
	worker: _FakeWorker

	def __init__(self, deck_size: int, faces: list) -> None:
		self.faces = faces
		self.built: list[int] = []
		self.deck_size = deck_size

	def get(self, card: int):
		if 0 <= card < len(self.faces):
			return self.faces[card]
		return None

	def ensure(self, card: int) -> bool:
		if not 0 <= card < self.deck_size:
			raise IndexError(f"card index {card} outside a deck of {self.deck_size}")
		if self.faces[card] is not None:
			return False
		self.built.append(card)
		self.faces[card] = object()
		return True


class _FakeWorker:
	"""Stands in for :class:`pasyans.faces.FaceWorker`: serves faces from the store
	and records queue requests instead of running a thread.

	``request`` always answers False -- no loading overlay in unit tests; the
	overlay's own wiring is covered by the FaceWorker and pump tests.
	"""

	def __init__(self, store: _FakeStore) -> None:
		self.store = store
		self.requests: list[int] = []

	def get(self, card: int):
		return self.store.get(card)

	def request(self, card: int) -> bool:
		# Mirrors FaceWorker.request: a cached face is a no-op, nothing new queues.
		if self.store.get(card) is None:
			self.requests.append(card)
		return False


class _RotRecorder:
	"""Replacement for ``show_card_rot`` that records what would have been drawn."""

	def __init__(self) -> None:
		self.calls: list[tuple[int, int, int]] = []

	def __call__(self, st: object, x: int, y: int, r: int) -> None:
		self.calls.append((x, y, r))

	def clear(self) -> None:
		self.calls.clear()


_ROT = _RotRecorder()
_SAVED: dict[str, object] = {}


def _install_fake_model(spread: _Grid, rots: _Grid, *, void_cells=frozenset(), deck_size=2):
	"""Point the GUI globals at fakes; return the previous values for :func:`_restore`."""
	store = _FakeStore(deck_size, [None] * deck_size)
	worker = _FakeWorker(store)
	store.worker = worker
	names = (
		"root",
		"model",
		"_faces",
		"_face_worker",
		"_status_revealed",
		"_status_matches",
		"GRID_COLS",
		"GRID_ROWS",
		"show_card_rot",
		"_pairing_store",
	)
	saved = {name: getattr(pasyans4, name, "__unset__") for name in names}
	patch = {
		"root": object(),  # truthiness is all repaint asks for
		"model": type(
			"M",
			(),
			{
				"spread": spread,
				"rots": rots,
				"void_cells": set(void_cells),
				"deck_size": deck_size,
				"matches": (),
			},
		)(),
		"_faces": store,
		"_face_worker": worker,
		"_status_revealed": _Var(),
		"_status_matches": _Var(),
		"GRID_COLS": 2,
		"GRID_ROWS": 2,
		"show_card_rot": _ROT,
		"_pairing_store": None,  # keeps the notify branch inert
	}
	for name, value in patch.items():
		setattr(pasyans4, name, value)
	state = GuiState(
		model=patch["model"],
		faces=cast(FaceStore, store),
		face_worker=cast(FaceWorker, worker),
		pimages=[],
		slot_images={},
		card_size=10,
		mat_border=1,
		nat_border=1,
		seed_var=cast("StringVar", _Var()),
		status_msg=cast("StringVar", _Var()),
		status_revealed=cast("StringVar", _Var()),
		status_matches=cast("StringVar", _Var()),
		sessions_dir=pathlib.Path(""),
	)
	return saved, store, state


def _restore(saved: dict[str, object]) -> None:
	for name, value in saved.items():
		if value == "__unset__":
			try:
				delattr(pasyans4, name)
			except AttributeError:  # pragma: no cover - defensive
				pass
		else:
			setattr(pasyans4, name, value)
	saved.clear()


def _call_within(seconds: float, fn) -> None:
	"""Call *fn* on a worker thread, failing the test instead of hanging the suite.

	A hang here is the bug being tested for, so it has to surface as a failure rather
	than stall the run.
	"""
	done = threading.Event()
	failure: list[BaseException] = []

	def run():
		try:
			fn()
		except BaseException as exc:  # noqa: BLE001 - any shape is a failure
			failure.append(exc)
		finally:
			done.set()

	thread = threading.Thread(target=run, daemon=True)
	thread.start()
	assert done.wait(seconds), f"{fn.__name__} never returned -- it took the face lock twice"
	assert not failure, f"{fn.__name__} raised {failure[0]!r}"


def test_repaint_after_remote_change_survives_a_missing_face():
	"""A card the browser revealed but Tk never drew must be queued, not deadlock.

	``rots`` sign-encodes state, so the negative rotation here marks a match-locked card
	whose face is still on screen: magnitude is the rotation, and the face is due.
	"""
	spread, rots = _Grid(UNSET_CARD), _Grid(0)
	spread[0, 0] = 0
	rots[0, 0] = -2  # locked at rotation 2
	saved, store, state = _install_fake_model(spread, rots)
	_ROT.clear()
	try:
		_call_within(5, lambda: pasyans4.repaint_after_remote_change(state))
		assert store.worker.requests == [0], "the browser-revealed card was never queued"
		assert _ROT.calls == [(0, 0, 2)], f"drew the wrong cells: {_ROT.calls}"
	finally:
		_restore(saved)


def test_repaint_after_remote_change_does_not_regenerate_existing_faces():
	spread, rots = _Grid(UNSET_CARD), _Grid(0)
	spread[0, 0] = 0
	rots[0, 0] = 1
	saved, store, state = _install_fake_model(spread, rots)
	store.faces[0] = object()  # already loaded
	_ROT.clear()
	try:
		_call_within(5, lambda: pasyans4.repaint_after_remote_change(state))
		assert store.worker.requests == [], "repaint re-queued a face that was already loaded"
		assert _ROT.calls == [(0, 0, 1)], f"drew the wrong cells: {_ROT.calls}"
	finally:
		_restore(saved)


def test_repaint_after_remote_change_leaves_voids_and_gaps_alone():
	"""Void slots belong to the slot art, and empty slots keep whatever they show."""
	spread, rots = _Grid(UNSET_CARD), _Grid(0)
	spread[1, 1] = 0  # the only real card
	saved, store, state = _install_fake_model(spread, rots, void_cells={(0, 0)})
	_ROT.clear()
	try:
		_call_within(5, lambda: pasyans4.repaint_after_remote_change(state))
		assert store.worker.requests == [0]
		assert _ROT.calls == [(1, 1, 0)], f"drew void or empty cells: {_ROT.calls}"
	finally:
		_restore(saved)
