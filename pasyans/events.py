"""Thread-safe event bus: the single funnel for every Pasyans input.

Design (see ``docs/PLAN-modular-event-loop-refactor.md`` §3):

* **Commands** are inbound *intents* -- a local mouse click, a remote web click, an
  operator reply, a reset. They may be ``publish``-ed from **any** thread (the web /
  SSE handlers included) and land in a FIFO queue. Only the Tk main thread ever
  ``drain``-s them and mutates game state, which keeps all mutation on one thread
  without requiring those other threads to touch Tkinter.

* **Notifications** are outward *broadcasts* -- e.g. "state changed at version v".
  They are emitted on the Tk thread after a committed mutation and delivered
  synchronously to whatever has subscribed (the SSE broadcaster, the status line...).
  This replaces today's parallel ``notify(...)`` push plus a defensive version-poll.

The bus owns no game logic and imports nothing from Tkinter or ``pasyans4``, so it is
fully testable headlessly. Wiring it into the app happens in a later phase.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

__all__ = [
	"Command",
	"EventBus",
	"LocalClick",
	"Notification",
	"OperatorReply",
	"RemoteClick",
	"Reset",
	"StateChanged",
]


# --- Commands (inbound intents) ---------------------------------------------------


@dataclass(frozen=True)
class LocalClick:
	"""A click on the desktop canvas at grid coordinates ``(x, y)``."""

	x: int
	y: int


@dataclass(frozen=True)
class RemoteClick:
	"""A click forwarded from a paired browser session."""

	token: str
	x: int
	y: int


@dataclass(frozen=True)
class OperatorReply:
	"""Free-text reply from the human operator to a waiting visitor."""

	token: str
	text: str


@dataclass(frozen=True)
class Reset:
	"""Start a fresh deal."""


#: Anything that requests a state transition. Consumed only on the Tk thread.
Command = LocalClick | RemoteClick | OperatorReply | Reset


# --- Notifications (outward broadcasts) ------------------------------------------


@dataclass(frozen=True)
class StateChanged:
	"""Game state advanced to ``version``; subscribers may repaint / push."""

	version: int


#: Anything broadcast back out to the world after a committed mutation.
Notification = StateChanged


class EventBus:
	"""FIFO command queue plus a synchronous notification dispatcher.

	Thread-safety contract: :meth:`publish` and :meth:`pending` are safe to call from
	any thread. :meth:`drain` is intended for the Tk main thread. :meth:`subscribe` /
	:meth:`notify` are likewise meant for the main thread, though subscription is
	guarded by its own lock so registration from a worker is harmless.
	"""

	def __init__(self) -> None:
		self._queue: deque[Command] = deque()
		self._queue_lock = threading.Lock()
		self._subscribers: list[Callable[[Notification], None]] = []
		self._sub_lock = threading.Lock()

	# -- commands ----------------------------------------------------------------

	def publish(self, event: Command) -> None:
		"""Enqueue a command. Safe from any thread; never blocks meaningfully."""
		with self._queue_lock:
			self._queue.append(event)

	def pending(self) -> int:
		"""Number of commands currently awaiting a drain."""
		with self._queue_lock:
			return len(self._queue)

	def drain(self, max_events: int | None = None) -> list[Command]:
		"""Pop up to ``max_events`` commands in FIFO order (all if ``None``).

		Returning a snapshot list lets the caller dispatch outside the lock, so a slow
		handler cannot stall publishers.
		"""
		out: list[Command] = []
		with self._queue_lock:
			limit = len(self._queue) if max_events is None else min(max_events, len(self._queue))
			for _ in range(limit):
				out.append(self._queue.popleft())
		return out

	# -- notifications -------------------------------------------------------------

	def subscribe(self, callback: Callable[[Notification], None]) -> Callable[[], None]:
		"""Register a notification listener; return a callable that unsubscribes it."""
		with self._sub_lock:
			self._subscribers.append(callback)

		def unsubscribe() -> None:
			with self._sub_lock:
				try:
					self._subscribers.remove(callback)
				except ValueError:  # pragma: no cover - double-unsubscribe is benign
					pass

		return unsubscribe

	def subscriber_count(self) -> int:
		with self._sub_lock:
			return len(self._subscribers)

	def notify(self, event: Notification) -> None:
		"""Broadcast to every subscriber, isolating individual handler failures.

		A misbehaving subscriber must not abort the rest nor bubble into the Tk event
		loop, so exceptions are swallowed here (delivery is best-effort).
		"""
		with self._sub_lock:
			targets: Iterable[Callable[[Notification], None]] = tuple(self._subscribers)
		for cb in targets:
			try:
				cb(event)
			except Exception:  # noqa: BLE001 - isolate subscriber failures by design
				continue
