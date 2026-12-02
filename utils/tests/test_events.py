"""Headless tests for the pure event bus."""

from __future__ import annotations

import threading

from pasyans.events import (
	Command,
	EventBus,
	LocalClick,
	OperatorReply,
	RemoteClick,
	Reset,
	StateChanged,
)


def test_drain_preserves_fifo_order():
	bus = EventBus()
	cmds: list[Command] = [LocalClick(0, 0), RemoteClick("t", 1, 2), Reset(), OperatorReply("t", "hi")]
	for c in cmds:
		bus.publish(c)
	assert bus.drain() == cmds


def test_pending_counts_queued_commands():
	bus = EventBus()
	assert bus.pending() == 0
	bus.publish(LocalClick(1, 1))
	bus.publish(Reset())
	assert bus.pending() == 2
	bus.drain(max_events=1)
	assert bus.pending() == 1


def test_drain_respects_max_and_leaves_remainder():
	bus = EventBus()
	for i in range(5):
		bus.publish(LocalClick(i, 0))
	first = bus.drain(max_events=3)
	assert first == [LocalClick(i, 0) for i in range(3)]
	assert bus.pending() == 2
	rest = bus.drain()
	assert rest == [LocalClick(i, 0) for i in range(3, 5)]
	assert bus.pending() == 0


def test_concurrent_publish_loses_nothing():
	bus = EventBus()
	n_threads, per_thread = 8, 250

	def worker(tid: int) -> None:
		for k in range(per_thread):
			bus.publish(LocalClick(tid, k))

	threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
	for t in threads:
		t.start()
	for t in threads:
		t.join()

	assert bus.pending() == n_threads * per_thread
	drained = bus.drain()
	assert len(drained) == n_threads * per_thread
	# every (tid, k) pair present exactly once regardless of interleaving
	pairs = {(c.x, c.y) for c in drained if isinstance(c, LocalClick)}
	assert pairs == {(t, k) for t in range(n_threads) for k in range(per_thread)}


def test_notify_delivers_to_all_subscribers():
	bus = EventBus()
	got_a: list[StateChanged] = []
	got_b: list[StateChanged] = []
	bus.subscribe(got_a.append)
	bus.subscribe(got_b.append)
	ev = StateChanged(version=7)
	bus.notify(ev)
	assert got_a == [ev] and got_b == [ev]
	assert bus.subscriber_count() == 2


def test_unsubscribe_stops_delivery():
	bus = EventBus()
	seen: list[int] = []
	unsub = bus.subscribe(lambda e: seen.append(e.version))
	bus.notify(StateChanged(1))
	unsub()
	bus.notify(StateChanged(2))
	assert seen == [1]
	assert bus.subscriber_count() == 0


def test_one_failing_subscriber_does_not_block_others():
	bus = EventBus()
	seen: list[int] = []

	def boom(_e: object) -> None:
		raise RuntimeError("subscriber exploded")

	bus.subscribe(boom)
	bus.subscribe(lambda e: seen.append(e.version))
	bus.notify(StateChanged(42))  # must not raise into caller
	assert seen == [42]


def test_double_unsubscribe_is_benign():
	bus = EventBus()
	unsub = bus.subscribe(lambda _e: None)
	unsub()
	unsub()  # second call should be a harmless no-op
	assert bus.subscriber_count() == 0
