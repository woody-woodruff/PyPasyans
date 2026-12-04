"""Unit tests for the headless command pump (:mod:`pasyans.pump`).

These drive dispatcher ordering and command-to-action mapping with stubbed sinks -- no
Tk, no GUI -- which is what closes the ``pasyans4`` event-pump coverage gap.
"""

from __future__ import annotations

import unittest

from pasyans.events import EventBus, LocalClick, OperatorReply, RemoteClick, Reset
from pasyans.pump import apply_command, dispatch, drain_pairing_clicks


class _Recorder:
	"""Collects sink calls so tests can assert exact ordering."""

	def __init__(self) -> None:
		self.clicks: list[tuple[int, int]] = []
		self.resets = 0

	def click(self, x: int, y: int) -> None:
		self.clicks.append((x, y))

	def reset(self) -> None:
		self.resets += 1


class ApplyCommandTest(unittest.TestCase):
	def test_local_and_remote_clicks_map_to_click_sink(self) -> None:
		rec = _Recorder()
		apply_command(LocalClick(1, 2), click=rec.click, reset=rec.reset)
		apply_command(RemoteClick("tok", 3, 4), click=rec.click, reset=rec.reset)
		self.assertEqual(rec.clicks, [(1, 2), (3, 4)])
		self.assertEqual(rec.resets, 0)

	def test_reset_maps_to_reset_sink(self) -> None:
		rec = _Recorder()
		apply_command(Reset(), click=rec.click, reset=rec.reset)
		self.assertEqual(rec.resets, 1)
		self.assertEqual(rec.clicks, [])

	def test_operator_reply_is_ignored(self) -> None:
		rec = _Recorder()
		apply_command(OperatorReply("t", "ok"), click=rec.click, reset=rec.reset)
		self.assertEqual(rec.clicks, [])
		self.assertEqual(rec.resets, 0)


class DispatchTest(unittest.TestCase):
	def test_drains_fifo_in_order(self) -> None:
		bus = EventBus()
		bus.publish(RemoteClick("tok", 1, 2))
		bus.publish(Reset())
		bus.publish(LocalClick(5, 6))
		rec = _Recorder()
		applied = dispatch(bus, click=rec.click, reset=rec.reset)
		self.assertEqual(applied, 3)
		self.assertEqual(rec.clicks, [(1, 2), (5, 6)])
		self.assertEqual(rec.resets, 1)

	def test_empty_bus_applies_nothing(self) -> None:
		rec = _Recorder()
		self.assertEqual(dispatch(EventBus(), click=rec.click, reset=rec.reset), 0)
		self.assertEqual(rec.clicks, [])
		self.assertEqual(rec.resets, 0)

	def test_drain_leaves_bus_empty(self) -> None:
		bus = EventBus()
		bus.publish(Reset())
		dispatch(bus, click=lambda *_: None, reset=lambda: None)
		self.assertEqual(bus.drain(), [])


class _FakeStore:
	"""Stands in for PairingStore: hands back queued clicks once."""

	def __init__(self, clicks: list[tuple[int, int]]) -> None:
		self._clicks = clicks

	def take_clicks(self) -> list[tuple[int, int]]:
		taken, self._clicks = self._clicks, []
		return taken


class DrainPairingClicksTest(unittest.TestCase):
	def test_applies_each_queued_click_in_order(self) -> None:
		rec = _Recorder()
		store = _FakeStore([(1, 2), (3, 4)])
		applied = drain_pairing_clicks(store, click=rec.click)
		self.assertEqual(applied, 2)
		self.assertEqual(rec.clicks, [(1, 2), (3, 4)])

	def test_no_queued_clicks_applies_nothing(self) -> None:
		rec = _Recorder()
		self.assertEqual(drain_pairing_clicks(_FakeStore([]), click=rec.click), 0)
		self.assertEqual(rec.clicks, [])

	def test_store_is_drained_after_call(self) -> None:
		store = _FakeStore([(9, 9)])
		drain_pairing_clicks(store, click=lambda *_: None)
		self.assertEqual(store.take_clicks(), [])


if __name__ == "__main__":
	unittest.main()
