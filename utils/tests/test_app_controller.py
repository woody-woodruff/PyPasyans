#!/usr/bin/env python3
"""utils/tests/test_app_controller.py — unit tests for the Tk-thread pump.

Covers :class:`pasyans.app_controller.AppController`: the ordering contract inside one
step (publish inbound browser clicks, then drain FIFO, then reconcile), the version guard
that keeps the local player's own moves from triggering a redundant full-grid repaint, and
the no-web-bridge path where there is nothing to publish. Rendering stays injected, so all
assertions are on recorded sink calls -- no GUI needed.
"""

from __future__ import annotations

import unittest
from collections.abc import Callable

import numpy as np

from pasyans.app_controller import AppController
from pasyans.events import EventBus, LocalClick, RemoteClick, Reset
from pasyans.model import BoardModel


def _card_list(edges: list) -> np.ndarray:
	# Same shape the production loader hands ``BoardModel``: a byte array of edge nibbles.
	return np.array(edges, dtype=np.byte)


def _model() -> BoardModel:
	"""A 2x2 board of plain cards; enough state for real click/reset mutations."""
	return BoardModel(_card_list([[1, 2, 3, 4]] * 4), 2, 2)


class _Recorder:
	"""Callable that appends its arguments, standing in for a Tk paint helper."""

	def __init__(self) -> None:
		self.calls: list = []

	def click(self, x: int, y: int) -> None:
		self.calls.append(("click", x, y))

	def reset(self) -> None:
		self.calls.append(("reset",))

	def paint(self) -> None:
		self.calls.append(("paint",))

	def names(self) -> list[str]:
		return [c[0] for c in self.calls]


class _FakeStore:
	"""Safe-keep stand-in handing out a fixed batch of browser clicks once."""

	def __init__(self, clicks: list[tuple[int, int]]) -> None:
		self._pending = list(clicks)
		self.taken = 0

	def take_clicks(self) -> list[tuple[int, int]]:
		self.taken += 1
		out, self._pending = self._pending, []
		return out


def _controller(
	model: BoardModel | None = None,
	*,
	store: _FakeStore | None = None,
	click_sink: Callable[[int, int], None] | None = None,
) -> tuple[AppController, _Recorder, EventBus, BoardModel]:
	rec = _Recorder()
	bus = EventBus()
	m = model if model is not None else _model()
	app = AppController(
		m,
		bus,
		click_sink=click_sink if click_sink is not None else rec.click,
		reset_sink=rec.reset,
		repaint_fn=rec.paint,
		pairing_store=store,
	)
	return app, rec, bus, m


class TestStepOrdering(unittest.TestCase):
	def test_applies_queued_browser_clicks(self):
		app, rec, _, _ = _controller(store=_FakeStore([(0, 0), (1, 1)]))
		result = app.step()
		self.assertEqual(rec.calls, [("click", 0, 0), ("click", 1, 1)])
		self.assertEqual(result.applied, 2)

	def test_pre_existing_bus_command_runs_before_a_published_click(self):
		# The store is drained onto the bus *before* dispatch, so anything already queued
		# (an operator reply, say) keeps its place ahead of an inbound browser click.
		app, rec, bus, _ = _controller(store=_FakeStore([(1, 1)]))
		bus.publish(LocalClick(x=0, y=0))
		app.step()
		self.assertEqual(rec.calls, [("click", 0, 0), ("click", 1, 1)])

	def test_reset_reaches_the_reset_sink(self):
		app, rec, bus, _ = _controller()
		bus.publish(Reset())
		app.step()
		self.assertEqual(rec.calls, [("reset",)])

	def test_no_store_publishes_nothing_but_still_drains(self):
		app, rec, bus, _ = _controller()  # pairing_store=None: headless run
		bus.publish(RemoteClick(token="", x=1, y=0))
		result = app.step()
		self.assertEqual(rec.calls, [("click", 1, 0)])
		self.assertFalse(result.repainted)

	def test_empty_step_is_quiet_and_does_not_touch_the_store(self):
		store = _FakeStore([])
		app, rec, _, _ = _controller(store=store)
		# A store hands out its batch once; publishing zero clicks must not even ask it.
		app.publish_queued_remote_clicks()
		self.assertEqual(store.taken, 1)
		before = store.taken
		result = app.step()
		self.assertEqual(before, 1)
		self.assertEqual(result, type(result)(applied=0, repainted=False))
		self.assertEqual(rec.names(), [])

	def test_multiple_steps_keep_fifo_order_across_passes(self):
		app, rec, bus, _ = _controller(store=_FakeStore([(0, 1)]))
		bus.publish(LocalClick(x=0, y=0))
		app.step()
		bus.publish(LocalClick(x=1, y=1))
		app.step()
		self.assertEqual(rec.calls, [("click", 0, 0), ("click", 0, 1), ("click", 1, 1)])


class TestVersionGuard(unittest.TestCase):
	def test_construction_alone_never_looks_like_a_remote_change(self):
		app, rec, _, _ = _controller()
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(rec.names(), [])

	def test_out_of_band_mutation_repaints_once(self):
		app, rec, _, m = _controller()
		m.zero()  # another device moved; version bumps
		self.assertTrue(app.reconcile_remote())
		self.assertEqual(rec.names(), ["paint"])
		# Stamped by the reconcile itself, so a second look is a no-op.
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(rec.names(), ["paint"])

	def test_stamp_version_suppresses_repaint_for_local_work(self):
		app, rec, _, m = _controller()
		m.deck[0] = 7
		app.stamp_version()  # Tk already painted this as part of its own handler
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(rec.names(), [])

	def test_step_reports_repaint_only_when_the_version_moved(self):
		app, rec, _, m = _controller()
		self.assertFalse(app.step().repainted)
		m.zero()
		self.assertTrue(app.step().repainted)
		self.assertFalse(app.step().repainted)
		self.assertEqual(rec.names(), ["paint"])

	def test_reconcile_survives_a_full_reset(self):
		# ``reset`` mutates the model on this thread; stamping after it must leave the
		# guard consistent rather than permanently behind.
		app, _, _, m = _controller()
		m.reset()
		app.stamp_version()
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(app.last_version, m.version)


class TestPublishQueuedRemoteClicks(unittest.TestCase):
	def test_returns_count_and_leaves_events_on_the_bus(self):
		store = _FakeStore([(0, 0), (1, 0), (0, 1)])
		app, _, bus, _ = _controller(store=store)
		self.assertEqual(app.publish_queued_remote_clicks(), 3)
		drained = bus.drain()
		self.assertEqual(len(drained), 3)
		self.assertEqual([(e.x, e.y) for e in drained if isinstance(e, RemoteClick)], [(0, 0), (1, 0), (0, 1)])

	def test_token_is_empty_by_contract(self):
		# ``token`` is reserved for the undo path; remote clicks carry none.
		app, _, bus, _ = _controller(store=_FakeStore([(0, 0)]))
		app.publish_queued_remote_clicks()
		event = bus.drain()[0]
		assert isinstance(event, RemoteClick)
		self.assertEqual(event.token, "")

	def test_without_a_store_returns_zero(self):
		app, _, _, _ = _controller()
		self.assertEqual(app.publish_queued_remote_clicks(), 0)


class TestSinksAreTheOnlyMutationPath(unittest.TestCase):
	def test_click_sink_mutating_the_model_does_not_double_paint(self):
		# Production wires click_sink to the canvas helper, which paints AND leaves the
		# model stamped elsewhere; here the sink mutates the model directly, which is the
		# case the guard exists for.
		m = _model()
		holder: list = []

		def sink(x: int, y: int) -> None:
			m.click(x, y)
			holder[0].stamp_version()

		app, rec, bus, _ = _controller(m, click_sink=sink)
		holder.append(app)
		bus.publish(LocalClick(x=0, y=0))
		result = app.step()
		self.assertEqual(result.applied, 1)
		self.assertFalse(result.repainted)
		self.assertEqual(rec.names(), [])

	def test_unstamped_sink_mutation_is_caught_by_the_guard(self):
		# Same mutation without stamping -- exactly what a second device looks like --
		# must be picked up on the next pass.
		m = _model()

		def sink(x: int, y: int) -> None:
			m.click(x, y)

		app, rec, bus, _ = _controller(m, click_sink=sink)
		bus.publish(LocalClick(x=0, y=0))
		result = app.step()
		self.assertTrue(result.repainted)
		self.assertEqual(rec.names(), ["paint"])

	def test_model_property_exposes_the_board(self):
		m = _model()
		app, _, _, _ = _controller(m)
		self.assertIs(app.model, m)


if __name__ == "__main__":
	unittest.main()
